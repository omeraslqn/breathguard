#define _POSIX_C_SOURCE 200809L
#include "worker.h"

#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static void report(uint64_t generation, enum bg_worker_event event)
{
    bg_worker_record record = {.generation = generation, .breath = generation, .event = event};
    if (write(STDOUT_FILENO, &record, sizeof record) != sizeof record)
        _exit(EXIT_FAILURE);
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return EXIT_FAILURE;
    uint64_t generation = strtoull(argv[1], NULL, 10);
    if (generation == 3) {
        /* Put READY beyond one poll's budget of stale records. */
        for (int i = 0; i < 40; ++i)
            report(generation - 1, BG_RESULT);
    }
    report(generation, BG_READY);
    if (generation == 3)
        return BG_EXIT_SETUP; /* A runtime exit, even if READY is still buffered. */
    if (generation == 4) {
        /* Idle time longer than the job timeout must be healthy. */
        struct timespec quiet = {.tv_nsec = 200000000};
        nanosleep(&quiet, NULL);
    }
    report(generation, BG_BEGIN);
    if (generation != 2)
        report(generation, BG_RESULT);
    for (;;)
        pause();
}
