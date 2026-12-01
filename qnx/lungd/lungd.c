#ifdef __QNX__
#define _POSIX_C_SOURCE 200809L
#endif

#include <stdio.h>
#include <stdlib.h>

#ifdef __QNX__
#include "plant.h"
#include "bg_qnx.h"

#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <pthread.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/stat.h>

/* Exchanging the middle buffer transfers ownership. Each thread always has
 * one private buffer, even if the other is preempted halfway through a copy. */
static bg_snapshot copies[3];
static atomic_uint middle = 1;
static unsigned writer = 0, reader = 2;
enum { DIRTY = 4 };

static void publish_snapshot(const bg_snapshot *s)
{
    copies[writer] = *s;
    writer = atomic_exchange_explicit(&middle, writer | DIRTY, memory_order_acq_rel) & ~DIRTY;
}

static const bg_snapshot *read_snapshot(void)
{
    static bool available;
    if (atomic_load_explicit(&middle, memory_order_acquire) & DIRTY) {
        reader = atomic_exchange_explicit(&middle, reader, memory_order_acq_rel) & ~DIRTY;
        available = true;
    }
    return available ? &copies[reader] : NULL;
}

static int read_device(resmgr_context_t *ctp, io_read_t *msg, RESMGR_OCB_T *ocb)
{
    int err = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (err)
        return err;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    /* One complete text record per open. Retry a short buffer with a larger read. */
    if (ocb->offset || !_IO_READ_GET_NBYTES(msg)) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    const bg_snapshot *s = read_snapshot();
    if (!s)
        return EAGAIN;
    static char line[384]; /* single dispatch thread, valid through reply */
    int n = snprintf(line, sizeof line, "tick=%" PRIu64 " p_aw_cmH2O=%.6f flow_Lps=%.6f phase=%u backup=%u "
                     "omitted=%" PRIu64 " bad_commands=%" PRIu64 " full_samples=%" PRIu64
                     " send_errors=%" PRIu64 " signal_overruns=%" PRIu64 "\n", s->tick,
                     s->sample.p_aw, s->sample.flow, (unsigned)s->sample.inspiratory,
                     (unsigned)s->backup, s->omitted, s->bad_commands, s->full_samples,
                     s->send_errors, s->signal_overruns);
    if (n < 0 || (size_t)n >= sizeof line)
        return EOVERFLOW;
    if (_IO_READ_GET_NBYTES(msg) < (size_t)n)
        return EMSGSIZE;
    SETIOV(ctp->iov, line, (size_t)n);
    _IO_SET_READ_NBYTES(ctp, n);
    ocb->offset += n;
    return _RESMGR_NPARTS(1);
}

typedef struct {
    bg_exchange *exchange;
    int coid;
} step_args;

static void *run_step(void *arg)
{
    const step_args *args = arg;
    bg_plant plant;
    bg_plant_init(&plant, &bg_default_patient, &bg_default_ventilator, NULL, 0);
    bg_timer timer;
    int err = bg_qnx_set_role(BG_LUNG_STEP);
    if (!err)
        err = bg_qnx_lock_and_prefault_stack();
    if (!err)
        err = bg_timer_start(&timer, UINT64_C(1000000000) / BG_SAMPLE_HZ);
    if (!err) {
        uint64_t skipped;
        while ((err = bg_qnx_wait_release(&timer, &skipped)) == 0) {
            plant.snapshot.signal_overruns = timer.signal_overruns;
            bg_plant_tick(&plant, args->exchange, skipped, args->coid);
            publish_snapshot(&plant.snapshot);
        }
        bg_qnx_timer_stop(&timer);
    }
    fprintf(stderr, "lungd step: %s\n", strerror(err));
    exit(EXIT_FAILURE);
}

static int serve_lung(step_args *args)
{
    int err = bg_qnx_block_timer_signal();
    if (!err)
        err = bg_qnx_set_role(BG_RESMGR);
    if (err)
        return err;
    dispatch_t *dispatch = dispatch_create();
    if (!dispatch)
        return errno;
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = io.read64 = read_device;
    iofunc_attr_t attr;
    iofunc_attr_init(&attr, S_IFCHR | 0444, NULL, NULL);
    if (resmgr_attach(dispatch, NULL, "/dev/lung", _FTYPE_ANY, 0, &connect, &io, &attr) == -1)
        return errno;
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx)
        return errno;
    pthread_t thread;
    err = pthread_create(&thread, NULL, run_step, args);
    if (err)
        return err;
    for (;;) {
        dispatch_context_t *next = dispatch_block(ctx);
        if (!next && errno == EINTR)
            continue;
        if (!next) {
            perror("lungd dispatch");
            exit(EXIT_FAILURE); /* the step thread still borrows args */
        }
        dispatch_handler(next); /* client errors are local to that request */
        ctx = next;
    }
}

static int start_plant(const char *pid_arg, const char *chid_arg)
{
    char *end;
    long pid = strtol(pid_arg, &end, 10);
    if (*end || pid <= 0 || pid > INT_MAX)
        return EINVAL;
    long chid = strtol(chid_arg, &end, 10);
    if (*end || end == chid_arg || chid < 0 || chid > INT_MAX)
        return EINVAL;
    char name[BG_EXCHANGE_NAME_SIZE];
    bg_exchange_name(name, (pid_t)pid);
    step_args args;
    int err = bg_exchange_map(name, false, &args.exchange);
    if (err)
        return err;
    err = bg_pulse_connect((pid_t)pid, (int)chid, &args.coid);
    if (!err) {
        /* Claim this session once both endpoints exist. The mappings survive unlink. */
        err = shm_unlink(name) == -1 ? errno : 0;
        if (!err)
            err = serve_lung(&args);
        bg_pulse_disconnect(args.coid);
    }
    bg_exchange_unmap(args.exchange);
    return err;
}
#endif

int main(int argc, char **argv)
{
#ifdef __QNX__
    if (argc == 3) {
        int err = start_plant(argv[1], argv[2]);
        fprintf(stderr, "lungd: %s\n", strerror(err));
        return EXIT_FAILURE;
    }
#else
    (void)argc, (void)argv;
#endif
    fprintf(stderr, "usage: lungd PID CHID (QNX only; tests/test_lungd_smoke covers the plant)\n");
    return EXIT_FAILURE;
}
