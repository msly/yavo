/* Observe setpgid calls made by the runtime, including in its pre-exec child. */
#define _DEFAULT_SOURCE 1
#define _XOPEN_SOURCE 700
#ifdef __APPLE__
#define _DARWIN_C_SOURCE 1
#endif
#include <unistd.h>

static int observe_setpgid(pid_t pid, pid_t group);
#define setpgid observe_setpgid
#include "yavo_rt.h"
#undef setpgid

static pid_t launcher;
static int trace_fd;
static bool become_session_leader;

static int observe_setpgid(pid_t pid, pid_t group) {
    if (getpid() == launcher) {
        if (write(trace_fd, "parent\n", 7) != 7) _exit(90);
    } else {
        if (pid != 0 || group != 0 || write(trace_fd, "child\n", 6) != 6) _exit(91);
        /* A session leader cannot change process groups. Exercise the kernel's EPERM. */
        if (become_session_leader && setsid() < 0) _exit(92);
    }
    return setpgid(pid, group);
}

int main(int argc, char **argv) {
    if (argc == 1) {
        /* Even an incorrectly launched target leaves evidence in redirected stdout. */
        printf("{\"pid\":%lld,\"pgid\":%lld}\n", (long long)getpid(), (long long)getpgrp());
        return 0;
    }
    if (argc != 2) return 2;
    become_session_leader = strcmp(argv[1], "deny") == 0;
    if (!become_session_leader && strcmp(argv[1], "normal") != 0) return 2;
    launcher = getpid();
    trace_fd = fcntl(STDERR_FILENO, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
    if (trace_fd < 0) return 95;
    yv_str program = {argv[0], strlen(argv[0])};
    yv_str empty = {"", 0};
    yv_str output = {"target.stdout", sizeof("target.stdout") - 1};
    yv_vec no_strings = {0};
    int64_t exit_code, signal_number, elapsed, error = 0;
    bool timed_out;
    int result = yv_process_run_with(program, no_strings, no_strings, empty, output, empty,
                                     5000, &exit_code, &signal_number, &timed_out, &elapsed, &error, 1, 1);
    close(trace_fd);
    printf("{\"result\":%d,\"errno\":%lld,\"exit\":%lld,\"signal\":%lld,\"timed_out\":%s}\n",
           result, (long long)error, (long long)exit_code, (long long)signal_number, timed_out ? "true" : "false");
    return 0;
}
