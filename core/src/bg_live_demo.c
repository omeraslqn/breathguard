/* Live 1 kHz ventilator loop that streams Telemetry v1 to dashboard/bridge.py
 * and accepts its fault commands. Runs on QNX 8.0, Linux and macOS.
 *
 * Two threads, as AGENTS.md rule 3 requires:
 *   RT loop    lung step + controller step + lock-free queue push. Nothing else.
 *   telemetry  drains the queue, runs the int8 classifier, talks UDP, injects faults. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE /* _SC_NPROCESSORS_ONLN */
#elif defined(__linux__)
#define _DEFAULT_SOURCE /* _SC_NPROCESSORS_ONLN */
#endif
#include "bg_lung.h"
#include "bg_nn.h"
#include "bg_qnx.h"
#ifdef BG_HAVE_STUDENT
#include "student_v1.h"
#endif

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <math.h>
#include <netinet/in.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

enum {
    BATCH = 20,                 /* samples per 20 ms packet */
    LATENESS_WINDOW = 10000,    /* 10 s of ticks */
    MISS_NS = 1000000,          /* a tick this late has missed its deadline */
    BLOCK = 10,                 /* 1 kHz -> 100 Hz block average */
    WINDOW = 300,               /* 3 s at 100 Hz */
    MAX_EFFORTS = 4096,
    MAX_EVENTS = 8,
    COMMANDS_PER_POLL = 8,
    MAX_HOGS = 8,
    PACKET_BYTES = 4096
};
#define AI_PAUSE_NS UINT64_C(400000000)
#define CONF_UNITS 1000.0 /* raw int32 logits have no calibrated scale; this is a display heuristic */

static atomic_bool stop_requested;
static atomic_bool rt_done;
static atomic_ullong deadline_misses, dropped_samples;
static atomic_int rt_error;

_Static_assert(ATOMIC_BOOL_LOCK_FREE == 2, "Signal and RT flags must be lock-free");
_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "RT status and queue indices must be lock-free");
_Static_assert(ATOMIC_LLONG_LOCK_FREE == 2, "RT counters must be lock-free");

typedef struct {
    const char *src, *host, *fault_bind;
    int port, fault_port;
    double duration_s;
    unsigned seed;
} options;

/* ---- RT loop ---------------------------------------------------------- */

typedef struct {
    bg_sample sample;
    uint64_t tick, lateness_ns, misses_through_tick;
} live_entry;

/* One producer and one consumer. Each releases its slot to the other. */
static struct {
    live_entry slots[BG_QUEUE_SLOTS];
    atomic_uint read_index, write_index;
} queue;

static bool enqueue(const live_entry *entry)
{
    unsigned write = atomic_load_explicit(&queue.write_index, memory_order_relaxed);
    unsigned next = (write + 1) % BG_QUEUE_SLOTS;
    if (next == atomic_load_explicit(&queue.read_index, memory_order_acquire))
        return false;
    queue.slots[write] = *entry;
    atomic_store_explicit(&queue.write_index, next, memory_order_release);
    return true;
}

static bool dequeue(live_entry *entry)
{
    unsigned read = atomic_load_explicit(&queue.read_index, memory_order_relaxed);
    if (read == atomic_load_explicit(&queue.write_index, memory_order_acquire))
        return false;
    *entry = queue.slots[read];
    atomic_store_explicit(&queue.read_index, (read + 1) % BG_QUEUE_SLOTS, memory_order_release);
    return true;
}

static bg_effort efforts[MAX_EFFORTS]; /* a breath effort every ~3 s, about 3.4 h */

static void make_efforts(unsigned seed)
{
    unsigned state = seed ? seed : 1u;
    for (size_t i = 0; i < MAX_EFFORTS; ++i) {
        state = state * 1664525u + 1013904223u;
        double jitter = (double)(state >> 16) / 65536.0 * 0.4 - 0.2;
        double onset = 1.0 + 3.0 * (double)i + jitter;
        efforts[i] = (bg_effort){onset, onset + 0.9};
    }
}

static void *rt_loop(void *arg)
{
    const uint64_t ticks = *(const uint64_t *)arg;
    int err = 0;
#ifdef __QNX__
    err = bg_qnx_set_role(BG_LUNG_STEP);
    if (!err)
        err = bg_qnx_lock_and_prefault_stack();
#endif
    bg_ctrl ctrl;
    bg_lung lung;
    bg_timer timer;
    bg_ctrl_init(&ctrl);
    bg_lung_init(&lung, efforts, MAX_EFFORTS);
    if (!err)
        err = bg_timer_start(&timer, UINT64_C(1000000000) / BG_SAMPLE_HZ);
#ifdef __QNX__
    bool armed = !err;
#endif
    for (uint64_t tick = 0;
         !err && !atomic_load_explicit(&stop_requested, memory_order_relaxed) &&
         (!ticks || tick < ticks);
         ++tick) {
        uint64_t late_ns;
        err = bg_timer_wait(&timer, &late_ns);
        if (err)
            break;
        if (late_ns >= MISS_NS)
            atomic_fetch_add_explicit(&deadline_misses, 1, memory_order_relaxed);
        live_entry entry = {
            .sample = bg_lung_step(&lung, &ctrl, &bg_default_patient, &bg_default_ventilator),
            .tick = tick, .lateness_ns = late_ns,
            .misses_through_tick = atomic_load_explicit(&deadline_misses, memory_order_relaxed)
        };
        if (!enqueue(&entry))
            atomic_fetch_add_explicit(&dropped_samples, 1, memory_order_relaxed);
    }
#ifdef __QNX__
    if (armed)
        bg_qnx_timer_stop(&timer);
#endif
    atomic_store(&rt_error, err);
    atomic_store(&rt_done, true);
    return NULL;
}

/* ---- Faults ----------------------------------------------------------- */

typedef struct {
    atomic_bool run, hog_ready;
    bool hog_announced;
    pthread_t hogs[MAX_HOGS];
    int hog_count;
    unsigned char *pressure;
} faults;

static void *hog_main(void *arg)
{
    faults *f = arg;
#ifdef __QNX__
    int err = bg_qnx_set_role(BG_CHAOS);
    if (err) {
        fprintf(stderr, "bg_live_demo: hog role setup failed: %s\n", strerror(err));
        return NULL;
    }
#elif defined(__linux__)
    /* Under `chrt -f`, new threads inherit FIFO. Hogs are background load. */
    struct sched_param normal = {0};
    pthread_setschedparam(pthread_self(), SCHED_OTHER, &normal);
#endif
    atomic_store(&f->hog_ready, true);
    volatile unsigned long sink = 0;
    while (atomic_load(&f->run))
        for (unsigned long i = 0; i < 100000; ++i)
            sink += i;
    return NULL;
}

static void start_hogs(faults *f)
{
    if (f->hog_count)
        return;
#ifdef _SC_NPROCESSORS_ONLN
    long cpus = sysconf(_SC_NPROCESSORS_ONLN);
#else
    long cpus = 4;
#endif
    int want = cpus < 1 ? 1 : cpus > MAX_HOGS ? MAX_HOGS : (int)cpus;
    atomic_store(&f->run, true);
    while (f->hog_count < want &&
           pthread_create(&f->hogs[f->hog_count], NULL, hog_main, f) == 0)
        ++f->hog_count;
}

#ifndef __QNX__
static bool start_pressure(faults *f)
{
    enum { MEM_PRESSURE_MIB = 128 };
    size_t bytes = (size_t)MEM_PRESSURE_MIB << 20;
    if (f->pressure)
        return false;
    f->pressure = malloc(bytes);
    if (!f->pressure)
        return false;
    memset(f->pressure, 0xA5, bytes); /* touch every page */
    return true;
}
#endif

static bool clear_faults(faults *f)
{
    bool was_active = f->hog_count || f->pressure;
    atomic_store(&f->run, false);
    for (int i = 0; i < f->hog_count; ++i)
        pthread_join(f->hogs[i], NULL);
    f->hog_count = 0;
    atomic_store(&f->hog_ready, false);
    f->hog_announced = false;
    free(f->pressure);
    f->pressure = NULL;
    return was_active;
}

/* ---- Telemetry -------------------------------------------------------- */

typedef struct {
    const options *opt;
    int udp, fault_udp;
    int role_error;
    struct sockaddr_in dest;
    bg_clock clock;
    faults faults;

    live_entry batch[BATCH];
    int batch_len;
    uint32_t lateness_us[LATENESS_WINDOW];
    uint32_t sorted_us[LATENESS_WINDOW]; /* kept off the thread stack for QNX */
    int lateness_len, lateness_head;
    uint64_t next_tick, dropped_reported;

    float window[4][WINDOW];
    int window_len, block_len;
    double block_sum[4];
    const char *ai_label;
    double ai_conf;
    uint64_t ai_us, ai_pause_until_ns;
    bool ai_ever_ran;

    char events[MAX_EVENTS][40];
    int event_count;
} telemetry;

static void add_event(telemetry *t, const char *fmt, ...)
{
    if (t->event_count == MAX_EVENTS)
        return;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(t->events[t->event_count++], sizeof t->events[0], fmt, ap);
    va_end(ap);
}

static uint64_t now_ns(const telemetry *t)
{
    uint64_t now = 0;
    bg_clock_now_ns(&t->clock, &now);
    return now;
}

static int compare_u32(const void *a, const void *b)
{
    uint32_t l = *(const uint32_t *)a, r = *(const uint32_t *)b;
    return (l > r) - (l < r);
}

static uint32_t lateness_p99(telemetry *t)
{
    size_t count = (size_t)t->lateness_len;
    memcpy(t->sorted_us, t->lateness_us, sizeof t->sorted_us[0] * count);
    qsort(t->sorted_us, count, sizeof t->sorted_us[0], compare_u32);
    size_t rank = (count * 99 + 99) / 100; /* nearest rank, as the bridge does */
    return t->sorted_us[rank - 1];
}

#ifdef BG_HAVE_STUDENT
static const char *const labels[5] = {
    "normal", "ineffective_effort", "double_trigger", "premature_cycling", "delayed_cycling"
};

static void classify_window(telemetry *t)
{
    static const bg_nn_model model = {
        .w1 = w1, .b1 = b1, .m1 = m1, .s1 = s1,
        .w2 = w2, .b2 = b2, .m2 = m2, .s2 = s2,
        .w3 = w3, .b3 = b3, .m3 = m3, .s3 = s3,
        .fc_w = fc_w, .fc_b = fc_b, .input_scale = input_scale,
    };
    int8_t x[4][WINDOW];
    int32_t logits[5];
    uint64_t start = now_ns(t);
    bg_nn_quantize_input(&model, (const float (*)[WINDOW])t->window, x);
    int best = bg_nn_classify(&model, (const int8_t (*)[WINDOW])x, logits);
    t->ai_us = (now_ns(t) - start) / 1000;
    double sum = 0.0;
    for (int i = 0; i < 5; ++i)
        sum += exp((double)(logits[i] - logits[best]) / CONF_UNITS);
    t->ai_label = labels[best];
    t->ai_conf = 1.0 / sum;
    t->ai_ever_ran = true;
}
#else
static void classify_window(telemetry *t)
{
    (void)t;
}
#endif

static void feed_window(telemetry *t, const bg_sample *s)
{
    const double v[4] = {s->p_aw, s->flow, s->vol, s->inspiratory ? 1.0 : 0.0};
    for (int c = 0; c < 4; ++c)
        t->block_sum[c] += v[c];
    if (++t->block_len < BLOCK)
        return;
    for (int c = 0; c < 4; ++c) {
        t->window[c][t->window_len] = (float)(t->block_sum[c] / BLOCK);
        t->block_sum[c] = 0.0;
    }
    t->block_len = 0;
    if (++t->window_len < WINDOW)
        return;
    t->window_len = 0;
    if (t->ai_pause_until_ns == 0)
        classify_window(t);
}

static const char *ai_status(const telemetry *t)
{
#ifdef BG_HAVE_STUDENT
    return t->ai_pause_until_ns ? "restarting" : t->ai_ever_ran ? "online" : "warming_up";
#else
    (void)t;
    return "offline";
#endif
}

static bool appendf(char *buf, size_t cap, size_t *pos, const char *fmt, ...)
{
    if (*pos >= cap)
        return false;
    va_list ap;
    va_start(ap, fmt);
    int written = vsnprintf(buf + *pos, cap - *pos, fmt, ap);
    va_end(ap);
    if (written < 0 || (size_t)written >= cap - *pos) {
        *pos = cap;
        return false;
    }
    *pos += (size_t)written;
    return true;
}

static void send_batch(telemetry *t)
{
    char buf[PACKET_BYTES];
    size_t pos = 0;
    const live_entry *last = &t->batch[BATCH - 1];
    double miss_times[BATCH];
    int miss_count = 0;

    for (int i = 0; i < BATCH; ++i) {
        const live_entry *entry = &t->batch[i];
        uint64_t us64 = entry->lateness_ns / 1000;
        uint32_t us = us64 > UINT32_MAX ? UINT32_MAX : (uint32_t)us64;
        t->lateness_us[t->lateness_head] = us;
        t->lateness_head = (t->lateness_head + 1) % LATENESS_WINDOW;
        if (t->lateness_len < LATENESS_WINDOW)
            ++t->lateness_len;
        feed_window(t, &entry->sample);
        if (entry->lateness_ns >= MISS_NS)
            miss_times[miss_count++] = entry->sample.t;
    }
    uint64_t dropped = atomic_load(&dropped_samples);
    if (dropped != t->dropped_reported) {
        add_event(t, "samples_dropped:%" PRIu64, dropped - t->dropped_reported);
        t->dropped_reported = dropped;
    }

    bool ok = appendf(buf, sizeof buf, &pos, "{\"src\":\"%s\",\"mode\":\"live\",\"t\":%.3f",
                      t->opt->src, last->sample.t);
    static const char *const names[3] = {"p_aw", "flow", "vol"};
    for (int c = 0; ok && c < 3; ++c) {
        ok = appendf(buf, sizeof buf, &pos, ",\"%s\":[", names[c]);
        for (int i = 0; ok && i < BATCH; ++i) {
            const bg_sample *s = &t->batch[i].sample;
            double v = c == 0 ? s->p_aw : c == 1 ? s->flow : s->vol;
            ok = appendf(buf, sizeof buf, &pos, "%s%.4f", i ? "," : "", v);
        }
        ok = ok && appendf(buf, sizeof buf, &pos, "]");
    }
    ok = ok && appendf(buf, sizeof buf, &pos, ",\"phase\":[");
    for (int i = 0; ok && i < BATCH; ++i)
        ok = appendf(buf, sizeof buf, &pos, "%s%d", i ? "," : "", t->batch[i].sample.inspiratory ? 1 : 0);
    ok = ok && appendf(buf, sizeof buf, &pos,
                       "],\"lateness_us_p99\":%" PRIu32 ",\"deadline_misses\":%" PRIu64 ",\"deadline_miss_times_s\":[",
                       lateness_p99(t), last->misses_through_tick);
    for (int i = 0; ok && i < miss_count; ++i)
        ok = appendf(buf, sizeof buf, &pos, "%s%.3f", i ? "," : "", miss_times[i]);
    bool paused = t->ai_pause_until_ns != 0;
    ok = ok && appendf(buf, sizeof buf, &pos,
                       "],\"ai\":{\"label\":\"%s\",\"conf\":%.2f,\"inference_us\":%" PRIu64 ",\"status\":\"%s\"},\"events\":[",
                       t->ai_ever_ran ? t->ai_label : "warming_up", t->ai_ever_ran ? t->ai_conf : 0.0,
                       paused ? UINT64_C(0) : t->ai_us, ai_status(t));
    for (int i = 0; ok && i < t->event_count; ++i)
        ok = appendf(buf, sizeof buf, &pos, "%s\"%s\"", i ? "," : "", t->events[i]);
    ok = ok && appendf(buf, sizeof buf, &pos, "]}\n");
    t->event_count = 0;
    if (ok)
        sendto(t->udp, buf, pos, 0, (const struct sockaddr *)&t->dest, sizeof t->dest);
}

static char *skip_space(char *p)
{
    return p + strspn(p, " \t\r\n");
}

/* The bridge sends one object with one literal ASCII command name. */
static char *parse_cmd(char *msg)
{
    char *p = skip_space(msg);
    if (*p != '{')
        return NULL;
    p = skip_space(p + 1);
    if (strncmp(p, "\"cmd\"", 5) != 0)
        return NULL;
    p = skip_space(p + 5);
    if (*p != ':')
        return NULL;
    p = skip_space(p + 1);
    if (*p != '"')
        return NULL;
    char *cmd = p + 1;
    char *end = cmd + strspn(cmd, "abcdefghijklmnopqrstuvwxyz_");
    if (*end != '"')
        return NULL;
    p = skip_space(end + 1);
    if (*p != '}' || *skip_space(p + 1) != '\0')
        return NULL;
    *end = '\0';
    return cmd;
}

static void handle_command(telemetry *t, const char *cmd)
{
    if (!strcmp(cmd, "cpu_hog")) {
        start_hogs(&t->faults);
    } else if (!strcmp(cmd, "mem_pressure")) {
#ifdef __QNX__
        /* mlockall(MCL_FUTURE) is active for the RT thread; skip 128 MiB in-process wiring. */
        add_event(t, "mem_pressure_skipped_qnx");
#else
        if (!t->faults.pressure)
            add_event(t, start_pressure(&t->faults) ? "mem_pressure_started" : "mem_pressure_unavailable");
#endif
#ifdef BG_HAVE_STUDENT
    } else if (!strcmp(cmd, "kill_ai")) {
        if (!t->ai_pause_until_ns)
            add_event(t, "ai_paused_sim");
        t->ai_pause_until_ns = now_ns(t) + AI_PAUSE_NS;
#endif
    } else if (!strcmp(cmd, "clear")) {
        if (clear_faults(&t->faults))
            add_event(t, "faults_cleared");
        if (t->ai_pause_until_ns) {
            t->ai_pause_until_ns = 0;
            add_event(t, "ai_resumed_sim");
        }
    }
}

static void poll_faults(telemetry *t)
{
    if (!t->faults.hog_announced && atomic_load(&t->faults.hog_ready)) {
        add_event(t, "cpu_hog_started");
        t->faults.hog_announced = true;
    }
    char msg[256];
    for (int i = 0; i < COMMANDS_PER_POLL; ++i) {
        ssize_t n = recv(t->fault_udp, msg, sizeof msg, 0);
        if (n < 0)
            break;
        if ((size_t)n >= sizeof msg || memchr(msg, '\0', (size_t)n))
            continue;
        msg[n] = '\0';
        char *cmd = parse_cmd(msg);
        if (cmd)
            handle_command(t, cmd);
    }
}

static void *telemetry_loop(void *arg)
{
    telemetry *t = arg;
#ifdef __QNX__
    t->role_error = bg_qnx_set_role(BG_TELEMETRY);
    if (t->role_error) {
        fprintf(stderr, "bg_live_demo: telemetry role setup failed: %s\n", strerror(t->role_error));
        atomic_store(&stop_requested, true);
        return NULL;
    }
#endif
    for (;;) {
        bool finished = atomic_load(&rt_done);
        live_entry entry;
        while (dequeue(&entry)) {
            if (entry.tick != t->next_tick) {
                t->batch_len = 0;
                t->window_len = t->block_len = 0;
                memset(t->block_sum, 0, sizeof t->block_sum);
            }
            t->next_tick = entry.tick + 1;
            t->batch[t->batch_len++] = entry;
            if (t->batch_len == BATCH) {
                t->batch_len = 0;
                send_batch(t);
            }
        }
        if (finished)
            return NULL;
        poll_faults(t);
        if (t->ai_pause_until_ns && now_ns(t) >= t->ai_pause_until_ns) {
            t->ai_pause_until_ns = 0;
            add_event(t, "ai_resumed_sim");
        }
        nanosleep(&(struct timespec){.tv_nsec = 2000000}, NULL);
    }
}

/* ---- Setup ------------------------------------------------------------ */

static void on_signal(int sig)
{
    (void)sig;
    atomic_store_explicit(&stop_requested, true, memory_order_relaxed);
}

static int open_udp(const struct sockaddr_in *bind_addr)
{
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0)
        return fd;
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0 ||
        (bind_addr && bind(fd, (const struct sockaddr *)bind_addr, sizeof *bind_addr) < 0)) {
        close(fd);
        return -1;
    }
    return fd;
}

static bool parse_int(const char *text, long lo, long hi, long *out)
{
    char *end;
    errno = 0;
    long v = strtol(text, &end, 10);
    *out = v;
    return !errno && end != text && !*end && v >= lo && v <= hi;
}

static bool parse_options(int argc, char **argv, options *o)
{
    *o = (options){.src = "linux", .host = "127.0.0.1", .fault_bind = "127.0.0.1",
                   .port = 5005, .fault_port = 5006, .seed = 17};
    for (int i = 1; i < argc; i += 2) {
        const char *flag = argv[i], *value = i + 1 < argc ? argv[i + 1] : NULL;
        long v;
        if (!value)
            return false;
        if (!strcmp(flag, "--src") && (!strcmp(value, "qnx") || !strcmp(value, "linux")))
            o->src = value;
        else if (!strcmp(flag, "--host"))
            o->host = value;
        else if (!strcmp(flag, "--fault-bind"))
            o->fault_bind = value;
        else if (!strcmp(flag, "--port") && parse_int(value, 1, 65535, &v))
            o->port = (int)v;
        else if (!strcmp(flag, "--fault-port") && parse_int(value, 1, 65535, &v))
            o->fault_port = (int)v;
        else if (!strcmp(flag, "--seed") && parse_int(value, 0, INT32_MAX, &v))
            o->seed = (unsigned)v;
        else if (!strcmp(flag, "--duration")) {
            char *end;
            o->duration_s = strtod(value, &end);
            if (end == value || *end || !(o->duration_s >= 0.0) || o->duration_s > 1e9)
                return false;
        } else
            return false;
    }
    return true;
}

int main(int argc, char **argv)
{
    options opt;
    static telemetry t;
    if (!parse_options(argc, argv, &opt)) {
        fputs("usage: bg_live_demo [--src qnx|linux] [--host IP] [--port UDP] [--fault-bind IP] [--fault-port UDP]\n"
              "                    [--duration SEC] [--seed N]\n", stderr);
        return 2;
    }
    t.opt = &opt;
    t.dest = (struct sockaddr_in){.sin_family = AF_INET, .sin_port = htons((uint16_t)opt.port)};
    if (inet_pton(AF_INET, opt.host, &t.dest.sin_addr) != 1) {
        fprintf(stderr, "bg_live_demo: --host must be an IPv4 address: %s\n", opt.host);
        return 2;
    }
    struct sockaddr_in fault_addr = {.sin_family = AF_INET, .sin_port = htons((uint16_t)opt.fault_port)};
    if (inet_pton(AF_INET, opt.fault_bind, &fault_addr.sin_addr) != 1) {
        fprintf(stderr, "bg_live_demo: --fault-bind must be an IPv4 address: %s\n", opt.fault_bind);
        return 2;
    }
    t.udp = open_udp(NULL);
    t.fault_udp = open_udp(&fault_addr);
    if (t.udp < 0 || t.fault_udp < 0) {
        fprintf(stderr, "bg_live_demo: UDP setup (fault port %d): %s\n", opt.fault_port, strerror(errno));
        if (t.udp >= 0)
            close(t.udp);
        if (t.fault_udp >= 0)
            close(t.fault_udp);
        return EXIT_FAILURE;
    }
    int err = bg_clock_init(&t.clock);
#ifdef __QNX__
    if (!err)
        err = bg_qnx_block_timer_signal(); /* before any thread starts */
#endif
    if (err) {
        fprintf(stderr, "bg_live_demo: clock setup: %s\n", strerror(err));
        close(t.udp);
        close(t.fault_udp);
        return EXIT_FAILURE;
    }
    struct sigaction sa = {.sa_handler = on_signal};
    sigemptyset(&sa.sa_mask);
    struct sigaction ign = {.sa_handler = SIG_IGN};
    sigemptyset(&ign.sa_mask);
    if (sigaction(SIGINT, &sa, NULL) < 0 || sigaction(SIGTERM, &sa, NULL) < 0 ||
        sigaction(SIGPIPE, &ign, NULL) < 0) {
        fprintf(stderr, "bg_live_demo: signal setup: %s\n", strerror(errno));
        close(t.udp);
        close(t.fault_udp);
        return EXIT_FAILURE;
    }

    t.ai_label = "warming_up";
    make_efforts(opt.seed);
    uint64_t ticks = 0;
    if (opt.duration_s > 0.0) {
        ticks = (uint64_t)ceil(opt.duration_s * BG_SAMPLE_HZ);
        if (ticks == 0)
            ticks = 1;
    }
    pthread_t rt_thread, tel_thread;
    if (pthread_create(&tel_thread, NULL, telemetry_loop, &t)) {
        fputs("bg_live_demo: telemetry thread start failed\n", stderr);
        close(t.udp);
        close(t.fault_udp);
        return EXIT_FAILURE;
    }
    if (pthread_create(&rt_thread, NULL, rt_loop, &ticks)) {
        fputs("bg_live_demo: RT thread start failed\n", stderr);
        atomic_store(&rt_done, true);
        pthread_join(tel_thread, NULL);
        close(t.udp);
        close(t.fault_udp);
        return EXIT_FAILURE;
    }
    fprintf(stderr, "bg_live_demo: src=%s telemetry -> %s:%d, fault commands on %s:%d\n",
            opt.src, opt.host, opt.port, opt.fault_bind, opt.fault_port);
    pthread_join(rt_thread, NULL);
    pthread_join(tel_thread, NULL);
    clear_faults(&t.faults);
    close(t.udp);
    close(t.fault_udp);
    err = atomic_load(&rt_error);
    if (err)
        fprintf(stderr, "bg_live_demo: RT loop stopped: %s\n", strerror(err));
    fprintf(stderr, "bg_live_demo: deadline_misses=%llu dropped_samples=%llu\n",
            atomic_load(&deadline_misses), atomic_load(&dropped_samples));
    return err || t.role_error ? EXIT_FAILURE : EXIT_SUCCESS;
}
