#include "peer.h"
#include "bg_lung.h"

static void publish_next(bg_peer *peer, bg_exchange *slots, const bg_sample *previous)
{
    double t = (double)peer->expected * (1.0 / BG_SAMPLE_HZ);
    bg_tick_command next = {peer->expected, bg_ctrl_step(&peer->ctrl, &peer->vent, t, previous)};
    if (!bg_command_publish(&slots->command, next))
        ++peer->full;
}

void bg_peer_start(bg_peer *peer, const bg_ventilator *vent, bg_exchange *slots)
{
    *peer = (bg_peer){.vent = *vent};
    bg_ctrl_init(&peer->ctrl);
    publish_next(peer, slots, NULL);
}

void bg_peer_wake(bg_peer *peer, bg_exchange *slots, bg_tick_sample *sample)
{
    if (!bg_sample_take(&slots->sample, sample) || sample->tick < peer->expected) {
        ++peer->stale_wakes;
        return;
    }
    peer->gaps += sample->tick - peer->expected;
    peer->expected = sample->tick + 1;
    publish_next(peer, slots, &sample->value);
}
