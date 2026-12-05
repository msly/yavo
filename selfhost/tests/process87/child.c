/* Child probe for process.runWith (stage B batch 28, process87). One mode per run:
 *   echo ARG...        each argument on stdout as "[ARG]"
 *   streams            alternate stdout/stderr lines, each written immediately
 *   cat                copy stdin to stdout; "bytes=N" on stderr
 *   env NAME...        "NAME=value" or "NAME unset" for each name
 *   exit N             exit with status N
 *   sleep              sleep until killed
 *   sleepms N          sleep N milliseconds, then exit 0
 *   signal             POSIX: terminate itself with SIGTERM
 *   orphan MARKER      start a grandchild that creates MARKER after 1.5 s, then exit 0
 *   late MARKER        (grandchild) sleep 1.5 s, then create MARKER */
#ifdef _WIN32
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#else
#define _POSIX_C_SOURCE 200809L
#include <signal.h>
#include <time.h>
#include <unistd.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void say(FILE *stream, const char *text) {
    fputs(text, stream);
    fflush(stream);
}

static void pause_ms(long ms) {
#ifdef _WIN32
    Sleep((DWORD)ms);
#else
    struct timespec t = {ms / 1000, (ms % 1000) * 1000000L};
    while (nanosleep(&t, &t) != 0) {}
#endif
}

#ifdef _WIN32
/* Built with -municode: take the UTF-16 command line and hand UTF-8 arguments on. */
static int probe_main(int argc, char **argv);
int wmain(int argc, wchar_t **wide) {
    char **argv = (char **)calloc((size_t)argc + 1, sizeof(char *));
    if (argv == NULL) return 66;
    for (int i = 0; i < argc; i++) {
        int n = WideCharToMultiByte(CP_UTF8, 0, wide[i], -1, NULL, 0, NULL, NULL);
        argv[i] = (char *)malloc((size_t)(n > 0 ? n : 1));
        if (argv[i] == NULL) return 66;
        if (n <= 0) argv[i][0] = 0;
        else WideCharToMultiByte(CP_UTF8, 0, wide[i], -1, argv[i], n, NULL, NULL);
    }
    return probe_main(argc, argv);
}
#define main probe_main
static
#endif
int main(int argc, char **argv) {
#ifdef _WIN32
    _setmode(0, _O_BINARY);
    _setmode(1, _O_BINARY);
    _setmode(2, _O_BINARY);
#endif
    if (argc < 2) return 64;
    const char *mode = argv[1];
    if (strcmp(mode, "echo") == 0) {
        for (int i = 2; i < argc; i++) printf("[%s]\n", argv[i]);
        return 0;
    }
    if (strcmp(mode, "streams") == 0) {
        say(stdout, "out-1\n");
        say(stderr, "err-1\n");
        say(stdout, "out-2\n");
        say(stderr, "err-2\n");
        return 0;
    }
    if (strcmp(mode, "cat") == 0) {
        char buffer[4096];
        size_t total = 0, n;
        while ((n = fread(buffer, 1, sizeof buffer, stdin)) > 0) {
            fwrite(buffer, 1, n, stdout);
            total += n;
        }
        fflush(stdout);
        fprintf(stderr, "bytes=%zu\n", total);
        return 0;
    }
    if (strcmp(mode, "env") == 0) {
        for (int i = 2; i < argc; i++) {
            const char *value = getenv(argv[i]);
            if (value) printf("%s=%s\n", argv[i], value);
            else printf("%s unset\n", argv[i]);
        }
        return 0;
    }
    if (strcmp(mode, "exit") == 0 && argc == 3) return atoi(argv[2]);
    if (strcmp(mode, "sleep") == 0) {
        for (;;) pause_ms(1000);
    }
    if (strcmp(mode, "sleepms") == 0 && argc == 3) {
        pause_ms(atol(argv[2]));
        return 0;
    }
    if (strcmp(mode, "signal") == 0) {
#ifndef _WIN32
        raise(SIGTERM);
#endif
        return 70;
    }
    if (strcmp(mode, "late") == 0 && argc == 3) {
        pause_ms(1500);
        FILE *marker = fopen(argv[2], "w");
        if (marker) fclose(marker);
        return 0;
    }
    if (strcmp(mode, "orphan") == 0 && argc == 3) {
#ifdef _WIN32
        wchar_t self[32768];
        if (GetModuleFileNameW(NULL, self, 32768) == 0) return 71;
        wchar_t marker[32768];
        if (MultiByteToWideChar(CP_UTF8, 0, argv[2], -1, marker, 32768) == 0) return 72;
        wchar_t command[65600];
        _snwprintf(command, 65600, L"\"%ls\" late \"%ls\"", self, marker);
        command[65599] = 0;
        STARTUPINFOW startup = {0};
        startup.cb = sizeof startup;
        PROCESS_INFORMATION child = {0};
        if (!CreateProcessW(self, command, NULL, NULL, FALSE, 0, NULL, NULL, &startup, &child)) return 73;
        CloseHandle(child.hThread);
        CloseHandle(child.hProcess);
#else
        pid_t pid = fork();
        if (pid < 0) return 73;
        if (pid == 0) {
            execl(argv[0], argv[0], "late", argv[2], (char *)NULL);
            _exit(74);
        }
#endif
        return 0;
    }
    return 65;
}
