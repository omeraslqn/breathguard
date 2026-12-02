#include "bg_qnx.h"
#include <errno.h>

#ifdef __QNX__
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <time.h>

#define NS_PER_SEC UINT64_C(1000000000)

static struct timespec timespec_ns(uint64_t ns)
{
    return (struct timespec){.tv_sec = (time_t)(ns / NS_PER_SEC), .tv_nsec = (long)(ns % NS_PER_SEC)};
}

int bg_clock_init(bg_clock *clock)
{
    *clock = (bg_clock){1, 1};
    return 0;
}

int bg_clock_now_ns(const bg_clock *clock, uint64_t *now_ns)
{
    (void)clock;
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) == -1)
        return errno;
    *now_ns = (uint64_t)ts.tv_sec * NS_PER_SEC + (uint64_t)ts.tv_nsec;
    return 0;
}

static void timer_signals(sigset_t *set)
{
    sigemptyset(set);
    sigaddset(set, SIGRTMIN);
}

int bg_qnx_block_timer_signal(void)
{
    sigset_t set;
    timer_signals(&set);
    return pthread_sigmask(SIG_BLOCK, &set, NULL);
}

int bg_timer_start(bg_timer *timer, uint64_t period_ns)
{
    if (!period_ns)
        return EINVAL;
    int err = bg_qnx_block_timer_signal();
    if (err)
        return err;
    *timer = (bg_timer){.period_ns = period_ns};
    bg_clock_init(&timer->clock);
    struct sigevent event;
    SIGEV_SIGNAL_INIT(&event, SIGRTMIN);
    if (timer_create(CLOCK_MONOTONIC, &event, &timer->id) == -1)
        return errno;

    /* QNX 8 removed dynamic ClockPeriod(). procnto -C selects the boot tick.
     * This request on the disarmed timer checks HIGH_RESOLUTION_TIMER ability. */
    struct itimerspec spec = {.it_value.tv_nsec = 1};
    if (timer_settime(timer->id, TIMER_TOLERANCE, &spec, NULL) == -1)
        err = errno;
    uint64_t now = 0;
    if (!err)
        err = bg_clock_now_ns(&timer->clock, &now);
    if (!err && now > UINT64_MAX - period_ns)
        err = EOVERFLOW;
    if (!err) {
        timer->deadline_ns = now + period_ns;
        spec.it_value = timespec_ns(timer->deadline_ns);
        spec.it_interval = timespec_ns(period_ns);
        if (timer_settime(timer->id, TIMER_ABSTIME, &spec, NULL) == -1)
            err = errno;
    }
    if (err)
        timer_delete(timer->id);
    return err;
}

static int accept_timer_signal(bg_timer *timer)
{
    sigset_t set;
    timer_signals(&set);
    while (sigwaitinfo(&set, NULL) == -1) {
        if (errno != EINTR)
            return errno;
    }
    int overrun = timer_getoverrun(timer->id);
    if (overrun == -1)
        return errno;
    timer->signal_overruns += (unsigned)overrun;
    return 0;
}

static int wait_deadline(bg_timer *timer, bool latest, uint64_t *late, uint64_t *skipped)
{
    uint64_t now = 0;
    bool need_signal = latest;
    do {
        if (need_signal) {
            int err = accept_timer_signal(timer);
            if (err)
                return err;
        }
        int err = bg_clock_now_ns(&timer->clock, &now);
        if (err)
            return err;
        need_signal = true;
    } while (now < timer->deadline_ns); /* an earlier grid signal may still have been pending */
    *late = now - timer->deadline_ns;
    *skipped = latest ? *late / timer->period_ns : 0;
    uint64_t serviced = timer->deadline_ns + *skipped * timer->period_ns;
    if (serviced > UINT64_MAX - timer->period_ns)
        return EOVERFLOW;
    timer->deadline_ns = serviced + timer->period_ns;
    timer->overruns += latest ? *skipped : (*late >= timer->period_ns);
    return 0;
}

int bg_timer_wait(bg_timer *timer, uint64_t *lateness_ns)
{
    uint64_t skipped;
    return wait_deadline(timer, false, lateness_ns, &skipped);
}

int bg_qnx_wait_release(bg_timer *timer, uint64_t *omitted)
{
    uint64_t late;
    return wait_deadline(timer, true, &late, omitted);
}

int bg_qnx_timer_stop(bg_timer *timer)
{
    return timer_delete(timer->id) == -1 ? errno : 0;
}

int bg_qnx_lock_and_prefault_stack(void)
{
    if (mlockall(MCL_CURRENT | MCL_FUTURE) == -1)
        return errno;
    /* Reserve 16 KiB of resident stack below this thread's setup frame. */
    volatile unsigned char stack[16 * 1024];
    for (size_t i = 0; i < sizeof stack; ++i)
        stack[i] = 0;
    return 0;
}

static int pin_thread(unsigned mask)
{
    /* D-007 uses two vCPUs. Refuse an image needing a wider mask layout. */
    if (_syspage_ptr->num_cpu < 2 || RMSK_SIZE(_syspage_ptr->num_cpu) != 1)
        return ENOTSUP;
    /* Mirrors QNX _thread_runmask with one 32-bit word per run/inherit mask. */
    struct { int size; unsigned run, inherit; } masks = {1, mask, mask};
    if (ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, &masks) == -1)
        return errno;
    masks.run = masks.inherit = 0;
    if (ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, &masks) == -1)
        return errno;
    return masks.run == mask && masks.inherit == mask ? 0 : EINVAL;
}

int bg_qnx_set_role(enum bg_role role)
{
    static const int priorities[] = {
        [BG_LUNG_STEP] = BG_LUNG_STEP_PRIORITY, [BG_CTRL] = BG_CTRL_PRIORITY,
        [BG_SUPERVISOR] = 40, [BG_RESMGR] = 12, [BG_TELEMETRY] = 10, [BG_CHAOS] = 5, [BG_AID] = 24
    };
    if ((unsigned)role >= sizeof priorities / sizeof *priorities)
        return EINVAL;
    int err = pin_thread(role == BG_LUNG_STEP || role == BG_CTRL ? BG_LUNG_CTRL_RUNMASK : 0x1u);
    if (err)
        return err;
    struct sched_param param = {.sched_priority = priorities[role]};
    int policy = SCHED_FIFO;
    if (role == BG_AID) {
        policy = SCHED_SPORADIC;
        param.sched_ss_low_priority = 4;
        param.sched_ss_max_repl = 1;
        param.sched_ss_init_budget.tv_nsec = 2000000;
        param.sched_ss_repl_period.tv_nsec = 20000000;
    }
    err = pthread_setschedparam(pthread_self(), policy, &param);
    if (err)
        return err;
    struct sched_param actual;
    int actual_policy;
    err = pthread_getschedparam(pthread_self(), &actual_policy, &actual);
    if (err)
        return err;
    if (actual_policy != policy || actual.sched_priority != param.sched_priority)
        return EINVAL;
    if (role == BG_AID && (actual.sched_ss_low_priority != 4 || actual.sched_ss_max_repl != 1 ||
        actual.sched_ss_init_budget.tv_sec != 0 || actual.sched_ss_init_budget.tv_nsec != 2000000 ||
        actual.sched_ss_repl_period.tv_sec != 0 || actual.sched_ss_repl_period.tv_nsec != 20000000))
        return EINVAL;
    return 0;
}

int bg_pulse_create(int *chid)
{
    /* Eight preallocated wakeups bound the pulse backlog if ctrl falls behind. */
    struct nto_channel_config config = {.num_pulses = 8, .options = _NTO_CHO_CUSTOM_EVENT};
    SIGEV_NONE_INIT(&config.event);
    *chid = ChannelCreatePulsePool(_NTO_CHF_FIXED_PRIORITY, &config);
    return *chid == -1 ? errno : 0;
}

int bg_pulse_connect(pid_t owner, int chid, int *coid)
{
    *coid = ConnectAttach(0, owner, chid, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC);
    return *coid == -1 ? errno : 0;
}

int bg_pulse_send(int coid)
{
    return MsgSendPulse(coid, BG_CTRL_PRIORITY, _PULSE_CODE_MINAVAIL, 0) == -1 ? errno : 0;
}

int bg_pulse_receive(int chid)
{
    struct _pulse pulse;
    if (MsgReceivePulse(chid, &pulse, sizeof pulse, NULL) == -1)
        return errno;
    return pulse.code == _PULSE_CODE_MINAVAIL ? 0 : EPROTO;
}

int bg_pulse_disconnect(int coid)
{
    return ConnectDetach(coid) == -1 ? errno : 0;
}

int bg_pulse_destroy(int chid)
{
    return ChannelDestroy(chid) == -1 ? errno : 0;
}

#else
/* Host clocks and ordered waits come from platform_posix.c. */
int bg_qnx_block_timer_signal(void) { return ENOTSUP; }
int bg_qnx_lock_and_prefault_stack(void) { return ENOTSUP; }
int bg_qnx_wait_release(bg_timer *timer, uint64_t *omitted)
{
    (void)timer;
    (void)omitted;
    return ENOTSUP;
}
int bg_qnx_timer_stop(bg_timer *timer) { (void)timer; return ENOTSUP; }
int bg_qnx_set_role(enum bg_role role) { (void)role; return ENOTSUP; }
int bg_pulse_create(int *chid) { (void)chid; return ENOTSUP; }
int bg_pulse_connect(pid_t owner, int chid, int *coid)
{
    (void)owner;
    (void)chid;
    (void)coid;
    return ENOTSUP;
}
int bg_pulse_send(int coid) { (void)coid; return ENOTSUP; }
int bg_pulse_receive(int chid) { (void)chid; return ENOTSUP; }
int bg_pulse_disconnect(int coid) { (void)coid; return ENOTSUP; }
int bg_pulse_destroy(int chid) { (void)chid; return ENOTSUP; }
#endif
