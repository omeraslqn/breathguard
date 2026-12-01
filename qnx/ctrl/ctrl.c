#define _POSIX_C_SOURCE 200809L
#include "bg_qnx.h"
#include "peer.h"

#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static int serve_peer(int chid, bg_exchange *slots)
{
    int err = bg_qnx_lock_and_prefault_stack();
    if (err)
        return err;
    bg_peer peer;
    bg_peer_start(&peer, &bg_default_ventilator, slots);
    printf("Start the plant with ./lungd %ld %d\n", (long)getpid(), chid);
    fflush(stdout);
    for (;;) {
        err = bg_pulse_receive(chid);
        if (err == EINTR)
            continue;
        if (err)
            break;
        bg_tick_sample sample;
        bg_peer_wake(&peer, slots, &sample);
    }
    fprintf(stderr, "ctrl stale=%" PRIu64 " gaps=%" PRIu64 " full=%" PRIu64 "\n",
            peer.stale_wakes, peer.gaps, peer.full);
    return err;
}

static int run_controller(void)
{
    int chid, err = bg_qnx_set_role(BG_CTRL);
    if (!err)
        err = bg_pulse_create(&chid);
    if (err)
        return err;
    char name[BG_EXCHANGE_NAME_SIZE];
    bg_exchange_name(name, getpid());
    bg_exchange *slots;
    err = bg_exchange_map(name, true, &slots);
    if (!err) {
        err = serve_peer(chid, slots);
        bg_exchange_unmap(slots);
        shm_unlink(name);
    }
    bg_pulse_destroy(chid);
    return err;
}

int main(void)
{
    int err = run_controller();
    if (err)
        fprintf(stderr, "ctrl: %s\n", strerror(err));
    return err ? EXIT_FAILURE : EXIT_SUCCESS;
}
