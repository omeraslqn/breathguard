"""Train and distill the v1 CNNs from T-004 shards, then export the int8 student."""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.fusion import fuse_conv_bn_eval

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from colab import quantize
from sim.lung import LABELS


TEMPERATURE = 4.0
CLASSES = len(LABELS)
INT8_BATCH_SIZE = 128


def conv_block(inputs, outputs, taps):
    return nn.Sequential(
        nn.Conv1d(inputs, outputs, taps, stride=2, padding=taps // 2),
        nn.BatchNorm1d(outputs),
        nn.ReLU(),
    )


def teacher_model():
    return nn.Sequential(
        conv_block(4, 64, 9),
        conv_block(64, 96, 7),
        conv_block(96, 128, 5),
        conv_block(128, 128, 5),
        nn.AdaptiveAvgPool1d(6),
        nn.Flatten(),
        nn.Linear(6 * 128, 128),
        nn.ReLU(),
        nn.Linear(128, CLASSES),
    )


class Student(nn.Module):
    def __init__(self):
        super().__init__()
        self.blocks = nn.ModuleList([
            conv_block(4, 16, 7),
            conv_block(16, 32, 5),
            conv_block(32, 32, 5),
        ])
        self.fc = nn.Linear(32, CLASSES)

    def forward(self, x):
        for block in self.blocks:
            x = block(x)
        return self.fc(x.mean(dim=-1))

    def fuse(self):
        # Fold training-time batch norm into each convolution for v1 inference.
        for index, (conv, bn, relu) in enumerate(self.blocks):
            self.blocks[index] = nn.Sequential(fuse_conv_bn_eval(conv, bn), relu)

    def layers(self):
        return [(layer.weight.detach().cpu().numpy(), layer.bias.detach().cpu().numpy())
                for layer in [*(block[0] for block in self.blocks), self.fc]]


def load_split(directory, split):
    """Load normalized x/y into host memory for shuffling across T-004 shards."""
    paths = sorted(directory.glob(f"{split}_*.npz"))
    if not paths:
        raise ValueError(f"no {split}_*.npz shards in {directory}")
    labels = []
    for path in paths:
        with np.load(path, allow_pickle=False) as shard:
            y = shard["y"]
        if y.ndim != 1 or not len(y) or not np.issubdtype(y.dtype, np.integer):
            raise ValueError(f"{path} must contain nonempty integer y[N]")
        if np.any((y < 0) | (y >= CLASSES)):
            raise ValueError(f"{path} contains invalid v1 labels")
        labels.append(y)

    # Allocate once: one million v1 windows take 4.8 GB as float32.
    x = np.empty((sum(map(len, labels)), 4, 300), dtype=np.float32)
    start = 0
    for path, y in zip(paths, labels):
        with np.load(path, allow_pickle=False) as shard:
            raw = shard["x"]
        if raw.shape != (len(y), 4, 300):
            raise ValueError(f"{path} must contain x[N,4,300] matching y")
        end = start + len(y)
        quantize.normalize(raw, out=x[start:end])
        start = end
        del raw
    return x, np.concatenate(labels)


def batches(data, batch_size, rng=None):
    x, y = data
    rows = None if rng is None else rng.permutation(len(y))
    for start in range(0, len(y), batch_size):
        selection = slice(start, start + batch_size)
        if rows is not None:
            selection = rows[selection]
        yield x[selection], y[selection]


def add_predictions(matrix, labels, predictions):
    counts = np.bincount(CLASSES * labels.astype(np.int64) + predictions, minlength=CLASSES**2)
    matrix += counts.reshape(CLASSES, CLASSES)


def scores(matrix):
    tp = matrix.diagonal()
    support = matrix.sum(axis=1)
    predicted = matrix.sum(axis=0)
    precision = tp / np.maximum(predicted, 1)
    recall = tp / np.maximum(support, 1)
    f1 = 2 * tp / np.maximum(support + predicted, 1)
    return {
        "macro_f1": float(f1.mean()),
        "per_class": {
            label: {"precision": float(precision[i]), "recall": float(recall[i])}
            for i, label in enumerate(LABELS)
        },
        "confusion_matrix": matrix.tolist(),
    }


@torch.inference_mode()
def validate(model, data, batch_size, device):
    matrix = np.zeros((CLASSES, CLASSES), dtype=np.int64)
    model.eval()
    for x, y in batches(data, batch_size):
        prediction = model(torch.from_numpy(x).to(device)).argmax(dim=1).cpu().numpy()
        add_predictions(matrix, y, prediction)
    return scores(matrix)["macro_f1"]


def distillation_loss(logits, labels, teacher_logits):
    hard = F.cross_entropy(logits, labels)
    soft = F.kl_div(
        F.log_softmax(logits / TEMPERATURE, dim=1),
        F.softmax(teacher_logits / TEMPERATURE, dim=1),
        reduction="batchmean",
    )
    return 0.5 * (hard + TEMPERATURE**2 * soft)


def fit(model, train_data, val_data, args, rng, teacher=None, input_scale=0.0):
    device = args.device
    weight_decay = 5e-3 if teacher is not None else 1e-2
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=weight_decay)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.epochs, eta_min=args.lr * 0.02
    )
    best_state, best_f1 = None, -1.0
    name = "teacher" if teacher is None else "student"
    for epoch in range(args.epochs):
        model.train()
        for x, y in batches(train_data, args.batch_size, rng):
            x = torch.from_numpy(x).to(device)
            y = torch.from_numpy(y).to(device, dtype=torch.long)
            optimizer.zero_grad(set_to_none=True)
            if teacher is None:
                loss = F.cross_entropy(model(x), y)
            else:
                x_student = x
                if input_scale > 0.0:
                    x_student = x + (torch.rand_like(x) - 0.5) * (1.5 * input_scale)
                with torch.no_grad():
                    teacher_logits = teacher(x)
                loss = distillation_loss(model(x_student), y, teacher_logits)
            loss.backward()
            optimizer.step()
        f1 = validate(model, val_data, args.batch_size, device)
        if f1 > best_f1:
            best_state, best_f1 = deepcopy(model.state_dict()), f1
        schedule.step()
        print(f"{name} epoch {epoch + 1}/{args.epochs} | val macro-F1 {f1:.4f}", flush=True)
    model.load_state_dict(best_state)
    model.eval()


@torch.inference_mode()
def _collect_activations(model, samples, device):
    """Collect post-ReLU float activation tensors for calibration samples."""
    layers = [[], [], []]
    for start in range(0, len(samples), INT8_BATCH_SIZE):
        x = torch.from_numpy(samples[start:start + INT8_BATCH_SIZE]).to(device)
        for index, block in enumerate(model.blocks):
            x = block(x)
            layers[index].append(x.cpu().numpy())
    return [np.concatenate(chunks, axis=0) for chunks in layers]


@torch.no_grad()
def equalize(model, samples, device):
    """Apply float-preserving Cross-Layer Equalization across fused conv layers."""
    for index in range(len(model.blocks)):
        acts = _collect_activations(model, samples, device)[index]
        ch_peak = np.maximum(np.percentile(acts, 99.99, axis=(0, 2)), 1e-2)
        alpha = np.clip(float(np.median(ch_peak)) / ch_peak, 0.1, 10.0).astype(np.float32)
        scale = torch.from_numpy(alpha).to(device)
        conv = model.blocks[index][0]
        conv.weight.mul_(scale[:, None, None])
        conv.bias.mul_(scale)
        if index + 1 < len(model.blocks):
            model.blocks[index + 1][0].weight.div_(scale[None, :, None])
        else:
            model.fc.weight.div_(scale[None, :])


def _fake_quant_sym(weight, per_channel=True):
    dims = tuple(range(1, weight.ndim)) if per_channel else None
    with torch.no_grad():
        scale = weight.abs().amax(dim=dims, keepdim=True).clamp(min=1e-8) / 127.0
        err = torch.clamp(torch.round(weight / scale), -127, 127) * scale - weight
    return weight + err


def _fake_quant_act(tensor, scale, lo=0):
    with torch.no_grad():
        err = torch.clamp(torch.round(tensor / scale), lo, 127) * scale - tensor
    return tensor + err


def fake_quant_forward(model, x, scales):
    """Forward pass with STE fake quantization matching the v1 int8 contract."""
    h = _fake_quant_act(x, scales[0], lo=-128)
    for block, act_scale in zip(model.blocks, scales[1:], strict=True):
        conv = block[0]
        w = _fake_quant_sym(conv.weight, per_channel=True)
        h = F.relu(F.conv1d(h, w, conv.bias, stride=conv.stride, padding=conv.padding))
        h = _fake_quant_act(h, act_scale, lo=0)
    pooled = _fake_quant_act(h.mean(dim=-1), scales[-1], lo=0)
    fc_w = _fake_quant_sym(model.fc.weight, per_channel=False)
    return F.linear(pooled, fc_w, model.fc.bias)


@torch.inference_mode()
def _validate_qat(model, val_data, scales, batch_size, device):
    """Evaluate real int8 val macro-F1 and float-vs-int8 agreement."""
    matrix = np.zeros((CLASSES, CLASSES), dtype=np.int64)
    int8_model = quantize.quantize_student(model.layers(), scales)
    same = total = 0
    model.eval()
    for x, y in batches(val_data, batch_size):
        pf = model(torch.from_numpy(x).to(device)).argmax(dim=1).cpu().numpy()
        pq = quantize.classify(int8_model, quantize.quantize_input(x, scales[0])).argmax(axis=1)
        add_predictions(matrix, y, pq)
        same += int(np.count_nonzero(pf == pq))
        total += len(y)
    return scores(matrix)["macro_f1"], same / max(total, 1)


def qat_finetune(model, teacher, train_data, val_data, scales, args, rng):
    """Fine-tune fused student with consistency QAT to align float and int8 predictions."""
    if args.qat_epochs == 0:
        return
    device = args.device
    best_state = deepcopy(model.state_dict())
    init_f1, best_agree = _validate_qat(model, val_data, scales, args.batch_size, device)
    best_score = init_f1 + 2.0 * best_agree
    print(f"qat init | val int8-F1 {init_f1:.4f} | val agree {best_agree:.2%}", flush=True)

    optimizer = torch.optim.AdamW(
        model.parameters(), lr=min(args.lr * 0.25, 5e-4), weight_decay=5e-4
    )
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.qat_epochs, eta_min=2e-5
    )
    for epoch in range(args.qat_epochs):
        model.train()
        for x, y in batches(train_data, args.batch_size, rng):
            xt = torch.from_numpy(x).to(device)
            yt = torch.from_numpy(y).to(device, dtype=torch.long)
            optimizer.zero_grad(set_to_none=True)
            f_logits = model(xt)
            q_logits = fake_quant_forward(model, xt, scales)
            with torch.no_grad():
                t_logits = teacher(xt)
            d_loss = 0.5 * (
                distillation_loss(f_logits, yt, t_logits)
                + distillation_loss(q_logits, yt, t_logits)
            )
            pf, pq = F.softmax(f_logits, dim=1), F.softmax(q_logits, dim=1)
            sym_kl = 0.5 * (
                F.kl_div(F.log_softmax(q_logits, dim=1), pf.detach(), reduction="batchmean")
                + F.kl_div(F.log_softmax(f_logits, dim=1), pq.detach(), reduction="batchmean")
            )
            diff_rel = (q_logits - f_logits).pow(2).mean() / f_logits.detach().var().clamp(min=1.0)
            loss = d_loss + 20.0 * sym_kl + 60.0 * diff_rel
            loss.backward()
            optimizer.step()
        schedule.step()
        val_f1, val_agree = _validate_qat(model, val_data, scales, args.batch_size, device)
        score = val_f1 + 2.0 * val_agree
        if val_f1 >= init_f1 - 0.015 and score > best_score:
            best_score, best_state = score, deepcopy(model.state_dict())
        print(
            f"qat epoch {epoch + 1}/{args.qat_epochs} | val int8-F1 {val_f1:.4f} | val agree {val_agree:.2%}",
            flush=True,
        )
    model.load_state_dict(best_state)
    model.eval()


@torch.inference_mode()
def calibrate(model, samples, input_scale, device):
    """Choose activation scales using only the calibration sample from train."""
    acts = _collect_activations(model, samples, device)
    if any(not np.all(np.isfinite(arr)) for arr in acts):
        raise ValueError("calibration encountered nonfinite activations")
    float_predictions = []
    for start in range(0, len(samples), INT8_BATCH_SIZE):
        x = torch.from_numpy(samples[start:start + INT8_BATCH_SIZE]).to(device)
        float_predictions.append(model(x).argmax(dim=1).cpu().numpy())

    inputs = quantize.quantize_input(samples, input_scale)
    layers = model.layers()

    def score_scales(scale_vec):
        candidate = quantize.quantize_student(layers, scale_vec)
        agreement = 0
        for start, labels in zip(range(0, len(inputs), INT8_BATCH_SIZE), float_predictions):
            logits = quantize.classify(candidate, inputs[start:start + INT8_BATCH_SIZE])
            agreement += int(np.count_nonzero(logits.argmax(axis=1) == labels))
        return agreement, candidate

    best_scales = [input_scale] + [
        quantize.activation_scale(float(np.percentile(a, 99.99))) for a in acts
    ]
    best_agreement, int8_model = score_scales(best_scales)
    for _ in range(2):
        for idx in (1, 2, 3):
            for pct in (100.0, 99.995, 99.99, 99.97, 99.95, 99.9, 99.8):
                trial = list(best_scales)
                trial[idx] = quantize.activation_scale(float(np.percentile(acts[idx - 1], pct)))
                agreement, candidate = score_scales(trial)
                if agreement > best_agreement:
                    best_agreement, best_scales, int8_model = agreement, trial, candidate

    base_last = best_scales[3]
    for fraction in (1.0, 0.9, 0.8, 0.7):
        trial = [*best_scales[:3], base_last * fraction]
        agreement, candidate = score_scales(trial)
        if agreement > best_agreement:
            best_agreement, int8_model = agreement, candidate

    print(f"Int8 calibration agreement {best_agreement / len(inputs):.2%}", flush=True)
    return int8_model


@torch.inference_mode()
def evaluate(teacher, student, int8_model, input_scale, data, device):
    models = ("float_teacher", "float_student", "int8_student")
    matrices = np.zeros((len(models), CLASSES, CLASSES), dtype=np.int64)
    same = total = 0
    for i, (x, y) in enumerate(batches(data, INT8_BATCH_SIZE), 1):
        inputs = torch.from_numpy(x).to(device)
        teacher_pred = teacher(inputs).argmax(dim=1).cpu().numpy()
        student_pred = student(inputs).argmax(dim=1).cpu().numpy()
        int8_pred = quantize.classify(int8_model, quantize.quantize_input(x, input_scale)).argmax(axis=1)
        for matrix, prediction in zip(matrices, (teacher_pred, student_pred, int8_pred)):
            add_predictions(matrix, y, prediction)
        same += int(np.count_nonzero(student_pred == int8_pred))
        total += len(y)
        if i % 64 == 0 or total == len(data[1]):
            print(f"Evaluated {total:,} test windows", flush=True)
    metrics = {name: scores(matrix) for name, matrix in zip(models, matrices)}
    for name, model in zip(models[:2], (teacher, student)):
        metrics[name]["parameter_count"] = sum(p.numel() for p in model.parameters())
    metrics["int8_student"]["parameter_count"] = metrics["float_student"]["parameter_count"]
    return {"labels": LABELS, "test_samples": total, "float_int8_argmax_agreement": same / total, **metrics}


def train(args):
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    device = args.device
    hardware = torch.cuda.get_device_name() if device == "cuda" else "CPU"
    print(f"Training on {hardware} using {args.data_dir}", flush=True)
    train_data = load_split(args.data_dir, "train")
    val_data = load_split(args.data_dir, "val")
    test_data = load_split(args.data_dir, "test")
    rows = rng.choice(len(train_data[0]), min(args.calibration_size, len(train_data[0])), replace=False)
    samples = train_data[0][rows]
    input_scale = quantize.activation_scale(float(np.abs(samples).max()))

    teacher = teacher_model().to(device)
    fit(teacher, train_data, val_data, args, rng)
    student = Student().to(device)
    fit(student, train_data, val_data, args, rng, teacher, input_scale=input_scale)
    student.fuse()
    equalize(student, samples, device)
    acts = _collect_activations(student, samples, device)
    qat_scales = [input_scale] + [
        quantize.activation_scale(float(np.percentile(arr, 99.99))) for arr in acts
    ]
    qat_finetune(student, teacher, train_data, val_data, qat_scales, args, rng)
    int8_model = calibrate(student, samples, input_scale, device)
    metrics = evaluate(teacher, student, int8_model, input_scale, test_data, device)
    quantize.export_student(int8_model, input_scale, samples, metrics, args.out_dir)
    print(f"Int8 test macro-F1 {metrics['int8_student']['macro_f1']:.4f} | "
          f"float agreement {metrics['float_int8_argmax_agreement']:.2%} | "
          f"exported to {args.out_dir}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/breathguard-v1"))
    parser.add_argument("--out-dir", type=Path, default=Path("colab/export"))
    parser.add_argument("--smoke", action="store_true", help="default to one epoch per phase")
    parser.add_argument("--epochs", type=int, help="epochs per model (default: 30)")
    parser.add_argument("--qat-epochs", type=int, help="consistency QAT epochs (default: 20)")
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--calibration-size", type=int, default=2048, help="target training windows for calibration")
    parser.add_argument("--lr", type=float, default=0.002)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    if args.epochs is None:
        args.epochs = 1 if args.smoke else 30
    if args.qat_epochs is None:
        args.qat_epochs = 1 if args.smoke else 20
    if min(args.epochs, args.batch_size, args.calibration_size) < 1 or args.qat_epochs < 0:
        parser.error("epochs, batch size and calibration size must be positive and qat-epochs nonnegative")
    if args.seed < 0 or not np.isfinite(args.lr) or args.lr <= 0:
        parser.error("seed must be nonnegative and learning rate must be positive and finite")
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA is unavailable; use --device cpu for local validation")
    try:
        train(args)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
