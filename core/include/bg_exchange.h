#ifndef BG_EXCHANGE_H
#define BG_EXCHANGE_H

#include "bg_ctrl.h"
#include <stdatomic.h>
#include <stdint.h>
#include <sys/types.h>

#define BG_EXCHANGE_NAME_SIZE 32

/* Both processes use the controller PID to locate their session. */
void bg_exchange_name(char name[BG_EXCHANGE_NAME_SIZE], pid_t controller);

typedef struct {
    uint64_t tick;
    bg_command value;
} bg_tick_command;

typedef struct {
    uint64_t tick;
    bg_sample value;
} bg_tick_sample;

typedef struct {
    atomic_uint full;
    bg_tick_command record;
} bg_command_slot;

typedef struct {
    atomic_uint full;
    bg_tick_sample record;
} bg_sample_slot;

typedef struct {
    bg_command_slot command;
    bg_sample_slot sample;
} bg_exchange;

/* One writer and one reader per slot. Full/empty fail immediately. */
bool bg_command_publish(bg_command_slot *slot, bg_tick_command record);
bool bg_command_take(bg_command_slot *slot, bg_tick_command *out);
bool bg_sample_publish(bg_sample_slot *slot, bg_tick_sample record);
bool bg_sample_take(bg_sample_slot *slot, bg_tick_sample *out);

/* The creator publishes the name to its peer only after create returns.
 * Unlink the name once the peer attaches. Each process unmaps its own view. */
int bg_exchange_map(const char *name, bool create, bg_exchange **out);
int bg_exchange_unmap(bg_exchange *exchange);

#endif
