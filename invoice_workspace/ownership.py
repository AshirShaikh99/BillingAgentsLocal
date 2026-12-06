"""OS-held workspace ownership prevents duplicate execution; lease heartbeats are observable."""

import logging
import os
import threading
import time
from uuid import uuid4


class WorkspaceBusy(RuntimeError):
    pass


class Ownership:
    def __init__(self, store):
        self.store = store
        self.owner = uuid4().hex
        self.handle = None
        self.stop = threading.Event()
        self.thread = None

    def acquire(self):
        handle = open(self.store.root / ".worker.lock", "a+")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                handle.write(" ")
                handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError) as exc:
            handle.close()
            raise WorkspaceBusy(
                "Another worker owns this workspace. Use its local interface or stop it before running a batch command."
            ) from exc
        self.handle = handle
        try:
            with self.store.db() as db:
                db.execute("DELETE FROM worker_leases")
                db.execute(
                    "INSERT INTO worker_leases VALUES (?,?,?)",
                    (self.owner, os.getpid(), time.time()),
                )
            self.store.recover()
            self.thread = threading.Thread(
                target=self._heartbeat, name="invoice-lease", daemon=True
            )
            self.thread.start()
        except BaseException:
            try:
                self.release()
            except Exception:
                logging.getLogger(__name__).exception(
                    "Lease cleanup failed during acquisition"
                )
            raise
        return self

    def _heartbeat(self):
        while not self.stop.wait(3):
            try:
                with self.store.db() as db:
                    db.execute(
                        "UPDATE worker_leases SET heartbeat=? WHERE owner=?",
                        (time.time(), self.owner),
                    )
            except Exception:
                logging.getLogger(__name__).exception(
                    "Workspace heartbeat could not be persisted"
                )

    def release(self):
        self.stop.set()
        if self.thread and self.thread.ident is not None:
            self.thread.join(timeout=5)
        if self.handle:
            try:
                with self.store.db() as db:
                    db.execute("DELETE FROM worker_leases WHERE owner=?", (self.owner,))
            finally:
                self.handle.close()
                self.handle = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *args):
        self.release()
