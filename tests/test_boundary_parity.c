#include "peer.h"
#include "plant.h"

#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

enum { TICKS = 12 * BG_SAMPLE_HZ };

typedef struct {
    const char *name;
    bg_patient patient;
    bg_ventilator vent;
    size_t count;
    bg_effort efforts[5];
} parity_case;

/* Inputs from test_parity.py: random_case(default_rng(seed)) and the effort
 * schedule from simulate(..., duration=12, fs=1000, seed=seed). */
static const parity_case cases[] = {
    {
        .name = "normal-17",
        .patient = {21.901495855958032, 0.029658385470146417, 4.732919329139119, 1.7126579963744337},
        .vent = {7.668058650993883, 16.83663044615944, 0.6152896565967115,
                 0.0881061370688959, 0.05694305697092868, 10.0, 0.25},
        .count = 4, .efforts = {
            {2.427806074181897, 3.1874905867870806},
            {5.15658540005591, 5.950025925343018},
            {7.615814770092019, 8.412147377054065},
            {10.37656069700168, 11.209650294857296},
        }
    },
    {
        .name = "double_trigger-1",
        .patient = {15.236432494005134, 0.07702782177955611, 11.409468642078304, 3.310810375281767},
        .vent = {6.455194818214967, 14.595124252076713, 0.6275591132430683,
                 0.16302696630122102, 0.05254288754795188, 10.0, 0.25},
        .count = 2, .efforts = {
            {2.48130711887813, 3.4752879641483934},
            {7.254006986971612, 8.24765697434747},
        }
    },
    {
        .name = "delayed_cycling-2",
        .patient = {10.232242684986328, 0.037909468604847396, 1.5570333345536145, 0.7516042934664138},
        .vent = {4.330879763998409, 11.299632414872457, 1.2574330148755926,
                 0.13433984941706423, 0.026670817553689073, 10.0, 0.25},
        .count = 5, .efforts = {
            {0.7448629565326397, 1.8965973055432042},
            {2.9194124269454322, 4.021564574414713},
            {5.67339043629631, 6.9283500839503285},
            {7.8708891988990315, 8.96421597156165},
            {10.227238912718628, 11.465126527475594},
        }
    },
};

static bool parity(const parity_case *c)
{
    bg_exchange slots = {0};
    bg_plant plant;
    bg_plant_init(&plant, &c->patient, &c->vent, c->efforts, c->count);
    bg_peer peer;
    bg_peer_start(&peer, &c->vent, &slots);

    bg_lung reference;
    bg_ctrl controller;
    bg_lung_init(&reference, c->efforts, c->count);
    bg_ctrl_init(&controller);
    double max_error = 0;
    for (uint64_t tick = 0; tick < TICKS; ++tick) {
        bg_sample ref = bg_lung_step(&reference, &controller, &c->patient, &c->vent);
        bg_plant_tick(&plant, &slots, 0, -1);
        bg_tick_sample sample;
        bg_peer_wake(&peer, &slots, &sample);
        if (plant.snapshot.backup || peer.stale_wakes || peer.full || peer.gaps ||
            sample.tick != tick || sample.value.inspiratory != ref.inspiratory) {
            fprintf(stderr, "%s tick %" PRIu64 ": exchange or breath phase mismatch\n", c->name, tick);
            return false;
        }
        const bg_sample s = sample.value;
        const double errors[] = {s.t - ref.t, s.p_aw - ref.p_aw, s.flow - ref.flow,
                                 s.vol - ref.vol, s.pmus - ref.pmus};
        for (size_t i = 0; i < sizeof errors / sizeof *errors; ++i) {
            double error = fabs(errors[i]);
            if (!(error < 1e-9)) {
                fprintf(stderr, "%s tick %" PRIu64 ": waveform error %.17g\n", c->name, tick, error);
                return false;
            }
            max_error = fmax(max_error, error);
        }
    }
    printf("%s %d ticks, max waveform error %.17g, identical breath boundaries\n",
           c->name, TICKS, max_error);
    return true;
}

static bool latched_backup(void)
{
    const parity_case *c = &cases[0];
    /* In normal-17 the second inspiration starts at tick 2631. Lose ctrl
     * during its pressure rise, then challenge the latch at the next timed start. */
    enum { LAST_COMMAND = 2680, START = 2631, END = 3247, NEXT = 8631, NEXT_END = 9247 };
    bg_plant plant;
    bg_exchange slots = {0};
    bg_peer peer;
    bg_plant_init(&plant, &c->patient, &c->vent, c->efforts, c->count);
    bg_peer_start(&peer, &c->vent, &slots);
    bool trigger_seen = false;
    for (uint64_t tick = 0; tick < TICKS; ++tick) {
        if (tick == NEXT && !bg_command_publish(&slots.command,
                (bg_tick_command){tick, {c->vent.peep, false}}))
            return false;
        bg_plant_tick(&plant, &slots, 0, -1);
        bg_tick_sample sample;
        if (tick < LAST_COMMAND)
            bg_peer_wake(&peer, &slots, &sample);
        else if (!bg_sample_take(&slots.sample, &sample))
            return false;
        if (peer.stale_wakes || peer.full || peer.gaps ||
            plant.snapshot.backup != (tick > LAST_COMMAND) || sample.tick != tick)
            return false;
        if (tick < LAST_COMMAND)
            continue;
        bool inspiratory = tick < END || (tick >= NEXT && tick < NEXT_END);
        double expected_pressure = c->vent.peep;
        if (inspiratory) {
            uint64_t start = tick < END ? START : NEXT;
            double elapsed = (double)(tick - start) / BG_SAMPLE_HZ;
            expected_pressure += c->vent.p_insp * fmin(1.0, elapsed / c->vent.rise);
        }
        if (sample.value.inspiratory != inspiratory ||
            !(fabs(sample.value.p_aw - expected_pressure) < 1e-9)) {
            fprintf(stderr, "backup tick %" PRIu64 ": phase or pressure discontinuity\n", tick);
            return false;
        }
        if (tick > END + c->vent.min_te * BG_SAMPLE_HZ && tick < NEXT - 1 &&
            sample.value.flow > c->vent.trig_flow)
            trigger_seen = true;
    }
    return trigger_seen;
}

int main(void)
{
    for (size_t i = 0; i < sizeof cases / sizeof *cases; ++i)
        if (!parity(&cases[i]))
            return EXIT_FAILURE;
    if (!latched_backup()) {
        fputs("Latched backup failed the mid-inspiration command loss test\n", stderr);
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
