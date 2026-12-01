#ifndef BG_NN_H
#define BG_NN_H

#include <stdint.h>

/* Borrow the v1 export arrays. Convolution weights are [output][input][tap].
 * b, m and s each have one entry per output. Shifts are nonnegative. */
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

/* Accept one 100 Hz window in physical units: cmH2O, L/s, L, phase. */
void bg_nn_quantize_input(const bg_nn_model *model, const float window[4][300],
                          int8_t x[4][300]);

/* Return the lowest index with the maximum logit. Scratch is per call. */
int bg_nn_classify(const bg_nn_model *model, const int8_t x[4][300],
                   int32_t logits[5]);

#endif
