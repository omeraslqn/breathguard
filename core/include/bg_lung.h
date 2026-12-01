#ifndef BG_LUNG_H
#define BG_LUNG_H

#include "bg_ctrl.h"
#include <stddef.h>
#include <stdint.h>

#define BG_SAMPLE_HZ 1000

typedef struct {
    double resistance, compliance, pmus_max, active_exp;
} bg_patient;

extern const bg_patient bg_default_patient;

typedef struct {
    double onset, end;
} bg_effort;

typedef struct {
    const bg_effort *efforts;
    size_t count, muscle_index, neural_index;
    uint64_t tick;
    bg_sample sample;
} bg_lung;

/* Borrow an onset-sorted schedule with end > onset for the entire run.
 * A NULL schedule with count zero models a patient without efforts. */
void bg_lung_init(bg_lung *lung, const bg_effort *efforts, size_t count);
/* Advance one simulated millisecond with the externally applied command. */
bg_sample bg_lung_apply(bg_lung *lung, bg_command cmd,
                        const bg_patient *patient, const bg_ventilator *vent);
bg_sample bg_lung_step(bg_lung *lung, bg_ctrl *ctrl,
                       const bg_patient *patient, const bg_ventilator *vent);

#endif
