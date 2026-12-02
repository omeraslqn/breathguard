/* AI asynchrony detector: one int8 classification per breath window,
 * reported to the supervisor through the worker record protocol. */
#define _POSIX_C_SOURCE 200809L
#include "bg_nn.h"
#include "bg_qnx.h"
#include "student_v1.h"
#include "worker.h"

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

typedef float bg_window[4][300];

/* Export vectors 0-3 are synthetic edge cases; the rest are real breaths. */
enum { DEMO_FIRST = 4, DEMO_COUNT = sizeof test_inputs / sizeof test_inputs[0] - DEMO_FIRST };

static const bg_nn_model model = {
    .w1 = w1, .b1 = b1, .m1 = m1, .s1 = s1,
    .w2 = w2, .b2 = b2, .m2 = m2, .s2 = s2,
    .w3 = w3, .b3 = b3, .m3 = m3, .s3 = s3,
    .fc_w = fc_w, .fc_b = fc_b, .input_scale = input_scale,
};

static volatile sig_atomic_t stopping;
static sigset_t stop_signals;

static void request_stop(int sig)
{
    (void)sig;
    stopping = 1;
}

static int parse_u64(const char *text, uint64_t min, uint64_t max, uint64_t *value)
{
    if (!text || *text < '0' || *text > '9')
        return EINVAL;
    char *end;
    errno = 0;
    unsigned long long v = strtoull(text, &end, 10);
    if (errno || *end || v < min || v > max)
        return EINVAL;
    *value = v;
    return 0;
}

/* Accept a regular file of whole native float32 [4][300] windows in
 * physical units (cmH2O, L/s, L, phase), replayed in a loop. */
static int open_windows(const char *path, int *fd, uint64_t *count)
{
    int f = open(path, O_RDONLY | O_NONBLOCK);
    if (f == -1)
        return errno;
    struct stat st;
    if (fstat(f, &st) == -1) {
        int err = errno;
        close(f);
        return err;
    }
    if (!S_ISREG(st.st_mode) || st.st_size <= 0 || st.st_size % (off_t)sizeof(bg_window)) {
        close(f);
        return EINVAL;
    }
    *fd = f;
    *count = (uint64_t)st.st_size / sizeof(bg_window);
    return 0;
}

static int read_window(int fd, uint64_t index, bg_window window)
{
    unsigned char *dst = (unsigned char *)window;
    off_t offset = (off_t)(index * sizeof(bg_window));
    size_t done = 0;
    while (done < sizeof(bg_window)) {
        ssize_t n = pread(fd, dst + done, sizeof(bg_window) - done, offset + (off_t)done);
        if (n == -1) {
            if (errno == EINTR && !stopping)
                continue;
            return errno;
        }
        if (n == 0)
            return EIO;
        done += (size_t)n;
    }
    return 0;
}

/* One write per record keeps each record atomic on the pipe. */
static int emit(uint64_t generation, uint64_t breath, enum bg_worker_event event, int classification)
{
    bg_worker_record record = {.generation = generation, .breath = breath,
                               .event = event, .classification = (uint32_t)classification};
    ssize_t n;
    do {
        n = write(STDOUT_FILENO, &record, sizeof record);
    } while (n == -1 && errno == EINTR && !stopping);
    if (n == -1)
        return errno;
    return n == (ssize_t)sizeof record ? 0 : EIO;
}

/* Sleep until the next release. A late breath starts the grid again
 * from now rather than bursting to catch up. */
static int wait_release(const bg_clock *clock, uint64_t *release, uint64_t period_ns)
{
    /* A stop between checking the flag and sleeping must wake the wait. */
    sigset_t previous_mask;
    if (sigprocmask(SIG_BLOCK, &stop_signals, &previous_mask) == -1)
        return errno;

    *release += period_ns;
    uint64_t now = 0;
    int err;
    while (!(err = bg_clock_now_ns(clock, &now)) && now < *release && !stopping) {
        uint64_t delay = *release - now;
        struct timespec ts = {.tv_sec = (time_t)(delay / 1000000000u),
                              .tv_nsec = (long)(delay % 1000000000u)};
        if (pselect(0, NULL, NULL, NULL, &ts, &previous_mask) == -1 && errno != EINTR) {
            err = errno;
            break;
        }
    }
    if (sigprocmask(SIG_SETMASK, &previous_mask, NULL) == -1)
        return errno;
    if (!err && now > *release)
        *release = now;
    return err;
}

static int setup(int argc, char **argv, uint64_t *generation, uint64_t *period_ns,
                 int *fd, uint64_t *count, bg_clock *clock)
{
    if (argc != 2 || parse_u64(argv[1], 1, UINT64_MAX, generation)) {
        fputs("usage: aid GENERATION (env: BG_AID_WINDOWS=FILE, BG_AID_PERIOD_MS=1..60000)\n", stderr);
        return EINVAL;
    }
    const char *period = getenv("BG_AID_PERIOD_MS");
    uint64_t period_ms = 100;
    if (period && parse_u64(period, 1, 60000, &period_ms)) {
        fprintf(stderr, "aid: BG_AID_PERIOD_MS must be 1..60000, got '%s'\n", period);
        return EINVAL;
    }
    *period_ns = period_ms * 1000000u;

    const char *path = getenv("BG_AID_WINDOWS");
    int err = 0;
    if (path && (err = open_windows(path, fd, count))) {
        fprintf(stderr, "aid: %s: %s (need whole float32 [4][300] windows)\n", path, strerror(err));
        return err;
    }

    struct sigaction action = {.sa_handler = request_stop};
    sigemptyset(&action.sa_mask);
    sigemptyset(&stop_signals);
    sigaddset(&stop_signals, SIGINT);
    sigaddset(&stop_signals, SIGTERM);
    /* exec preserves the launcher's signal mask. Enable both handlers
     * before READY, including when pselect restores the running mask. */
    if (sigaction(SIGINT, &action, NULL) || sigaction(SIGTERM, &action, NULL) ||
        sigprocmask(SIG_UNBLOCK, &stop_signals, NULL) == -1)
        return errno;
#ifdef __QNX__
    /* Repeat the launcher's sporadic budget so a standalone run matches. */
    err = bg_qnx_set_role(BG_AID);
    if (err) {
        fprintf(stderr, "aid scheduling: %s\n", strerror(err));
        return err;
    }
#endif
    err = bg_clock_init(clock);
    if (err) {
        fprintf(stderr, "aid clock: %s\n", strerror(err));
        return err;
    }
    return 0;
}

int main(int argc, char **argv)
{
    static bg_window window;
    static int8_t x[4][300];
    uint64_t generation, period_ns, count = 0, release;
    int fd = -1;
    bg_clock clock;
    if (setup(argc, argv, &generation, &period_ns, &fd, &count, &clock) ||
        bg_clock_now_ns(&clock, &release) || emit(generation, 0, BG_READY, 0)) {
        if (fd != -1)
            close(fd);
        return BG_EXIT_SETUP;
    }

    int err = 0;
    for (uint64_t breath = 1; !err && !stopping; ++breath) {
        const int8_t (*input)[300] = test_inputs[DEMO_FIRST + (breath - 1) % DEMO_COUNT];
        err = emit(generation, breath, BG_BEGIN, 0);
        if (!err && fd != -1 && !(err = read_window(fd, (breath - 1) % count, window))) {
            bg_nn_quantize_input(&model, (const float (*)[300])window, x);
            input = (const int8_t (*)[300])x;
        }
        if (!err) {
            int32_t logits[5];
            err = emit(generation, breath, BG_RESULT, bg_nn_classify(&model, input, logits));
        }
        if (!err)
            err = wait_release(&clock, &release, period_ns);
    }
    if (fd != -1)
        close(fd);
    if (stopping)
        return EXIT_SUCCESS;
    fprintf(stderr, "aid: %s\n", strerror(err));
    return EXIT_FAILURE;
}
