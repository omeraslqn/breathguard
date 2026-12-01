#define _POSIX_C_SOURCE 200809L
#include "bg_platform.h"

#include <errno.h>
#include <time.h>
#ifdef __APPLE__
#include <mach/mach_time.h>
#endif

#define NS_PER_SEC UINT64_C(1000000000)

int bg_clock_init(bg_clock *clock)
{
#ifdef __APPLE__
    mach_timebase_info_data_t info;
    if (mach_timebase_info(&info) != KERN_SUCCESS || info.denom == 0)
        return EIO;
    *clock = (bg_clock){info.numer, info.denom};
#else
    *clock = (bg_clock){1, 1};
#endif
    return 0;
}

int bg_clock_now_ns(const bg_clock *clock, uint64_t *now_ns)
{
#ifdef __APPLE__
    uint64_t ticks = mach_absolute_time();
    *now_ns = (ticks / clock->denominator) * clock->numerator
              + (ticks % clock->denominator) * clock->numerator / clock->denominator;
#else
    (void)clock;
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) < 0)
        return errno ? errno : EIO;
    *now_ns = (uint64_t)ts.tv_sec * NS_PER_SEC + (uint64_t)ts.tv_nsec;
#endif
    return 0;
}

static struct timespec to_timespec(uint64_t ns)
{
    return (struct timespec){.tv_sec = (time_t)(ns / NS_PER_SEC),
                             .tv_nsec = (long)(ns % NS_PER_SEC)};
}

int bg_timer_start(bg_timer *timer, uint64_t period_ns)
{
    if (!period_ns)
        return EINVAL;
    *timer = (bg_timer){.period_ns = period_ns};
    int err = bg_clock_init(&timer->clock);
    if (err)
        return err;
    uint64_t now = 0;
    err = bg_clock_now_ns(&timer->clock, &now);
    if (err)
        return err;
    if (now > UINT64_MAX - period_ns)
        return EOVERFLOW;
    timer->deadline_ns = now + period_ns;
    return 0;
}

int bg_timer_wait(bg_timer *timer, uint64_t *lateness_ns)
{
    uint64_t now = 0;
    int err;
#ifdef __APPLE__
    for (;;) {
        err = bg_clock_now_ns(&timer->clock, &now);
        if (err)
            return err;
        if (now >= timer->deadline_ns)
            break;
        struct timespec remaining = to_timespec(timer->deadline_ns - now);
        if (nanosleep(&remaining, NULL) < 0 && errno != EINTR)
            return errno ? errno : EIO;
    }
#else
    struct timespec deadline = to_timespec(timer->deadline_ns);
    do {
        err = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &deadline, NULL);
    } while (err == EINTR);
    if (err)
        return err;
    err = bg_clock_now_ns(&timer->clock, &now);
    if (err)
        return err;
#endif
    *lateness_ns = now - timer->deadline_ns;
    if (*lateness_ns >= timer->period_ns)
        ++timer->overruns;
    if (timer->deadline_ns > UINT64_MAX - timer->period_ns)
        return EOVERFLOW;
    timer->deadline_ns += timer->period_ns;
    return 0;
}

_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "Telemetry needs lock-free unsigned indices");

void bg_queue_init(bg_queue *queue)
{
    atomic_init(&queue->read_index, 0);
    atomic_init(&queue->write_index, 0);
}

bool bg_queue_push(bg_queue *queue, const bg_sample *sample)
{
    unsigned write = atomic_load_explicit(&queue->write_index, memory_order_relaxed);
    unsigned next = (write + 1) % BG_QUEUE_SLOTS;
    if (next == atomic_load_explicit(&queue->read_index, memory_order_acquire))
        return false;
    queue->samples[write] = *sample;
    atomic_store_explicit(&queue->write_index, next, memory_order_release);
    return true;
}

bool bg_queue_pop(bg_queue *queue, bg_sample *sample)
{
    unsigned read = atomic_load_explicit(&queue->read_index, memory_order_relaxed);
    if (read == atomic_load_explicit(&queue->write_index, memory_order_acquire))
        return false;
    *sample = queue->samples[read];
    atomic_store_explicit(&queue->read_index, (read + 1) % BG_QUEUE_SLOTS, memory_order_release);
    return true;
}
