#include "nn_vectors.h"

#include <inttypes.h>
#include <math.h>
#include <stdio.h>

static int test_quantizer(bg_nn_model model)
{
    model.input_scale = 0.25f;
    static const float window[4][300] = {
        {5.0f, -5.0f, 1280.0f, -1290.0f}, /* pressure / 40 */
        {0.75f, -0.75f, INFINITY, -INFINITY}, /* flow / 2 */
        {0.625f, -0.625f, NAN}, /* volume */
        {0.0f, 1.0f, 0.5f}, /* phase */
    };
    static const int8_t expected[4][300] = {
        {1, -1, 127, -128}, {2, -2, 127, -128}, {3, -3, 0}, {0, 4, 2},
    };
    int8_t actual[4][300];
    bg_nn_quantize_input(&model, window, actual);
    for (int c = 0; c < 4; ++c) {
        for (int t = 0; t < 300; ++t) {
            if (actual[c][t] != expected[c][t]) {
                fprintf(stderr, "quantizer [%d][%d]: expected %d, got %d\n",
                        c, t, expected[c][t], actual[c][t]);
                return 1;
            }
        }
    }
    return 0;
}

int main(void)
{
    bg_nn_model model = vector_model();
    int32_t logits[5];
    for (size_t v = 0; v < VECTOR_COUNT; ++v) {
        int prediction = bg_nn_classify(&model, test_inputs[v], logits);
        int best = 0;
        for (int c = 0; c < 5; ++c) {
            int32_t expected = test_logits[v][c];
            if (logits[c] != expected) {
                fprintf(stderr, "vector %zu logit %d: expected %" PRId32 ", got %" PRId32 "\n",
                        v, c, expected, logits[c]);
                return 1;
            }
            if (expected > test_logits[v][best])
                best = c;
        }
        if (prediction != best) {
            fprintf(stderr, "vector %zu: expected class %d, got %d\n", v, best, prediction);
            return 1;
        }
    }

    static const int8_t zero_weights[5][32] = {{0}};
    static const int32_t tied_bias[5] = {-8, -2, -7, -2, -5};
    model.fc_w = zero_weights;
    model.fc_b = tied_bias;
    if (bg_nn_classify(&model, test_inputs[0], logits) != 1) {
        fputs("tie must select the first maximum\n", stderr);
        return 1;
    }
    return test_quantizer(model);
}
