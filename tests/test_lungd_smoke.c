#define _POSIX_C_SOURCE 200809L
#include "plant.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

/* Drives the lungd plant through a real shared-memory exchange, as lungd and
 * ctrl do on QNX, without needing timers or the resource manager. */
static int test_plant(bg_exchange *plant_view, bg_exchange *ctrl_view)
{
    bg_plant plant;
    bg_plant_init(&plant, &bg_default_patient, &bg_default_ventilator, NULL, 0);
    bg_ctrl ctrl;
    bg_ctrl_init(&ctrl);
    bg_tick_command first = {0, bg_ctrl_step(&ctrl, &bg_default_ventilator, 0, NULL)};
    if (!bg_command_publish(&ctrl_view->command, first) ||
        bg_command_publish(&ctrl_view->command, (bg_tick_command){0}))
        return 1;
    bg_plant_tick(&plant, plant_view, 0, -1);
    bg_tick_sample sample;
    if (plant.snapshot.backup || !bg_sample_take(&ctrl_view->sample, &sample) ||
        sample.tick != 0 || !sample.value.inspiratory)
        return 2;
    bg_plant_tick(&plant, plant_view, 0, -1); /* first missing command, mid-inspiration */
    if (!plant.snapshot.backup || !plant.snapshot.sample.inspiratory ||
        plant.snapshot.sample.p_aw <= first.value.target)
        return 3;
    bg_command_publish(&ctrl_view->command, (bg_tick_command){4, {5.0, false}});
    bg_plant_tick(&plant, plant_view, 2, -1);
    const bg_snapshot *s = &plant.snapshot;
    if (!s->backup || !s->sample.inspiratory || s->tick != 4 || s->omitted != 2 ||
        s->bad_commands != 1 || s->full_samples != 1 ||
        !bg_sample_take(&ctrl_view->sample, &sample) || sample.tick != 1)
        return 4;
    /* Exercise each independent cause of first entry, including a gap with a
     * valid command for the release at which simulation resumes. */
    const bg_tick_command faults[] = {{1, {5, true}}, {0, {NAN, true}}, {2, {5, true}}};
    for (size_t i = 0; i < sizeof faults / sizeof *faults; ++i) {
        bg_plant_init(&plant, &bg_default_patient, &bg_default_ventilator, NULL, 0);
        uint64_t skipped = i == 2 ? 2 : 0;
        if (!bg_command_publish(&ctrl_view->command, faults[i]))
            return 5;
        bg_plant_tick(&plant, plant_view, skipped, -1);
        if (!plant.snapshot.backup || plant.snapshot.omitted != skipped ||
            plant.snapshot.bad_commands != (skipped == 0) ||
            !bg_sample_take(&ctrl_view->sample, &sample))
            return 6;
    }
    return 0;
}

int main(void)
{
    char name[BG_EXCHANGE_NAME_SIZE];
    bg_exchange_name(name, getpid());
    bg_exchange *plant_view = NULL, *ctrl_view = NULL;
    int err = bg_exchange_map(name, true, &plant_view);
    if (!err) {
        err = bg_exchange_map(name, false, &ctrl_view);
        shm_unlink(name);
    }
    if (err) {
        if (plant_view)
            bg_exchange_unmap(plant_view);
        fprintf(stderr, "test_lungd_smoke: exchange setup failed: %s\n", strerror(err));
        return 1;
    }
    int failed = test_plant(plant_view, ctrl_view);
    bg_exchange_unmap(ctrl_view);
    bg_exchange_unmap(plant_view);
    if (failed)
        fprintf(stderr, "test_lungd_smoke: check %d failed\n", failed);
    return failed ? 1 : 0;
}
