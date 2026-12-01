# Student model contract v1 (fixed so training (T-007) and C inference (T-009) can proceed in parallel)

- **Input:** `x[4][300]` float. Channels are `p_aw/40`, `flow/2`, `vol/1`, `phase`, at 100 Hz over a 3 s window (dataset contract v1).
- **Architecture (student):**
  1. `conv1d(4→16, k=7, stride=2, pad=3)` + ReLU → 150
  2. `conv1d(16→32, k=5, stride=2, pad=2)` + ReLU → 75
  3. `conv1d(32→32, k=5, stride=2, pad=2)` + ReLU → 38
  4. global average pool over time → 32
  5. `linear(32→5)` → logits in `sim.lung.LABELS` order
  - About 8.3k parameters, under 10 KB as int8.
- **Quantization:**
  - Weights: symmetric per-output-channel int8 for the three convolution layers, and symmetric shared per-tensor int8 for the final `linear(32→5)` layer (`fc_w`), because `bg_nn.c` outputs raw `int32_t` logits with no output requantizer and argmax requires equal logit units across all 5 classes.
  - Activations: per-tensor int8 with zero-point 0 after each ReLU, since outputs are non-negative.
  - Bias: int32.
  - Each convolution output is `clamp(round_half_away(sat32(acc + b) * M / 2^s), 0, 127)`.
    `acc` is the dot product. Add the channel bias `b` and saturate to the signed int32 range before multiplying in int64.
    `M` is a plain `int32_t` multiplier and `0 <= s <= 63`. TFLite Q31 fixed-point encoding does not apply.
    Division by the power of two rounds to nearest, with halfway values rounded away from zero.
  - The global average pool works on int32 sums divided by 38 with the same rounding rule.
  - Logits stay int32. The predicted class is the argmax, ties going to the lowest index.
- **Export format:** `colab/export/student_v1.h`, C arrays: `w1`, `b1`, `m1`, `s1`, …, `fc_w`, `fc_b`, plus the input quantization
  scale. It also includes 32 test vectors (`int8` inputs and the expected int32 logits) produced by a bit-exact Python
  reference of the integer path.
- **Teacher:** free choice, larger, trained on an A100. The student is distilled from the teacher with soft targets (T=4) plus hard labels.

### C export layout

The T-007 header can use `tests/nn_fixture.h` as its declaration template. Each `wN` is
`int8_t[output][input][tap]`. Each `bN`, `mN`, and `sN` is `int32_t[output]`.
The dense layer uses `int8_t fc_w[5][32]` and `int32_t fc_b[5]`.
The remaining symbols are `float input_scale` (normalized units per count),
`int8_t test_inputs[32][4][300]`, and `int32_t test_logits[32][5]`.
Define the data as `static const`. CTest picks up the header at `colab/export/student_v1.h` on build.
