#ifndef BG_NN_VECTORS_H
#define BG_NN_VECTORS_H

#include "bg_nn.h"
#ifdef BG_NN_STUDENT_EXPORT
#include "student_v1.h"
#else
#include "nn_fixture.h"
#endif

#define VECTOR_COUNT (sizeof(test_inputs) / sizeof(test_inputs[0]))
_Static_assert(sizeof(test_inputs) == 32 * sizeof(int8_t[4][300]), "v1 input vectors");
_Static_assert(sizeof(test_logits) == 32 * sizeof(int32_t[5]), "v1 reference logits");

static inline bg_nn_model vector_model(void)
{
    return (bg_nn_model){
        .w1 = w1, .b1 = b1, .m1 = m1, .s1 = s1,
        .w2 = w2, .b2 = b2, .m2 = m2, .s2 = s2,
        .w3 = w3, .b3 = b3, .m3 = m3, .s3 = s3,
        .fc_w = fc_w, .fc_b = fc_b, .input_scale = input_scale,
    };
}

#endif
