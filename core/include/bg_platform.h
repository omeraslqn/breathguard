#ifndef BG_PLATFORM_H
#define BG_PLATFORM_H

#include "bg_ctrl.h"
#include <stdatomic.h>
#include <stdint.h>
#ifdef __QNX__
#include <time.h>
#endif

typedef struct {
    uint32_t numerator, denominator;
} bg_clock;

typedef struct {
    bg_clock clock;
    uint64_t period_ns, deadline_ns, overruns;
#ifdef __QNX__
    timer_t id;
    uint64_t signal_overruns;
#endif
} bg_timer;

/* Clock and timer calls return zero on success or a POSIX error number. */
int bg_clock_init(bg_clock *clock);
int bg_clock_now_ns(const bg_clock *clock, uint64_t *now_ns);
int bg_timer_start(bg_timer *timer, uint64_t period_ns);
/* Service each absolute deadline in order. A tick counts as one overrun
 * if it wakes at least one full period late. Overdue waits return immediately. */
int bg_timer_wait(bg_timer *timer, uint64_t *lateness_ns);

#define BG_QUEUE_SLOTS 256u
typedef struct {
    bg_sample samples[BG_QUEUE_SLOTS];
    atomic_uint read_index, write_index;
} bg_queue;

/* Single producer, single consumer. One slot stays empty. Full and empty
 * return false immediately. A full queue preserves its unread samples. */
void bg_queue_init(bg_queue *queue);
bool bg_queue_push(bg_queue *queue, const bg_sample *sample);
bool bg_queue_pop(bg_queue *queue, bg_sample *sample);

#endif
