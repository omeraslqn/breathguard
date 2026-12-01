#include "bg_lung.h"

#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static bool number(const char *arg, double *value)
{
    char *end;
    errno = 0;
    *value = strtod(arg, &end);
    return end != arg && *end == '\0' && !errno && isfinite(*value);
}

/* Each line is one onset/end pair in seconds, separated by whitespace. */
static bool read_schedule(FILE *file, bg_effort **efforts, size_t *count)
{
    size_t capacity = 0;
    char line[256];
    while (fgets(line, sizeof line, file)) {
        bg_effort effort;
        char extra;
        if (sscanf(line, "%lf %lf %c", &effort.onset, &effort.end, &extra) != 2 ||
            !isfinite(effort.onset) || !isfinite(effort.end) || effort.onset >= effort.end ||
            (*count && effort.onset < (*efforts)[*count - 1].onset))
            return false;
        if (*count == capacity) {
            if (capacity > SIZE_MAX / sizeof **efforts / 2)
                return false;
            capacity = capacity ? capacity * 2 : 16;
            bg_effort *grown = realloc(*efforts, capacity * sizeof *grown);
            if (!grown)
                return false;
            *efforts = grown;
        }
        (*efforts)[(*count)++] = effort;
    }
    return !ferror(file);
}

int main(int argc, char **argv)
{
    double seconds;
    if ((argc != 2 && argc != 3 && argc != 14) || !number(argv[1], &seconds) ||
        seconds * BG_SAMPLE_HZ < 1.0 || seconds * BG_SAMPLE_HZ >= 0x1p64) {
        fputs("usage: bg_sim_cli SECONDS [SCHEDULE [R C PMUS_MAX ACTIVE_EXP "
              "PEEP P_INSP TI RISE TRIG_FLOW BACKUP_RR MIN_TE]]\n"
              "SCHEDULE contains one whitespace-separated onset/end pair per line.\n", stderr);
        return EXIT_FAILURE;
    }
    bg_patient p = bg_default_patient;
    bg_ventilator v = bg_default_ventilator;
    if (argc == 14) {
        double *fields[] = {&p.resistance, &p.compliance, &p.pmus_max, &p.active_exp,
                            &v.peep, &v.p_insp, &v.ti, &v.rise, &v.trig_flow, &v.backup_rr, &v.min_te};
        for (size_t i = 0; i < sizeof fields / sizeof *fields; ++i) {
            if (!number(argv[3 + i], fields[i])) {
                fprintf(stderr, "invalid numeric setting: %s\n", argv[3 + i]);
                return EXIT_FAILURE;
            }
        }
        if (p.resistance <= 0 || p.compliance <= 0 || v.rise <= 0 || v.backup_rr <= 0) {
            fputs("R, C, RISE and BACKUP_RR must be positive\n", stderr);
            return EXIT_FAILURE;
        }
    }

    bg_effort *efforts = NULL;
    size_t count = 0;
    if (argc >= 3) {
        FILE *file = fopen(argv[2], "r");
        if (!file) {
            perror(argv[2]);
            return EXIT_FAILURE;
        }
        bool ok = read_schedule(file, &efforts, &count);
        fclose(file);
        if (!ok) {
            fprintf(stderr, "could not read effort schedule: %s\n", argv[2]);
            free(efforts);
            return EXIT_FAILURE;
        }
    }

    bg_lung lung;
    bg_ctrl ctrl;
    bg_lung_init(&lung, efforts, count);
    bg_ctrl_init(&ctrl);
    uint64_t ticks = (uint64_t)(seconds * BG_SAMPLE_HZ);
    puts("t,p_aw,flow,vol,pmus,phase");
    for (uint64_t i = 0; i < ticks; ++i) {
        bg_sample s = bg_lung_step(&lung, &ctrl, &p, &v);
        if (printf("%.17g,%.17g,%.17g,%.17g,%.17g,%d\n",
                   s.t, s.p_aw, s.flow, s.vol, s.pmus, s.inspiratory) < 0)
            break;
    }
    free(efforts);
    return fflush(stdout) || ferror(stdout) ? EXIT_FAILURE : EXIT_SUCCESS;
}
