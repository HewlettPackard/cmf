import concurrent.futures
import multiprocessing
import os
from pathlib import Path
import pickle
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from cmflib.cmf_async_api import CmfAsyncProxy
from cmflib.cmf_subprocess_manager import CmfAsyncError, shutdown_worker


class FakeCmf:
    def __init__(self, filepath="mlmd", pipeline_name="", **kwargs):
        if pipeline_name == "init-fails":
            raise ValueError("initialization failed")
        self.pipeline_name = pipeline_name
        self.graph = False

    def log_dataset(self, url, event="input"):
        if event == "wait":
            Path(url + ".started").touch()
            while not Path(url + ".release").exists():
                time.sleep(0.01)
        if event == "fail":
            raise ValueError("logging failed")
        if event == "missing":
            return None
        with open(url + ".calls", "a", encoding="utf-8") as stream:
            stream.write(self.pipeline_name + "\n")
        return self.pipeline_name

    def create_execution(self, execution_type):
        if execution_type == "cwd":
            return os.getcwd()
        return execution_type

    def create_dataslice(self, name):
        return FakeDataSlice(name)

    def finalize(self):
        return None


class FakeDataSlice:
    def __init__(self, name):
        self.name = name
        self.props = {}

    def add_data(self, path, custom_properties=None):
        self.props[path] = custom_properties

    def commit(self, custom_properties=None):
        return self.name, self.props, custom_properties


class AsyncLoggingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.patch = mock.patch("cmflib.cmf.Cmf", FakeCmf)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.shutdown)
        self.path = os.path.join(self.directory.name, "artifact")

    def shutdown(self):
        try:
            shutdown_worker(timeout=10)
        except CmfAsyncError:
            pass

    def wait_for_file(self, path):
        deadline = time.monotonic() + 10
        while not os.path.exists(path):
            if time.monotonic() > deadline:
                self.fail(f"Timed out waiting for {path}")
            time.sleep(0.01)

    def test_submit_does_not_wait_and_operations_are_fifo(self):
        first = CmfAsyncProxy(pipeline_name="first")
        second = CmfAsyncProxy(pipeline_name="second")
        blocked = first.log_dataset(self.path, "wait")
        self.wait_for_file(self.path + ".started")
        following = second.log_dataset(self.path)
        self.assertFalse(blocked.done())
        self.assertFalse(following.done())
        Path(self.path + ".release").touch()
        self.assertEqual(blocked.result(timeout=10), "first")
        self.assertEqual(following.result(timeout=10), "second")
        first.finalize()
        second.finalize()
        self.assertEqual(Path(self.path + ".calls").read_text().splitlines(), ["first", "second"])

    def test_failure_stops_only_its_session_and_is_reported_at_finalize(self):
        failed = CmfAsyncProxy(pipeline_name="failed")
        healthy = CmfAsyncProxy(pipeline_name="healthy")
        first = failed.log_dataset(self.path, "fail")
        skipped = failed.log_dataset(self.path)
        good = healthy.log_dataset(self.path)
        with self.assertRaisesRegex(CmfAsyncError, "logging failed"):
            first.result(timeout=10)
        with self.assertRaisesRegex(CmfAsyncError, "earlier failure"):
            skipped.result(timeout=10)
        self.assertEqual(good.result(timeout=10), "healthy")
        with self.assertRaisesRegex(CmfAsyncError, "logging failed"):
            failed.finalize()
        healthy.finalize()
        self.assertEqual(Path(self.path + ".calls").read_text().splitlines(), ["healthy"])

    def test_missing_artifact_result_is_reported_as_failure(self):
        client = CmfAsyncProxy(pipeline_name="missing")
        result = client.log_dataset(self.path, "missing")
        with self.assertRaisesRegex(CmfAsyncError, "did not return an artifact"):
            result.result(timeout=10)
        with self.assertRaisesRegex(CmfAsyncError, "did not return an artifact"):
            client.finalize()

    def test_initialization_failure_is_visible_and_does_not_stop_other_sessions(self):
        failed = CmfAsyncProxy(pipeline_name="init-fails")
        healthy = CmfAsyncProxy(pipeline_name="healthy")
        with self.assertRaisesRegex(CmfAsyncError, "initialization failed"):
            failed.flush(timeout=10)
        with self.assertRaisesRegex(CmfAsyncError, "initialization failed"):
            failed.finalize()
        self.assertNotIn(failed._session_id, failed._manager._sessions)
        self.assertEqual(healthy.create_execution("training").result(timeout=10), "training")
        healthy.finalize()

    def test_dataslice_commit_returns_a_future(self):
        client = CmfAsyncProxy(pipeline_name="dataslice")
        dataslice = client.create_dataslice("validation")
        dataslice.add_data("data/a", {"category": "original"})
        result = dataslice.commit({"source": "test"})
        dataslice.add_data("data/a", {"category": "changed"})
        self.assertEqual(
            result.result(timeout=10),
            ("validation", {"data/a": {"category": "original"}}, {"source": "test"}),
        )
        client.finalize()

    def test_concurrent_results_are_routed_to_the_right_futures(self):
        client = CmfAsyncProxy(pipeline_name="routing")
        results = {}
        lock = threading.Lock()

        def submit(index):
            result = client.create_execution(str(index)).result(timeout=10)
            with lock:
                results[index] = result

        threads = [threading.Thread(target=submit, args=(i,)) for i in range(30)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())
        self.assertEqual(results, {i: str(i) for i in range(30)})
        client.finalize()

    def test_full_queue_blocks_until_worker_makes_space(self):
        with mock.patch("cmflib.cmf_subprocess_manager.QUEUE_CAPACITY", 2):
            client = CmfAsyncProxy(pipeline_name="bounded")
            blocked = client.log_dataset(self.path, "wait")
            self.wait_for_file(self.path + ".started")
            queued = [client.create_execution(str(i)) for i in range(2)]
            submitted = threading.Event()
            results = []

            def submit():
                results.append(client.create_execution("last"))
                submitted.set()

            thread = threading.Thread(target=submit)
            thread.start()
            try:
                self.assertFalse(submitted.wait(0.2))
            finally:
                Path(self.path + ".release").touch()
            self.assertTrue(submitted.wait(10))
            thread.join(timeout=10)
            blocked.result(timeout=10)
            self.assertEqual([item.result(timeout=10) for item in queued], ["0", "1"])
            self.assertEqual(results[0].result(timeout=10), "last")
            client.finalize()

    def test_unserializable_task_is_not_accepted(self):
        client = CmfAsyncProxy(pipeline_name="serialization")
        with self.assertRaises((TypeError, AttributeError)):
            client.create_execution(lambda: None)
        self.assertEqual(client.create_execution("valid").result(timeout=10), "valid")
        client.finalize()

    def test_sessions_preserve_their_creation_working_directories(self):
        original = os.getcwd()
        first = CmfAsyncProxy(pipeline_name="first")
        try:
            os.chdir(self.directory.name)
            second = CmfAsyncProxy(pipeline_name="second")
            self.assertEqual(first.create_execution("cwd").result(timeout=10), original)
            self.assertEqual(
                second.create_execution("cwd").result(timeout=10), self.directory.name
            )
            first.finalize()
            second.finalize()
        finally:
            os.chdir(original)

    def test_shutdown_timeout_includes_waiting_for_queue_capacity(self):
        with mock.patch("cmflib.cmf_subprocess_manager.QUEUE_CAPACITY", 1):
            client = CmfAsyncProxy(pipeline_name="bounded-shutdown")
            client.log_dataset(self.path, "wait")
            self.wait_for_file(self.path + ".started")
            queued = client.create_execution("queued")
            try:
                with self.assertRaises(TimeoutError):
                    shutdown_worker(timeout=0.1)
            finally:
                Path(self.path + ".release").touch()
            shutdown_worker(timeout=10)
            self.assertEqual(queued.result(timeout=10), "queued")

    def test_worker_crash_reports_unknown_without_replaying(self):
        client = CmfAsyncProxy(pipeline_name="crash")
        pending = client.log_dataset(self.path, "wait")
        self.wait_for_file(self.path + ".started")
        client._manager.worker_process.terminate()
        client._manager.worker_process.join(timeout=10)
        with self.assertRaisesRegex(CmfAsyncError, "unknown"):
            pending.result(timeout=10)
        with self.assertRaises(CmfAsyncError):
            client.finalize()

    def test_finalize_timeout_does_not_cancel_accepted_work(self):
        client = CmfAsyncProxy(pipeline_name="slow", finalize_timeout=0.05)
        future = client.log_dataset(self.path, "wait")
        self.wait_for_file(self.path + ".started")
        with self.assertRaises(concurrent.futures.TimeoutError):
            client.finalize()
        Path(self.path + ".release").touch()
        self.assertEqual(future.result(timeout=10), "slow")
        client._finalizer.result(timeout=10)
        client.finalize()


class SyncCompatibilityTests(unittest.TestCase):
    def test_default_factory_returns_synchronous_cmf(self):
        from cmflib.cmf import Cmf

        with mock.patch.object(Cmf, "__init__", return_value=None):
            self.assertIsInstance(Cmf(), Cmf)

    def test_artifact_write_and_dvc_errors_are_not_silenced(self):
        from cmflib.dvc_wrapper import commit_output
        from cmflib.metadata_helper import put_artifact

        store = mock.Mock()
        store.put_artifacts.side_effect = RuntimeError("metadata failed")
        with self.assertRaisesRegex(RuntimeError, "metadata failed"):
            put_artifact(store, object())

        process = mock.Mock()
        process.communicate.return_value = ("", "dvc failed")
        process.returncode = 1
        with mock.patch("cmflib.dvc_wrapper.subprocess.Popen", return_value=process):
            with self.assertRaisesRegex(Exception, "DVC add/import-url failed"):
                commit_output("missing-file", "execution")

    def test_malformed_task_does_not_reuse_previous_task_id(self):
        from cmflib.cmf_worker_loop import worker_loop

        tasks = queue.Queue()
        results = queue.Queue()
        tasks.put(pickle.dumps(("first", "session", "_init_session", (), {
            "_working_directory": os.getcwd()
        })))
        tasks.put(pickle.dumps(("malformed",)))
        with mock.patch("cmflib.cmf_worker_loop._execute", return_value="done"):
            with self.assertRaises(ValueError):
                worker_loop(tasks, results)
        task_id, succeeded, payload = results.get_nowait()
        self.assertEqual((task_id, succeeded, pickle.loads(payload)), ("first", True, "done"))
        self.assertTrue(results.empty())

    def test_normal_process_exit_drains_and_finalizes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "events")
            script = """
import sys, time
import cmflib.cmf as cmf_module
from cmflib.cmf_async_api import CmfAsyncProxy
path = sys.argv[1]
class Fake:
    def __init__(self, **kwargs):
        self.graph = False
    def log_dataset(self, url):
        time.sleep(0.2)
        with open(url, "a") as output:
            output.write("logged\\n")
        return "artifact"
    def finalize(self):
        with open(path, "a") as output:
            output.write("finalized\\n")
cmf_module.Cmf = Fake
client = CmfAsyncProxy()
client.log_dataset(path)
"""
            subprocess.run(
                [sys.executable, "-c", script, path],
                check=True,
                timeout=20,
            )
            self.assertEqual(Path(path).read_text().splitlines(), ["logged", "finalized"])

    def test_nonfork_start_methods(self):
        script = """
import multiprocessing
import sys
import cmflib.cmf as cmf_module
from cmflib.cmf_async_api import CmfAsyncProxy, shutdown_worker
class Fake:
    def __init__(self, **kwargs):
        self.graph = False
    def create_execution(self, value):
        return value
    def finalize(self):
        pass
cmf_module.Cmf = Fake
def main():
    multiprocessing.set_start_method(sys.argv[1])
    client = CmfAsyncProxy()
    assert client.create_execution("ok").result(timeout=15) == "ok"
    client.finalize()
    shutdown_worker()
if __name__ == "__main__":
    main()
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "start_methods.py"
            path.write_text(script)
            for method in ("spawn", "forkserver"):
                if method in multiprocessing.get_all_start_methods():
                    with self.subTest(method=method):
                        subprocess.run(
                            [sys.executable, str(path), method],
                            check=True,
                            timeout=30,
                        )

    def test_real_cmf_logs_artifact_and_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            remote = Path(directory) / "remote"
            repo.mkdir()
            remote.mkdir()
            env = os.environ.copy()
            env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
            commands = [
                ["git", "init", "-q"],
                ["git", "config", "user.name", "CMF Test"],
                ["git", "config", "user.email", "cmf-test@example.invalid"],
                ["git", "remote", "add", "origin", str(remote)],
                ["dvc", "init", "-q"],
                ["dvc", "remote", "add", "-d", "local", str(remote)],
                ["git", "add", "."],
                ["git", "commit", "-qm", "Initialize test repository"],
            ]
            for command in commands:
                subprocess.run(command, cwd=repo, env=env, check=True, capture_output=True)
            (repo / "data.txt").write_text("test data\n")
            script = """
import time
from pathlib import Path
import cmflib.cmf as cmf_module
from cmflib.cmf import Cmf
from cmflib.cmf_subprocess_manager import CmfAsyncError
from ml_metadata.metadata_store import metadata_store
from ml_metadata.proto import metadata_store_pb2
commit_output = cmf_module.commit_output
def gated_commit_output(*args, **kwargs):
    Path("hashing.started").touch()
    deadline = time.monotonic() + 30
    while not Path("training.done").exists():
        if time.monotonic() > deadline:
            raise RuntimeError("training did not continue")
        time.sleep(0.01)
    return commit_output(*args, **kwargs)
cmf_module.commit_output = gated_commit_output
writer = Cmf(filepath="mlmd", pipeline_name="test", async_logging=True)
writer.flush(timeout=30)
other = Cmf(filepath="other-mlmd", pipeline_name="other", async_logging=True)
try:
    other.flush(timeout=30)
except CmfAsyncError as exc:
    assert "same metadata branch" in str(exc)
else:
    raise AssertionError("different branches in one working tree were accepted")
try:
    other.finalize()
except CmfAsyncError:
    pass
writer.create_context("train")
execution = writer.create_execution("training")
artifact = writer.log_dataset("data.txt", "input")
deadline = time.monotonic() + 30
while not Path("hashing.started").exists():
    if time.monotonic() > deadline:
        raise RuntimeError("worker did not begin hashing")
    time.sleep(0.01)
assert not artifact.done()
Path("training.done").touch()
writer.log_metric("metrics", {"loss": 0.5})
writer.commit_metrics("metrics")
writer.finalize()
assert execution.result().id > 0
assert artifact.result().id > 0 and artifact.result().uri
config = metadata_store_pb2.ConnectionConfig()
config.sqlite.filename_uri = "mlmd"
config.sqlite.connection_mode = 1
store = metadata_store.MetadataStore(config)
assert store.get_artifacts_by_id([artifact.result().id])
synchronous = Cmf(filepath="mlmd", pipeline_name="sync")
assert isinstance(synchronous, Cmf) and hasattr(synchronous, "store")
assert callable(synchronous.log_dataset_with_version)
assert synchronous.create_context("train").id > 0
assert synchronous.create_execution("training").id > 0
synchronous.finalize()
"""
            subprocess.run(
                [sys.executable, "-c", script],
                cwd=repo,
                env=env,
                check=True,
                timeout=90,
                capture_output=True,
                text=True,
            )


if __name__ == "__main__":
    unittest.main()
