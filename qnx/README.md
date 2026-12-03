# BreathGuard on QNX 8.0

The measured setup used Windows 11 x86-64, WSL2 Ubuntu 26.04 with KVM available, and QNX SDP 8.0 Build 141
installed inside WSL2. The T-001 and T-021 benchmarks used a two-vCPU, 1 GB QNX 8.0 guest in QEMU inside WSL2.
Linux ran directly in WSL2. The live dashboard rerun used the same guest, with QEMU's host threads pinned to four WSL2 CPUs.
[T-001 measurements](../docs/measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)

Keep SDP binaries, headers, images and licenses outside the repository.

## Set up WSL2 and boot QNX

Request the QNX SDP 8.0 non-commercial license through myQNX and download the **Linux Hosts** QNX Software
Center installer. Run setup from the BreathGuard checkout in WSL2 Ubuntu. Set `DOWNLOADS_DIR` if the installer
is outside `$HOME/Downloads`. [WSL2 scripts](wsl/) · [QNX Everywhere](https://www.qnx.com/getqnx) · [QNX Software Center CLI](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/commandline_qsc.html)

```bash
bash qnx/wsl/setup_wsl_qnx.sh
```

If setup adds your user to the `kvm` group, start a new WSL login session and check access to `/dev/kvm`.
Then build the image and stage BreathGuard from the repo root. [QNX mkqnximage reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnximage.html)

```bash
bash qnx/wsl/qnx_vm.sh
bash qnx/wsl/qnx_build_bg.sh
```

The build script uses `qcc -Vgcc_ntox86_64` through the CMake toolchain, builds a separate native Linux
copy, then calls `qnx_add_files.sh`. That script writes `local/snippets/data_files.custom` in the image
directory and stages the files under `/data` in the guest. Use the QEMU console for the checks below.

```sh
cd /data
./hello
pidin info
./test_lungd_smoke
./test_boundary_parity
sh test_supervisor.sh ./supervisor ./supervisor_worker
./bg_rt_demo
```

For the T-001 and T-021 benchmark configuration, check for two processors in `pidin info`. T-001 reported
`CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB`. To inspect options or stop the guest, run this block in a
second WSL2 terminal.

```bash
(
  source "${QNX_SDP_ROOT:-$HOME/qnx800}/qnxsdp-env.sh"
  cd "${QNX_WORK_DIR:-$HOME/bg-qnx}/vm" || exit
  mkqnximage --options
  mkqnximage --stop
)
```

### Script settings

Set these environment variables when using paths that differ from the defaults. Use the same values in each
terminal that builds or runs the image.

| Variable | Default or use |
| --- | --- |
| `QNX_SDP_ROOT` | `$HOME/qnx800`, the Linux SDP install directory |
| `QNX_QSC_ROOT` | `$HOME/qnx/qnxsoftwarecenter`, the QNX Software Center install directory |
| `DOWNLOADS_DIR` | `$WIN_HOME/Downloads` when `WIN_HOME` is set, otherwise `$HOME/Downloads`. Set `WIN_HOME` to the mounted Windows profile directory when needed. |
| `QNX_INSTALLER` | Optional explicit path to the Linux installer. Otherwise setup searches `DOWNLOADS_DIR`. |
| `QNX_WORK_DIR` | `$HOME/bg-qnx`, with the image in `vm/` and staged binaries in `bin/` |
| `REPO_DIR` | Repository containing the scripts. Set it to use another checkout. |
| `BUNDLE`, `BUNDLE_REF` | Optional Git bundle file and branch (default `main`). The build script clones into a new `REPO_DIR` or fast-forwards the checked-out branch from the bundle. |
| `QNX_BUILD_DIR`, `LINUX_BUILD_DIR` | `build-qnx` and `build-linux` under `REPO_DIR` |
| `GUEST_FILES` | Directory of guest files to stage alongside the binaries. Defaults to the `guest/` directory next to the scripts. |

### Two-vCPU benchmarks

Stop the QNX VM before running the Linux probe. Run the guest probe at the QEMU console. Both accept
`BG_RT_DEMO` to override the executable, `TMPDIR` for I/O scratch space, and `CPU_HOG_COUNT` to
override the CPU-only load (the WSL2 CPU count on Linux, four hogs on QNX). The guest executable defaults to
`$GUEST_DATA_DIR/bg_rt_demo` with `GUEST_DATA_DIR=/data`.

```bash
# WSL2 Ubuntu, from the repo root
bash qnx/wsl/linux_loadtest.sh
```

To repeat just the measured Linux idle configuration, run `sudo chrt -f 80 ./build-linux/bg_rt_demo`.

```sh
# QNX guest console
sh /data/loadtest.sh
```

The two-vCPU probe results are in the measurement log. [T-001 load comparison](../docs/measurements.md#t-001-load-comparison-same-desktop-60-s--1-khz-bg_rt_demo-each) · [T-021 guest verification](../docs/measurements.md#t-021-guest-verification-2026-12-02-same-desktop)

### Live dashboard setup

After staging the binaries, stop the guest and any stale second QEMU instance. Run `bash qnx/wsl/qnx_net_setup.sh`
in WSL2 to prepare the libvirt bridge. Use `LIBVIRT_NETWORK` to override the default network and
`QEMU_BRIDGE_HELPER`, `QEMU_BRIDGE_CONFIG` or `QEMU_BRIDGE_COMPAT_CONFIG` to override QEMU's host paths.

Boot the staged two-vCPU image and run `dhcpcd -b vtnet0` in the guest if it has no address. Start
`bash qnx/wsl/live_demo.sh` in one WSL2 tab. It finds the guest's newest DHCP lease, starts the bridge with
`--cmd-also`, the Vite panel and the Linux loop under `sudo chrt -f 80`. Start `bg_live_demo --src qnx` in the
guest, then run `bash qnx/wsl/pin_cores.sh` in another tab. It pins QEMU's threads to the last four WSL2 CPUs
and moves the demo processes off them. With QEMU confined to two CPUs, QNX missed many more deadlines under the
CPU-hog fault (observed, not logged). Check `pidin info` reports two processors and that only one QEMU runs.

Use `47870c1` or a later build that retains the Linux hog scheduling change. Start Linux with `sudo chrt -f 80`
so both live loops run at real-time priority. Verify telemetry reaches the recorder and that the bridge can
send commands to both demos with `--cmd-also` before recording. [Live measurements](../docs/measurements.md#live-split-screen-dashboard) · [Capture commands](../docs/video-script.md#a-split-screen-dashboard-take)

## T-011 plant and supervisor

The image must allow the D-007 thread settings, a public pulse channel, attachment of `/dev/lung`, memory
locking and a sub-tick timer. Setup errors go to stderr. [Thread settings](../docs/architecture-review.md) · [QNX timer abilities](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timer_settime.html)

1. From `/data`, start `./ctrl` in one guest shell. Copy the PID and CHID from its output into `./lungd PID CHID` in a second shell. This starts the 1 kHz simulated plant with default ventilator settings and an empty patient effort schedule.
2. Run `cat /dev/lung` from another shell. Each open returns one snapshot with `p_aw_cmH2O`, `flow_Lps` and the current tick. Stop the controller and read again to observe the tick advancing with `backup=1`. Restart both processes for a fresh run.
3. Run `./bg_rt_demo` separately for the 60 s wake-lateness benchmark. The plant snapshot counts skipped releases and invalid or missing commands separately.

The supervisor regression above kills the first test worker, waits for a stalled job on the second, and checks that the fourth returns a fresh result after the third exits with status 126 following READY.

Run `./supervisor ./aid /dev/lung` to supervise the detector and observe plant backup, or omit `/dev/lung` when running without `lungd`. The supervisor samples `/dev/lung` every 10 ms and logs `backup source=lungd observed_tick=<N>` once when it observes entry into timed backup. The recorded tick comes from that observation.

The supervisor passes the decimal generation as the worker's first argument. The worker writes one binary record per progress event to stdout and uses stderr for logs. The supervisor allows 2 s for startup and 100 ms for an announced job. Idle time between jobs is unlimited. Recovery timestamps span a continuous outage, from the first observed fault to observed readiness and the first matching result. [Worker record format](supervisor/worker.h)

The int8 detector (`qnx/aid/aid.c`, built when `colab/export/student_v1.h` exists) runs under `SCHED_SPORADIC` on CPU 0. By default, `aid` classifies one exported simulated breath every 100 ms. Set `BG_AID_PERIOD_MS` to change the period or `BG_AID_WINDOWS=FILE` to loop over windows from a regular file. Each window is 4,800 headerless bytes of native-endian float32, laid out channel-major as `[4][300]`. In order, the four channels are pressure (cmH2O), flow (L/s), volume (L), and phase.

From `/data`, run `sh test_aid.sh ./supervisor ./aid`. The script tests crash recovery with `SIGKILL` and
checks shutdown with `SIGTERM` during a 60 s release period. Its 8 s watchdog reports the active stage on
timeout. CTest enforces a 10 s limit on `aid_supervised`. [T-019 guest verification](../docs/measurements.md#t-019-guest-verification-2026-12-02-same-desktop)
