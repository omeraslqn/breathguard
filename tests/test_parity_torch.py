"""Sample-for-sample checks against the NumPy/Python reference."""

import unittest

import numpy as np
import torch

from sim.lung import Patient, Ventilator, random_case, simulate
from sim.lung_torch import simulate_batch


class TorchParityTest(unittest.TestCase):
    def check_parity(self, device):
        seeds = list(range(20))
        cases = [random_case(np.random.default_rng(seed)) for seed in seeds]
        # Exercise backup active expiration and overlapping effort tails.
        cases[0] = (Patient(pmus_max=0.0), Ventilator())
        cases[1] = (
            Patient(rr=42.0, ti_neural=1.7, rr_jitter=0.15),
            Ventilator(ti=0.55),
        )
        patients, ventilators = zip(*cases)
        duration = 30.137  # includes an incomplete final tensor block
        batch = simulate_batch(
            patients, ventilators, duration=duration, seeds=seeds, device=device
        )
        for index, ((patient, vent), seed) in enumerate(zip(cases, seeds)):
            with self.subTest(device=device, seed=seed):
                expected = simulate(patient, vent, duration=duration, seed=seed)
                actual = batch.case(index)
                np.testing.assert_array_equal(actual.t, expected.t)
                np.testing.assert_array_equal(actual.vent_phase, expected.vent_phase)
                for name in ("p_aw", "flow", "vol", "pmus"):
                    np.testing.assert_allclose(
                        getattr(actual, name), getattr(expected, name), atol=1e-6, rtol=0,
                        err_msg=name,
                    )
                self.assertEqual(actual.breaths, expected.breaths)
                self.assertEqual(actual.efforts, expected.efforts)

    def test_cpu(self):
        self.check_parity("cpu")

    @unittest.skipUnless(torch.cuda.is_available(), "CUDA is unavailable")
    def test_cuda(self):
        self.check_parity("cuda")


if __name__ == "__main__":
    unittest.main()
