"""Serial worker for opt-in CMF logging."""

import logging
import os
import pickle
import subprocess
import typing as t

logger = logging.getLogger(__name__)


def _close_session(session: t.Any) -> None:
    if getattr(session, "graph", False):
        driver = getattr(session, "driver", None)
        if driver is not None:
            driver.close()


def _repository(path: str) -> t.Optional[str]:
    result = subprocess.run(
        ["git", "-C", path, "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    return os.path.realpath(result.stdout.strip()) if result.returncode == 0 else None


def _check_session_branches(sessions: dict, filepath: str) -> None:
    existing = [
        session for session in sessions.values()
        if hasattr(session, "cmf_init_path") and hasattr(session, "branch_name")
    ]
    if not existing:
        return
    directory = os.path.dirname(filepath) or os.getcwd()
    repository = _repository(directory)
    if repository is None:
        return
    branch = os.path.basename(filepath)
    for session in existing:
        if (
            session.branch_name != branch
            and _repository(session.cmf_init_path) == repository
        ):
            raise RuntimeError(
                "Concurrent async sessions in the same Git working tree must use "
                "the same metadata branch (filepath basename)"
            )


def _execute(
    sessions: dict, session_id: str, method: str, args: tuple, kwargs: dict
) -> t.Any:
    if method == "_init_session":
        from cmflib.cmf import Cmf

        _check_session_branches(sessions, kwargs.get("filepath", "mlmd"))
        sessions[session_id] = Cmf(*args, **kwargs, async_logging=False)
        return None
    if session_id not in sessions:
        raise RuntimeError(f"CMF session {session_id} was not initialized")
    session = sessions[session_id]
    if method == "_barrier":
        return None
    if method == "_commit_dataslice":
        dataslice = session.create_dataslice(kwargs["name"])
        for path, properties in kwargs["props"].items():
            dataslice.add_data(path, custom_properties=properties)
        return dataslice.commit(custom_properties=kwargs["custom_properties"])
    result = getattr(session, method)(*args, **kwargs)
    if method in ("log_dataset", "log_model") and result is None:
        raise RuntimeError(f"{method} did not return an artifact")
    return result


def worker_loop(task_queue: t.Any, result_queue: t.Any) -> None:
    """Execute accepted tasks in order; a failed session is not advanced."""
    sessions: t.Dict[str, t.Any] = {}
    directories: t.Dict[str, str] = {}
    failures: t.Dict[str, str] = {}
    while True:
        # Queue and protocol failures are fatal, not responses to a previous task.
        payload = task_queue.get()
        if payload is None:
            result_queue.put(None)
            return
        task_id, session_id, method, args, kwargs = pickle.loads(payload)
        original_dir = os.getcwd()
        try:
            if method == "_init_session":
                working_directory = kwargs.pop("_working_directory")
                os.chdir(working_directory)
            elif session_id in directories:
                os.chdir(directories[session_id])
            if method == "_finalize_session":
                session = sessions.pop(session_id, None)
                directories.pop(session_id, None)
                previous_error = failures.pop(session_id, None)
                if session is not None:
                    if previous_error is None:
                        try:
                            session.finalize()
                        except Exception:
                            try:
                                _close_session(session)
                            except Exception:
                                logger.exception("Could not close failed CMF session %s", session_id)
                            raise
                    else:
                        try:
                            _close_session(session)
                        except Exception as exc:
                            raise RuntimeError(
                                f"CMF session failed earlier: {previous_error}; "
                                f"cleanup also failed: {exc}"
                            ) from exc
                if previous_error is not None:
                    raise RuntimeError(f"CMF session failed earlier: {previous_error}")
                value = None
            else:
                if session_id in failures:
                    raise RuntimeError(
                        f"CMF session stopped after an earlier failure: {failures[session_id]}"
                    )
                value = _execute(sessions, session_id, method, args, kwargs)
                if method == "_init_session":
                    directories[session_id] = working_directory
            try:
                result = pickle.dumps(value)
            except Exception as exc:
                raise RuntimeError(
                    "The operation completed but its result could not be serialized; "
                    f"side effects may have occurred: {exc}"
                ) from exc
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if method != "_finalize_session":
                failures.setdefault(session_id, message)
            result_queue.put((task_id, False, message))
        else:
            result_queue.put((task_id, True, result))
        finally:
            os.chdir(original_dir)
