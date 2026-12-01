"""Colab CLI smoke test: `colab run --gpu T4 colab/smoke_test.py`."""
import time

import torch

print("CUDA available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("Device:", torch.cuda.get_device_name(0))
    x = torch.randn(4096, 4096, device="cuda")
    torch.cuda.synchronize()
    t0 = time.time()
    for _ in range(20):
        x = x @ x
        x = x / x.norm()
    torch.cuda.synchronize()
    print(f"20 matmuls 4096^2: {time.time() - t0:.3f} s")
