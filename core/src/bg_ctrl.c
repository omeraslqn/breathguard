#include "bg_ctrl.h"

#include <math.h>

const bg_ventilator bg_default_ventilator = {
    .peep = 5.0, .p_insp = 12.0, .ti = 0.9, .rise = 0.1,
    .trig_flow = 2.0 / 60.0, .backup_rr = 10.0, .min_te = 0.25
};

void bg_ctrl_init(bg_ctrl *ctrl)
{
    *ctrl = (bg_ctrl){.start_time = -10.0, .cycle_time = -10.0};
}

bg_command bg_ctrl_step(bg_ctrl *ctrl, const bg_ventilator *v, double t,
                        const bg_sample *previous)
{
    if (ctrl->inspiratory && t - ctrl->start_time >= v->ti) {
        ctrl->inspiratory = false;
        ctrl->cycle_time = t;
    } else if (!ctrl->inspiratory && t - ctrl->cycle_time >= v->min_te) {
        bool triggered = previous && previous->flow > v->trig_flow;
        if (triggered || t - ctrl->start_time >= 60.0 / v->backup_rr) {
            ctrl->inspiratory = true;
            ctrl->start_time = t;
        }
    }

    double target = v->peep;
    if (ctrl->inspiratory)
        target += v->p_insp * fmin(1.0, (t - ctrl->start_time) / v->rise);
    return (bg_command){.target = target, .inspiratory = ctrl->inspiratory};
}
