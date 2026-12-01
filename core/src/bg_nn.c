#include "bg_nn.h"

#include <math.h>
#include <string.h>

enum {
    INPUT_CHANNELS = 4, INPUT_WIDTH = 300, CLASSES = 5, STRIDE = 2,
    CONV1_CHANNELS = 16, CONV1_WIDTH = 150, CONV1_TAPS = 7,
    CONV2_CHANNELS = 32, CONV2_WIDTH = 75,  CONV2_TAPS = 5,
    CONV3_CHANNELS = 32, CONV3_WIDTH = 38,  CONV3_TAPS = 5,
    CONV1_PAD = CONV1_TAPS / 2, CONV2_PAD = CONV2_TAPS / 2, CONV3_PAD = CONV3_TAPS / 2,
    INPUT_PITCH = INPUT_WIDTH + 2 * CONV1_PAD,
    FIRST_PITCH = CONV1_WIDTH + 2 * CONV2_PAD,
    SECOND_PITCH = CONV2_WIDTH + 2 * CONV3_PAD
};

void bg_nn_quantize_input(const bg_nn_model *model, const float window[4][300],
                          int8_t x[4][300])
{
    static const float units[INPUT_CHANNELS] = {40.0f, 2.0f, 1.0f, 1.0f};
    for (int c = 0; c < INPUT_CHANNELS; ++c) {
        for (int t = 0; t < INPUT_WIDTH; ++t) {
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
                      int in_pitch, const int8_t in[][in_pitch],
                      const int8_t w[][inputs][taps], const int32_t bias[],
                      const int32_t multiplier[], const int32_t shift[],
                      int out_pitch, int out_pad, int8_t out[][out_pitch])
{
    for (int oc = 0; oc < outputs; ++oc) {
        int32_t dot[CONV1_WIDTH] = {0}; /* Longest output is conv1. */
        for (int ic = 0; ic < inputs; ++ic) {
            for (int k = 0; k < taps; ++k) {
                int32_t weight = w[oc][ic][k];
                for (int t = 0; t < width; ++t)
                    dot[t] += weight * in[ic][STRIDE * t + k];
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
    int8_t input[INPUT_CHANNELS][INPUT_PITCH] = {{0}};
    int8_t first[CONV1_CHANNELS][FIRST_PITCH] = {{0}};
    int8_t second[CONV2_CHANNELS][SECOND_PITCH] = {{0}};
    int8_t third[CONV3_CHANNELS][CONV3_WIDTH];
    for (int c = 0; c < INPUT_CHANNELS; ++c)
        memcpy(&input[c][CONV1_PAD], x[c], sizeof(x[c]));
    conv_relu(INPUT_CHANNELS, CONV1_CHANNELS, CONV1_TAPS, CONV1_WIDTH,
              INPUT_PITCH, (const int8_t (*)[INPUT_PITCH])input, model->w1,
              model->b1, model->m1, model->s1, FIRST_PITCH, CONV2_PAD, first);
    conv_relu(CONV1_CHANNELS, CONV2_CHANNELS, CONV2_TAPS, CONV2_WIDTH,
              FIRST_PITCH, (const int8_t (*)[FIRST_PITCH])first, model->w2,
              model->b2, model->m2, model->s2, SECOND_PITCH, CONV3_PAD, second);
    conv_relu(CONV2_CHANNELS, CONV3_CHANNELS, CONV3_TAPS, CONV3_WIDTH,
              SECOND_PITCH, (const int8_t (*)[SECOND_PITCH])second, model->w3,
              model->b3, model->m3, model->s3, CONV3_WIDTH, 0, third);

    int8_t pooled[CONV3_CHANNELS];
    for (int c = 0; c < CONV3_CHANNELS; ++c) {
        int32_t sum = 0;
        for (int t = 0; t < CONV3_WIDTH; ++t)
            sum += third[c][t];
        pooled[c] = (int8_t)((sum + CONV3_WIDTH / 2) / CONV3_WIDTH);
    }

    int best = 0;
    for (int i = 0; i < CLASSES; ++i) {
        int32_t dot = 0;
        for (int c = 0; c < CONV3_CHANNELS; ++c)
            dot += model->fc_w[i][c] * pooled[c];
        logits[i] = biased_sum(dot, model->fc_b[i]);
        if (logits[i] > logits[best])
            best = i;
    }
    return best;
}
