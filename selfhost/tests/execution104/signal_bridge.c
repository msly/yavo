/* Test-only driver/backend witness. Real source is emitted and compiled first.
 * The controlled backend installs this launcher; only its child gets RLIMIT_CPU.
 * This separates the existing 128+N driver contract from retired run-cache setup. */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>

static int copy(const char *source, const char *output) {
    FILE *in = fopen(source, "rb"), *out = fopen(output, "wb");
    if (!in || !out) return 82;
    char bytes[8192];
    size_t n;
    while ((n = fread(bytes, 1, sizeof bytes, in))) {
        if (fwrite(bytes, 1, n, out) != n) return 83;
    }
    int error = ferror(in) || fclose(in) || fclose(out);
    return error || chmod(output, 0700) ? 84 : 0;
}

int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "version") == 0) {
        const char *version = getenv("YAVO_EXECUTION104_ZIG_VERSION");
        if (!version) return 81;
        puts(version);
        return 0;
    }
    if (argc > 1 && strcmp(argv[1], "cc") == 0) {
        const char *log = getenv("YAVO_EXECUTION104_BACKEND_ARGV");
        FILE *record = log ? fopen(log, "wb") : NULL;
        if (!record) return 85;
        const char *output = NULL;
        for (int i = 0; i < argc; ++i) {
            if (fwrite(argv[i], 1, strlen(argv[i]) + 1, record) != strlen(argv[i]) + 1) return 86;
            if (strcmp(argv[i], "-o") == 0 && i + 1 < argc) output = argv[i + 1];
        }
        if (fclose(record) || !output) return 87;
        return copy(argv[0], output);
    }
    const char *program = getenv("YAVO_EXECUTION104_SPIN");
    const char *log = getenv("YAVO_EXECUTION104_CHILD");
    FILE *record = log ? fopen(log, "wb") : NULL;
    if (!program || !record) return 88;
    if (fprintf(record, "rlimit_cpu=1,2\nprogram=%s\n", program) < 0 || fclose(record)) return 89;
    struct rlimit limit = {1, 2};
    if (setrlimit(RLIMIT_CPU, &limit)) return 90;
    char *const arguments[] = {(char *)program, NULL};
    execv(program, arguments);
    return 91;
}
