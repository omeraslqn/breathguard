#ifndef BG_NN_H
#define BG_NN_H

#include <stdint.h>

/* Borrow the v1 export arrays. Convolution weights are [output][input][tap].
 * Each convolution applies clamp(round_half_away(sat32(acc + b) * M / 2^s), 0, 127).
 * Saturate the biased dot product to int32, multiply in int64, then round
 * to nearest with ties away from zero. Each channel supplies b, a plain
 * int32_t multiplier M, and 0 <= s <= 63. TFLite Q31 fixed-point does not apply. */
typedef struct {
    const int8_t (*w1)[4][7];
    const int32_t *b1, *m1, *s1;
    const int8_t (*w2)[16][5];
    const int32_t *b2, *m2, *s2;
    const int8_t (*w3)[32][5];
    const int32_t *b3, *m3, *s3;
    const int8_t (*fc_w)[32];
    const int32_t *fc_b;
    float input_scale; /* Positive, finite normalized units per int8 count. */
} bg_nn_model;

/* C11 callers with mutable 2D arrays use explicit casts for pre-C23
 * GCC/qcc with -Wpedantic. Pass (const float (*)[300])window to the
 * quantizer and (const int8_t (*)[300])x to the classifier. */

/* Accept one 100 Hz window in physical units: cmH2O, L/s, L, phase. */
void bg_nn_quantize_input(const bg_nn_model *model, const float window[4][300],
                          int8_t x[4][300]);

/* Return the lowest index with the maximum logit.
 * Reentrant. Uses about 8 KB of stack, no heap. */
int bg_nn_classify(const bg_nn_model *model, const int8_t x[4][300],
                   int32_t logits[5]);

#endif
