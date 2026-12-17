/* Linux test-only GNU time substitute; launch via exec, no shell. */
#define _DEFAULT_SOURCE
#include <errno.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static double tv(struct timeval v) { return v.tv_sec + v.tv_usec / 1e6; }

int main(int argc, char **argv) {
    struct rusage usage;
    struct timespec start, end;
    int status;
    if (argc < 2 || clock_gettime(CLOCK_MONOTONIC, &start)) return 125;
    pid_t child = fork();
    if (child < 0) return 125;
    if (child == 0) {
        execv(argv[1], argv + 1);
        perror("execv");
        _exit(127);
    }
    while (wait4(child, &status, 0, &usage) < 0) {
        if (errno != EINTR) return 125;
    }
    if (clock_gettime(CLOCK_MONOTONIC, &end)) return 125;
    double ms = (end.tv_sec - start.tv_sec) * 1000.0 + (end.tv_nsec - start.tv_nsec) / 1e6;
    fprintf(stderr, "D43,%.6f,%ld,%.6f,%.6f\n", ms, usage.ru_maxrss,
            tv(usage.ru_utime), tv(usage.ru_stime));
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return 125;
}
