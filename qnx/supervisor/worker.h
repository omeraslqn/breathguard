#ifndef BG_WORKER_H
#define BG_WORKER_H

#include <stdint.h>

/* Fatal launcher/setup failure only until the worker reports READY. */
#define BG_EXIT_SETUP 126

/* supervisor WORKER starts WORKER GENERATION with a fresh stdout pipe.
 * Write each complete native record in one write(). Use stderr for diagnostics.
 * READY follows worker initialization. BEGIN precedes work. RESULT completes
 * that same breath. The worker can stay quiet indefinitely between jobs. */
enum bg_worker_event { BG_READY = 1, BG_BEGIN, BG_RESULT };
typedef struct {
    uint64_t generation, breath;
    uint32_t event, classification;
} bg_worker_record;

#endif
