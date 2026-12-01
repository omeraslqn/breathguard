#ifndef BG_PLANT_H
#define BG_PLANT_H

#include "bg_lung.h"
#include "bg_exchange.h"

typedef struct {
    uint64_t tick, omitted, bad_commands, full_samples, send_errors, signal_overruns;
    bool backup;
    bg_sample sample;
} bg_snapshot;

typedef struct {
    bg_patient patient;
    bg_ventilator vent;
    bg_lung lung;
    bg_ctrl applied;
    bg_snapshot snapshot;
} bg_plant;

/* Simulation settings are fixed before arming. A gap or bad command latches
 * timed backup until a new plant is initialized. */
void bg_plant_init(bg_plant *plant, const bg_patient *patient, const bg_ventilator *vent,
                   const bg_effort *efforts, size_t count);
void bg_plant_tick(bg_plant *plant, bg_exchange *slots, uint64_t skipped, int coid);

#endif
