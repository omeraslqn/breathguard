#include "plant.h"
#include "bg_qnx.h"
#include <math.h>

void bg_plant_init(bg_plant *plant, const bg_patient *patient, const bg_ventilator *vent,
                   const bg_effort *efforts, size_t count)
{
    *plant = (bg_plant){.patient = *patient, .vent = *vent};
    bg_lung_init(&plant->lung, efforts, count);
    bg_ctrl_init(&plant->applied);
}

void bg_plant_tick(bg_plant *plant, bg_exchange *slots, uint64_t skipped, int coid)
{
    const bg_ventilator *vent = &plant->vent;
    bg_snapshot *s = &plant->snapshot;
    /* Omitted releases are waveform gaps. Resume from the last integrated volume. */
    plant->lung.tick += skipped;
    s->tick = plant->lung.tick;
    s->omitted += skipped;
    double t = (double)s->tick * (1.0 / BG_SAMPLE_HZ);
    bg_tick_command cmd;
    bool valid = bg_command_take(&slots->command, &cmd) && cmd.tick == s->tick &&
                 isfinite(cmd.value.target) && cmd.value.target >= vent->peep &&
                 cmd.value.target <= vent->peep + vent->p_insp &&
                 (cmd.value.inspiratory || cmd.value.target == vent->peep);
    if (!valid)
        ++s->bad_commands;
    s->backup |= skipped != 0 || !valid;
    if (s->backup) {
        cmd.value = bg_ctrl_step(&plant->applied, vent, t, NULL);
    } else if (cmd.value.inspiratory != plant->applied.inspiratory) {
        plant->applied.inspiratory = cmd.value.inspiratory;
        if (cmd.value.inspiratory)
            plant->applied.start_time = t;
        else
            plant->applied.cycle_time = t;
    }

    s->sample = bg_lung_apply(&plant->lung, cmd.value, &plant->patient, vent);
    if (!bg_sample_publish(&slots->sample, (bg_tick_sample){s->tick, s->sample}))
        ++s->full_samples;
    else if (coid >= 0 && bg_pulse_send(coid))
        ++s->send_errors;
}
