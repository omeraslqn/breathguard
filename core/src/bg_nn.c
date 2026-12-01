#include "bg_nn.h"

#include <math.h>
#include <string.h>

void bg_nn_quantize_input(const bg_nn_model *model, const float window[4][300],
                          int8_t x[4][300])
{
    static const float units[4] = {40.0f, 2.0f, 1.0f, 1.0f};
    for (int c = 0; c < 4; ++c) {
        for (int t = 0; t < 300; ++t) {
            float q = (window[c][t] / units[c]) / model->input_scale;
            if (isnan(q))
                x[c][t] = 0;
            else if (q >= INT8_MAX)
                x[c][t] = INT8_MAX;
            else if (q <= INT8_MIN)
                x[c][t] = INT8_MIN;
            else
                x[c][t] = (int8_t)roundf(q);
        }
    }
}

/* The largest dot product has 160 terms and fits in int32. Widen the
 * bias addition so even an extreme exported bias has defined behavior. */
static int32_t biased_sum(int32_t dot, int32_t bias)
{
    int64_t sum = (int64_t)dot + bias;
    if (sum > INT32_MAX)
        return INT32_MAX;
    if (sum < INT32_MIN)
        return INT32_MIN;
    return (int32_t)sum;
}

static int8_t requant_relu(int32_t acc, int32_t multiplier, int32_t shift)
{
    int64_t product = (int64_t)acc * multiplier;
    /* All negative rounded values map to zero under ReLU. The positive
     * product is at most 2^62. Use unsigned math for the rounding offset. */
    if (product <= 0 || shift >= 64)
        return 0;
    uint64_t value = (uint64_t)product;
    if (shift > 0)
        value = (value + (UINT64_C(1) << (shift - 1))) >> shift;
    return value > INT8_MAX ? INT8_MAX : (int8_t)value;
}

/* Called only with the three fixed v1 shapes below. Each input row already
 * has zero padding on both ends. Accumulating across time in the inner loop
 * reuses each weight without testing padding on every multiply. */
static void conv_relu(int inputs, int outputs, int taps, int width,
                      int in_pitch, int8_t in[][in_pitch],
                      const int8_t w[][inputs][taps], const int32_t bias[],
                      const int32_t multiplier[], const int32_t shift[],
                      int out_pitch, int out_pad, int8_t out[][out_pitch])
{
    for (int oc = 0; oc < outputs; ++oc) {
        int32_t dot[150] = {0}; /* Longest output is conv1. */
        for (int ic = 0; ic < inputs; ++ic) {
            for (int k = 0; k < taps; ++k) {
                int32_t weight = w[oc][ic][k];
                for (int t = 0; t < width; ++t)
                    dot[t] += weight * in[ic][2 * t + k];
            }
        }
        for (int t = 0; t < width; ++t)
            out[oc][out_pad + t] = requant_relu(biased_sum(dot[t], bias[oc]),
                                                multiplier[oc], shift[oc]);
    }
}

int bg_nn_classify(const bg_nn_model *model, const int8_t x[4][300],
                   int32_t logits[5])
{
    int8_t input[4][300 + 6] = {{0}};
    int8_t first[16][150 + 4] = {{0}};
    int8_t second[32][75 + 4] = {{0}};
    int8_t third[32][38];
    for (int c = 0; c < 4; ++c)
        memcpy(&input[c][3], x[c], 300);
    conv_relu(4, 16, 7, 150, 306, input, model->w1, model->b1, model->m1,
              model->s1, 154, 2, first);
    conv_relu(16, 32, 5, 75, 154, first, model->w2, model->b2, model->m2,
              model->s2, 79, 2, second);
    conv_relu(32, 32, 5, 38, 79, second, model->w3, model->b3, model->m3,
              model->s3, 38, 0, third);

    int8_t pooled[32];
    for (int c = 0; c < 32; ++c) {
        int32_t sum = 0;
        for (int t = 0; t < 38; ++t)
            sum += third[c][t];
        pooled[c] = (int8_t)((sum + 19) / 38);
    }

    int best = 0;
    for (int i = 0; i < 5; ++i) {
        int32_t dot = 0;
        for (int c = 0; c < 32; ++c)
            dot += model->fc_w[i][c] * pooled[c];
        logits[i] = biased_sum(dot, model->fc_b[i]);
        if (logits[i] > logits[best])
            best = i;
    }
    return best;
}
