"""Repeated flights in several processes: same report, clear errors, no leftovers."""

import multiprocessing
import os
import tempfile
import unittest
from functools import partial
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

from test_design import compile_payload, design_payload

from app.schemas import MonteCarloConfig
from app.simulation import monte_carlo, trial_pool
from app.simulation.monte_carlo import run_monte_carlo
from app.simulation.trial_pool import helper_count, solve_in_helpers


def beat(directory, name):
    """Keep a heartbeat file fresh until the process ends."""
    path = Path(directory) / f"{name}-{os.getpid()}"
    while True:
        path.write_text(str(monotonic()))
        sleep(0.05)


def fail_on_two(item):
    if item == 2:
        raise RuntimeError("flight 2 broke")
    return item * 10


def run_beats(directory):
    list(solve_in_helpers(partial(beat, directory), ["a", "b"], 2))


class TrialPoolTests(unittest.TestCase):
    def test_report_does_not_depend_on_the_number_of_processes(self):
        config, _ = compile_payload(design_payload())
        config.flight.max_time = 1.5
        config.flight.monte_carlo = MonteCarloConfig(
            samples=5,
            seed=3,
            mass_std_pct=5,
            drag_std_pct=10,
            thrust_std_pct=5,
            wind_east_std_m_s=2,
        )
        alone = run_monte_carlo(config, progress=lambda *_: None)
        seen = []
        with patch.object(monte_carlo, "PARALLEL_SECONDS", 0):
            together = run_monte_carlo(
                config, progress=lambda *step: seen.append(step), helpers=lambda _: 2
            )
        self.assertEqual(together.model_dump_json(), alone.model_dump_json())
        self.assertEqual(seen, sorted(seen))
        self.assertEqual((seen[0], seen[-1]), ((1, 5), (5, 5)))

    def test_an_error_in_a_helper_reaches_the_caller(self):
        with self.assertRaisesRegex(RuntimeError, "flight 2 broke"):
            list(solve_in_helpers(fail_on_two, [1, 2, 3], 2))
        self.assertEqual(
            sorted(solve_in_helpers(fail_on_two, [1, 3, 4], 2)),
            [(0, 10), (1, 30), (2, 40)],
        )

    def test_helpers_end_with_a_terminated_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            # Real workers are daemonic, which normally forbids child processes.
            worker = multiprocessing.get_context("spawn").Process(
                target=run_beats, args=(directory,), daemon=True
            )
            worker.start()
            try:
                deadline = monotonic() + 30
                while len(os.listdir(directory)) < 2:
                    self.assertTrue(worker.is_alive())
                    self.assertLess(monotonic(), deadline)
                    sleep(0.05)
            finally:
                worker.terminate()
                worker.join(5)
            sleep(2)
            before = [path.read_text() for path in Path(directory).iterdir()]
            sleep(0.5)
            after = [path.read_text() for path in Path(directory).iterdir()]
            self.assertEqual(before, after)

    def test_helper_count_leaves_room_for_the_computer(self):
        cases = (
            (12, 16, 60, 4),
            (12, 0.9, 60, 2),
            (12, 0.2, 60, 0),
            (4, 16, 60, 2),
            (1, 16, 60, 0),
            (12, 16, 3, 3),
        )
        for processors, gigabytes, flights, expected in cases:
            with (
                self.subTest(processors=processors, gigabytes=gigabytes),
                patch.object(
                    trial_pool.os, "process_cpu_count", return_value=processors
                ),
                patch.object(
                    trial_pool,
                    "available_memory",
                    return_value=int(gigabytes * 1024**3),
                ),
            ):
                self.assertEqual(helper_count(flights), expected)
        self.assertGreater(trial_pool.available_memory(), 0)


if __name__ == "__main__":
    unittest.main()
