"""Verify that a NumPy export builds and matches the v1 C kernel."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from colab import quantize
import nn_ref


ROOT = Path(__file__).resolve().parents[1]


class QuantizeExportTest(unittest.TestCase):
    def test_requantization_boundaries(self):
        lo, hi = -(2**31), 2**31 - 1
        acc = np.array([2, -2, 1, 5, -5, 127, 128, lo, hi, 1], dtype=np.int32)
        bias = np.array([hi, lo, 0, 0, 0, 0, 0, 0, 0, 0], dtype=np.int32)
        m = np.array([hi, lo, 1, 1, -1, 1, 1, lo, hi, 1], dtype=np.int32)
        s = np.array([62, 63, 1, 1, 1, 0, 0, 63, 63, 63], dtype=np.int32)
        np.testing.assert_array_equal(
            quantize.requantize(acc, bias, m, s), [1, 1, 1, 3, 3, 127, 127, 1, 0, 0]
        )
        model, inputs, logits = nn_ref.make_fixture()
        np.testing.assert_array_equal(quantize.classify(model, inputs), logits)

    def test_export_compiles_and_matches_c(self):
        rng = np.random.default_rng(7)
        windows = quantize.normalize(rng.normal(size=(32, 4, 300)).astype(np.float32))
        input_scale = quantize.activation_scale(np.abs(windows).max())
        shapes = ((16, 4, 7), (32, 16, 5), (32, 32, 5), (5, 32))
        layers = [(rng.normal(0, 0.1, shape), rng.normal(0, 0.1, shape[0])) for shape in shapes]
        model = quantize.quantize_student(layers, [input_scale, 0.02, 0.03, 0.02])
        inputs = quantize.quantize_input(windows, input_scale)
        logits = quantize.classify(model, inputs)
        np.testing.assert_array_equal(logits, nn_ref.classify(model, inputs))
        self.assertGreater(len(np.unique(logits, axis=0)), 1)

        # CMake discovers the header at its normal path in an isolated source
        # tree. The real tree can already have an export and stays untouched.
        with TemporaryDirectory(prefix="bg-quantize-") as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            shutil.copy2(ROOT / "CMakeLists.txt", src)
            shutil.copytree(ROOT / "core", src / "core")
            shutil.copytree(ROOT / "qnx", src / "qnx")
            shutil.copytree(ROOT / "tests", src / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            export = src / "colab" / "export"
            metrics = {"test_samples": len(windows)}
            quantize.export_student(model, input_scale, windows, metrics, export)
            self.assertEqual(json.loads((export / "metrics.json").read_text()), metrics)

            build = Path(tmp) / "build"
            for command in (
                ["cmake", "-S", str(src), "-B", str(build)],
                ["cmake", "--build", str(build), "--target", "test_nn_student"],
                ["ctest", "--test-dir", str(build), "-R", "^nn_student$", "--output-on-failure"],
            ):
                result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("1/1 Test", result.stdout)

            # Verify bg_nn_quantize_input with the exported non-power-of-two input_scale
            # on synthetic physical float32 windows matches quantize.quantize_input bit-exactly.
            raw_windows = rng.normal(0.0, 20.0, size=(4, 4, 300)).astype(np.float32)
            expected_q = quantize.quantize_input(quantize.normalize(raw_windows), input_scale)
            raw_path = Path(tmp) / "raw.bin"
            out_path = Path(tmp) / "quant.bin"
            raw_path.write_bytes(raw_windows.tobytes())
            probe_c = Path(tmp) / "probe_quant.c"
            probe_exe = Path(tmp) / "probe_quant"
            probe_c.write_text(
                '#include <stdio.h>\n'
                '#include "bg_nn.h"\n'
                '#include "student_v1.h"\n'
                'int main(int argc, char **argv) {\n'
                '    bg_nn_model model = {.input_scale = input_scale};\n'
                '    float raw[4][300];\n'
                '    int8_t out[4][300];\n'
                '    FILE *fin = fopen(argv[1], "rb");\n'
                '    FILE *fout = fopen(argv[2], "wb");\n'
                '    if (!fin || !fout) return 1;\n'
                '    for (int i = 0; i < 4; ++i) {\n'
                '        if (fread(raw, sizeof(raw), 1, fin) != 1) return 1;\n'
                '        bg_nn_quantize_input(&model, raw, out);\n'
                '        if (fwrite(out, sizeof(out), 1, fout) != 1) return 1;\n'
                '    }\n'
                '    fclose(fin); fclose(fout);\n'
                '    return 0;\n'
                '}\n'
            )
            for command in (
                [
                    "cc", "-std=c11", "-O2", "-ffp-contract=off",
                    "-I", str(src / "core" / "include"), "-I", str(export),
                    str(probe_c), str(src / "core" / "src" / "bg_nn.c"),
                    "-lm", "-o", str(probe_exe),
                ],
                [str(probe_exe), str(raw_path), str(out_path)],
            ):
                result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            actual_q = np.frombuffer(out_path.read_bytes(), dtype=np.int8).reshape(4, 4, 300)
            np.testing.assert_array_equal(actual_q, expected_q)


if __name__ == "__main__":
    unittest.main()
