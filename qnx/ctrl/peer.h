#ifndef BG_PEER_H
#define BG_PEER_H

#include "bg_exchange.h"

typedef struct {
    bg_ctrl ctrl;
    bg_ventilator vent;
    uint64_t expected, stale_wakes, gaps, full;
} bg_peer;

/* Prime an empty exchange with the command for tick zero. */
void bg_peer_start(bg_peer *peer, const bg_ventilator *vent, bg_exchange *slots);
/* Consume one sample and issue the following tick's command. Empty and stale
 * wakeups leave the controller state unchanged. */
void bg_peer_wake(bg_peer *peer, bg_exchange *slots, bg_tick_sample *sample);

#endif
