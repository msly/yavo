
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#ifdef _WIN32
#include <windows.h>
#include <wchar.h>
#include <io.h>
#include <fcntl.h>
int wmain(int argc, wchar_t **argv) {
    /* The oracle writes exact bytes; do not let the CRT translate LF to CRLF. */
    if (_setmode(_fileno(stdout), _O_BINARY) == -1 ||
        _setmode(_fileno(stderr), _O_BINARY) == -1) return 97;
    if (argc > 2 && wcscmp(argv[1], L"slow") == 0) {
        HANDLE file = CreateFileW(argv[2], GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (file == INVALID_HANDLE_VALUE) return 98;
        CloseHandle(file); Sleep(400); printf("slow-child\n"); return 0;
    }
    if (argc > 1 && wcscmp(argv[1], L"fast") == 0) { printf("fast-child\n"); return 0; }
    if (argc > 1 && wcscmp(argv[1], L"exit37") == 0) return 37;
    if (argc > 1 && wcscmp(argv[1], L"exit127") == 0) return 127;
    if (argc > 1 && wcscmp(argv[1], L"wide-status") == 0) ExitProcess(0xf1234567u);
    if (argc > 1 && wcscmp(argv[1], L"stdin") == 0) {
        unsigned char buf[4096]; DWORD got;
        while (ReadFile(GetStdHandle(STD_INPUT_HANDLE), buf, sizeof buf, &got, NULL) && got)
            for (DWORD i = 0; i < got; i++) printf("%02x", buf[i]);
        printf("\n"); return 0;
    }
    for (int i = 1; i < argc; i++) {
        int n = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, argv[i], -1, NULL, 0, NULL, NULL);
        char *p = malloc(n);
        WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, argv[i], -1, p, n, NULL, NULL);
        printf("%d:", n - 1);
        for (int j = 0; j < n - 1; j++) printf("%02x", (unsigned char)p[j]);
        printf("\n"); free(p);
    }
#else
#include <time.h>
int main(int argc, char **argv) {
    if (argc > 2 && strcmp(argv[1], "slow") == 0) {
        FILE *file = fopen(argv[2], "wb"); if (file == NULL) return 98; fclose(file);
        struct timespec delay = {0, 400000000}; nanosleep(&delay, NULL);
        printf("slow-child\n"); return 0;
    }
    if (argc > 1 && strcmp(argv[1], "fast") == 0) { printf("fast-child\n"); return 0; }
    if (argc > 1 && strcmp(argv[1], "exit37") == 0) return 37;
    if (argc > 1 && strcmp(argv[1], "exit127") == 0) return 127;
    if (argc > 1 && strcmp(argv[1], "signal") == 0) { raise(SIGTERM); return 99; }
    if (argc > 1 && strcmp(argv[1], "stdin") == 0) {
        int c; while ((c = getchar()) != EOF) printf("%02x", (unsigned char)c);
        printf("\n"); return 0;
    }
    for (int i = 1; i < argc; i++) {
        size_t n = strlen(argv[i]); printf("%zu:", n);
        for (size_t j = 0; j < n; j++) printf("%02x", (unsigned char)argv[i][j]);
        printf("\n");
    }
#endif
    fflush(stdout); fprintf(stderr, "helper-stderr\n"); return 0;
}
