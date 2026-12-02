#ifndef BG_QNX_H
#define BG_QNX_H

#include "bg_platform.h"
#include <sys/types.h>

enum bg_role {
    BG_LUNG_STEP, BG_CTRL, BG_SUPERVISOR, BG_RESMGR, BG_TELEMETRY, BG_CHAOS, BG_AID
};

#define BG_LUNG_STEP_PRIORITY 60
#define BG_CTRL_PRIORITY 59
#define BG_LUNG_CTRL_RUNMASK 0x2u

/* Setup calls return POSIX error numbers. Native scheduling and pulses return
 * ENOTSUP on hosts. Reserve SIGRTMIN for one active periodic timer per process.
 * Block it in the initial thread before starting any other threads. */
int bg_qnx_block_timer_signal(void);
/* Lock process memory and pre-touch the calling RT thread's stack before arming. */
int bg_qnx_lock_and_prefault_stack(void);
int bg_qnx_set_role(enum bg_role role);
/* Plant-only wait. Consume a timer signal and omit expired grid releases. */
int bg_qnx_wait_release(bg_timer *timer, uint64_t *omitted);
int bg_qnx_timer_stop(bg_timer *timer);

int bg_pulse_create(int *chid);
int bg_pulse_connect(pid_t owner, int chid, int *coid);
int bg_pulse_send(int coid);
int bg_pulse_receive(int chid);
int bg_pulse_disconnect(int coid);
int bg_pulse_destroy(int chid);

#endif
