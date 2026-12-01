#ifndef BG_CTRL_H
#define BG_CTRL_H

#include <stdbool.h>

typedef struct {
    double peep, p_insp, ti, rise, trig_flow, backup_rr, min_te;
} bg_ventilator;

extern const bg_ventilator bg_default_ventilator;

typedef struct {
    bool inspiratory;
    double start_time, cycle_time;
} bg_ctrl;

typedef struct {
    double t, p_aw, flow, vol, pmus;
    bool inspiratory;
} bg_sample;

typedef struct {
    double target;
    bool inspiratory;
} bg_command;

void bg_ctrl_init(bg_ctrl *ctrl);
/* Pass NULL for previous on the first step. All times are in seconds. */
bg_command bg_ctrl_step(bg_ctrl *ctrl, const bg_ventilator *v, double t,
                        const bg_sample *previous);

#endif
