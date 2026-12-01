#define _POSIX_C_SOURCE 200809L
#include "bg_exchange.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "Shared slot ownership must be lock-free");

bool bg_command_publish(bg_command_slot *slot, bg_tick_command record)
{
    if (atomic_load_explicit(&slot->full, memory_order_acquire))
        return false;
    slot->record = record;
    atomic_store_explicit(&slot->full, 1, memory_order_release);
    return true;
}

bool bg_command_take(bg_command_slot *slot, bg_tick_command *out)
{
    if (!atomic_load_explicit(&slot->full, memory_order_acquire))
        return false;
    *out = slot->record;
    atomic_store_explicit(&slot->full, 0, memory_order_release);
    return true;
}

bool bg_sample_publish(bg_sample_slot *slot, bg_tick_sample record)
{
    if (atomic_load_explicit(&slot->full, memory_order_acquire))
        return false;
    slot->record = record;
    atomic_store_explicit(&slot->full, 1, memory_order_release);
    return true;
}

bool bg_sample_take(bg_sample_slot *slot, bg_tick_sample *out)
{
    if (!atomic_load_explicit(&slot->full, memory_order_acquire))
        return false;
    *out = slot->record;
    atomic_store_explicit(&slot->full, 0, memory_order_release);
    return true;
}

void bg_exchange_name(char name[BG_EXCHANGE_NAME_SIZE], pid_t controller)
{
    snprintf(name, BG_EXCHANGE_NAME_SIZE, "/bg-lung-%ld", (long)controller);
}

static int map_slots(int fd, bool create, bg_exchange **out)
{
    struct stat st;
    if (create && ftruncate(fd, sizeof(bg_exchange)) == -1)
        return errno;
    if (fstat(fd, &st) == -1)
        return errno;
    /* Some shared-memory implementations round the backing size to a page. */
    if (st.st_size < (off_t)sizeof(bg_exchange))
        return EINVAL;

    bg_exchange *view = mmap(NULL, sizeof(*view), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (view == MAP_FAILED)
        return errno;
    if (create) {
        atomic_init(&view->command.full, 0);
        atomic_init(&view->sample.full, 0);
    }
    *out = view;
    return 0;
}

int bg_exchange_map(const char *name, bool create, bg_exchange **out)
{
    int fd = shm_open(name, O_RDWR | (create ? O_CREAT | O_EXCL : 0), 0600);
    if (fd == -1)
        return errno;
    int err = map_slots(fd, create, out);
    close(fd);
    if (create && err)
        shm_unlink(name);
    return err;
}

int bg_exchange_unmap(bg_exchange *exchange)
{
    return munmap(exchange, sizeof(*exchange)) == -1 ? errno : 0;
}
