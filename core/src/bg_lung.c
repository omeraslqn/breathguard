#include "bg_lung.h"

#include <math.h>

const bg_patient bg_default_patient = {
    .resistance = 10.0, .compliance = 0.05, .pmus_max = 6.0, .active_exp = 2.0
};

void bg_lung_init(bg_lung *lung, const bg_effort *efforts, size_t count)
{
    *lung = (bg_lung){.efforts = efforts, .count = count};
}

static double muscle_pressure(bg_lung *lung, double t, double amplitude)
{
    /* Python uses the first matching effort, even if its relaxation
     * overlaps the next effort's neural inspiration. */
    while (lung->muscle_index < lung->count) {
        const bg_effort e = lung->efforts[lung->muscle_index];
        if (t < e.onset)
            break;
        if (t < e.end)
            return amplitude * sin(1.5707963267948966 * (t - e.onset) / (e.end - e.onset));
        if (t < e.end + 0.6)
            return amplitude * exp(-(t - e.end) / 0.15);
        ++lung->muscle_index;
    }
    return 0.0;
}

bg_sample bg_lung_apply(bg_lung *lung, bg_command cmd,
                        const bg_patient *patient, const bg_ventilator *vent)
{
    const double dt = 1.0 / BG_SAMPLE_HZ;
    double t = (double)lung->tick * dt;
    double pm = muscle_pressure(lung, t, patient->pmus_max);
    while (lung->neural_index < lung->count && t >= lung->efforts[lung->neural_index].end)
        ++lung->neural_index;
    bool neural = lung->neural_index < lung->count && t >= lung->efforts[lung->neural_index].onset;
    if (lung->sample.inspiratory && !neural && pm < 0.2 * patient->pmus_max)
        pm -= patient->active_exp;

    double vol = lung->sample.vol;
    double flow = ((cmd.target - vent->peep) + pm - vol / patient->compliance) / patient->resistance;
    lung->sample = (bg_sample){
        .t = t, .p_aw = cmd.target, .flow = flow, .vol = fmax(vol + flow * dt, -0.05),
        .pmus = pm, .inspiratory = cmd.inspiratory
    };
    ++lung->tick;
    return lung->sample;
}

bg_sample bg_lung_step(bg_lung *lung, bg_ctrl *ctrl,
                       const bg_patient *patient, const bg_ventilator *vent)
{
    double t = (double)lung->tick * (1.0 / BG_SAMPLE_HZ);
    bg_command cmd = bg_ctrl_step(ctrl, vent, t, lung->tick ? &lung->sample : NULL);
    return bg_lung_apply(lung, cmd, patient, vent);
}
