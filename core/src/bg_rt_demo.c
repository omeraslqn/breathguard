#include "bg_lung.h"
#include "bg_platform.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { SECONDS = 60, TICKS = SECONDS * BG_SAMPLE_HZ };

static int compare_ns(const void *a, const void *b)
{
    uint64_t left = *(const uint64_t *)a, right = *(const uint64_t *)b;
    return (left > right) - (left < right);
}

int main(void)
{
    uint64_t lateness[TICKS] = {0};
    bg_effort efforts[SECONDS / 3];
    for (size_t i = 0; i < sizeof efforts / sizeof *efforts; ++i) {
        double onset = 1.0 + 3.0 * (double)i;
        efforts[i] = (bg_effort){onset, onset + 0.9};
    }
    bg_ctrl ctrl;
    bg_lung lung;
    bg_ctrl_init(&ctrl);
    bg_lung_init(&lung, efforts, sizeof efforts / sizeof *efforts);

    bg_timer timer;
    int err = bg_timer_start(&timer, UINT64_C(1000000000) / BG_SAMPLE_HZ);
    for (size_t i = 0; !err && i < TICKS; ++i) {
        err = bg_timer_wait(&timer, &lateness[i]);
        if (!err)
            bg_lung_step(&lung, &ctrl, &bg_default_patient, &bg_default_ventilator);
    }
    if (err) {
        fprintf(stderr, "periodic timer: %s\n", strerror(err));
        return EXIT_FAILURE;
    }
    qsort(lateness, TICKS, sizeof *lateness, compare_ns);
    printf("ticks=%d period_ns=%" PRIu64 "\n"
           "lateness_ns p50=%" PRIu64 " p99=%" PRIu64 " max=%" PRIu64 "\n"
           "overruns=%" PRIu64 "\n", TICKS, timer.period_ns, lateness[TICKS / 2 - 1],
           lateness[TICKS * 99 / 100 - 1], lateness[TICKS - 1], timer.overruns);
    return EXIT_SUCCESS;
}
