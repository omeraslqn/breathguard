#define _POSIX_C_SOURCE 200809L
#include "plant.h"
#include "bg_qnx.h"

#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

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

static int test_plant(bg_exchange *plant_view, bg_exchange *ctrl_view)
{
    bg_plant plant;
    bg_plant_init(&plant, &bg_default_patient, &bg_default_ventilator, NULL, 0);
    bg_ctrl ctrl;
    bg_ctrl_init(&ctrl);
    bg_tick_command first = {0, bg_ctrl_step(&ctrl, &bg_default_ventilator, 0, NULL)};
    if (!bg_command_publish(&ctrl_view->command, first) ||
        bg_command_publish(&ctrl_view->command, (bg_tick_command){0}))
        return EIO;
    bg_plant_tick(&plant, plant_view, 0, -1);
    bg_tick_sample sample;
    if (plant.snapshot.backup || !bg_sample_take(&ctrl_view->sample, &sample) ||
        sample.tick != 0 || !sample.value.inspiratory)
        return EIO;
    bg_plant_tick(&plant, plant_view, 0, -1); /* first missing command, mid-inspiration */
    if (!plant.snapshot.backup || !plant.snapshot.sample.inspiratory ||
        plant.snapshot.sample.p_aw <= first.value.target)
        return EIO;
    bg_command_publish(&ctrl_view->command, (bg_tick_command){4, {5.0, false}});
    bg_plant_tick(&plant, plant_view, 2, -1);
    publish_snapshot(&plant.snapshot);
    const bg_snapshot *s = read_snapshot();
    if (!s || !s->backup || !s->sample.inspiratory || s->tick != 4 || s->omitted != 2 ||
        s->bad_commands != 1 || s->full_samples != 1 ||
        !bg_sample_take(&ctrl_view->sample, &sample) || sample.tick != 1)
        return EIO;
    /* Exercise each independent cause of first entry, including a gap with a
     * valid command for the release at which simulation resumes. */
    const bg_tick_command faults[] = {{1, {5, true}}, {0, {NAN, true}}, {2, {5, true}}};
    for (size_t i = 0; i < sizeof faults / sizeof *faults; ++i) {
        bg_plant_init(&plant, &bg_default_patient, &bg_default_ventilator, NULL, 0);
        uint64_t skipped = i == 2 ? 2 : 0;
        if (!bg_command_publish(&ctrl_view->command, faults[i]))
            return EIO;
        bg_plant_tick(&plant, plant_view, skipped, -1);
        if (!plant.snapshot.backup || plant.snapshot.omitted != skipped ||
            plant.snapshot.bad_commands != (skipped == 0) ||
            !bg_sample_take(&ctrl_view->sample, &sample))
            return EIO;
    }
    return 0;
}

static int self_test(void)
{
    char name[BG_EXCHANGE_NAME_SIZE];
    bg_exchange_name(name, getpid());
    bg_exchange *plant_view = NULL, *ctrl_view = NULL;
    int err = bg_exchange_map(name, true, &plant_view);
    if (!err) {
        err = bg_exchange_map(name, false, &ctrl_view);
        shm_unlink(name);
    }
    if (!err) {
        err = test_plant(plant_view, ctrl_view);
        bg_exchange_unmap(ctrl_view);
    }
    if (plant_view)
        bg_exchange_unmap(plant_view);
    return err;
}

#ifdef __QNX__
#include <pthread.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/stat.h>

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
    int err;
    if (argc == 2 && strcmp(argv[1], "--self-test") == 0)
        err = self_test();
#ifdef __QNX__
    else if (argc == 3)
        err = start_plant(argv[1], argv[2]);
#endif
    else {
        fprintf(stderr, "usage: lungd --self-test (QNX also supports PID CHID)\n");
        return EXIT_FAILURE;
    }
    if (err)
        fprintf(stderr, "lungd: %s\n", strerror(err));
    return err ? EXIT_FAILURE : EXIT_SUCCESS;
}
