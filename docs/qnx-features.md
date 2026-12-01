# QNX 8.0 Feature Feasibility (Desk Study — T-001a)

> Status: **Desk study complete** (`2026-12-01`). All items below are assessed from official QNX 8.0 / QNX Everywhere documentation and release notes. Hands-on verification on Windows + QEMU (`AVAILABLE` / `NOT AVAILABLE` / `ALTERNATIVE` with runtime logs and jitter measurements) happens in **T-001**.

## Summary

| Feature | Desk-Study Status | Impact on BreathGuard (`T-003` / `T-006`) | Primary Official Doc Link |
| --- | --- | --- | --- |
| Adaptive partitioning (APS) | `NOT IN 8.0 / NOT IN FREE TIER` | **Architecture change needed in T-003:** APS (`sched_aps`) was removed in QNX OS 8.0. Replace partition budgets with priority hierarchy + sporadic scheduling (`SCHED_SPORADIC`) / CPU pinning. | [APS View (QNX 8.0 IDE User Guide)](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.ide.userguide/topic/APS_view.html) |
| High-resolution periodic timers / clock period | `LIKELY AVAILABLE` | Tickless kernel in 8.0; dynamic `ClockPeriod()` changes are removed (use `procnto -C` if needed). Use `timer_create(CLOCK_MONOTONIC, ...)` + `timer_settime()` with `TIMER_TOLERANCE` and `PROCMGR_AID_HIGH_RESOLUTION_TIMER`. | [High-Resolution Timers & Tolerance](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/timing_tolerance.html) |
| Resource manager framework | `LIKELY AVAILABLE` | Core `libc` API (`resmgr_attach`, `iofunc_*`, `dispatch_create`) for `/dev/lung`. | [`resmgr_attach()` Reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/r/resmgr_attach.html) |
| Message passing and pulses | `LIKELY AVAILABLE` | Core microkernel IPC (`ChannelCreate`, `ConnectAttach`, `MsgSend`, `MsgReceive`, `MsgReply`, `MsgSendPulse`). | [`MsgSend()` Reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgsend.html) |
| Process restart and supervision (HAM) | `LIKELY AVAILABLE` | HAM (`ham`, `libham`) is documented in 8.0; verify package availability in the free QNX Everywhere QEMU image in T-001. Fallback: lightweight custom `supervisor` via pulses + `posix_spawn`/`waitpid`. | [High Availability Framework](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/process_High_Availability.html) |
| System profiler / tracelogger | `LIKELY AVAILABLE` | `tracelogger` + instrumented kernel (`procnto-smp-instr`) + System Profiler in VS Code QNX Toolkit / Momentics. Verify instrumented kernel is in the QEMU image in T-001. | [`tracelogger` Utility](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/t/tracelogger.html) |
| QEMU x86_64 target images on Windows | `LIKELY AVAILABLE` | SDP 8.0 supports 64-bit x86_64 Windows 10/11 and includes `mkqnximage --type=qemu --arch=x86_64` + `com.qnx.qnx800.quickstart.qemu`. Note: official QSTI QEMU scripts target Linux shells; Windows may use `qnxsdp-env.bat` or WSL2 Ubuntu for smooth QEMU execution. | [QNX 8.0.2 Release Notes](https://www.qnx.com/developers/docs/relnotes8.0/com.qnx.doc.release_notes/topic/8.0.2_prod_release_notes/8.0.2_rn.html) |
| QNX Everywhere licence for public OSS repo | `LIKELY AVAILABLE` | Permitted for non-commercial hackathon OSS code (`Apache-2.0`) that interoperates with QNX, **provided no proprietary QNX headers, libraries, binaries, licenses, or target images are committed to the repo**. | [QNX Non-Commercial License PDF](https://www.qnx.com/download/download/77519/BB_QNX_Development_License_Non-Commercial_License_Class_v4_2023-12-15.pdf) |

---

## Detailed Findings

### 1. Adaptive Partitioning (APS)
- **Status:** `NOT IN 8.0 / NOT IN FREE TIER`
- **Evidence:** QNX OS 8.0 introduced a redesigned constant-time, tickless microkernel scheduler and **removed the Adaptive Partitioning Scheduler (`sched_aps` / `[module=aps]`)**. The QNX 8.0 IDE User Guide explicitly states that QNX OS 8.0 does not support adaptive partitioning.
- **Implication for BreathGuard:** `docs/architecture.md` (v0) proposed 70% RT / 20% AI / 10% Other APS partitions. In **T-003**, Astra should specify the QNX 8.0 replacement strategy:
  - Strict real-time FIFO/RR priority separation (`ctrl` and `lungd` above `aid`, `telemetryd`, and `chaos`).
  - Optional sporadic scheduling (`SCHED_SPORADIC`) or core affinity/pinning so `aid` / `chaos` cannot starve `ctrl`.
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.ide.userguide/topic/APS_view.html
  - https://community.qnx.com/sf/go/post122632

### 2. High-Resolution Periodic Timers / Clock Period
- **Status:** `LIKELY AVAILABLE`
- **Evidence:** QNX OS 8.0 is **fully tickless**, using per-core hardware timers programmed on demand.
  - Dynamically changing the system clock period at runtime via `ClockPeriod()` is **removed** in 8.0; static tick configuration (if ever needed for normal-resolution timers) is done via `procnto -C` at boot.
  - Sub-tick / precise periodic timers use `timer_create(CLOCK_MONOTONIC, ...)` and `timer_settime()` with `TIMER_TOLERANCE` (setting a small tolerance like `1 ns` on an inactive timer before arming).
  - Using high-resolution tolerances requires the process manager ability `PROCMGR_AID_HIGH_RESOLUTION_TIMER` (`procmgr_ability()`).
- **To verify in T-001:** Measure actual 1 kHz timer jitter on QEMU x86_64 and confirm `PROCMGR_AID_HIGH_RESOLUTION_TIMER` / privilege behavior on the free SDP image.
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/timing_tolerance.html
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/kernel.html

### 3. Resource Manager Framework
- **Status:** `LIKELY AVAILABLE`
- **Evidence:** `resmgr_attach()`, `iofunc_*`, and `dispatch_create()` are part of the core QNX 8.0 `libc` (`#include <sys/iofunc.h>`, `<sys/resmgr.h>`, `<sys/dispatch.h>`). This directly supports exposing `/dev/lung` from `lungd`.
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/r/resmgr_attach.html

### 4. Message Passing and Pulses
- **Status:** `LIKELY AVAILABLE`
- **Evidence:** Core QNX Neutrino microkernel IPC primitives (`ChannelCreate()`, `ConnectAttach()`, `MsgSend()`, `MsgReceive()`, `MsgReply()`, `MsgSendPulse()`, `MsgReceivePulse()`) are foundational in QNX OS 8.0, including `ChannelCreatePulsePool()` for bounded/pre-allocated pulse pools in real-time servers.
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgsend.html
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgsendpulse.html
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.getting_started/topic/s1_msg_Message_handling.html

### 5. Process Restart and Supervision (HAM or equivalent in 8.0)
- **Status:** `LIKELY AVAILABLE`
- **Evidence:** The QNX OS High Availability Framework (`ham`, Guardian mirror process, `libham` / `ham_attach()`) is documented for QNX SDP 8.0.
- **Caveat to verify in T-001:** Confirm whether `ham` binary and `libham` headers/libraries are installed in the free QNX Everywhere SDP 8.0 + QEMU image. If absent or restricted in the default QEMU IFS, our fallback is a small C `supervisor` process using `posix_spawn()`, `waitpid()`, and periodic heartbeat pulses.
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/process_High_Availability.html

### 6. System Profiler / `tracelogger`
- **Status:** `LIKELY AVAILABLE`
- **Evidence:** `tracelogger` (System Analysis Toolkit) captures `.kev` kernel event traces from the instrumented kernel (`procnto-smp-instr`), and the QNX Toolkit for VS Code / Momentics IDE provides System Profiler visualization.
- **Caveat to verify in T-001:** Confirm that the QEMU target image boots or can boot `procnto-smp-instr` and includes `tracelogger` on target (plus `pidin` and `top`).
- **Docs:**
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/t/tracelogger.html
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.sat/topic/datacapture_Buffer_management_tracelogger.html

### 7. QEMU x86_64 Target Images for 8.0 on a Windows Host
- **Status:** `LIKELY AVAILABLE`
- **Evidence:**
  - QNX SDP 8.0 supports 64-bit **x86_64 Windows 10/11** and **x86_64 Ubuntu 22.04/24.04 / RHEL 9** as host OSes (macOS and ARM64 hosts are **not** supported).
  - SDP 8.0 provides both `mkqnximage --type=qemu --arch=x86_64 [--run]` and the QNX Software Center package `com.qnx.qnx800.quickstart.qemu` (*Quick Start Target Image for QEMU*).
- **Caveat to verify in T-001:** Official QSTI QEMU documentation/scripts (`unpack_qemu_image.sh`, bridge networking) are written primarily for Linux hosts; on Windows 10/11, check whether `mkqnximage --type=qemu` + native Windows QEMU works cleanly via `qnxsdp-env.bat`, or whether running the Linux SDP / QEMU inside WSL2 (Ubuntu) on the Windows PC is smoother.
- **Docs:**
  - https://www.qnx.com/developers/docs/relnotes8.0/com.qnx.doc.release_notes/topic/8.0.2_prod_release_notes/8.0.2_rn.html
  - https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html
  - https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/install.html
  - https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnximage.html

### 8. Licence Terms of QNX Everywhere for a Public Open-Source Hackathon Repo
- **Status:** `LIKELY AVAILABLE`
- **Evidence:**
  - QNX OS and SDP 8.0 are **proprietary** software licensed free-of-charge for students, hobbyists, researchers, and non-commercial prototyping under the **QNX Development License — Non-Commercial License**.
  - Developing open-source software (`Apache-2.0` per `AGENTS.md` Rule 7) that is *interoperable* with QNX and published publicly at no charge for a non-commercial hackathon is permitted under the Non-Commercial terms, **subject to strict separation**:
    1. **Publish only our own original source code, build scripts, docs, and synthetic ML artifacts** (`core/`, `qnx/`, `sim/`, `colab/`, `docs/`, `LICENSE`).
    2. **NEVER commit proprietary QNX SDP files** (headers, `libc`/OS binaries, license keys/files, `.ifs` boot images, `.qcow2`/`.img` QEMU target images, or `com.qnx.*` packages) to GitHub.
    3. Keep the repository private until submission day (`AGENTS.md` Rule 7), and clearly state in `README.md` that users must obtain QNX SDP 8.0 separately via QNX Everywhere (`qnx.com/getqnx`).
- **Docs & Links:**
  - https://www.qnx.com/download/download/77519/BB_QNX_Development_License_Non-Commercial_License_Class_v4_2023-12-15.pdf
  - https://blackberry.qnx.com/en/products/qnx-everywhere
  - https://www.qnx.com/getqnx
  - https://qnx.devpost.com/

---

## Hardware Note (T-001 Item 5 Pre-Answer)
- **Does Ömer have a Raspberry Pi 5?** **NO** (per Ömer + D-006).
- **Does an official QNX 8.0 image for Raspberry Pi 5 exist?** **YES** (QNX Everywhere provides an official Raspberry Pi 5 target image, though BreathGuard targets QEMU x86_64 per D-003 and D-006).
