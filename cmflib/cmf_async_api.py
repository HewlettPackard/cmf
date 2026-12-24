"""Opt-in asynchronous CMF client."""

import concurrent.futures
import functools
import os
import threading
import typing as t
import uuid

from cmflib.cmf_subprocess_manager import get_manager, shutdown_worker


class CmfAsyncProxy:
    """Submit CMF operations to a shared serial worker.

    Public CMF methods return futures. Call ``result()`` on a future when its
    result is needed. ``flush()`` and ``finalize()`` wait for earlier operations
    and raise if the session failed.
    """

    def __init__(
        self,
        filepath: str = "mlmd",
        pipeline_name: str = "",
        custom_properties: t.Optional[t.Dict] = None,
        graph: bool = False,
        finalize_timeout: t.Optional[float] = None,
    ):
        self.filepath = filepath
        self.pipeline_name = pipeline_name
        self.finalize_timeout = finalize_timeout
        self._session_id = uuid.uuid4().hex
        self._lock = threading.Lock()
        self._finalizer: t.Optional[concurrent.futures.Future] = None
        working_directory = os.getcwd()
        self._manager = get_manager()
        self._manager.open_session(
            self._session_id,
            {
                "filepath": filepath,
                "pipeline_name": pipeline_name,
                "custom_properties": custom_properties,
                "graph": graph,
                "_working_directory": working_directory,
            },
        )

    def _submit_task(
        self, method: str, *args: t.Any, **kwargs: t.Any
    ) -> concurrent.futures.Future:
        with self._lock:
            if self._finalizer is not None:
                raise RuntimeError("CMF async session is finalizing or finalized")
            return self._manager.submit(self._session_id, method, args, kwargs)

    def __getattr__(self, name: str) -> t.Any:
        if name.startswith("_"):
            raise AttributeError(name)
        from cmflib.cmf import Cmf

        if callable(getattr(Cmf, name, None)):
            return functools.partial(self._submit_task, name)
        raise AttributeError(f"{type(self).__name__!s} has no attribute {name!r}")

    def create_dataslice(self, name: str) -> "CmfAsyncProxy.DataSlice":
        return self.DataSlice(name, self)

    class DataSlice:
        """Collect dataslice properties in the caller until commit."""

        def __init__(self, name: str, proxy: "CmfAsyncProxy"):
            self.name = name
            self.proxy = proxy
            self.props: t.Dict[str, t.Dict] = {}

        def add_data(
            self, path: str, custom_properties: t.Optional[t.Dict] = None
        ) -> None:
            self.props[path] = dict(custom_properties or {})

        def commit(
            self, custom_properties: t.Optional[t.Dict] = None
        ) -> concurrent.futures.Future:
            return self.proxy._submit_task(
                "_commit_dataslice",
                name=self.name,
                props=self.props,
                custom_properties=custom_properties,
            )

    def flush(self, timeout: t.Optional[float] = None) -> None:
        """Wait for earlier session operations and raise on failure."""
        self._submit_task("_barrier").result(timeout=timeout)

    def finalize(self) -> None:
        """Drain and finalize this session, raising on any earlier failure."""
        with self._lock:
            if self._finalizer is None:
                self._finalizer = self._manager.finalize_session(self._session_id)
            future = self._finalizer
        try:
            future.result(timeout=self.finalize_timeout)
        finally:
            if future.done():
                self._manager.forget_session(self._session_id, future)
