#include "bg_platform.h"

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
