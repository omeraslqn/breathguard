#include "nn_vectors.h"
#include "bg_platform.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

enum { RUNS = 10000 };

static int compare_ns(const void *left, const void *right)
{
    uint64_t a = *(const uint64_t *)left;
    uint64_t b = *(const uint64_t *)right;
    return (a > b) - (a < b);
}

int main(void)
{
    static uint64_t elapsed[RUNS];
    bg_nn_model model = vector_model();
    bg_clock clock;
    if (bg_clock_init(&clock) != 0) {
        fputs("monotonic clock initialization failed\n", stderr);
        return 1;
    }

    int64_t checksum = 0;
    const size_t vector_count = sizeof(test_inputs) / sizeof(test_inputs[0]);
    for (size_t i = 0; i < RUNS; ++i) {
        const int8_t (*input)[300] = test_inputs[i % vector_count];
        int32_t logits[5];
        uint64_t start, end;
        if (bg_clock_now_ns(&clock, &start) != 0)
            return 1;
        int prediction = bg_nn_classify(&model, input, logits);
        if (bg_clock_now_ns(&clock, &end) != 0)
            return 1;
        elapsed[i] = end - start;
        checksum += logits[prediction];
    }
    qsort(elapsed, RUNS, sizeof(elapsed[0]), compare_ns);
    double median = elapsed[RUNS / 2 - 1] / 2.0 + elapsed[RUNS / 2] / 2.0;
    printf("runs=%d median_ns=%.1f max_ns=%" PRIu64 " checksum=%" PRId64 "\n",
           RUNS, median, elapsed[RUNS - 1], checksum);
    return 0;
}
