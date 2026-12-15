# Opt-in asynchronous logging

`Cmf` remains synchronous by default. To run logging in a child process, opt in:

```python
from cmflib.cmf import Cmf

writer = Cmf(filepath="mlmd", pipeline_name="training", async_logging=True)
writer.create_context("train")
execution = writer.create_execution("training")
dataset = writer.log_dataset("data/train.csv", "input")

# Training can continue while the worker hashes the dataset.
train_model()

# Wait for all preceding tasks and report failures.
writer.finalize()
print(execution.result().id, dataset.result().id)
```

In async mode, public CMF methods return
[`concurrent.futures.Future`](https://docs.python.org/3/library/concurrent.futures.html#future-objects)
objects. Call `result()` when the actual return value is needed. A future cannot
be cancelled after submission. Pass actual values, not futures, to subsequent
operations; use `execution.result().id`, for example. `create_dataslice()`
returns a local dataslice builder; its `commit()` returns a future.
Future callbacks run on the result-dispatch thread; they must not block waiting
for another CMF future, `flush()`, or `finalize()`.

The worker owns the actual CMF instance. Mutable attributes such as `store`,
`execution`, and `child_context` are not shared with the proxy. Use synchronous
mode when direct access to CMF state or immediate return values is required.
Async server mode is not supported.

## Ordering and backpressure

All async sessions in one Python process share one worker and a FIFO queue.
The worker executes one operation at a time. Concurrent callers are ordered
by their successful queue submissions; separate Python processes do not share
a worker or a global order.
The worker uses Python's configured multiprocessing start method. Applications
using `spawn` or `forkserver` must follow Python's main-module guard rules.

The queue holds up to **128 waiting operations**. Submitting to a full queue
blocks until a slot is available or the worker fails. Initialization is also
queued: creating an async client does not guarantee that its worker-side CMF
session has initialized. Call `flush()` to wait for initialization and any
earlier work.

Arguments and results must be pickle-serializable. Arguments are serialized
before submission, so later mutations of argument objects are not included.
Artifact files are not copied: keep them available and unchanged until the
corresponding future completes. Relative paths use the working directory in
which the async session was created.

CMF changes Git branches when initializing a session. Concurrent async sessions
in the same Git working tree must use the same metadata branch (the basename of
`filepath`); initialization of a conflicting session fails. Do not change the
working tree's Git branch concurrently from the training process or another
process. A separate working tree can be used for a different branch.

## Completion and errors

* `writer.flush(timeout=None)` waits for all earlier session operations. It
  raises if initialization or an earlier operation failed.
* `writer.finalize()` drains that session, finalizes CMF, and raises on failure.
  Finalize before relying on metadata or deleting artifacts.
* `finalize_timeout` optionally limits the wait **after** finalization is
  submitted. A timeout does not cancel work; call `finalize()` again to wait.
  Queue backpressure can also delay submission.
* Normal interpreter shutdown drains and finalizes open sessions and therefore
  may delay process exit. Errors during automatic shutdown are logged; use
  explicit `finalize()` if the application must handle them or set an exit code.

An operation failure is logged and stops subsequent operations in that
session; other sessions can continue. Its future and the session's `flush()`
or `finalize()` report the failure. If the worker exits unexpectedly, pending
outcomes are unknown: an operation may already have committed side effects.
There is no automatic restart or replay. Resolve unknown outcomes before
retrying. Some legacy CMF and external-tool paths log errors internally rather
than raising them, so a successful future is not a guarantee against every
failure hidden by those paths.

DVC add/import and MLMD artifact-update errors are propagated in both sync and
async modes rather than being logged and ignored.

The in-memory queue is not durable. Abrupt process termination, machine
failure, or a killed worker can lose pending tasks. A normal shutdown is not a
substitute for a durable job queue.

To explicitly drain all open sessions and stop the process-local worker:

```python
from cmflib.cmf_async_api import shutdown_worker

shutdown_worker()  # waits without a timeout by default
```

`shutdown_worker(timeout=...)` raises `TimeoutError` if draining does not
finish in time; it does not kill the worker. Call it again to continue waiting.
After a worker failure, call `shutdown_worker()` to clean up; it reports the
failure. A subsequent async session starts a new worker, without replaying
earlier operations.

## Live demo

From the repository root, with CMF's Python dependencies, Git and DVC installed:

```bash
python examples/async_logging_demo.py
```

The demo trains the same scikit-learn model in synchronous and async modes
using a synthetic 128 MiB dataset. It creates and removes two temporary local
Git/DVC repositories; it does not clean or modify an existing repository.
`--size-mib 16` provides a smaller run.

Show how quickly training starts, then compare total time including
finalization. The async call can return while logging continues, but
finalization still waits. The demo also verifies dataset and model hashes,
MLMD artifact records, and model hyperparameters. Timings depend on the
machine and workload.
