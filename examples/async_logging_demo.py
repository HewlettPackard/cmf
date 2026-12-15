#!/usr/bin/env python3
"""Compare synchronous and asynchronous CMF logging in isolated repositories."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
THREAD_LIMITS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")


def file_md5(path):
    digest = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_command(command, cwd, env):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(
            f"Command failed: {' '.join(command)}\n{result.stderr or result.stdout}"
        )


def prepare_repository(repo, remote, source, env):
    repo.mkdir()
    remote.mkdir()
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "CMF Demo"],
        ["git", "config", "user.email", "cmf-demo@example.invalid"],
        ["git", "config", "commit.gpgsign", "false"],
        ["git", "remote", "add", "origin", str(remote)],
        ["dvc", "init", "-q"],
        ["dvc", "remote", "add", "-d", "local", str(remote)],
        ["git", "add", "."],
        ["git", "commit", "-qm", "Initialize demo"],
    ):
        run_command(command, repo, env)
    shutil.copyfile(source, repo / "dataset.npy")


def run_pipeline(mode, expected_hash):
    print(f"\n{mode.upper()} MODE: Initializing CMF and capturing the Python environment...", flush=True)
    setup_start = time.perf_counter()
    import numpy as np
    from ml_metadata.metadata_store import metadata_store
    from ml_metadata.proto import metadata_store_pb2
    from sklearn.linear_model import SGDClassifier

    from cmflib.cmf import Cmf
    from cmflib.cmf_async_api import shutdown_worker

    async_mode = mode == "async"
    hyperparameters = {"loss": "log_loss", "max_iter": 5, "random_state": 42}
    writer = Cmf(filepath="mlmd", pipeline_name="demo", async_logging=async_mode)
    writer.create_context("training")
    execution = writer.create_execution("sgd-training", custom_properties=hyperparameters.copy())
    if async_mode:
        writer.flush(timeout=60)

    print(f"  Initialization completed in {time.perf_counter() - setup_start:.1f}s (excluded below).", flush=True)
    start = time.perf_counter()
    dataset = writer.log_dataset("dataset.npy", "input")
    submitted = time.perf_counter()
    pending = not dataset.done() if async_mode else False
    print(f"  Dataset logging call returned after {submitted - start:.4f}s.", flush=True)
    if async_mode:
        print(f"  Logging still running when call returned: {pending}", flush=True)

    data = np.load("dataset.npy", mmap_mode="r")
    labels = (data[:, 0] + 0.5 * data[:, 1] > 0).astype(np.int32)
    model = SGDClassifier(**hyperparameters, tol=None, n_jobs=1)
    training_start = time.perf_counter()
    print(f"  Training started {training_start - start:.3f}s after logging began.", flush=True)
    model.fit(data, labels)
    training_finished = time.perf_counter()
    accuracy = float(model.score(data[:10000], labels[:10000]))
    print(f"  Training finished in {training_finished - training_start:.3f}s.", flush=True)

    with open("model.pkl", "wb") as stream:
        pickle.dump(model, stream)
    model_hash = file_md5("model.pkl")
    model_artifact = writer.log_model("model.pkl", "output", model_framework="sklearn")
    writer.log_metric("training_metrics", {"accuracy": accuracy})
    writer.commit_metrics("training_metrics")
    print("  Waiting for finalization...", flush=True)
    finalize_start = time.perf_counter()
    writer.finalize()
    finished = time.perf_counter()

    if async_mode:
        execution = execution.result(timeout=30)
        dataset = dataset.result(timeout=30)
        model_artifact = model_artifact.result(timeout=30)
        shutdown_worker(timeout=30)

    if dataset.uri != expected_hash or model_artifact.uri != model_hash:
        raise RuntimeError("The logged dataset or model hash does not match the file")
    config = metadata_store_pb2.ConnectionConfig()
    config.sqlite.filename_uri = "mlmd"
    config.sqlite.connection_mode = 1
    store = metadata_store.MetadataStore(config)
    artifacts = store.get_artifacts_by_id([dataset.id, model_artifact.id])
    executions = store.get_executions_by_id([execution.id])
    if len(artifacts) != 2 or len(executions) != 1 or accuracy <= 0.9:
        raise RuntimeError("Metadata or model accuracy verification failed")
    recorded = executions[0].custom_properties
    if (
        recorded["loss"].string_value != hyperparameters["loss"]
        or recorded["max_iter"].int_value != hyperparameters["max_iter"]
        or recorded["random_state"].int_value != hyperparameters["random_state"]
    ):
        raise RuntimeError("Logged hyperparameters did not match the model")

    result = {
        "mode": mode,
        "log_call_s": submitted - start,
        "training_start_s": training_start - start,
        "training_fit_s": training_finished - training_start,
        "finalize_s": finished - finalize_start,
        "total_s": finished - start,
        "pending_at_return": pending,
        "accuracy": accuracy,
    }
    Path("demo-result.json").write_text(json.dumps(result), encoding="utf-8")
    print(
        f"  Finalization: {result['finalize_s']:.3f}s; total: {result['total_s']:.3f}s.",
        flush=True,
    )
    print("  Dataset/model hashes, artifacts and hyperparameters verified.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size-mib", type=int, default=128, help="Synthetic dataset size (default: 128 MiB)")
    parser.add_argument("--run-mode", choices=("sync", "async"), help=argparse.SUPPRESS)
    parser.add_argument("--expected-hash", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.run_mode:
        if not args.expected_hash:
            parser.error("--expected-hash is required for internal runs")
        run_pipeline(args.run_mode, args.expected_hash)
        return
    if args.size_mib < 1:
        parser.error("--size-mib must be at least 1")

    for variable in THREAD_LIMITS:
        os.environ[variable] = "1"
    import numpy as np

    env = os.environ.copy()
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["DVC_NO_ANALYTICS"] = "1"
    for command in ("git", "dvc"):
        if shutil.which(command, path=env["PATH"]) is None:
            raise RuntimeError(f"{command} is required and was not found on PATH")

    print(f"Creating a synthetic {args.size_mib} MiB dataset in a temporary workspace...", flush=True)
    with tempfile.TemporaryDirectory(prefix="cmf-async-demo-") as directory:
        base = Path(directory)
        source = base / "source.npy"
        rows = args.size_mib * 1024 * 1024 // (256 * 4)
        np.save(source, np.random.default_rng(42).standard_normal((rows, 256), dtype=np.float32))
        expected_hash = file_md5(source)
        print("Dataset ready. Preparing isolated repositories...", flush=True)
        results = []
        for mode in ("sync", "async"):
            repo = base / mode
            print(f"Preparing {mode} repository...", flush=True)
            prepare_repository(repo, base / f"{mode}-remote", source, env)
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--run-mode", mode,
                 "--expected-hash", expected_hash],
                cwd=repo, env=env, check=True,
            )
            results.append(json.loads((repo / "demo-result.json").read_text(encoding="utf-8")))
        print("\nCOMPARISON (initialization excluded)")
        print(f"{'Mode':<8} {'Log call':>10} {'Training starts':>16} {'Finalize':>10} {'Total':>10}")
        for result in results:
            print(
                f"{result['mode']:<8} {result['log_call_s']:>9.4f}s "
                f"{result['training_start_s']:>15.3f}s "
                f"{result['finalize_s']:>9.3f}s {result['total_s']:>9.3f}s"
            )
        print("Timings vary with machine load. Async finalization waits for pending logging.")
    print("Temporary demo repositories cleaned up.")


if __name__ == "__main__":
    main()
