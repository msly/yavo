/* Local child only. All marker files live in the harness's empty directory. */
#ifdef _WIN32
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#define pause_ms(n) Sleep(n)
#define pid() GetCurrentProcessId()
#else
#define _POSIX_C_SOURCE 200809L
#include <time.h>
#include <unistd.h>
#define pid() getpid()
static void pause_ms(long ms) {
    struct timespec t = {ms / 1000, (ms % 1000) * 1000000};
    nanosleep(&t, NULL);
}
#endif
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

static int mark(const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) return 1;
    fprintf(f, "%ld\n", (long)pid());
    return fclose(f);
}

static int gate(const char *label) {
    char name[32];
    int n = (int)strtol(label, NULL, 16);
    snprintf(name, sizeof name, "ready-%x", n);
    if (mark(name)) return 70;
    int tries = 0;
    for (int i = 0; i < 16; i++) {
        snprintf(name, sizeof name, "ready-%x", i);
        FILE *f;
        while (!(f = fopen(name, "rb"))) {
            if (++tries > 3000) return 71;
            pause_ms(5);
        }
        fclose(f);
    }
    putchar(label[0]);
    return 20 + n;
}

int main(int argc, char **argv) {
#ifdef _WIN32
    _setmode(1, _O_BINARY);
    _setmode(2, _O_BINARY);
#endif
    if (argc < 2) return 64;
    const char *mode = argv[1];
    if (!strcmp(mode, "must-not-run")) return mark("unexpected-spawn");
    const char *value = getenv("YV_FIXTURE");
    if (!value || strcmp(value, "local") || getenv("YV_NOT_INHERITED")) return 65;
    if (!strcmp(mode, "gate") && argc == 3) return gate(argv[2]);
    if (!strcmp(mode, "literal")) {
        if (argc != 6 || strcmp(argv[2], "two words") || argv[3][0] ||
            strcmp(argv[4], "$HOME;*") || strcmp(argv[5], "a\"b") || getchar() != EOF) return 66;
        const unsigned char raw[] = {0, 255, 'A'};
        fwrite(raw, 1, sizeof raw, stdout);
        fputs("ABCD", stderr);
        return 0;
    }
    if (!strcmp(mode, "flood")) {
        unsigned char a[8192], b[8192];
        memset(a, 'O', sizeof a);
        memset(b, 'E', sizeof b);
        for (int i = 0; i < 128; i++) {
            if (fwrite(b, 1, sizeof b, stderr) != sizeof b ||
                fwrite(a, 1, sizeof a, stdout) != sizeof a) return 67;
        }
        return 0;
    }
    putchar('O');
    fflush(stdout);
    fputc('E', stderr);
    fflush(stderr);
    if (!strcmp(mode, "pause")) {
        if (mark("paused")) return 68;
        pause_ms(10000);
        return mark("survived");
    }
    return !strcmp(mode, "nonzero") ? 7 : 69;
}
