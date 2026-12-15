"""Manage a process-local, serial CMF worker."""

import concurrent.futures
import logging
import multiprocessing
import multiprocessing.util
import os
import pickle
import queue
import threading
import time
import typing as t
import uuid

from cmflib.cmf_worker_loop import worker_loop

logger = logging.getLogger(__name__)

QUEUE_CAPACITY = 128


class CmfAsyncError(RuntimeError):
    """A worker operation failed, or its outcome could not be determined."""


class CmfSubprocessManager:
    """Own one worker and dispatch its results to the corresponding futures."""

    def __init__(self) -> None:
        self._owner_pid = os.getpid()
        self._submit_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._pending: t.Dict[str, t.Tuple[str, concurrent.futures.Future]] = {}
        self._sessions: t.Dict[str, t.Optional[concurrent.futures.Future]] = {}
        self._closing = False
        self._closed = False
        self._worker_error: t.Optional[str] = None
        self.task_queue = multiprocessing.Queue(maxsize=QUEUE_CAPACITY)
        self.result_queue = multiprocessing.Queue()
        self.worker_process = multiprocessing.Process(
            target=worker_loop,
            args=(self.task_queue, self.result_queue),
            name="cmf-logging-worker",
            daemon=False,
        )
        try:
            self.worker_process.start()
        except BaseException:
            self.task_queue.close()
            self.result_queue.close()
            raise
        self._dispatcher = threading.Thread(
            target=self._dispatch_results, name="cmf-result-dispatcher", daemon=True
        )
        self._dispatcher.start()
        # Drain before multiprocessing closes queue feeders and joins children.
        self._exit_finalizer = multiprocessing.util.Finalize(
            None, self._shutdown_at_exit, exitpriority=20
        )

    def _check_owner(self) -> None:
        if os.getpid() != self._owner_pid:
            raise CmfAsyncError("A CMF async session cannot be used from a forked process")

    def _check_worker(self) -> None:
        with self._state_lock:
            error = self._worker_error
        if error:
            raise CmfAsyncError(error)
        if not self.worker_process.is_alive():
            raise CmfAsyncError(
                "CMF worker exited unexpectedly; pending task outcomes are unknown"
            )

    def open_session(self, session_id: str, kwargs: t.Dict[str, t.Any]) -> None:
        self._check_owner()
        with self._submit_lock:
            if self._closing:
                raise CmfAsyncError("CMF worker is shutting down")
            with self._state_lock:
                self._sessions[session_id] = None
            try:
                self._enqueue(session_id, "_init_session", (), kwargs)
            except BaseException:
                with self._state_lock:
                    self._sessions.pop(session_id, None)
                raise

    def submit(
        self, session_id: str, method: str, args: tuple, kwargs: dict
    ) -> concurrent.futures.Future:
        self._check_owner()
        with self._submit_lock:
            if self._closing:
                raise CmfAsyncError("CMF worker is shutting down")
            with self._state_lock:
                if session_id not in self._sessions:
                    raise CmfAsyncError("CMF async session is closed")
                if self._sessions[session_id] is not None:
                    raise CmfAsyncError("CMF async session is finalizing")
            return self._enqueue(session_id, method, args, kwargs)

    def finalize_session(self, session_id: str) -> concurrent.futures.Future:
        self._check_owner()
        with self._submit_lock:
            if self._closing:
                raise CmfAsyncError("CMF worker is shutting down")
            return self._finalize_session_locked(session_id)

    def _finalize_session_locked(
        self, session_id: str, deadline: t.Optional[float] = None
    ) -> concurrent.futures.Future:
        with self._state_lock:
            if session_id not in self._sessions:
                raise CmfAsyncError("CMF async session is closed")
            existing = self._sessions[session_id]
        if existing is not None:
            return existing
        future = self._enqueue(session_id, "_finalize_session", (), {}, deadline)
        with self._state_lock:
            self._sessions[session_id] = future
        return future

    def forget_session(self, session_id: str, future: concurrent.futures.Future) -> None:
        with self._state_lock:
            if self._sessions.get(session_id) is future:
                self._sessions.pop(session_id, None)

    def _enqueue(
        self, session_id: str, method: str, args: tuple, kwargs: dict,
        deadline: t.Optional[float] = None,
    ) -> concurrent.futures.Future:
        self._check_worker()
        task_id = uuid.uuid4().hex
        # Serialize before accepting the task: Queue's feeder otherwise hides errors.
        payload = pickle.dumps((task_id, session_id, method, args, kwargs))
        future: concurrent.futures.Future = concurrent.futures.Future()
        # Submitted operations cannot be cancelled once admitted to the FIFO.
        future.set_running_or_notify_cancel()
        with self._state_lock:
            self._pending[task_id] = (session_id, future)
        try:
            while True:
                self._check_worker()
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("Timed out submitting CMF shutdown tasks")
                try:
                    self.task_queue.put(
                        payload, timeout=0.2 if remaining is None else min(0.2, remaining)
                    )
                    return future
                except queue.Full:
                    continue
        except BaseException:
            with self._state_lock:
                self._pending.pop(task_id, None)
            raise

    def _fail_pending(self, message: str) -> None:
        with self._state_lock:
            if self._worker_error is None:
                self._worker_error = message
            pending = list(self._pending.values())
            self._pending.clear()
        for _, future in pending:
            future.set_exception(CmfAsyncError(message))
        logger.error("%s", message)

    def _dispatch_results(self) -> None:
        while True:
            try:
                response = self.result_queue.get(timeout=0.2)
            except queue.Empty:
                if not self.worker_process.is_alive():
                    with self._state_lock:
                        closed = self._closed
                    if not closed:
                        self._fail_pending(
                            "CMF worker exited unexpectedly; pending task outcomes are unknown"
                        )
                    return
                continue
            except Exception as exc:
                self._fail_pending(
                    f"CMF result channel failed; pending task outcomes are unknown: {exc}"
                )
                if self.worker_process.is_alive():
                    self.worker_process.terminate()
                return

            if response is None:
                return
            if not isinstance(response, tuple) or len(response) != 3:
                self._fail_pending(
                    "Invalid CMF worker response; pending task outcomes are unknown"
                )
                if self.worker_process.is_alive():
                    self.worker_process.terminate()
                return
            task_id, ok, value = response
            with self._state_lock:
                entry = self._pending.pop(task_id, None)
            if entry is None:
                logger.error("Received a result for unknown CMF task %s", task_id)
                continue
            _, future = entry
            if ok:
                try:
                    decoded = pickle.loads(value)
                except Exception as exc:
                    future.set_exception(
                        CmfAsyncError(f"Cannot decode CMF task result: {exc}")
                    )
                    self._fail_pending(
                        "CMF result decoding failed; pending task outcomes are unknown"
                    )
                    if self.worker_process.is_alive():
                        self.worker_process.terminate()
                    return
                future.set_result(decoded)
            else:
                logger.error("CMF task %s failed: %s", task_id, value)
                future.set_exception(CmfAsyncError(value))

    def _abort(self) -> None:
        self._fail_pending(
            "CMF worker failed; pending task outcomes are unknown"
        )
        if self.worker_process.is_alive():
            self.worker_process.terminate()
        self.worker_process.join()
        with self._state_lock:
            self._closed = True
        self._dispatcher.join(timeout=5)
        self.task_queue.cancel_join_thread()
        self.task_queue.close()
        self.result_queue.close()
        self._exit_finalizer.cancel()

    def shutdown(self, timeout: t.Optional[float] = None) -> None:
        """Finalize sessions and drain the worker. A timeout does not kill it."""
        self._check_owner()
        if timeout is not None and timeout < 0:
            raise ValueError("timeout must be non-negative")
        deadline = None if timeout is None else time.monotonic() + timeout
        acquired = (
            self._shutdown_lock.acquire() if timeout is None
            else self._shutdown_lock.acquire(timeout=timeout)
        )
        if not acquired:
            raise TimeoutError("Timed out waiting for CMF shutdown")
        try:
            self._shutdown(deadline)
        finally:
            self._shutdown_lock.release()

    def _shutdown(self, deadline: t.Optional[float]) -> None:
        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        acquired = (
            self._submit_lock.acquire() if remaining is None
            else self._submit_lock.acquire(timeout=remaining)
        )
        if not acquired:
            raise TimeoutError("Timed out waiting to submit CMF shutdown tasks")
        try:
            if self._closed:
                return
            if not self._closing:
                self._closing = True
                with self._state_lock:
                    self._shutdown_sessions = list(self._sessions.items())
                self._finalizers: t.List[concurrent.futures.Future] = []
                self._sentinel_sent = False
            if not self._sentinel_sent:
                try:
                    self._check_worker()
                    while self._shutdown_sessions:
                        session_id, existing = self._shutdown_sessions[0]
                        self._finalizers.append(
                            existing if existing is not None
                            else self._finalize_session_locked(session_id, deadline)
                        )
                        self._shutdown_sessions.pop(0)
                    while True:
                        self._check_worker()
                        remaining = (
                            None if deadline is None else deadline - time.monotonic()
                        )
                        if remaining is not None and remaining <= 0:
                            raise TimeoutError("Timed out submitting CMF shutdown")
                        try:
                            self.task_queue.put(
                                None,
                                timeout=0.2 if remaining is None else min(0.2, remaining),
                            )
                            self._sentinel_sent = True
                            break
                        except queue.Full:
                            continue
                except CmfAsyncError:
                    self._abort()
                    raise
        finally:
            self._submit_lock.release()

        errors = []
        for future in self._finalizers:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                future.result(timeout=remaining)
            except concurrent.futures.TimeoutError:
                raise TimeoutError("Timed out draining CMF worker; it is still running")
            except CmfAsyncError as exc:
                errors.append(str(exc))
        with self._state_lock:
            worker_error = self._worker_error
        if worker_error:
            self._abort()
            raise CmfAsyncError(worker_error)
        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        self.worker_process.join(remaining)
        if self.worker_process.is_alive():
            raise TimeoutError("Timed out draining CMF worker; it is still running")
        if self.worker_process.exitcode != 0:
            self._abort()
            raise CmfAsyncError(
                f"CMF worker exited with code {self.worker_process.exitcode}; "
                "pending task outcomes are unknown"
            )
        with self._state_lock:
            self._closed = True
        self._dispatcher.join()
        self.task_queue.close()
        self.task_queue.join_thread()
        self.result_queue.close()
        self._exit_finalizer.cancel()
        if errors:
            raise CmfAsyncError("CMF shutdown failed: " + "; ".join(errors))

    def _shutdown_at_exit(self) -> None:
        try:
            self.shutdown()
        except Exception:
            logger.exception("CMF worker could not finish during process shutdown")


_manager: t.Optional[CmfSubprocessManager] = None
_manager_lock = threading.Lock()


def _after_fork() -> None:
    global _manager, _manager_lock
    _manager = None
    _manager_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def get_manager() -> CmfSubprocessManager:
    """Return the shared worker manager for this Python process."""
    global _manager
    with _manager_lock:
        if _manager is None or _manager._closed:
            _manager = CmfSubprocessManager()
        return _manager


def shutdown_worker(timeout: t.Optional[float] = None) -> None:
    """Drain and shut down the current process's worker, if one exists."""
    with _manager_lock:
        manager = _manager
    if manager is not None:
        manager.shutdown(timeout)
