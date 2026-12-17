/* Linux-only local fixture. The test process supervises any grandchildren. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void send_bytes(int stream, unsigned rounds) {
    unsigned char block[16384];
    for (size_t i = 0; i < sizeof block; i++) block[i] = (unsigned char)(i + stream);
    for (unsigned i = 0; i < rounds; i++) {
        size_t n = 0;
        while (n < sizeof block) {
            ssize_t written = write(stream, block + n, sizeof block - n);
            assert(written > 0);
            n += (size_t)written;
        }
    }
}

int main(int argc, char **argv) {
    assert(argc == 3);
    assert(strcmp(argv[2], "literal ;|$ & \"\\") == 0);
    assert(getenv("PATH") == NULL && strcmp(getenv("YV_CASE"), "raw") == 0);
    char c;
    assert(read(0, &c, 1) == 0);
    const char *mode = argv[1];
    if (!strcmp(mode, "flood")) {
        /* A serial 'read stdout until EOF, then stderr' would deadlock. */
        send_bytes(2, 256);
        send_bytes(1, 256);
        return 23;
    }
    if (!strcmp(mode, "boundary")) {
        send_bytes(1, 1);
        send_bytes(2, 1);
        assert(write(2, "!", 1) == 1);
        return 0;
    }
    if (!strcmp(mode, "busy")) {
        for (;;) { send_bytes(1, 1); send_bytes(2, 1); }
    }
    if (!strcmp(mode, "tree") || !strcmp(mode, "timeout")) {
        pid_t child = fork();
        assert(child >= 0);
        if (child == 0) for (;;) pause();
        fprintf(stdout, "%ld\n", (long)child);
        fflush(stdout);
        if (mode[1] == 'i') for (;;) pause();
        return 0;
    }
    if (!strcmp(mode, "closed")) {
        close(1); close(2);
        for (;;) pause();
    }
    if (!strcmp(mode, "signal")) raise(SIGTERM);
    return 99;
}
