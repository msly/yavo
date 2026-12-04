/* Test-only native backend. Capture the private input and fail with status 23. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <wchar.h>
#define ARG wchar_t
#define LIT(x) L##x
#define CMP wcscmp
#define FIND wcsstr
#define OPEN _wfopen
#define ENTRY wmain
#else
#define ARG char
#define LIT(x) x
#define CMP strcmp
#define FIND strstr
#define OPEN fopen
#define ENTRY main
#endif

static int capture(const ARG *input, const char *target) {
    FILE *in = OPEN(input, LIT("rb"));
    if (!in) return 0;
    FILE *out = fopen(target, "wb");
    if (!out) { fclose(in); return 0; }
    unsigned char buffer[8192];
    size_t n;
    int ok = 1;
    while ((n = fread(buffer, 1, sizeof buffer, in)) > 0) {
        if (fwrite(buffer, 1, n, out) != n) { ok = 0; break; }
    }
    if (ferror(in)) ok = 0;
    if (fclose(in) != 0) ok = 0;
    if (fclose(out) != 0) ok = 0;
    return ok;
}

int ENTRY(int argc, ARG **argv) {
    const ARG *input = NULL, *program = NULL;
    if (argc < 2 || CMP(argv[1], LIT("cc")) != 0) return 90;
    for (int i = 2; i < argc; ++i) {
        if (CMP(argv[i], LIT("-o")) == 0 && i + 1 < argc) {
            program = argv[++i];
        } else if (CMP(argv[i], LIT("-I")) == 0 && i + 1 < argc) {
            ++i;
        } else if (argv[i][0] != LIT('-')) {
            input = argv[i];
        }
    }
    if (!input || !program || !capture(input, "backend-input.c")) return 91;
    /* The driver passes a private path, distinct from the requested export. */
    FILE *location = fopen("backend-private.marker", "wb");
    if (!location) return 92;
    int private_input = 0;
    for (const ARG *p = input; *p; ++p) {
        if ((*p == LIT('/') || *p == LIT('\\')) && CMP(p+1, LIT("main.c")) == 0)
            private_input = FIND(input, LIT("yavo-selfhost-")) != NULL;
    }
    if (fputc(private_input ? '1' : '0', location) == EOF || fclose(location) != 0) return 93;
    if (getenv("YAVO_BUILDEMIT_PARTIAL")) {
        FILE *out = OPEN(program, LIT("wb"));
        if (!out) return 94;
        if (fwrite("partial\n", 1, 8, out) != 8 || fclose(out) != 0) return 95;
    }
    return 23;
}
