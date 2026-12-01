# BreathGuard on QNX 8.0 (`qnx/`)

> Host OS decision (see [docs/decisions.md](../docs/decisions.md) `D-006`): **Windows 10/11 (x86_64)** running QNX SDP 8.0 + QEMU x86_64 target. macOS / Apple Silicon is not supported as a QNX SDP 8.0 host.
>
> **License boundary:** Do NOT commit any QNX SDP binaries, headers, target images (`.ifs`, `.qcow2`, `.vmdk`), or license files into this repo.

## T-001 Windows Quick-Start Guide

Follow these steps on the **Windows 10/11 x86_64 desktop** to bring up QNX SDP 8.0 and run the first QEMU x86_64 C program.

### 1. Accounts & Free Non-Commercial License
1. Register for the hackathon on https://qnx.devpost.com/.
2. Create/sign in to your **myQNX** account and request the free **QNX Everywhere (Non-Commercial)** license for QNX SDP 8.0 at:
   - https://www.qnx.com/getqnx
   - Program page: https://blackberry.qnx.com/en/products/qnx-everywhere
3. Confirm your QNX SDP 8.0 Non-Commercial license appears under your myQNX profile.

### 2. Install QNX Software Center (QSC) & QNX SDP 8.0 on Windows
1. Download the **QNX Software Center (Windows x86_64)** installer from your myQNX Download Center and run the installer (accepting the default path, e.g. `C:\qnx` or `C:\Users\<user>\qnx800`).
2. Launch **QNX Software Center** from the Start Menu and sign in with your **myQNX** credentials.
3. Activate/bind your **QNX SDP 8.0 Non-Commercial** license when prompted.
4. In QSC, install:
   - **QNX Software Development Platform 8.0** (`com.qnx.qnx800`)
   - **QNX SDP 8.0 Quick Start Target Image for QEMU** (`com.qnx.qnx800.quickstart.qemu`) — optional/reference QSTI; we can also build minimal QEMU images with `mkqnximage`.
5. Ensure **Git**, **CMake**, **QEMU (`qemu-system-x86_64`)**, and **VS Code** (with the *QNX Toolkit* extension) or **Antigravity** are installed on the Windows PC, then clone this repo:
   ```powershell
   git clone https://github.com/omeraslqn/breathguard.git
   cd breathguard
   ```

### 3. Initialize the QNX SDP 8.0 Environment
Open a Windows **Command Prompt (`cmd.exe`)** and source the SDP environment script from your SDP installation directory (adjust `C:\qnx800` to your actual install path):
```cmd
C:\qnx800\qnxsdp-env.bat
qcc -V
```
*(If `mkqnximage` or QSTI scripts require a Linux shell/networking stack on Windows, WSL2 Ubuntu is the documented fallback host for running the Linux SDP + `qemu-system-x86_64`.)*

### 4. Create and Boot a QEMU x86_64 QNX 8.0 Target
In a scratch directory **outside** the git repo (for example `C:\qnx-work\qemu-x86_64`):
```cmd
mkdir C:\qnx-work\qemu-x86_64
cd C:\qnx-work\qemu-x86_64
mkqnximage --type=qemu --arch=x86_64
mkqnximage --run
```
Or, if using the unpacked **Quick Start Target Image (`com.qnx.qnx800.quickstart.qemu`)**, follow the `README.md` inside `<QNX_SDP_ROOT>\images\qemu` (see https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html).

Verify inside the QNX shell over SSH/serial:
```sh
uname -a
pidin info
```

### 5. Cross-Compile and Run a C11 `"hello"` Smoke Test
Write a minimal `hello.c` in your scratch directory (or later from `core/`):
```c
#include <stdio.h>
int main(void) {
    printf("Hello from QNX 8.0!\n");
    return 0;
}
```
Build on the Windows host for `x86_64`:
```cmd
qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -O2 hello.c -o hello
```
Copy `hello` to the running QEMU target (via `scp` / QNX VM shared IP shown by `ifconfig` inside QEMU) and execute it on the QNX target:
```sh
./hello
```
Record the exact working commands, host paths, QEMU flags, and target IP/SSH steps back into this file during **T-001**.

### 6. T-001 Feature Verification Checklist
Once the QEMU target is booted, verify each item from `handoff/neon.md` (`T-001`) and update [docs/qnx-features.md](../docs/qnx-features.md) from desk-study status to `AVAILABLE`, `NOT AVAILABLE`, or `ALTERNATIVE` with real command output:
- [ ] Confirm APS status on target (`sched_aps` / `<sys/sched_aps.h>` absent in 8.0; verify `SCHED_SPORADIC` / priorities).
- [ ] Run a 1 kHz periodic timer test (`timer_create(CLOCK_MONOTONIC, ...)` + `TIMER_TOLERANCE` / pulses) and measure jitter.
- [ ] Verify `<sys/resmgr.h>` / `resmgr_attach` compiles and attaches `/dev/test`.
- [ ] Verify `ChannelCreate` / `MsgSend` / `MsgReceive` / `MsgSendPulse` round-trip.
- [ ] Check whether `ham` and `<ha/ham.h>` (`libham`) exist in the SDP & QEMU target image.
- [ ] Check `pidin`, `top`, `tracelogger`, and whether `procnto-smp-instr` is available in the QEMU image.
