"""Recordings and background jobs. Both live in a temporary folder that disappears with the program."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
import secrets
import tempfile
import threading
import traceback
from typing import Any, Callable

import numpy as np

from .dsp import AudioBuffer, AudioError
from .tts import Cancelled

MAX_STORED_BYTES = 3 * 1024 * 1024 * 1024
KEPT_JOBS = 3


class FileStore:
    """Every edit creates a new clip, so going back is just showing an older one. When there is no
    room left, the clips that were not used for the longest time are dropped."""

    def __init__(self, max_bytes: int = MAX_STORED_BYTES) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="voiceforge-", ignore_cleanup_errors=True)
        self.folder = Path(self._temp.name)
        self._max_bytes = max_bytes
        self._entries: OrderedDict[str, tuple[int, int]] = OrderedDict()  # id: size, sample rate (0 for uploads)
        self._lock = threading.Lock()

    def _path(self, entry_id: str) -> Path:
        return self.folder / entry_id

    def _remember(self, entry_id: str, size: int, rate: int) -> str:
        with self._lock:
            self._entries[entry_id] = (size, rate)
            while len(self._entries) > 1 and sum(size for size, _ in self._entries.values()) > self._max_bytes:
                oldest, _ = self._entries.popitem(last=False)
                self._path(oldest).unlink(missing_ok=True)
        return entry_id

    def _use(self, entry_id: str) -> int:
        """Sample rate of the entry. Raises KeyError if it is unknown or was dropped."""
        with self._lock:
            self._entries.move_to_end(entry_id)
            return self._entries[entry_id][1]

    def add_clip(self, audio: AudioBuffer) -> str:
        entry_id = secrets.token_hex(12)
        with self._path(entry_id).open("wb") as file:
            np.save(file, audio.samples, allow_pickle=False)
        return self._remember(entry_id, audio.samples.nbytes, audio.sample_rate)

    def clip(self, entry_id: str) -> AudioBuffer:
        rate = self._use(entry_id)
        if not rate:
            raise KeyError(entry_id)
        with self._path(entry_id).open("rb") as file:
            return AudioBuffer(np.load(file, allow_pickle=False), rate)

    def add_upload(self, data: bytes) -> str:
        entry_id = secrets.token_hex(12)
        self._path(entry_id).write_bytes(data)
        return self._remember(entry_id, len(data), 0)

    def upload(self, entry_id: str) -> bytes:
        try:
            self._use(entry_id)
        except KeyError as exc:
            raise AudioError("clip_missing", "This file is no longer available.") from exc
        return self._path(entry_id).read_bytes()

    def close(self) -> None:
        self._temp.cleanup()


@dataclass
class Job:
    id: str
    total: int
    status: str = "queued"  # queued, running, done, cancelled, failed
    done: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)  # name (empty for the whole job) and code
    result: dict[str, Any] | None = None


class JobControl:
    """What the running work can use to report and to notice that it should stop."""

    def __init__(self, job: Job, stop: threading.Event, output: Path, lock: Any) -> None:
        self._job, self._stop, self.output, self._lock = job, stop, output, lock

    def should_stop(self) -> bool:
        return self._stop.is_set()

    def step(self) -> None:
        with self._lock:
            self._job.done = min(self._job.total, self._job.done + 1)

    def problem(self, name: str, error: Exception) -> None:
        with self._lock:
            self._job.errors.append({"name": name, "code": getattr(error, "code", "internal")})


class JobManager:
    """Runs one job at a time in the background."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job")
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._stops: dict[str, threading.Event] = {}
        self._lock = threading.RLock()

    def _output(self, job_id: str) -> Path:
        return self._folder / f"job-{job_id}"

    def start(self, total: int, work: Callable[[JobControl], dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            if any(other.status in ("queued", "running") for other in self._jobs.values()):
                raise AudioError("busy", "Another job is still running.")
            job = Job(id=secrets.token_hex(8), total=total)
            stop = self._stops[job.id] = threading.Event()
            self._jobs[job.id] = job
            while len(self._jobs) > KEPT_JOBS:
                old, _ = self._jobs.popitem(last=False)
                self._stops.pop(old)
                self._output(old).unlink(missing_ok=True)
        self._pool.submit(self._run, job, JobControl(job, stop, self._output(job.id), self._lock), work)
        return self.state(job.id)

    def _run(self, job: Job, control: JobControl, work: Callable[[JobControl], dict[str, Any]]) -> None:
        job.status = "running"
        try:
            result = work(control)
            if control.should_stop():
                raise Cancelled
            job.result, status = result, "done"
        except Cancelled:
            status = "cancelled"
        except Exception as exc:
            if not isinstance(exc, AudioError):
                traceback.print_exc()
            control.problem("", exc)
            status = "failed"
        if status != "done":
            control.output.unlink(missing_ok=True)
        job.status = status  # Last, because the page fetches the result as soon as it sees this

    def state(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            return asdict(self._jobs[job_id])

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            self._stops[job_id].set()
            return self.state(job_id)

    def file(self, job_id: str) -> Path:
        """Raises KeyError if the job did not produce a file."""
        with self._lock:
            if self._jobs[job_id].status != "done" or not self._output(job_id).exists():
                raise KeyError(job_id)
            return self._output(job_id)

    def close(self) -> None:
        with self._lock:
            for stop in self._stops.values():
                stop.set()
        self._pool.shutdown(wait=True)
