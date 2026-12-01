"""Calibrate, run and export the BreathGuard v1 integer student with NumPy."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from colab.constants import F_SCALE, P_SCALE, PHASE_SCALE, V_SCALE


INPUT_DIVISORS = np.array([P_SCALE, F_SCALE, V_SCALE, PHASE_SCALE], dtype=np.float32)[:, None]
I32 = np.iinfo(np.int32)


def normalize(windows, *, out=None):
    """Convert float32 waveforms in physical units to the v1 model units."""
    return np.divide(windows, INPUT_DIVISORS, out=out, dtype=np.float32)


def round_half_away(values):
    return np.copysign(np.floor(np.abs(values).astype(np.float64) + 0.5), values)


def quantize_input(windows, scale):
    """Quantize normalized windows using the same float32 division as C."""
    counts = np.asarray(windows, dtype=np.float32) / np.float32(scale)
    counts = np.where(np.isnan(counts), 0.0, np.clip(counts, -128, 127))
    return round_half_away(counts).astype(np.int8)


def activation_scale(peak):
    """Convert a calibration maximum into normalized units per count."""
    return float(np.float32(float(peak) / 127)) if peak > 0 else 1.0


def multiplier_shift(ratio):
    """Encode positive scales as a plain int32 multiplier divided by 2**shift."""
    _, exponent = np.frexp(ratio)
    # Keep 30 significant bits so rounding cannot overflow the signed int32.
    shift = np.clip(30 - exponent, 0, 63).astype(np.int32)
    multiplier = round_half_away(np.ldexp(ratio, shift))
    if np.any(~np.isfinite(multiplier) | (multiplier < 0) | (multiplier > I32.max)):
        raise ValueError("requantization scale is outside the v1 multiplier range")
    return multiplier.astype(np.int32), shift


def _quantize_layer(weight, bias, input_scale, *, shared_scale=False):
    # A zero-weight channel can still have a bias. Keep its scale fine enough
    # to retain the bias while keeping the exported bias in range.
    weight = np.asarray(weight, dtype=np.float64)
    bias = np.asarray(bias, dtype=np.float64)
    peak = np.max(np.abs(weight.reshape(len(bias), -1)), axis=1)
    scale = np.maximum(peak / 127, np.abs(bias) / (input_scale * I32.max))
    if shared_scale:
        scale[:] = scale.max()
    scale = np.where(scale > 0, scale, 1.0)
    broadcast_scale = scale.reshape((-1,) + (1,) * (weight.ndim - 1))
    weights = round_half_away(weight / broadcast_scale).clip(-127, 127).astype(np.int8)
    bias = round_half_away(bias / (input_scale * scale)).clip(I32.min, I32.max).astype(np.int32)
    return weights, bias, scale


def quantize_student(layers, scales):
    """Quantize three (weight, bias) conv pairs and a dense pair in v1 order.

    The four scales describe the input and the three post-ReLU activations.
    """
    model = {}
    for layer, ((weight, bias), input_scale, output_scale) in enumerate(
        zip(layers[:3], scales[:-1], scales[1:], strict=True), 1
    ):
        w, b, weight_scale = _quantize_layer(weight, bias, input_scale)
        m, s = multiplier_shift(input_scale * weight_scale / output_scale)
        model.update({f"w{layer}": w, f"b{layer}": b, f"m{layer}": m, f"s{layer}": s})
    # With raw int32 logits and no output requantizer, all logits must have
    # equal units for argmax. The dense rows therefore share their scale.
    model["fc_w"], model["fc_b"], _ = _quantize_layer(
        *layers[3], scales[-1], shared_scale=True
    )
    return model


def requantize(acc, bias, multiplier, shift):
    """Apply the v1 saturated bias, multiply, signed rounding and ReLU."""
    biased = np.clip(acc.astype(np.int64) + bias, I32.min, I32.max)
    product = biased * multiplier
    # Negative products round to nonpositive values and ReLU maps them to 0.
    # Unsigned arithmetic can hold the largest product plus the shift-63 offset.
    value = np.maximum(product, 0).astype(np.uint64)
    shift = shift.astype(np.uint64)
    offset = np.where(shift > 0, np.left_shift(np.uint64(1), np.maximum(shift, 1) - 1), 0)
    return np.minimum((value + offset) >> shift, 127).astype(np.int8)


def classify(model, x):
    """Return bit-exact int32 logits for a batch of int8 v1 windows."""
    for layer in (1, 2, 3):
        weight = model[f"w{layer}"]
        taps = weight.shape[-1]
        pad = taps // 2
        padded = np.pad(x, ((0, 0), (0, 0), (pad, pad)))
        windows = sliding_window_view(padded, taps, axis=-1)[:, :, ::2, :]
        # Each dot product has at most 160 int8 terms and fits in int32.
        dot = np.einsum("nctk,ock->not", windows, weight, dtype=np.int32)
        x = requantize(dot, *(model[f"{key}{layer}"][:, None] for key in ("b", "m", "s")))
    pooled = (x.sum(axis=-1, dtype=np.int32) + 19) // 38
    logits = pooled @ model["fc_w"].T
    return np.clip(logits.astype(np.int64) + model["fc_b"], I32.min, I32.max).astype(np.int32)


def _initializer(array, indent=""):
    if array.ndim == 1:
        rows = [", ".join(map(str, array[i:i + 20])) for i in range(0, len(array), 20)]
        if len(rows) == 1:
            return "{" + rows[0] + "}"
    else:
        rows = [_initializer(row, indent + "    ") for row in array]
    child_indent = indent + "    "
    return "{\n" + child_indent + (",\n" + child_indent).join(rows) + "\n" + indent + "}"


def export_student(model, input_scale, windows, metrics, out_dir: Path):
    """Write the C student, 32 integer reference vectors and test metrics."""
    indices = np.linspace(0, len(windows) - 1, 28, dtype=int)
    # Vectors 0-3 cover boundary inputs (all 0, all -128, all 127, 127 at edge taps).
    test_inputs = np.zeros((32, 4, 300), dtype=np.int8)
    test_inputs[1:3] = np.array([-128, 127], dtype=np.int8)[:, None, None]
    test_inputs[3, :, [0, -1]] = 127
    test_inputs[4:] = quantize_input(windows[indices], input_scale)
    arrays = {**model, "test_inputs": test_inputs, "test_logits": classify(model, test_inputs)}
    lines = [
        "/* Generated by colab/quantize.py. */",
        "#ifndef BG_NN_STUDENT_V1_H",
        "#define BG_NN_STUDENT_V1_H",
        "#include <stdint.h>",
        "",
        f"static const float input_scale = {np.float32(input_scale):.9e}f;",
        "",
    ]
    for name, array in arrays.items():
        if name == "test_inputs":
            lines.append("/* Vectors 0-3 are edge cases (all 0, all -128, all 127, and 127 at edge taps). */")
        dims = "".join(f"[{length}]" for length in array.shape)
        lines.extend([f"static const {array.dtype.name}_t {name}{dims} = {_initializer(array)};", ""])

    report = json.dumps(metrics, indent=2, allow_nan=False) + "\n"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "student_v1.h").write_text("\n".join([*lines, "#endif", ""]))
    (out_dir / "metrics.json").write_text(report)
