#define _POSIX_C_SOURCE 200809L
#include "bg_qnx.h"
#include "worker.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

_Static_assert(sizeof(bg_worker_record) <= _POSIX_PIPE_BUF, "Write progress records atomically");
extern char **environ;
#define POLL_NS UINT64_C(10000000)
#define JOB_TIMEOUT_NS UINT64_C(100000000)
#define START_TIMEOUT_NS UINT64_C(2000000000)

static volatile sig_atomic_t stopping;

static void request_stop(int sig)
{
    (void)sig;
    stopping = 1;
}

typedef struct {
    pid_t pid;
    int fd;
    uint64_t generation, started, fault, breath, job_started;
    bool ready, busy, result_valid, terminating;
} worker;

static int spawn_worker(worker *w, const char *self, const char *path, uint64_t now)
{
    posix_spawn_file_actions_t actions;
    int err = posix_spawn_file_actions_init(&actions);
    if (err)
        return err;
    int pipefd[2];
    if (pipe(pipefd) == -1) {
        err = errno;
        posix_spawn_file_actions_destroy(&actions);
        return err;
    }
    if (fcntl(pipefd[0], F_SETFL, O_NONBLOCK) == -1)
        err = errno;
    if (!err)
        err = posix_spawn_file_actions_addclose(&actions, pipefd[0]);
    if (!err)
        err = posix_spawn_file_actions_adddup2(&actions, pipefd[1], STDOUT_FILENO);
    if (!err && pipefd[1] != STDOUT_FILENO)
        err = posix_spawn_file_actions_addclose(&actions, pipefd[1]);

    char generation[32];
    snprintf(generation, sizeof generation, "%" PRIu64, w->generation + 1);
    char *argv[] = {(char *)self, "--launch", (char *)path, generation, NULL};
    pid_t pid;
    if (!err) {
        if (strchr(self, '/'))
            err = posix_spawn(&pid, self, &actions, NULL, argv, environ);
        else
            err = posix_spawnp(&pid, self, &actions, NULL, argv, environ);
    }
    if (!err) {
        *w = (worker){.pid = pid, .fd = pipefd[0], .generation = w->generation + 1,
                      .started = now, .fault = w->fault};
        printf("spawn generation=%" PRIu64 " pid=%ld\n", w->generation, (long)pid);
    }
    posix_spawn_file_actions_destroy(&actions);
    close(pipefd[1]);
    if (err)
        close(pipefd[0]);
    return err;
}

static double elapsed_ms(uint64_t now, uint64_t start)
{
    return (double)(now - start) / 1000000.0;
}

static int accept_progress(worker *w, const bg_worker_record *m, uint64_t now)
{
    if (m->generation != w->generation)
        return 0;
    switch (m->event) {
    case BG_READY:
        if (w->ready)
            return EPROTO;
        w->ready = true;
        if (w->fault)
            printf("ready generation=%" PRIu64 " fault_to_ready_ms=%.3f\n",
                   w->generation, elapsed_ms(now, w->fault));
        break;
    case BG_BEGIN:
        if (!w->ready || w->busy || (w->result_valid && m->breath <= w->breath))
            return EPROTO;
        w->busy = true;
        w->breath = m->breath;
        w->job_started = now;
        break;
    case BG_RESULT:
        if (!w->busy || m->breath != w->breath || m->classification >= 5)
            return EPROTO;
        w->busy = false;
        w->result_valid = true;
        printf("result generation=%" PRIu64 " breath=%" PRIu64 " class=%u",
               m->generation, m->breath, (unsigned)m->classification);
        if (w->fault) {
            printf(" fault_to_fresh_ms=%.3f", elapsed_ms(now, w->fault));
            w->fault = 0;
        }
        putchar('\n');
        break;
    default:
        return EPROTO;
    }
    return 0;
}

static int read_progress(worker *w, uint64_t now)
{
    bg_worker_record m;
    ssize_t n;
    do {
        n = read(w->fd, &m, sizeof m);
    } while (n == -1 && errno == EINTR);
    if (n == -1)
        return errno;
    if (n == 0)
        return EPIPE;
    if ((size_t)n != sizeof m)
        return EPROTO;
    return accept_progress(w, &m, now);
}

static int mark_fault(worker *w, const char *reason, uint64_t now)
{
    printf("fault generation=%" PRIu64 " reason=%s result=unavailable\n", w->generation, reason);
    if (!w->fault)
        w->fault = now; /* preserve the outage through unsuccessful replacements */
    w->result_valid = false;
    w->terminating = true;
    if (kill(w->pid, SIGKILL) == -1 && errno != ESRCH)
        return errno;
    return 0;
}

static int poll_child(worker *w, const char *self, const char *path, uint64_t now)
{
    int status;
    pid_t pid = waitpid(w->pid, &status, WNOHANG);
    if (pid < 0)
        return errno == EINTR ? 0 : errno;
    if (pid > 0) {
        bool setup_exit = WIFEXITED(status) && WEXITSTATUS(status) == BG_EXIT_SETUP;
        /* READY can still be in the pipe if the worker exits between polls. */
        if (setup_exit) {
            while (!w->ready && read_progress(w, now) == 0) { }
        }
        close(w->fd);
        w->pid = 0;
        if (!w->ready && setup_exit)
            return ENOEXEC; /* scheduling or exec failed before worker startup */
        if (!w->terminating) {
            if (!w->fault)
                w->fault = now; /* external fault time starts at first observation */
            printf("fault generation=%" PRIu64 " reason=exit result=unavailable\n", w->generation);
        }
        printf("reaped generation=%" PRIu64 "\n", w->generation);
        return spawn_worker(w, self, path, now);
    }
    if (w->terminating)
        return 0;
    /* Bound work per poll. Before READY, a closed pipe can precede the
     * launcher's exit status; the startup timeout still bounds that wait. */
    for (int i = 0; i < 32; ++i) {
        int err = read_progress(w, now);
        if (err == EAGAIN || (err == EPIPE && !w->ready))
            break;
        if (err)
            return mark_fault(w, err == EPIPE ? "closed" : "protocol", now);
    }
    if (!w->ready && now - w->started >= START_TIMEOUT_NS)
        return mark_fault(w, "startup", now);
    if (w->busy && now - w->job_started >= JOB_TIMEOUT_NS)
        return mark_fault(w, "stall", now);
    return 0;
}

typedef struct {
    bool in_backup;
} lung_observer;

static bool parse_u64_field(const char *text, const char *prefix, uint64_t *out)
{
    size_t len = strlen(prefix);
    const char *cur = text;
    while ((cur = strstr(cur, prefix)) != NULL) {
        if (cur == text || cur[-1] == ' ' || cur[-1] == '\t' || cur[-1] == '\n') {
            const char *val = cur + len;
            if (*val >= '0' && *val <= '9') {
                char *end = NULL;
                errno = 0;
                unsigned long long parsed = strtoull(val, &end, 10);
                if (!errno && end != val &&
                    (*end == '\0' || *end == ' ' || *end == '\n' || *end == '\r' || *end == '\t')) {
                    *out = (uint64_t)parsed;
                    return true;
                }
            }
        }
        cur += len;
    }
    return false;
}

static void poll_lung(lung_observer *obs, const char *lung_path)
{
    int fd;
    do {
        fd = open(lung_path, O_RDONLY | O_NONBLOCK);
    } while (fd == -1 && errno == EINTR);
    if (fd == -1)
        return;

    char buf[512];
    size_t total = 0;
    while (total < sizeof buf - 1) {
        ssize_t n = read(fd, buf + total, sizeof buf - 1 - total);
        if (n > 0) {
            total += (size_t)n;
            continue;
        }
        if (n == -1 && errno == EINTR)
            continue;
        break;
    }
    close(fd);
    buf[total] = '\0';

    uint64_t tick = 0, backup = 0;
    if (!parse_u64_field(buf, "tick=", &tick) || !parse_u64_field(buf, "backup=", &backup))
        return;
    if (backup != 0) {
        if (!obs->in_backup) {
            obs->in_backup = true;
            printf("backup source=lungd tick=%" PRIu64 "\n", tick);
        }
    } else {
        obs->in_backup = false;
    }
}

static int supervise(const char *self, const char *path, const char *lung_path)
{
    bg_clock clock;
    int err = bg_clock_init(&clock);
#ifdef __QNX__
    if (!err)
        err = bg_qnx_set_role(BG_SUPERVISOR);
#endif
    uint64_t poll_at = 0;
    if (!err)
        err = bg_clock_now_ns(&clock, &poll_at);
    worker w = {0};
    lung_observer lung_obs = {0};
    if (!err)
        err = spawn_worker(&w, self, path, poll_at);
    while (!err && !stopping) {
        uint64_t now;
        err = bg_clock_now_ns(&clock, &now);
        if (err)
            break;
        if (now < poll_at) {
            struct timespec delay = {.tv_nsec = (long)(poll_at - now)};
            if (nanosleep(&delay, NULL) == -1 && errno != EINTR)
                err = errno;
            continue;
        }
        poll_at += ((now - poll_at) / POLL_NS + 1) * POLL_NS;
        err = poll_child(&w, self, path, now);
        if (!err && lung_path)
            poll_lung(&lung_obs, lung_path);
    }
    if (w.pid > 0) {
        kill(w.pid, SIGKILL);
        while (waitpid(w.pid, NULL, 0) == -1 && errno == EINTR) { }
        close(w.fd);
    }
    return err;
}

int main(int argc, char **argv)
{
    if (argc == 4 && strcmp(argv[1], "--launch") == 0) {
#ifdef __QNX__
        int err = bg_qnx_set_role(BG_AID);
        if (err) {
            fprintf(stderr, "worker scheduling: %s\n", strerror(err));
            return BG_EXIT_SETUP;
        }
#endif
        execv(argv[2], &argv[2]);
        perror(argv[2]);
        return BG_EXIT_SETUP;
    }
    if (argc != 2 && argc != 3) {
        fprintf(stderr, "usage: ./supervisor WORKER_PATH [LUNG_PATH]\n");
        return EXIT_FAILURE;
    }
    struct sigaction action = {.sa_handler = request_stop};
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGINT, &action, NULL) || sigaction(SIGTERM, &action, NULL))
        return EXIT_FAILURE;
    action.sa_handler = SIG_DFL; /* waitpid needs child status even if the caller ignored SIGCHLD */
    if (sigaction(SIGCHLD, &action, NULL))
        return EXIT_FAILURE;
    setvbuf(stdout, NULL, _IOLBF, 0);
    int err = supervise(argv[0], argv[1], argc == 3 ? argv[2] : NULL);
    if (err)
        fprintf(stderr, "supervisor: %s\n", strerror(err));
    return err ? EXIT_FAILURE : EXIT_SUCCESS;
}
