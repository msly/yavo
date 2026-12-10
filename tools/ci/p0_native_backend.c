/* Test-only transparent backend witness. Preserve argv, private C/header and
 * actual cwd, then delegate to the separately bound locked Zig executable. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#include <process.h>
#include <direct.h>
#include <wchar.h>
#define ARG wchar_t
#define LIT(x) L##x
#define CMP wcscmp
#define LEN wcslen
#define OPEN _wfopen
#define ENV _wgetenv
#define ENTRY wmain
#else
#include <unistd.h>
#define ARG char
#define LIT(x) x
#define CMP strcmp
#define LEN strlen
#define OPEN fopen
#define ENV getenv
#define ENTRY main
#endif

static ARG *join(const ARG *directory, const ARG *name) {
    size_t a = LEN(directory), b = LEN(name);
    ARG *p = calloc(a + b + 2, sizeof *p);
    if (!p) exit(90);
    memcpy(p, directory, a * sizeof *p);
    p[a] = LIT('/');
    memcpy(p + a + 1, name, (b + 1) * sizeof *p);
    return p;
}
static int field(FILE *file, const ARG *arg) {
#ifdef _WIN32
    int size = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, arg, -1, NULL, 0, NULL, NULL);
    if (!size) return 0;
    char *bytes = malloc((size_t)size);
    if (!bytes || WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, arg, -1, bytes, size, NULL, NULL) != size) return 0;
    size -= 1;
#else
    size_t size = strlen(arg);
    const char *bytes = arg;
#endif
    unsigned char length[4] = {(unsigned char)size, (unsigned char)(size >> 8),
                              (unsigned char)(size >> 16), (unsigned char)(size >> 24)};
    int ok = fwrite(length, 1, 4, file) == 4 && fwrite(bytes, 1, (size_t)size, file) == (size_t)size;
#ifdef _WIN32
    free(bytes);
#endif
    return ok;
}
static int copy(const ARG *from, const ARG *directory, const ARG *name) {
    ARG *target = join(directory, name);
    FILE *in = OPEN(from, LIT("rb")), *out = OPEN(target, LIT("wbx"));
    free(target);
    if (!in || !out) return 0;
    unsigned char buffer[8192];
    size_t n;
    while ((n = fread(buffer, 1, sizeof buffer, in)) != 0) {
        if (fwrite(buffer, 1, n, out) != n) return 0;
    }
    int ok = !ferror(in);
    if (fclose(in)) ok = 0;
    if (fclose(out)) ok = 0;
    return ok;
}
int ENTRY(int argc, ARG **argv) {
    const ARG *real = ENV(LIT("YAVO_P0_REAL_ZIG")), *directory = ENV(LIT("YAVO_P0_WITNESS"));
    if (!real || !directory || argc != 12 || CMP(argv[1], LIT("cc")) || CMP(argv[7], LIT("-I")) || CMP(argv[10], LIT("-o"))) return 91;
    ARG *arguments = join(directory, LIT("argv.bin"));
    FILE *log = OPEN(arguments, LIT("wbx"));
    free(arguments);
    if (!log || !field(log, real)) return 92;
    for (int i = 1; i < argc; ++i) if (!field(log, argv[i])) return 93;
    if (fclose(log)) return 94;
    ARG *header = join(argv[8], LIT("yavo_rt.h"));
    if (!copy(argv[9], directory, LIT("input.c")) || !copy(header, directory, LIT("yavo_rt.h"))) return 95;
    free(header);
#ifdef _WIN32
    ARG *cwd = _wgetcwd(NULL, 0);
#else
    ARG *cwd = getcwd(NULL, 0);
#endif
    ARG *cwd_name = join(directory, LIT("cwd.bin"));
    log = OPEN(cwd_name, LIT("wbx"));
    free(cwd_name);
    if (!log || !cwd || !field(log, cwd) || fclose(log)) return 96;
    free(cwd);
    argv[0] = (ARG *)real;
#ifdef _WIN32
    intptr_t status = _wspawnv(_P_WAIT, real, (const wchar_t * const *)argv);
    return status < 0 ? 97 : (int)status;
#else
    execv(real, argv);
    return 97;
#endif
}
