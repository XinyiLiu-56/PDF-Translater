"""One cancellation signal per submission, including all files in the batch."""

from contextlib import contextmanager
from subprocess import Popen
from threading import Event, Lock


class TranslationStopped(Exception):
    pass


class Cancellation:
    def __init__(self):
        self._event = Event()
        self._lock = Lock()
        self._worker: Popen | None = None

    def check(self):
        if self._event.is_set():
            raise TranslationStopped

    def stop(self):
        with self._lock:
            self._event.set()
            if self._worker is not None and self._worker.poll() is None:
                self._worker.terminate()

    @contextmanager
    def watch(self, process: Popen):
        # Stop can arrive between Popen and registration, or while stdout
        # is blocked waiting for a model response.
        with self._lock:
            self.check()
            self._worker = process
        try:
            yield
        finally:
            with self._lock:
                self._worker = None
            self.check()
