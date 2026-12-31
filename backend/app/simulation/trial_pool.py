"""Helper processes that solve independent Monte Carlo flights at the same time."""

import ctypes
import multiprocessing
import os
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from threading import Thread

from app.simulation.worker import _watch_parent

MAX_HELPERS = 4
# Measured peak of one helper is well below this; the rest is headroom.
HELPER_BYTES = 400 * 1024**2


def available_memory() -> int:
    """Physical memory that can be used without swapping, or a cautious guess."""
    if sys.platform == "win32":

        class Status(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("load", ctypes.c_ulong),
                *(
                    (name, ctypes.c_ulonglong)
                    for name in ("total", "free", *(f"unused{i}" for i in range(5)))
                ),
            ]

        status = Status(length=ctypes.sizeof(Status))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.free
        return 0
    if sys.platform == "linux":
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
        return 0
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 4


def helper_count(flights: int) -> int:
    """Leave half of the processors and enough memory to the rest of the computer."""
    processors = (os.process_cpu_count() or 1) // 2
    return min(MAX_HELPERS, processors, available_memory() // HELPER_BYTES, flights)


def _prepare_helper() -> None:
    # A helper must not outlive a worker that was cancelled or timed out.
    Thread(target=_watch_parent, name="parent-watch", daemon=True).start()
    # A windowed app has no usable descriptors 1 and 2, and the worker's log is not
    # shared. Errors travel back to the worker with their traceback.
    sink = os.open(os.devnull, os.O_WRONLY)
    for descriptor in (1, 2):
        if descriptor != sink:
            os.dup2(sink, descriptor)
    if sink > 2:
        os.close(sink)


def solve_in_helpers[Item, Result](
    solve: Callable[[Item], Result], items: list[Item], helpers: int
) -> Iterator[tuple[int, Result]]:
    """Yield ``(index, result)`` as flights finish; stop everything on an error."""
    # Workers are daemonic so that a closing app ends them. Python lets only
    # ordinary processes have children; the parent watch covers these instead.
    process = multiprocessing.current_process()
    if process.daemon:
        process.daemon = False
    pool = ProcessPoolExecutor(
        helpers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_prepare_helper,
    )
    try:
        pending = {pool.submit(solve, item): index for index, item in enumerate(items)}
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            # Report the earliest flight when several fail together.
            for future in sorted(done, key=pending.__getitem__):
                yield pending.pop(future), future.result()
    finally:
        pool.shutdown(cancel_futures=True)
