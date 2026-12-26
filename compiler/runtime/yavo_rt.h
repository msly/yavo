/* Yavo P0 runtime. Included by every generated C file; requires C17 and a compiler
 * with the GCC/Clang overflow builtins (the pinned `zig cc` provides both). */
#ifndef YAVO_RT_H
#define YAVO_RT_H

/* Strict C17 hides POSIX declarations; the runtime is the first header of every generated
 * file, so request them here (signals and alternate stacks are used for P-STACK). */
#if !defined(_WIN32)
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE 1 /* O_PATH for search-only project directories. */
#endif
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE 1
#endif
#ifndef _XOPEN_SOURCE
#define _XOPEN_SOURCE 700
#endif
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
#define _DARWIN_C_SOURCE 1
#endif
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdio.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winternl.h>
#include <wchar.h>
#else
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#if defined(__linux__)
#include <sys/syscall.h>
#include <sys/socket.h>
#include <limits.h>
#endif
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#include <sys/sysctl.h>
#endif
#endif

#define YV_NORETURN _Noreturn
#define YV_UNREACHABLE() __builtin_unreachable()
#define YV_PANIC_EXIT_CODE 101

typedef struct {
    const char *ptr;
    size_t len;
} yv_str;

/* ---- Output: stdout is buffered, stderr is written immediately. ---- */

static const char *yv_rt_file = "?";
typedef struct { const char *file; uint32_t line; } yv_source_entry;
static const yv_source_entry *yv_rt_sources = NULL;
static size_t yv_rt_sources_len = 0;
static void yv_rt_set_sources(const yv_source_entry *sources, size_t len) {
    yv_rt_sources = sources;
    yv_rt_sources_len = len;
}
static const char *yv_source_location(uint32_t *line) {
    for (size_t i = yv_rt_sources_len; i > 0; --i) {
        if (*line >= yv_rt_sources[i - 1].line) {
            *line -= yv_rt_sources[i - 1].line - 1;
            return yv_rt_sources[i - 1].file;
        }
    }
    return yv_rt_file;
}
static char yv_out_buf[8192];
static size_t yv_out_len = 0;

/* A pending statement's source location belongs to its thread. The buffered
 * bytes and their last source location are protected by the output lock. */
static _Thread_local uint32_t yv_io_line = 0, yv_io_col = 0;
static uint32_t yv_out_line = 0, yv_out_col = 0;

YV_NORETURN static void yv_output_failure(uint32_t line, uint32_t col);
static void yv_out_lock(void);
static void yv_out_unlock(void);
static void yv_in_lock(void);
static void yv_in_unlock(void);

static inline void yv_output_at(uint32_t line, uint32_t col) {
    yv_io_line = line;
    yv_io_col = col;
}

/* Raw best-effort writer: never reports an error through the buffered writer. */
static bool yv_os_write(int fd, const char *p, size_t n) {
#ifdef _WIN32
    HANDLE h = GetStdHandle(fd == 2 ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE);
    while (n > 0) {
        DWORD chunk = n > 0x40000000u ? 0x40000000u : (DWORD)n;
        DWORD written = 0;
        if (!WriteFile(h, p, chunk, &written, NULL) || written == 0) return false;
        p += written;
        n -= written;
    }
#else
    while (n > 0) {
        size_t chunk = n > 0x40000000u ? 0x40000000u : n;
        ssize_t w = write(fd, p, chunk);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) return false;
        p += w;
        n -= (size_t)w;
    }
#endif
    return true;
}

/* Checked, immediate stdout output. Keep SIGPIPE handling local to the
 * calling thread and leave any already-pending signal untouched. */
static int64_t yv_checked_stdout(const char *p, size_t n) {
    if (n == 0) return 0;
#ifdef _WIN32
    HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    while (n > 0) {
        DWORD chunk = n > 0x40000000u ? 0x40000000u : (DWORD)n;
        DWORD written = 0;
        if (!WriteFile(h, p, chunk, &written, NULL)) {
            DWORD error = GetLastError();
            return error == 0 ? ERROR_WRITE_FAULT : error;
        }
        if (written == 0) return ERROR_WRITE_FAULT;
        p += written;
        n -= written;
    }
    return 0;
#else
    sigset_t mask, old, pending;
    sigemptyset(&mask);
    sigaddset(&mask, SIGPIPE);
    int err = pthread_sigmask(SIG_BLOCK, &mask, &old);
    if (err != 0) return err;
    if (sigpending(&pending) != 0) {
        err = errno;
    } else {
        bool was_pending = sigismember(&pending, SIGPIPE) == 1;
        while (n > 0) {
            size_t chunk = n > 0x40000000u ? 0x40000000u : n;
            ssize_t written = write(STDOUT_FILENO, p, chunk);
            if (written < 0 && errno == EINTR) continue;
            if (written <= 0) {
                err = written < 0 ? errno : EIO;
                if (err == EPIPE && !was_pending && sigpending(&pending) == 0 &&
                        sigismember(&pending, SIGPIPE) == 1) {
                    int consumed;
                    (void)sigwait(&mask, &consumed);
                }
                break;
            }
            p += written;
            n -= (size_t)written;
        }
    }
    int restore_error = pthread_sigmask(SIG_SETMASK, &old, NULL);
    return err != 0 ? err : restore_error;
#endif
}

static int yv_io_write_all(yv_str text, int64_t *code, uint32_t line, uint32_t col) {
    (void)line;
    (void)col;
    yv_out_lock();
    *code = yv_checked_stdout(yv_out_buf, yv_out_len);
    // A partial write must not be retried from byte zero.
    yv_out_len = 0;
    if (*code == 0) *code = yv_checked_stdout(text.ptr, text.len);
    yv_out_unlock();
    return *code == 0 ? 0 : 2;
}

static void yv_flush(void) {
    yv_out_lock();
    if (yv_out_len > 0) {
        if (!yv_os_write(1, yv_out_buf, yv_out_len))
            yv_output_failure(yv_out_line, yv_out_col);
        yv_out_len = 0;
    }
    yv_out_unlock();
}

static void yv_write(int fd, const char *p, size_t n) {
    yv_out_lock();
    if (fd != 1) {
        yv_flush();
        if (!yv_os_write(fd, p, n)) yv_output_failure(yv_io_line, yv_io_col);
        yv_out_unlock();
        return;
    }
    if (n > sizeof yv_out_buf - yv_out_len) {
        yv_flush();
        if (n > sizeof yv_out_buf) {
            if (!yv_os_write(1, p, n)) yv_output_failure(yv_io_line, yv_io_col);
            yv_out_unlock();
            return;
        }
    }
    memcpy(yv_out_buf + yv_out_len, p, n);
    yv_out_len += n;
    if (n > 0) {
        yv_out_line = yv_io_line;
        yv_out_col = yv_io_col;
    }
    yv_out_unlock();
}

static void yv_write_u64(int fd, uint64_t v) {
    char buf[20];
    size_t i = sizeof buf;
    do {
        buf[--i] = (char)('0' + v % 10);
        v /= 10;
    } while (v != 0);
    yv_write(fd, buf + i, sizeof buf - i);
}

static void yv_write_i64(int fd, int64_t v) {
    if (v < 0) {
        yv_write(fd, "-", 1);
        yv_write_u64(fd, (uint64_t)0 - (uint64_t)v);
    } else {
        yv_write_u64(fd, (uint64_t)v);
    }
}

static void yv_write_bool(int fd, bool b) {
    if (b) yv_write(fd, "true", 4);
    else yv_write(fd, "false", 5);
}

static void yv_write_str(int fd, yv_str s) { yv_write(fd, s.ptr, s.len); }

static bool yv_str_eq(yv_str a, yv_str b) {
    return a.len == b.len && (a.len == 0 || memcmp(a.ptr, b.ptr, a.len) == 0);
}

/* ---- Process lifecycle and panics. ---- */

YV_NORETURN static void yv_exit_process(int code) {
#ifdef _WIN32
    ExitProcess((UINT)code);
#else
    _exit(code);
#endif
    YV_UNREACHABLE();
}

static void yv_os_write_u32(int fd, uint32_t value) {
    char buf[10];
    size_t i = sizeof buf;
    do {
        buf[--i] = (char)('0' + value % 10);
        value /= 10;
    } while (value != 0);
    (void)yv_os_write(fd, buf + i, sizeof buf - i);
}

/* stdout/stderr may both be unusable. Attempt one raw diagnostic, then exit;
 * do not call yv_panic/yv_write/yv_flush here and recurse on the same error. */
YV_NORETURN static void yv_output_failure(uint32_t line, uint32_t col) {
    const char *file = yv_source_location(&line);
    static const char prefix[] = "yavo panic [P-SYSTEM] at ";
    static const char suffix[] = ": output write failed\n";
    (void)yv_os_write(2, prefix, sizeof prefix - 1);
    (void)yv_os_write(2, file, strlen(file));
    (void)yv_os_write(2, ":", 1);
    yv_os_write_u32(2, line);
    (void)yv_os_write(2, ":", 1);
    yv_os_write_u32(2, col);
    (void)yv_os_write(2, suffix, sizeof suffix - 1);
    yv_exit_process(YV_PANIC_EXIT_CODE);
}

/* ---- Stack overflow (P-STACK). A fault in the guard area of the current thread's stack is
 * reported as a panic from an alternate signal stack (Windows: a vectored handler with a
 * reserved stack guarantee). Buffered stdout is written best effort, without taking the
 * output lock. The faulting source position is unknown, so line and column are 0. ---- */
#define YV_ALT_STACK 65536
YV_NORETURN static void yv_stack_overflow(void) {
    if (yv_out_len > 0 && yv_out_len <= sizeof yv_out_buf) (void)yv_os_write(1, yv_out_buf, yv_out_len);
    static const char prefix[] = "yavo panic [P-STACK] at ";
    static const char suffix[] = ":0:0: stack overflow (recursion or values nested too deeply)\n";
    (void)yv_os_write(2, prefix, sizeof prefix - 1);
    (void)yv_os_write(2, yv_rt_file, strlen(yv_rt_file));
    (void)yv_os_write(2, suffix, sizeof suffix - 1);
    yv_exit_process(YV_PANIC_EXIT_CODE);
}

#ifdef _WIN32
static LONG CALLBACK yv_stack_handler(PEXCEPTION_POINTERS e) {
    if (e->ExceptionRecord->ExceptionCode == EXCEPTION_STACK_OVERFLOW) yv_stack_overflow();
    return EXCEPTION_CONTINUE_SEARCH;
}
static void yv_stack_guard_thread(void) {
    ULONG guarantee = YV_ALT_STACK;
    (void)SetThreadStackGuarantee(&guarantee);
}
static void yv_stack_guard_release(void) {}
static void yv_stack_guard_init(void) {
    (void)AddVectoredExceptionHandler(1, yv_stack_handler);
    yv_stack_guard_thread();
}
#else
#if defined(__linux__)
int pthread_getattr_np(pthread_t thread, pthread_attr_t *attr);
#endif
/* The highest address of the current thread's stack and how far it may grow down. */
static _Thread_local uintptr_t yv_stack_hi = 0, yv_stack_max = 0;
static _Thread_local void *yv_alt_stack = NULL;

static void yv_fault(int sig, siginfo_t *si, void *ctx) {
    (void)ctx;
    uintptr_t a = (uintptr_t)si->si_addr;
    /* A fault below the stack top and at most a guard area past its maximum size. */
    if (yv_stack_hi != 0 && a < yv_stack_hi && yv_stack_hi - a <= yv_stack_max + ((uintptr_t)1 << 20)) yv_stack_overflow();
    signal(sig, SIG_DFL); /* not a stack overflow: the default action when the fault repeats */
}

static void yv_stack_guard_bounds(bool main_thread) {
#if defined(__APPLE__)
    pthread_t self = pthread_self();
    yv_stack_hi = (uintptr_t)pthread_get_stackaddr_np(self);
    yv_stack_max = pthread_get_stacksize_np(self);
#elif defined(__linux__)
    pthread_attr_t attr;
    if (pthread_getattr_np(pthread_self(), &attr) == 0) {
        void *addr = NULL;
        size_t size = 0;
        if (pthread_attr_getstack(&attr, &addr, &size) == 0) {
            yv_stack_hi = (uintptr_t)addr + size;
            yv_stack_max = size;
        }
        pthread_attr_destroy(&attr);
    }
#endif
    /* The main thread's stack grows on demand up to the resource limit; some libcs report
     * only the part mapped so far. */
    struct rlimit rl;
    if (main_thread && getrlimit(RLIMIT_STACK, &rl) == 0) {
        uintptr_t limit = rl.rlim_cur == RLIM_INFINITY ? ((uintptr_t)1 << 30) : (uintptr_t)rl.rlim_cur;
        if (limit > yv_stack_max) yv_stack_max = limit;
    }
}

static void yv_stack_guard_thread(void) {
    yv_stack_guard_bounds(false);
    /* mmap, not malloc: the alternate stack is not a program allocation (alloc-check, fault injection). */
    yv_alt_stack = mmap(NULL, YV_ALT_STACK, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (yv_alt_stack == MAP_FAILED) yv_alt_stack = NULL;
    if (yv_alt_stack != NULL) {
        stack_t ss;
        memset(&ss, 0, sizeof ss);
        ss.ss_sp = yv_alt_stack;
        ss.ss_size = YV_ALT_STACK;
        if (sigaltstack(&ss, NULL) != 0) {
            munmap(yv_alt_stack, YV_ALT_STACK);
            yv_alt_stack = NULL;
        }
    }
}

static void yv_stack_guard_release(void) {
    if (yv_alt_stack != NULL) {
        stack_t ss;
        memset(&ss, 0, sizeof ss);
        ss.ss_flags = SS_DISABLE;
        (void)sigaltstack(&ss, NULL);
        munmap(yv_alt_stack, YV_ALT_STACK);
        yv_alt_stack = NULL;
    }
}

static void yv_stack_guard_init(void) {
    yv_stack_guard_thread();
    yv_stack_guard_bounds(true);
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = yv_fault;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigemptyset(&sa.sa_mask);
    (void)sigaction(SIGSEGV, &sa, NULL);
    (void)sigaction(SIGBUS, &sa, NULL);
}
#endif

#if defined(__linux__) && defined(SYS_openat2) && defined(O_PATH)
/* Record a missing stdin before any worker can temporarily reuse fd 0. */
static int yv_dir_initial_stdin_error, yv_dir_initial_stdio_error;
static int yv_dir_stdin_error(void) {
    int flags;
    do flags = fcntl(STDIN_FILENO, F_GETFD); while (flags < 0 && errno == EINTR);
    return flags < 0 ? errno : 0;
}
#endif

static void yv_rt_init(const char *file) {
#if defined(__linux__) && defined(SYS_openat2) && defined(O_PATH)
    yv_dir_initial_stdin_error = yv_dir_stdin_error();
    yv_dir_initial_stdio_error = yv_dir_initial_stdin_error;
    for (int fd = 1; fd <= 2 && !yv_dir_initial_stdio_error; ++fd) {
        int flags;
        do flags = fcntl(fd, F_GETFD); while (flags < 0 && errno == EINTR);
        if (flags < 0) yv_dir_initial_stdio_error = errno;
    }
#endif
    yv_rt_file = file;
    yv_stack_guard_init();
}

/* Test builds (`YAVO_ALLOC_CHECK=1` adds -DYV_ALLOC_CHECK) count live heap blocks. Freeing more
 * blocks than were allocated (two copies of one value both dropped) stops the program at once;
 * blocks still alive at a normal exit (a missed drop) are reported. Both exit with status 102.
 * Use-after-free is not detected by this check. */
#ifdef YV_ALLOC_CHECK
static int64_t yv_live_blocks = 0;
#define YV_COUNT_ALLOC() ((void)__atomic_add_fetch(&yv_live_blocks, 1, __ATOMIC_RELAXED))
#define YV_COUNT_FREE()                                                                   \
    do {                                                                                  \
        if (__atomic_sub_fetch(&yv_live_blocks, 1, __ATOMIC_RELAXED) < 0) {                                                    \
            yv_out_lock();                                                               \
            yv_flush();                                                                   \
            yv_write(2, "yavo alloc-check: a heap block was freed twice\n", 47);          \
            yv_exit_process(102);                                                         \
        }                                                                                 \
    } while (0)
#else
#define YV_COUNT_ALLOC() ((void)0)
#define YV_COUNT_FREE() ((void)0)
#endif

static int yv_rt_exit(void) {
    yv_out_lock();
    yv_flush();
#ifdef YV_ALLOC_CHECK
    int64_t live = __atomic_load_n(&yv_live_blocks, __ATOMIC_RELAXED);
    if (live != 0) {
        yv_write(2, "yavo alloc-check: ", 18);
        yv_write_i64(2, live);
        yv_write(2, " heap block(s) still alive at exit\n", 35);
        yv_out_unlock();
        return 102;
    }
#endif
    yv_out_unlock();
    return 0;
}

/* Format fixed by ERRORS.md: `yavo panic [<category>] at <file>:<line>:<col>: <message>` */
static void yv_panic_begin(const char *category, uint32_t line, uint32_t col) {
    /* Keep the lock until process termination so the diagnostic is one record.
     * The lock is reentrant: printing/formatting may panic while already held. */
    yv_out_lock();
    yv_output_at(line, col);
    yv_flush();
    yv_write(2, "yavo panic [", 12);
    yv_write(2, category, strlen(category));
    yv_write(2, "] at ", 5);
    const char *file = yv_source_location(&line);
    yv_write(2, file, strlen(file));
    yv_write(2, ":", 1);
    yv_write_u64(2, line);
    yv_write(2, ":", 1);
    yv_write_u64(2, col);
    yv_write(2, ": ", 2);
}

YV_NORETURN static void yv_panic_end(void) {
    yv_write(2, "\n", 1);
    yv_exit_process(YV_PANIC_EXIT_CODE);
    YV_UNREACHABLE();
}

YV_NORETURN static void yv_panic(const char *category, const char *message, uint32_t line, uint32_t col) {
    yv_panic_begin(category, line, col);
    yv_write(2, message, strlen(message));
    yv_panic_end();
}

/* ---- Integer operations, instantiated for every P0 integer type. ---- */

#define YV_INT_OPS(S, T, BITS, SIGNED, MIN)                                                         \
    static inline T yv_add_##S(T a, T b, uint32_t line, uint32_t col) {                             \
        T r;                                                                                        \
        if (__builtin_add_overflow(a, b, &r)) yv_panic("P-OVERFLOW", "integer overflow in `+` on " #S, line, col); \
        return r;                                                                                   \
    }                                                                                               \
    static inline T yv_sub_##S(T a, T b, uint32_t line, uint32_t col) {                             \
        T r;                                                                                        \
        if (__builtin_sub_overflow(a, b, &r)) yv_panic("P-OVERFLOW", "integer overflow in `-` on " #S, line, col); \
        return r;                                                                                   \
    }                                                                                               \
    static inline T yv_mul_##S(T a, T b, uint32_t line, uint32_t col) {                             \
        T r;                                                                                        \
        if (__builtin_mul_overflow(a, b, &r)) yv_panic("P-OVERFLOW", "integer overflow in `*` on " #S, line, col); \
        return r;                                                                                   \
    }                                                                                               \
    static inline T yv_neg_##S(T a, uint32_t line, uint32_t col) {                                  \
        if (SIGNED && a == (T)(MIN)) yv_panic("P-OVERFLOW", "integer overflow in unary `-` on " #S, line, col); \
        return (T)(0 - a);                                                                          \
    }                                                                                               \
    static inline T yv_div_##S(T a, T b, uint32_t line, uint32_t col) {                             \
        if (b == 0) yv_panic("P-DIV-ZERO", "division by zero", line, col);                         \
        if (SIGNED && a == (T)(MIN) && b == (T)-1)                                                  \
            yv_panic("P-DIV-OVERFLOW", "division of the minimum " #S " by -1 overflows", line, col);      \
        return (T)(a / b);                                                                          \
    }                                                                                               \
    static inline T yv_rem_##S(T a, T b, uint32_t line, uint32_t col) {                             \
        if (b == 0) yv_panic("P-DIV-ZERO", "remainder by zero", line, col);                        \
        if (SIGNED && a == (T)(MIN) && b == (T)-1)                                                  \
            yv_panic("P-DIV-OVERFLOW", "remainder of the minimum " #S " by -1 overflows", line, col);     \
        return (T)(a % b);                                                                          \
    }                                                                                               \
    static inline T yv_addw_##S(T a, T b) { return (T)((uint64_t)a + (uint64_t)b); }                \
    static inline T yv_subw_##S(T a, T b) { return (T)((uint64_t)a - (uint64_t)b); }                \
    static inline T yv_mulw_##S(T a, T b) { return (T)((uint64_t)a * (uint64_t)b); }                \
    static inline T yv_shl_##S(T a, int64_t n, uint32_t line, uint32_t col) {                       \
        if (n < 0 || n >= BITS) yv_panic("P-SHIFT", "shift amount out of range for " #S, line, col); \
        return (T)((uint64_t)a << n);                                                               \
    }                                                                                               \
    static inline T yv_shr_##S(T a, int64_t n, uint32_t line, uint32_t col) {                       \
        if (n < 0 || n >= BITS) yv_panic("P-SHIFT", "shift amount out of range for " #S, line, col); \
        return (T)(a >> n);                                                                         \
    }

YV_INT_OPS(i8, int8_t, 8, 1, INT8_MIN)
YV_INT_OPS(i16, int16_t, 16, 1, INT16_MIN)
YV_INT_OPS(i32, int32_t, 32, 1, INT32_MIN)
YV_INT_OPS(i64, int64_t, 64, 1, INT64_MIN)
YV_INT_OPS(u8, uint8_t, 8, 0, 0)
YV_INT_OPS(u16, uint16_t, 16, 0, 0)
YV_INT_OPS(u32, uint32_t, 32, 0, 0)
YV_INT_OPS(u64, uint64_t, 64, 0, 0)

static inline int64_t yv_shift_amount_u64(uint64_t n, uint32_t line, uint32_t col) {
    if (n > 63) yv_panic("P-SHIFT", "shift amount out of range", line, col);
    return (int64_t)n;
}

/* ---- Checked conversions `T(x)`: panic with P-CONVERT when the value does not fit. ---- */

static inline void yv_conv_check_s(int64_t v, int64_t lo, uint64_t hi, uint32_t line, uint32_t col) {
    if (v < lo || (v > 0 && (uint64_t)v > hi))
        yv_panic("P-CONVERT", "integer conversion out of range", line, col);
}

static inline void yv_conv_check_u(uint64_t v, uint64_t hi, uint32_t line, uint32_t col) {
    if (v > hi) yv_panic("P-CONVERT", "integer conversion out of range", line, col);
}

#define YV_CONV_S(FS, FT, TS, TT, LO, HI)                                       \
    static inline TT yv_conv_##FS##_##TS(FT v, uint32_t line, uint32_t col) {   \
        yv_conv_check_s((int64_t)v, LO, HI, line, col);                         \
        return (TT)v;                                                           \
    }
#define YV_CONV_U(FS, FT, TS, TT, LO, HI)                                       \
    static inline TT yv_conv_##FS##_##TS(FT v, uint32_t line, uint32_t col) {   \
        yv_conv_check_u((uint64_t)v, HI, line, col);                            \
        return (TT)v;                                                           \
    }
#define YV_CONV_TO_ALL(KIND, FS, FT)                                             \
    KIND(FS, FT, i8, int8_t, INT8_MIN, INT8_MAX)                                 \
    KIND(FS, FT, i16, int16_t, INT16_MIN, INT16_MAX)                             \
    KIND(FS, FT, i32, int32_t, INT32_MIN, INT32_MAX)                             \
    KIND(FS, FT, i64, int64_t, INT64_MIN, INT64_MAX)                             \
    KIND(FS, FT, u8, uint8_t, 0, UINT8_MAX)                                      \
    KIND(FS, FT, u16, uint16_t, 0, UINT16_MAX)                                   \
    KIND(FS, FT, u32, uint32_t, 0, UINT32_MAX)                                   \
    KIND(FS, FT, u64, uint64_t, 0, UINT64_MAX)

YV_CONV_TO_ALL(YV_CONV_S, i8, int8_t)
YV_CONV_TO_ALL(YV_CONV_S, i16, int16_t)
YV_CONV_TO_ALL(YV_CONV_S, i32, int32_t)
YV_CONV_TO_ALL(YV_CONV_S, i64, int64_t)
YV_CONV_TO_ALL(YV_CONV_U, u8, uint8_t)
YV_CONV_TO_ALL(YV_CONV_U, u16, uint16_t)
YV_CONV_TO_ALL(YV_CONV_U, u32, uint32_t)
YV_CONV_TO_ALL(YV_CONV_U, u64, uint64_t)

/* ---- Owned heap values: String and Vec. ----
 * A moved-from or empty value is all zeros, so dropping it is a no-op. Growth checks the
 * capacity arithmetic (P-CAPACITY) and the allocation itself (P-OOM). */

typedef struct {
    char *ptr;
    int64_t len;
    int64_t cap;
} yv_string;

typedef struct {
    void *ptr;
    int64_t len;
    int64_t cap;
} yv_vec;

// A raw byte slice uses the same ordered, checked stdout path as text.
static int yv_io_write_bytes(yv_vec data, int64_t *code, uint32_t line, uint32_t col) {
    return yv_io_write_all((yv_str){(const char *)data.ptr, (size_t)data.len}, code, line, col);
}

YV_NORETURN static void yv_capacity_overflow(uint32_t line, uint32_t col) {
    yv_panic("P-CAPACITY", "capacity overflow", line, col);
}

/* Makes room for at least `need` elements of `elem` bytes, growing geometrically. */
static void yv_grow_capped(void **ptr, int64_t *cap, int64_t elem, int64_t need, int64_t limit,
                           uint32_t line, uint32_t col) {
    if (need > limit) yv_capacity_overflow(line, col);
    if (need <= *cap) return;
    int64_t newcap = *cap < 4 ? 4 : *cap;
    while (newcap < need) {
        if (__builtin_mul_overflow(newcap, (int64_t)2, &newcap)) {
            newcap = need;
            break;
        }
    }
    if (newcap > limit) newcap = limit;
    size_t bytes;
    if (__builtin_mul_overflow((size_t)newcap, (size_t)elem, &bytes) || bytes > (size_t)PTRDIFF_MAX) {
        yv_capacity_overflow(line, col);
    }
    bool fresh = *ptr == NULL;
    void *p = realloc(*ptr, bytes);
    if (p == NULL) yv_panic("P-OOM", "out of memory", line, col);
    if (fresh) YV_COUNT_ALLOC();
    *ptr = p;
    *cap = newcap;
}

static void yv_grow(void **ptr, int64_t *cap, int64_t elem, int64_t need, uint32_t line, uint32_t col) {
    yv_grow_capped(ptr, cap, elem, need, INT64_MAX, line, col);
}

static inline yv_str yv_string_view(const yv_string *s) {
    yv_str v = {s->ptr ? s->ptr : "", (size_t)s->len};
    return v;
}

static void yv_string_push(yv_string *s, yv_str t, uint32_t line, uint32_t col) {
    int64_t need;
    if (t.len > (size_t)INT64_MAX || __builtin_add_overflow(s->len, (int64_t)t.len, &need)) {
        yv_capacity_overflow(line, col);
    }
    yv_grow((void **)&s->ptr, &s->cap, 1, need, line, col);
    if (t.len) memcpy(s->ptr + s->len, t.ptr, t.len);
    s->len = need;
}

static yv_string yv_string_from(yv_str t, uint32_t line, uint32_t col) {
    yv_string s = {0};
    yv_string_push(&s, t, line, col);
    return s;
}

static void yv_string_drop(yv_string *s) {
    if (s->ptr) {
        YV_COUNT_FREE();
        free(s->ptr);
    }
    s->ptr = NULL;
    s->len = s->cap = 0;
}

static int yv_str_cmp(yv_str a, yv_str b) {
    size_t n = a.len < b.len ? a.len : b.len;
    int c = n ? memcmp(a.ptr, b.ptr, n) : 0;
    if (c != 0) return c < 0 ? -1 : 1;
    return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
}

/* `s[i]`: the byte at index `i`. */
static inline uint8_t yv_str_at(yv_str s, int64_t i, uint32_t line, uint32_t col) {
    if (i < 0 || (uint64_t)i >= (uint64_t)s.len) yv_panic("P-INDEX", "index out of bounds", line, col);
    return (uint8_t)s.ptr[i];
}

/* Appends one element slot and returns its address; the caller stores the value. */
static void *yv_vec_push_slot(yv_vec *v, int64_t elem, uint32_t line, uint32_t col) {
    int64_t need;
    if (__builtin_add_overflow(v->len, (int64_t)1, &need)) yv_capacity_overflow(line, col);
    yv_grow(&v->ptr, &v->cap, elem, need, line, col);
    void *slot = (char *)v->ptr + v->len * elem;
    v->len = need;
    return slot;
}

static void *yv_vec_at(const yv_vec *v, int64_t elem, int64_t i, uint32_t line, uint32_t col) {
    if (i < 0 || i >= v->len) yv_panic("P-INDEX", "index out of bounds", line, col);
    return (char *)v->ptr + i * elem;
}

/* `v.reserve(n)`: total capacity at least `n`; a negative `n` or an impossible size panics. */
static void yv_vec_reserve(yv_vec *v, int64_t elem, int64_t n, uint32_t line, uint32_t col) {
    if (n < 0) yv_capacity_overflow(line, col);
    yv_grow(&v->ptr, &v->cap, elem, n, line, col);
}

/* Experimental trusted local C boundary. The caller chooses the explicit
 * fixed-width ABI. No raw pointer is exposed to Yavo. Error 1 invalid buffer,
 * 2 external code, 3 invalid written length; owned resources additionally 4
 * invalid slot or group. Native code is trusted, not sandboxed. */
typedef int32_t (*yv_native_transform_fn)(const uint8_t *, uint64_t,
                                          uint8_t *, uint64_t, uint64_t *);
static int yv_native_prepare_output(yv_vec input, yv_vec *out, int64_t limit,
                                    uint32_t line, uint32_t col) {
    const int64_t max_bytes = 16777216;
    out->len = 0;
    if (input.len < 0 || input.len > max_bytes || limit < 0 || limit > max_bytes)
        return 1;
    /* Defensive range check. The generated code also rejects overlapping
     * borrows. Subtract in the known direction, avoiding wrapping addition. */
    if (input.len && out->cap) {
        uintptr_t a = (uintptr_t)input.ptr, b = (uintptr_t)out->ptr;
        if ((a >= b && a - b < (uint64_t)out->cap) ||
            (a < b && b - a < (uint64_t)input.len)) return 1;
    }
    yv_vec_reserve(out, 1, limit, line, col);
    if (limit) memset(out->ptr, 0, (size_t)limit);
    return 0;
}
static int yv_native_publish_output(yv_vec *out, int64_t limit, int32_t status,
                                    uint64_t actual, int64_t *written, int64_t *code) {
    if (status) { *code = status; return 2; }
    if (actual > (uint64_t)limit) return 3;
    out->len = (int64_t)actual;
    *written = out->len;
    return 0;
}
static int yv_native_transform(yv_native_transform_fn call, yv_vec input,
                               yv_vec *out, int64_t limit, int64_t *written,
                               int64_t *code, uint32_t line, uint32_t col) {
    int prepared = yv_native_prepare_output(input, out, limit, line, col);
    if (prepared) return prepared;
    uint8_t empty_in = 0, empty_out = 0;
    const uint8_t *src = input.len ? input.ptr : &empty_in;
    uint8_t *dst = limit ? out->ptr : &empty_out;
    uint64_t actual = UINT64_MAX;
    int32_t status = call(src, (uint64_t)input.len, dst, (uint64_t)limit, &actual);
    return yv_native_publish_output(out, limit, status, actual, written, code);
}

/* The generator ties the three checked literal names to one immutable
 * descriptor. No external lookup, mutable registry or user-visible pointer.
 * A non-null state left on failure must already be destroyable by this group. */
typedef struct {
    int32_t (*open)(const uint8_t *, uint64_t, void **);
    int32_t (*apply)(void *, const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *);
    void (*drop)(void *);
} yv_native_resource_ops;
typedef struct {
    void *state;
    const yv_native_resource_ops *ops;
} yv_native_resource;
static void yv_native_resource_drop(yv_native_resource *resource) {
    yv_native_resource old = *resource;
    *resource = (yv_native_resource){0};
    if (old.state) old.ops->drop(old.state);
}
static int yv_native_resource_open(const yv_native_resource_ops *group, yv_vec input,
                                    bool *has, yv_native_resource *slot, int64_t *code,
                                    uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (*has) return 4;
    if (input.len < 0 || input.len > 16777216) return 1;
    uint8_t empty = 0;
    void *state = NULL;
    int32_t status = group->open(input.len ? input.ptr : &empty, (uint64_t)input.len, &state);
    if (status) {
        if (state) group->drop(state);
        *code = status;
        return 2;
    }
    if (!state) return 4;
    *slot = (yv_native_resource){state, group};
    *has = true;
    return 0;
}
static int yv_native_resource_apply(const yv_native_resource_ops *group, yv_native_resource *resource,
                                    yv_vec input, yv_vec *out, int64_t limit, int64_t *written,
                                    int64_t *code, uint32_t line, uint32_t col) {
    out->len = 0;
    if (!resource->state || resource->ops != group) return 4;
    int prepared = yv_native_prepare_output(input, out, limit, line, col);
    if (prepared) return prepared;
    uint8_t empty_in = 0, empty_out = 0;
    const uint8_t *src = input.len ? input.ptr : &empty_in;
    uint8_t *dst = limit ? out->ptr : &empty_out;
    uint64_t actual = UINT64_MAX;
    int32_t status = group->apply(resource->state, src, (uint64_t)input.len, dst,
                                  (uint64_t)limit, &actual);
    return yv_native_publish_output(out, limit, status, actual, written, code);
}

/* `v[a..b]`: a view of elements `a` up to (not including) `b`; it owns nothing. */
static yv_vec yv_vec_slice(yv_vec v, int64_t a, int64_t b, int64_t elem, uint32_t line, uint32_t col) {
    if (a < 0 || b < a || b > v.len) yv_panic("P-INDEX", "slice bounds out of range", line, col);
    yv_vec s = {v.ptr ? (char *)v.ptr + a * elem : NULL, b - a, b - a};
    return s;
}

/* `s[a..b]` on text: bytes `a` up to `b`; both ends must fall on character boundaries (S3). */
static yv_str yv_str_slice(yv_str s, int64_t a, int64_t b, uint32_t line, uint32_t col) {
    if (a < 0 || b < a || (uint64_t)b > (uint64_t)s.len) yv_panic("P-INDEX", "slice bounds out of range", line, col);
    if ((a < (int64_t)s.len && ((unsigned char)s.ptr[a] & 0xC0) == 0x80) ||
        (b < (int64_t)s.len && ((unsigned char)s.ptr[b] & 0xC0) == 0x80)) {
        yv_panic("P-STR-BOUNDARY", "a text slice must start and end on character boundaries", line, col);
    }
    yv_str r = {s.ptr + a, (size_t)(b - a)};
    return r;
}

/* An empty vector with room for exactly `n` elements (vector literals, clones). */
static yv_vec yv_vec_with_cap(int64_t elem, int64_t n, uint32_t line, uint32_t col) {
    yv_vec v = {0};
    if (n > 0) {
        v.cap = 0;
        yv_grow(&v.ptr, &v.cap, elem, n, line, col);
    }
    return v;
}

static void yv_vec_free(yv_vec *v) {
    if (v->ptr) {
        YV_COUNT_FREE();
        free(v->ptr);
    }
    v->ptr = NULL;
    v->len = v->cap = 0;
}

/* An Id contains no address. Both Arena identities and reused-slot generations
 * are nonwrapping, so dropping an Arena or reusing a slot cannot revive an Id. */
typedef struct { uint64_t arena, slot, generation; } yv_id;
typedef struct { uint64_t generation; int64_t next; bool live; } yv_arena_slot;
typedef struct {
    yv_vec slots;
    uint64_t identity;
    int64_t free_head, len;
} yv_arena;

static uint64_t yv_arena_identity_counter = 0;

static yv_arena yv_arena_new(uint32_t line, uint32_t col) {
    uint64_t old = __atomic_load_n(&yv_arena_identity_counter, __ATOMIC_RELAXED);
    for (;;) {
        if (old == UINT64_MAX) yv_capacity_overflow(line, col);
        if (__atomic_compare_exchange_n(&yv_arena_identity_counter, &old, old + 1, false,
                                        __ATOMIC_RELAXED, __ATOMIC_RELAXED)) break;
    }
    yv_arena a = {0};
    a.identity = old + 1;
    a.free_head = -1;
    return a;
}

static int yv_id_cmp(yv_id a, yv_id b) {
    if (a.arena != b.arena) return a.arena < b.arena ? -1 : 1;
    if (a.slot != b.slot) return a.slot < b.slot ? -1 : 1;
    return a.generation < b.generation ? -1 : a.generation > b.generation;
}

static bool yv_id_eq(yv_id a, yv_id b) { return yv_id_cmp(a, b) == 0; }
static int yv_cmp_id(const void *a, const void *b) { return yv_id_cmp(*(const yv_id *)a, *(const yv_id *)b); }

/* The compiler emits a typed entry with this header as its first member. */
static yv_arena_slot *yv_arena_entry(const yv_arena *a, int64_t stride, uint64_t slot) {
    return (yv_arena_slot *)((char *)a->slots.ptr + (int64_t)slot * stride);
}

static yv_id yv_arena_add_slot(yv_arena *a, int64_t stride, uint32_t line, uint32_t col) {
    int64_t live;
    if (__builtin_add_overflow(a->len, (int64_t)1, &live)) yv_capacity_overflow(line, col);
    yv_arena_slot *s;
    uint64_t index;
    if (a->free_head >= 0) {
        index = (uint64_t)a->free_head;
        s = yv_arena_entry(a, stride, index);
        if (s->generation == UINT64_MAX) yv_capacity_overflow(line, col);
        a->free_head = s->next;
        s->generation++;
    } else {
        index = (uint64_t)a->slots.len;
        s = (yv_arena_slot *)yv_vec_push_slot(&a->slots, stride, line, col);
        s->generation = 1;
    }
    s->next = -1;
    s->live = true;
    a->len = live;
    yv_id id = {a->identity, index, s->generation};
    return id;
}

static yv_arena_slot *yv_arena_get(const yv_arena *a, yv_id id, int64_t stride, uint32_t line, uint32_t col) {
    if (id.arena != a->identity) yv_panic("P-ARENA-ID", "Id belongs to another Arena", line, col);
    if (id.slot >= (uint64_t)a->slots.len) return NULL;
    yv_arena_slot *s = yv_arena_entry(a, stride, id.slot);
    return s->live && s->generation == id.generation ? s : NULL;
}

static yv_arena_slot *yv_arena_remove(yv_arena *a, yv_id id, int64_t stride, uint32_t line, uint32_t col) {
    yv_arena_slot *s = yv_arena_get(a, id, stride, line, col);
    if (!s) return NULL;
    s->live = false;
    s->next = a->free_head;
    a->free_head = (int64_t)id.slot;
    a->len--;
    return s;
}

static void yv_arena_free(yv_arena *a) {
    yv_vec_free(&a->slots);
    memset(a, 0, sizeof(*a));
}

/* A ring buffer: removing from either end never shifts the remaining elements. */
typedef struct {
    void *ptr;
    int64_t len, cap, head;
} yv_deque;

static int64_t yv_deque_index(const yv_deque *d, int64_t logical) {
    /* Avoid head + logical overflowing even when a capacity approaches PTRDIFF_MAX. */
    int64_t tail = d->cap - d->head;
    return logical < tail ? d->head + logical : logical - tail;
}

static void *yv_deque_slot(const yv_deque *d, int64_t elem, int64_t logical) {
    return (char *)d->ptr + yv_deque_index(d, logical) * elem;
}

static void yv_deque_reserve(yv_deque *d, int64_t elem, int64_t need, uint32_t line, uint32_t col) {
    if (need < 0) yv_capacity_overflow(line, col);
    if (need <= d->cap) return;
    void *fresh = NULL;
    int64_t cap = 0;
    /* yv_grow validates both multiplication and PTRDIFF_MAX before allocating. */
    yv_grow(&fresh, &cap, elem, need, line, col);
    if (d->len) {
        int64_t first = d->cap - d->head;
        if (first > d->len) first = d->len;
        memcpy(fresh, (char *)d->ptr + d->head * elem, (size_t)first * (size_t)elem);
        if (first < d->len) memcpy((char *)fresh + first * elem, d->ptr, (size_t)(d->len - first) * (size_t)elem);
    }
    if (d->ptr) { YV_COUNT_FREE(); free(d->ptr); }
    d->ptr = fresh;
    d->cap = cap;
    d->head = 0;
}

static void *yv_deque_push_slot(yv_deque *d, int64_t elem, bool front, uint32_t line, uint32_t col) {
    int64_t need;
    if (__builtin_add_overflow(d->len, (int64_t)1, &need)) yv_capacity_overflow(line, col);
    yv_deque_reserve(d, elem, need, line, col);
    if (front) d->head = d->head ? d->head - 1 : d->cap - 1;
    void *slot = yv_deque_slot(d, elem, front ? 0 : d->len);
    d->len = need;
    return slot;
}

static bool yv_deque_pop(yv_deque *d, int64_t elem, bool front, void *out) {
    if (!d->len) return false;
    void *slot = yv_deque_slot(d, elem, front ? 0 : d->len - 1);
    memcpy(out, slot, (size_t)elem);
    memset(slot, 0, (size_t)elem);
    d->len--;
    if (!d->len) d->head = 0;
    else if (front) d->head = d->head == d->cap - 1 ? 0 : d->head + 1;
    return true;
}

static void yv_deque_free(yv_deque *d) {
    if (d->ptr) { YV_COUNT_FREE(); free(d->ptr); }
    memset(d, 0, sizeof(*d));
}

/* ---- Box[T]: one heap block; NULL is an empty (moved-out) box. ---- */
static void *yv_box_alloc(size_t size, uint32_t line, uint32_t col) {
    void *p = malloc(size ? size : 1);
    if (p == NULL) yv_panic("P-OOM", "out of memory", line, col);
    YV_COUNT_ALLOC();
    return p;
}

static void yv_box_free(void *p) {
    if (p) {
        YV_COUNT_FREE();
        free(p);
    }
}

/* Box contents that run no user code when dropped are released from a per-thread worklist
 * instead of recursively, so a long chain or a deep tree of boxes needs no stack depth. The
 * release order is unobservable because no user `drop` runs (the compiler checks this). */
typedef struct { void *p; void (*drop)(void *); } yv_released;
static _Thread_local yv_released *yv_release_items = NULL;
static _Thread_local size_t yv_release_len = 0, yv_release_cap = 0;
static _Thread_local bool yv_releasing = false;

static void yv_box_release(void *p, void (*drop)(void *)) {
    if (yv_release_len == yv_release_cap) {
        size_t ncap = yv_release_cap ? yv_release_cap * 2 : 64;
        yv_released *items = (yv_released *)realloc(yv_release_items, ncap * sizeof *items);
        if (items == NULL) yv_panic("P-OOM", "out of memory", 0, 0);
        yv_release_items = items;
        yv_release_cap = ncap;
    }
    yv_release_items[yv_release_len++] = (yv_released){p, drop};
    if (yv_releasing) return;
    yv_releasing = true;
    while (yv_release_len > 0) {
        yv_released r = yv_release_items[--yv_release_len];
        r.drop(r.p);
        yv_box_free(r.p);
    }
    yv_releasing = false;
}

/* The worklist buffer of a finishing thread. */
static void yv_release_done(void) {
    free(yv_release_items);
    yv_release_items = NULL;
    yv_release_len = yv_release_cap = 0;
}

/* ---- Map[K, V]: insertion-ordered hash map. ----
 * Entries live in `ents` in insertion order; the generated per-type entry struct starts with a
 * `bool live` flag. A removed entry stays (not live) until the next rebuild and keeps its slot,
 * so lookups probe past it. `slots` is an open-addressing table of entry index + 1 (0 = empty)
 * whose size is a power of two kept at least twice the entry count, so probing always ends.
 * All-zero is an empty map. The generated code supplies hashing and key comparison. */

typedef struct {
    yv_vec ents;
    int64_t live;
    int64_t *slots;
    int64_t nslots;
} yv_map;

/* splitmix64 finalizer */
static inline uint64_t yv_hash_u64(uint64_t x) {
    x ^= x >> 30;
    x *= 0xbf58476d1ce4e5b9ULL;
    x ^= x >> 27;
    x *= 0x94d049bb133111ebULL;
    x ^= x >> 31;
    return x;
}

/* FNV-1a, finalized; `String` and `str` keys hash their UTF-8 bytes the same way. */
static inline uint64_t yv_hash_bytes(const uint8_t *p, size_t n) {
    uint64_t h = 0xcbf29ce484222325ULL;
    for (size_t i = 0; i < n; i++) {
        h ^= p[i];
        h *= 0x100000001b3ULL;
    }
    return yv_hash_u64(h);
}

/* The slot table size for `entries` entries: a power of two, at least 4 * entries + 4. */
static int64_t yv_map_slot_count(int64_t entries, uint32_t line, uint32_t col) {
    int64_t want, n = 8;
    if (__builtin_mul_overflow(entries, (int64_t)4, &want) || __builtin_add_overflow(want, (int64_t)4, &want)) {
        yv_capacity_overflow(line, col);
    }
    while (n < want) {
        if (__builtin_mul_overflow(n, (int64_t)2, &n)) yv_capacity_overflow(line, col);
    }
    return n;
}

/* Replaces the slot table with an empty one of `n` slots. */
static void yv_map_slots_reset(yv_map *m, int64_t n, uint32_t line, uint32_t col) {
    if (m->slots) {
        YV_COUNT_FREE();
        free(m->slots);
        m->slots = NULL;
        m->nslots = 0;
    }
    if ((uint64_t)n > (uint64_t)(PTRDIFF_MAX / (int64_t)sizeof(int64_t))) yv_capacity_overflow(line, col);
    int64_t *s = (int64_t *)calloc((size_t)n, sizeof(int64_t));
    if (s == NULL) yv_panic("P-OOM", "out of memory", line, col);
    YV_COUNT_ALLOC();
    m->slots = s;
    m->nslots = n;
}

/* Records entry `idx` (whose key hashes to `h`) in the first free slot of its probe sequence. */
static void yv_map_slot_put(yv_map *m, uint64_t h, int64_t idx) {
    uint64_t mask = (uint64_t)m->nslots - 1, i = h & mask;
    while (m->slots[i] != 0) i = (i + 1) & mask;
    m->slots[i] = idx + 1;
}

/* Frees the storage; the entries' contents must already be dropped. */
static void yv_map_free(yv_map *m) {
    yv_vec_free(&m->ents);
    if (m->slots) {
        YV_COUNT_FREE();
        free(m->slots);
    }
    m->slots = NULL;
    m->nslots = 0;
    m->live = 0;
}

/* `os.exit(code)`: output is flushed; nothing else is cleaned up (V11). */
YV_NORETURN static void yv_os_exit(int64_t code) {
    /* Stop other writers from appending between this flush and process exit. */
    yv_out_lock();
    yv_flush();
    yv_exit_process((int)code);
    YV_UNREACHABLE();
}

/* ---- Views into text. The results point into the original bytes; nothing is copied. ---- */

static inline bool yv_is_space(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f'; }

/* ASCII whitespace removed from both ends. */
static yv_str yv_str_trim(yv_str s) {
    size_t a = 0, b = s.len;
    while (a < b && yv_is_space(s.ptr[a])) a++;
    while (b > a && yv_is_space(s.ptr[b - 1])) b--;
    yv_str r = {s.ptr + a, b - a};
    return r;
}

static void yv_push_view(yv_vec *v, const char *p, size_t n, uint32_t line, uint32_t col) {
    yv_str piece = {p, n};
    *(yv_str *)yv_vec_push_slot(v, (int64_t)sizeof(yv_str), line, col) = piece;
}

/* Maximal runs of non-whitespace. */
static yv_vec yv_str_fields(yv_str s, uint32_t line, uint32_t col) {
    yv_vec v = {0};
    size_t i = 0;
    while (i < s.len) {
        while (i < s.len && yv_is_space(s.ptr[i])) i++;
        size_t start = i;
        while (i < s.len && !yv_is_space(s.ptr[i])) i++;
        if (i > start) yv_push_view(&v, s.ptr + start, i - start, line, col);
    }
    return v;
}

/* Lines without their `\n` (and a `\r` before it); a final newline does not start a new line. */
static yv_vec yv_str_lines(yv_str s, uint32_t line, uint32_t col) {
    yv_vec v = {0};
    size_t start = 0;
    for (size_t i = 0; i < s.len; i++) {
        if (s.ptr[i] == '\n') {
            size_t end = (i > start && s.ptr[i - 1] == '\r') ? i - 1 : i;
            yv_push_view(&v, s.ptr + start, end - start, line, col);
            start = i + 1;
        }
    }
    if (start < s.len) yv_push_view(&v, s.ptr + start, s.len - start, line, col);
    return v;
}

/* ---- Output targets: printing writes to a file descriptor, `format` appends to a String. ---- */

typedef struct {
    int fd;
    yv_string *buf;
    uint32_t line, col;
} yv_out;

static void yv_out_bytes(const yv_out *o, const char *p, size_t n) {
    if (o->buf) {
        yv_str t = {p, n};
        yv_string_push(o->buf, t, o->line, o->col);
    } else {
        yv_write(o->fd, p, n);
    }
}

static void yv_out_u64(const yv_out *o, uint64_t v) {
    char buf[20];
    size_t i = sizeof buf;
    do {
        buf[--i] = (char)('0' + v % 10);
        v /= 10;
    } while (v != 0);
    yv_out_bytes(o, buf + i, sizeof buf - i);
}

static void yv_out_i64(const yv_out *o, int64_t v) {
    if (v < 0) {
        yv_out_bytes(o, "-", 1);
        yv_out_u64(o, (uint64_t)0 - (uint64_t)v);
    } else {
        yv_out_u64(o, (uint64_t)v);
    }
}

static void yv_out_bool(const yv_out *o, bool b) {
    if (b) yv_out_bytes(o, "true", 4);
    else yv_out_bytes(o, "false", 5);
}

static void yv_out_str(const yv_out *o, yv_str s) { yv_out_bytes(o, s.ptr, s.len); }

/* Floats print as the shortest decimal that reads back as the same value, always with a `.`
 * or an exponent so they cannot be mistaken for integers. Exponents from -7 to 20 print in
 * fixed notation (10.0, 0.001, 1e-7 is 0.0000001), others as `1e21`, `1.5e-8`; also -0.0,
 * inf, -inf, NaN. */
static void yv_out_float(const yv_out *o, double v, bool single) {
    if (v != v) {
        yv_out_bytes(o, "NaN", 3);
        return;
    }
    if (isinf(v)) {
        if (v < 0) yv_out_bytes(o, "-inf", 4);
        else yv_out_bytes(o, "inf", 3);
        return;
    }
    char sci[48], buf[400];
    int p = 1;
    for (; p <= 17; p++) {
        snprintf(sci, sizeof sci, "%.*e", p - 1, v);
        if (single ? strtof(sci, NULL) == (float)v : strtod(sci, NULL) == v) break;
    }
    char *e = strchr(sci, 'e');
    int exp = e ? atoi(e + 1) : 0;
    int n;
    if (exp >= -7 && exp < 21) {
        int decimals = p - 1 - exp;
        n = snprintf(buf, sizeof buf, "%.*f", decimals > 0 ? decimals : 0, v);
        if (n < 0) n = 0;
        yv_out_bytes(o, buf, (size_t)n);
        if (strchr(buf, '.') == NULL) yv_out_bytes(o, ".0", 2);
        return;
    }
    /* `1.5e-08` becomes `1.5e-8`. */
    n = e ? (int)(e - sci) : (int)strlen(sci);
    yv_out_bytes(o, sci, (size_t)n);
    n = snprintf(buf, sizeof buf, "e%d", exp);
    yv_out_bytes(o, buf, (size_t)(n > 0 ? n : 0));
}

static void yv_out_f64(const yv_out *o, double v) { yv_out_float(o, v, false); }
static void yv_out_f32(const yv_out *o, float v) { yv_out_float(o, (double)v, true); }

/* `${x:.N}`: exactly N digits after the point (rounded as by C `%.*f`); NaN and infinities
 * print as in `yv_out_float`. */
static void yv_out_fixed(const yv_out *o, double v, int digits) {
    if (v != v || isinf(v)) {
        yv_out_float(o, v, false);
        return;
    }
    char buf[400];
    int n = snprintf(buf, sizeof buf, "%.*f", digits, v);
    yv_out_bytes(o, buf, (size_t)(n > 0 ? n : 0));
}

/* `totalCmp` (stdlib contract §4): a total order over all bit patterns, from flipped-sign
 * unsigned keys. The result is an `Ordering` tag: Less 0, Equal 1, Greater 2. */
static inline uint32_t yv_f64_total_cmp(double a, double b) {
    uint64_t x, y;
    memcpy(&x, &a, sizeof x);
    memcpy(&y, &b, sizeof y);
    x = (x >> 63) ? ~x : (x | 0x8000000000000000ull);
    y = (y >> 63) ? ~y : (y | 0x8000000000000000ull);
    return x < y ? 0u : (x == y ? 1u : 2u);
}

static inline uint32_t yv_f32_total_cmp(float a, float b) {
    uint32_t x, y;
    memcpy(&x, &a, sizeof x);
    memcpy(&y, &b, sizeof y);
    x = (x >> 31) ? ~x : (x | 0x80000000u);
    y = (y >> 31) ? ~y : (y | 0x80000000u);
    return x < y ? 0u : (x == y ? 1u : 2u);
}

/* Float to integer: truncates toward zero; NaN, infinities and values outside the target's
 * range panic (semantic table §7). The bounds are exclusive and exactly representable. */
#define YV_F2I(S, T, LOW_OK, HIGH)                                                             \
    static inline T yv_f2i_##S(double x, uint32_t line, uint32_t col) {                        \
        if (!((LOW_OK) && x < (HIGH)))                                                         \
            yv_panic("P-FLOAT-CONVERT", "float value is NaN, infinite or out of range for " #S, line, col); \
        return (T)x;                                                                           \
    }
YV_F2I(i8, int8_t, x > -129.0, 128.0)
YV_F2I(i16, int16_t, x > -32769.0, 32768.0)
YV_F2I(i32, int32_t, x > -2147483649.0, 2147483648.0)
YV_F2I(i64, int64_t, x >= -9223372036854775808.0, 9223372036854775808.0)
YV_F2I(u8, uint8_t, x > -1.0, 256.0)
YV_F2I(u16, uint16_t, x > -1.0, 65536.0)
YV_F2I(u32, uint32_t, x > -1.0, 4294967296.0)
YV_F2I(u64, uint64_t, x > -1.0, 18446744073709551616.0)

/* ---- Text queries and conversions (stdlib contract §2). ---- */

/* Byte offset of the first occurrence of `t` in `s`, or -1. */
static int64_t yv_str_find(yv_str s, yv_str t) {
    if (t.len == 0) return 0;
    if (t.len > s.len) return -1;
    /* Search only legal candidate starts. A one-byte ASCII separator is
     * especially common for line and field cursors. Keep explicit lengths
     * throughout: both the needle and the haystack may contain NUL. */
    if (t.len == 1) {
        const char *hit = (const char *)memchr(s.ptr, t.ptr[0], s.len);
        return hit ? (int64_t)(hit - s.ptr) : -1;
    }
    size_t end = s.len - t.len + 1;
    for (size_t i = 0; i < end;) {
        const char *hit = (const char *)memchr(s.ptr + i, t.ptr[0], end - i);
        if (!hit) break;
        i = (size_t)(hit - s.ptr);
        if (memcmp(hit + 1, t.ptr + 1, t.len - 1) == 0) return (int64_t)i;
        i++;
    }
    return -1;
}

static bool yv_str_starts(yv_str s, yv_str t) { return t.len <= s.len && (t.len == 0 || memcmp(s.ptr, t.ptr, t.len) == 0); }

static bool yv_str_ends(yv_str s, yv_str t) {
    return t.len <= s.len && (t.len == 0 || memcmp(s.ptr + s.len - t.len, t.ptr, t.len) == 0);
}

/* Pieces between occurrences of `sep` (empty pieces kept); an empty `sep` gives the whole text. */
static yv_vec yv_str_split(yv_str s, yv_str sep, uint32_t line, uint32_t col) {
    yv_vec v = {0};
    if (sep.len == 0) {
        yv_push_view(&v, s.ptr, s.len, line, col);
        return v;
    }
    size_t start = 0;
    while (start < s.len) {
        yv_str tail = {s.ptr + start, s.len - start};
        int64_t found = yv_str_find(tail, sep);
        if (found < 0) break;
        yv_push_view(&v, tail.ptr, (size_t)found, line, col);
        start += (size_t)found + sep.len;
    }
    yv_push_view(&v, s.ptr + start, s.len - start, line, col);
    return v;
}

/* ASCII letters changed; every other byte (including non-ASCII UTF-8) is kept as it is. */
static yv_string yv_str_case(yv_str s, bool upper, uint32_t line, uint32_t col) {
    yv_string r = yv_string_from(s, line, col);
    for (int64_t i = 0; i < r.len; i++) {
        char c = r.ptr[i];
        if (upper && c >= 'a' && c <= 'z') r.ptr[i] = (char)(c - 32);
        if (!upper && c >= 'A' && c <= 'Z') r.ptr[i] = (char)(c + 32);
    }
    return r;
}

/* An optional sign followed by decimal digits, nothing else; false when out of `int` range. */
static bool yv_str_parse_int(yv_str s, int64_t *out) {
    size_t i = 0;
    bool neg = false;
    if (i < s.len && (s.ptr[i] == '+' || s.ptr[i] == '-')) {
        neg = s.ptr[i] == '-';
        i++;
    }
    if (i == s.len) return false;
    uint64_t v = 0, limit = neg ? (uint64_t)INT64_MAX + 1 : (uint64_t)INT64_MAX;
    for (; i < s.len; i++) {
        char c = s.ptr[i];
        if (c < '0' || c > '9') return false;
        uint64_t d = (uint64_t)(c - '0');
        if (v > (limit - d) / 10) return false;
        v = v * 10 + d;
    }
    *out = neg ? (int64_t)((uint64_t)0 - v) : (int64_t)v;
    return true;
}

/* `s.parseFloat()`: decimal notation only (digits, `.`, sign, exponent), the whole text. */
static bool yv_str_parse_float(yv_str s, double *out) {
    char buf[400];
    if (s.len == 0 || s.len >= sizeof buf) return false;
    for (size_t i = 0; i < s.len; i++) {
        char c = s.ptr[i];
        if (!((c >= '0' && c <= '9') || c == '.' || c == '-' || c == '+' || c == 'e' || c == 'E')) return false;
        buf[i] = c;
    }
    buf[s.len] = 0;
    char *end = NULL;
    double v = strtod(buf, &end);
    if (end != buf + s.len) return false;
    *out = v;
    return true;
}

/* -1 for valid UTF-8, otherwise the offset of the first invalid (or truncated) sequence. */
static int64_t yv_utf8_check(const char *p, size_t n) {
    const unsigned char *s = (const unsigned char *)p;
    size_t i = 0;
    while (i < n) {
        unsigned char c = s[i];
        size_t len;
        uint32_t min, cp;
        if (c < 0x80) {
            i++;
            continue;
        } else if ((c & 0xE0) == 0xC0) {
            len = 2, min = 0x80, cp = c & 0x1F;
        } else if ((c & 0xF0) == 0xE0) {
            len = 3, min = 0x800, cp = c & 0x0F;
        } else if ((c & 0xF8) == 0xF0) {
            len = 4, min = 0x10000, cp = c & 0x07;
        } else {
            return (int64_t)i;
        }
        if (i + len > n) return (int64_t)i;
        for (size_t k = 1; k < len; k++) {
            if ((s[i + k] & 0xC0) != 0x80) return (int64_t)i;
            cp = (cp << 6) | (s[i + k] & 0x3F);
        }
        if (cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return (int64_t)i;
        i += len;
    }
    return -1;
}

/* The caller exclusively borrows an owning byte vector; out is a separate,
 * zero-initialized result slot. Failure must not touch either slot. */
static int64_t yv_try_take_utf8(yv_vec *bytes, yv_string *out) {
    int64_t bad = yv_utf8_check(bytes->ptr ? (const char *)bytes->ptr : "", (size_t)bytes->len);
    if (bad >= 0) return bad;
    *out = (yv_string){ (char *)bytes->ptr, bytes->len, bytes->cap };
    *bytes = (yv_vec){0};
    return -1;
}

/* ---- Stable sorting (stdlib contract §4): merge sort with a temporary buffer. ---- */

typedef int (*yv_cmp_fn)(const void *, const void *);
/* A comparison with a context (the captured values of a `sortBy` closure). */
typedef int (*yv_cmp_ctx_fn)(void *, const void *, const void *);

/* Heap owns its elements and its comparator environment. Comparator results choose only
 * which in-bounds slots to exchange; every iteration moves strictly up/down the tree, so
 * inconsistent comparators cannot loop forever or duplicate/drop elements. */
typedef struct {
    yv_vec elems;
    void *ctx;
    yv_cmp_ctx_fn cmp;
    void (*drop_ctx)(void *);
} yv_heap;

static void yv_heap_swap(char *a, char *b, size_t elem) {
    for (size_t i = 0; i < elem; i++) { char c = a[i]; a[i] = b[i]; b[i] = c; }
}

static void yv_heap_sift_up(yv_heap *h, int64_t elem) {
    int64_t child = h->elems.len - 1;
    char *p = (char *)h->elems.ptr;
    while (child > 0) {
        int64_t parent = (child - 1) / 2;
        if (h->cmp(h->ctx, p + child * elem, p + parent * elem) >= 0) break;
        yv_heap_swap(p + child * elem, p + parent * elem, (size_t)elem);
        child = parent;
    }
}

static bool yv_heap_pop(yv_heap *h, int64_t elem, void *out) {
    int64_t n = h->elems.len;
    if (!n) return false;
    char *p = (char *)h->elems.ptr;
    memcpy(out, p, (size_t)elem);
    n--;
    if (n) memcpy(p, p + n * elem, (size_t)elem);
    memset(p + n * elem, 0, (size_t)elem);
    h->elems.len = n;
    int64_t parent = 0;
    /* parent < n / 2 is the exact condition for an existing left child; multiplication
     * below is bounded by n, including when n is close to the capacity limit. */
    while (parent < n / 2) {
        int64_t child = parent * 2 + 1;
        if (child + 1 < n && h->cmp(h->ctx, p + (child + 1) * elem, p + child * elem) < 0) child++;
        if (h->cmp(h->ctx, p + child * elem, p + parent * elem) >= 0) break;
        yv_heap_swap(p + child * elem, p + parent * elem, (size_t)elem);
        parent = child;
    }
    return true;
}

/* Only `cmp(x, y) < 0` ("x goes strictly before y") is asked, so a comparison that breaks its
   contract gives a wrong order but never touches memory outside the vector (K3). */
static void yv_sort_ctx(yv_vec *v, size_t elem, yv_cmp_ctx_fn cmp, void *ctx, uint32_t line, uint32_t col) {
    int64_t n = v->len;
    if (n < 2) return;
    size_t bytes;
    if (__builtin_mul_overflow((size_t)n, elem, &bytes)) yv_capacity_overflow(line, col);
    char *tmp = (char *)malloc(bytes);
    if (tmp == NULL) yv_panic("P-OOM", "out of memory", line, col);
    YV_COUNT_ALLOC();
    char *a = (char *)v->ptr, *src = a, *dst = tmp;
    for (int64_t width = 1; width < n; width *= 2) {
        for (int64_t lo = 0; lo < n; lo += 2 * width) {
            int64_t mid = lo + width < n ? lo + width : n, hi = lo + 2 * width < n ? lo + 2 * width : n;
            int64_t i = lo, j = mid, k = lo;
            while (i < mid && j < hi) {
                /* Ties keep the left element first: the sort is stable. */
                if (cmp(ctx, src + (size_t)j * elem, src + (size_t)i * elem) < 0) memcpy(dst + (size_t)k++ * elem, src + (size_t)j++ * elem, elem);
                else memcpy(dst + (size_t)k++ * elem, src + (size_t)i++ * elem, elem);
            }
            while (i < mid) memcpy(dst + (size_t)k++ * elem, src + (size_t)i++ * elem, elem);
            while (j < hi) memcpy(dst + (size_t)k++ * elem, src + (size_t)j++ * elem, elem);
        }
        char *t = src;
        src = dst;
        dst = t;
    }
    if (src != a) memcpy(a, src, bytes);
    YV_COUNT_FREE();
    free(tmp);
}

typedef struct { yv_cmp_fn cmp; } yv_cmp_box;

static int yv_cmp_unboxed(void *ctx, const void *a, const void *b) {
    return ((yv_cmp_box *)ctx)->cmp(a, b);
}

static void yv_sort(yv_vec *v, size_t elem, yv_cmp_fn cmp, uint32_t line, uint32_t col) {
    yv_cmp_box box = {cmp};
    yv_sort_ctx(v, elem, yv_cmp_unboxed, &box, line, col);
}

#define YV_CMP_INT(S, T)                                          \
    static int yv_cmp_##S(const void *a, const void *b) {         \
        T x = *(const T *)a, y = *(const T *)b;                   \
        return x < y ? -1 : (x > y ? 1 : 0);                      \
    }
YV_CMP_INT(i8, int8_t)
YV_CMP_INT(i16, int16_t)
YV_CMP_INT(i32, int32_t)
YV_CMP_INT(i64, int64_t)
YV_CMP_INT(u8, uint8_t)
YV_CMP_INT(u16, uint16_t)
YV_CMP_INT(u32, uint32_t)
YV_CMP_INT(u64, uint64_t)
static int yv_cmp_str(const void *a, const void *b) { return yv_str_cmp(*(const yv_str *)a, *(const yv_str *)b); }
static int yv_cmp_String(const void *a, const void *b) {
    return yv_str_cmp(yv_string_view((const yv_string *)a), yv_string_view((const yv_string *)b));
}

/* ---- Standard input, files and command-line arguments (stdlib contract §5). ----
 * 0 = success; otherwise the return value is one plus the error case index.
 * 1 = Utf8 (byte offset), 2 = Io (OS code), fs only: 3 = InvalidPath.
 * Limited reads add TooLarge and InvalidLimit (io: 3/4, fs: 4/5). */

/* Always probe for EOF at the exact limit. Add one only after bounding by the
 * scratch buffer size, so even INT64_MAX is valid and does not preallocate. */
static size_t yv_read_request(int64_t remaining, size_t capacity) {
    return remaining >= (int64_t)capacity ? capacity : (size_t)remaining + 1;
}

/* Each chunk fits in the 64 KiB scratch buffer. Reject excess before growing
 * the result, and clamp its geometric capacity to the caller's byte budget. */
static bool yv_read_append(yv_string *out, const char *src, size_t n, int64_t max_bytes,
                           uint32_t line, uint32_t col) {
    if ((int64_t)n > max_bytes - out->len) return false;
    int64_t need = out->len + (int64_t)n;
    yv_grow_capped((void **)&out->ptr, &out->cap, 1, need, max_bytes, line, col);
    memcpy(out->ptr + out->len, src, n);
    out->len = need;
    return true;
}

static char yv_in_buf[65536];
static size_t yv_in_pos = 0, yv_in_len = 0;
static bool yv_in_eof = false;

/* Refills the stdin buffer while the caller holds the input lock; false at end
 * of input. The only nested I/O lock order is input -> output. A system error
 * is reported through `*err`. */
static bool yv_in_fill(size_t request, int64_t *err) {
    if (yv_in_eof) return false;
    yv_flush(); /* a prompt written before reading must be visible */
#ifdef _WIN32
    DWORD got = 0;
    if (!ReadFile(GetStdHandle(STD_INPUT_HANDLE), yv_in_buf, (DWORD)request, &got, NULL)) {
        DWORD e = GetLastError();
        if (e == ERROR_BROKEN_PIPE) {
            yv_in_eof = true;
            return false;
        }
        *err = (int64_t)e;
        return false;
    }
    if (got == 0) {
        yv_in_eof = true;
        return false;
    }
    yv_in_pos = 0;
    yv_in_len = got;
    return true;
#else
    for (;;) {
        ssize_t got = read(0, yv_in_buf, request);
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) {
            *err = errno;
            return false;
        }
        if (got == 0) {
            yv_in_eof = true;
            return false;
        }
        yv_in_pos = 0;
        yv_in_len = (size_t)got;
        return true;
    }
#endif
}

static int yv_utf8_status(const yv_string *s, int64_t *code) {
    int64_t bad = yv_utf8_check(s->ptr ? s->ptr : "", (size_t)s->len);
    if (bad < 0) return 0;
    *code = bad;
    return 1;
}

/* A failed size check consumes the prefix but leaves the probe and any
 * previous readLine lookahead buffered for the next stdin operation. */
static int yv_io_read_all_limited(int64_t max_bytes, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    if (max_bytes < 0) return 4;
    yv_in_lock();
    int64_t err = 0;
    for (;;) {
        int64_t remaining = max_bytes - out->len;
        if (yv_in_pos == yv_in_len && !yv_in_fill(yv_read_request(remaining, sizeof yv_in_buf), &err)) break;
        if (!yv_read_append(out, yv_in_buf + yv_in_pos, yv_in_len - yv_in_pos, max_bytes, line, col)) {
            yv_in_pos += (size_t)remaining;
            yv_in_unlock();
            yv_string_drop(out);
            return 3;
        }
        yv_in_pos = yv_in_len;
    }
    yv_in_unlock();
    if (err != 0) {
        *code = err;
        return 2;
    }
    return yv_utf8_status(out, code);
}

static int yv_io_read_all(yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    return yv_io_read_all_limited(INT64_MAX, out, code, line, col);
}

/* `io.readLine()`: the next line without its `\n` (or `\r\n`); `*has` is false at the end. */
static int yv_io_read_line(yv_string *out, bool *has, int64_t *code, uint32_t line, uint32_t col) {
    yv_in_lock();
    int64_t err = 0;
    *has = false;
    for (;;) {
        if (yv_in_pos == yv_in_len && !yv_in_fill(sizeof yv_in_buf, &err)) break;
        char *start = yv_in_buf + yv_in_pos;
        char *nl = (char *)memchr(start, '\n', yv_in_len - yv_in_pos);
        size_t n = nl ? (size_t)(nl - start) : yv_in_len - yv_in_pos;
        yv_str t = {start, n};
        yv_string_push(out, t, line, col);
        *has = true;
        yv_in_pos += n;
        if (nl) {
            yv_in_pos++;
            if (out->len > 0 && out->ptr[out->len - 1] == '\r') out->len--;
            break;
        }
    }
    yv_in_unlock();
    if (err != 0) {
        *code = err;
        return 2;
    }
    return yv_utf8_status(out, code);
}

/* Keep the normal growth/reuse path for records up to 2 MiB. A single
 * outlier should not pin its storage for the rest of a short-line stream.
 * Require two small rows so alternating short/long rows do not thrash.
 * Reallocating a live String is safe only under the exclusive inout loan.
 * Shrinking is optional: a failed realloc leaves the original data intact. */
static void yv_line_trim(yv_string *out, int64_t previous, bool has) {
    if (out->cap <= 2 * 1024 * 1024) return;
    if (!has) {
        yv_string_drop(out);
        return;
    }
    int64_t recent = previous > out->len ? previous : out->len;
    if (recent > out->cap / 16) return;
    /* recent <= cap/16 bounds both the doubling and the size_t cast. */
    int64_t keep = (int64_t)sizeof yv_in_buf;
    while (keep < recent * 2) keep *= 2;
    char *smaller = (char *)realloc(out->ptr, (size_t)keep);
    if (smaller != NULL) {
        out->ptr = smaller;
        out->cap = keep;
    }
}

/* `io.readLineInto(&buffer)`: the caller owns this String exclusively.
 * Reuse its capacity, but never expose partial input or invalid UTF-8,
 * including when the caller catches the error and keeps using the String.
 * The ordinary line reader still owns buffering, locking and validation. */
static int yv_io_read_line_into(yv_string *out, bool *has, int64_t *code, uint32_t line, uint32_t col) {
    int64_t previous = out->len;
    out->len = 0;
    int status = yv_io_read_line(out, has, code, line, col);
    if (status != 0) {
        out->len = 0;
        *has = false;
    }
    yv_line_trim(out, previous, *has);
    return status;
}

/* A NUL-terminated copy of a path (not counted as a program allocation); NULL if it has a NUL. */
static char *yv_path_copy(yv_str path, uint32_t line, uint32_t col) {
    if (path.len > 0 && memchr(path.ptr, 0, path.len) != NULL) return NULL;
    char *p = (char *)malloc(path.len + 1);
    if (p == NULL) yv_panic("P-OOM", "out of memory", line, col);
    if (path.len > 0) memcpy(p, path.ptr, path.len);
    p[path.len] = 0;
    return p;
}

#ifdef _WIN32
/* The UTF-16 form of a NUL-terminated UTF-8 path, or NULL. */
static wchar_t *yv_wide(const char *s) {
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, NULL, 0);
    if (n <= 0) return NULL;
    wchar_t *w = (wchar_t *)malloc((size_t)n * sizeof(wchar_t));
    if (w == NULL) return NULL;
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, w, n);
    return w;
}
#endif

/* Open exactly one regular file, refusing a final symlink/reparse point.
 * Keep the native handle opaque to Yavo. Sharing this path with the legacy
 * positional reader preserves its seek and validation rules. */
#ifdef _WIN32
typedef HANDLE yv_input_handle;
#else
typedef int yv_input_handle;
#endif

/* A project source path starts at cwd and consists of plain components.
 * Keep this check at the OS boundary, even when imports came from identifiers. */
static bool yv_project_source_path(yv_str path) {
    if (path.len < 6 || path.ptr[0] != '.' || path.ptr[1] != '/') return false;
    if (memcmp(path.ptr + path.len - 3, ".yv", 3) != 0) return false;
    int64_t start = 2;
    for (int64_t i = start; i <= path.len; ++i) {
        if (i == path.len || path.ptr[i] == '/') {
            int64_t n = i - start;
            if (!n || (i == path.len && n <= 3) ||
                (path.ptr[start] == '.' && (n == 1 || (n == 2 && path.ptr[start + 1] == '.'))))
                return false;
#ifdef _WIN32
            /* Win32 normalization would otherwise allow aliases like ".. ". */
            if (path.ptr[i - 1] == '.' || path.ptr[i - 1] == ' ') return false;
#endif
            start = i + 1;
        } else {
            unsigned char c = (unsigned char)path.ptr[i];
            if (c < 32 || c == 127 || c == ':' || c == '\\') return false;
        }
    }
    return true;
}

#ifdef _WIN32
/* Open one component at a time relative to the verified directory handle.
 * Attribute-only opens do not establish the sharing protection we need;
 * never look up a checked prefix again by path. */
typedef NTSTATUS (NTAPI *yv_nt_create_file)(PHANDLE, ACCESS_MASK, POBJECT_ATTRIBUTES,
    PIO_STATUS_BLOCK, PLARGE_INTEGER, ULONG, ULONG, ULONG, ULONG, PVOID, ULONG);
typedef ULONG (NTAPI *yv_nt_to_dos_error)(NTSTATUS);

static HANDLE yv_project_open_windows(wchar_t *path, int64_t *error) {
    HMODULE nt = GetModuleHandleW(L"ntdll.dll");
    yv_nt_create_file create = nt ? (yv_nt_create_file)GetProcAddress(nt, "NtCreateFile") : NULL;
    yv_nt_to_dos_error convert = nt ? (yv_nt_to_dos_error)GetProcAddress(nt, "RtlNtStatusToDosError") : NULL;
    if (!create || !convert) { *error = ERROR_CALL_NOT_IMPLEMENTED; return INVALID_HANDLE_VALUE; }
    HANDLE dir = CreateFileW(L".", FILE_TRAVERSE | FILE_READ_ATTRIBUTES | SYNCHRONIZE,
                             FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                             OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (dir == INVALID_HANDLE_VALUE) { *error = GetLastError(); return INVALID_HANDLE_VALUE; }
    wchar_t *part = path + 2;
    for (;;) {
        wchar_t *slash = wcschr(part, L'/');
        size_t bytes = (slash ? (size_t)(slash - part) : wcslen(part)) * sizeof *part;
        if (bytes > UINT16_MAX) {
            *error = ERROR_FILENAME_EXCED_RANGE;
            CloseHandle(dir);
            return INVALID_HANDLE_VALUE;
        }
        UNICODE_STRING name = {(USHORT)bytes, (USHORT)bytes, part};
        /* Every lookup is a single component. FILE_OPEN_REPARSE_POINT
         * opens the link itself for rejection below. Do not combine it with
         * the object manager's conflicting OBJ_DONT_REPARSE policy. */
        OBJECT_ATTRIBUTES attr = {.Length = sizeof attr, .RootDirectory = dir, .ObjectName = &name,
                                  .Attributes = OBJ_CASE_INSENSITIVE};
        IO_STATUS_BLOCK io;
        HANDLE next;
        /* NtCreateFile validates SYNCHRONIZE for synchronous opens before
         * generic rights are mapped. FILE_GENERIC_READ includes it explicitly. */
        ACCESS_MASK access = slash ? FILE_TRAVERSE | FILE_READ_ATTRIBUTES | SYNCHRONIZE : FILE_GENERIC_READ;
        ULONG options = FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT |
                        (slash ? FILE_DIRECTORY_FILE : FILE_NON_DIRECTORY_FILE);
        NTSTATUS status = create(&next, access, &attr, &io, NULL, 0, FILE_SHARE_READ,
                                 FILE_OPEN, options, NULL, 0);
        CloseHandle(dir);
        if (status < 0) { *error = convert(status); return INVALID_HANDLE_VALUE; }
        BY_HANDLE_FILE_INFORMATION info;
        if (!GetFileInformationByHandle(next, &info)) *error = GetLastError();
        else if (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) *error = ERROR_ACCESS_DENIED;
        if (*error) { CloseHandle(next); return INVALID_HANDLE_VALUE; }
        if (!slash) return next;
        dir = next;
        part = slash + 1;
    }
}
#else
/* Descend from a cwd descriptor. Never resolve a previously checked prefix
 * again by name, and apply the same no-follow rule to the leaf. */
static int yv_project_open(char *path, int flags) {
#if defined(O_SEARCH)
    const int search = O_SEARCH;
#elif defined(O_PATH)
    const int search = O_PATH;
#else
    const int search = O_RDONLY;
#endif
    const int directory_flags = search | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC;
    int dir = AT_FDCWD;
    char *part = path + 2;
    for (;;) {
        char *slash = strchr(part, '/');
        if (slash) *slash = 0;
        int next;
        do next = openat(dir, part, slash ? directory_flags : flags);
        while (next < 0 && errno == EINTR);
        int error = errno;
        if (dir != AT_FDCWD) (void)close(dir);
        if (next < 0) { errno = error; return -1; }
        if (!slash) return next;
        dir = next;
        part = slash + 1;
    }
}
#endif

static int yv_regular_open_mode(yv_str path, int64_t offset, yv_input_handle *out, int64_t *code,
                                uint32_t line, uint32_t col, bool project) {
    if (project && !yv_project_source_path(path)) return 3;
    char *p = yv_path_copy(path, line, col);
    if (p == NULL) return 3;
    int64_t err = 0;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (w == NULL) return 3;
    HANDLE h;
    if (project) h = yv_project_open_windows(w, &err);
    else {
        h = CreateFileW(w, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                        FILE_FLAG_OPEN_REPARSE_POINT, NULL);
        if (h == INVALID_HANDLE_VALUE) err = GetLastError();
    }
    DWORD open_error = (DWORD)err;
    free(w);
    if (h == INVALID_HANDLE_VALUE) {
        *code = (int64_t)open_error;
        return 2;
    }
    BY_HANDLE_FILE_INFORMATION info;
    LARGE_INTEGER pos;
    pos.QuadPart = offset;
    if (GetFileType(h) != FILE_TYPE_DISK) err = ERROR_INVALID_HANDLE;
    else if (!GetFileInformationByHandle(h, &info)) err = GetLastError();
    else if (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))
        err = ERROR_ACCESS_DENIED;
    else if (offset && !SetFilePointerEx(h, pos, NULL, FILE_BEGIN)) err = GetLastError();
    if (err) CloseHandle(h);
    else *out = h;
#else
    /* Refuse a replaced symlink and do not block opening a replaced FIFO. */
    int fd;
    int flags = O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY;
    if (project) fd = yv_project_open(p, flags);
    else do fd = open(p, flags); while (fd < 0 && errno == EINTR);
    int open_error = fd < 0 ? errno : 0;
    free(p);
    if (fd < 0) {
        *code = open_error;
        return 2;
    }
    /* A caller may have started with one of the standard streams closed.
     * Do not retain or expose that descriptor as an input handle. */
    if (fd <= STDERR_FILENO) {
        int moved;
        do moved = fcntl(fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
        while (moved < 0 && errno == EINTR);
        int move_error = moved < 0 ? errno : 0;
        (void)close(fd);
        if (moved < 0) { *code = move_error; return 2; }
        fd = moved;
    }
    struct stat st;
    if (fstat(fd, &st) < 0) err = errno;
    else if (!S_ISREG(st.st_mode)) err = EINVAL;
    else if ((int64_t)(off_t)offset != offset) err = EOVERFLOW;
    else if (offset && lseek(fd, (off_t)offset, SEEK_SET) == (off_t)-1) err = errno;
    if (err) (void)close(fd);
    else *out = fd;
#endif
    if (err) { *code = err; return 2; }
    return 0;
}

static int yv_regular_open(yv_str path, int64_t offset, yv_input_handle *out, int64_t *code,
                           uint32_t line, uint32_t col) {
    return yv_regular_open_mode(path, offset, out, code, line, col, false);
}

/* Return a nonempty complete UTF-8 prefix or EOF; callers advance by its
 * actual byte length. If a malformed sequence follows valid bytes, the next
 * call reports its absolute offset. A 4-byte minimum guarantees progress at
 * a valid code point. Each call opens its own regular file, with no snapshot
 * or protection against replacement of ancestor directories. */
static int yv_fs_read_text_chunk_mode(yv_str path, int64_t offset, int64_t max_bytes, yv_string *out,
                                      int64_t *code, uint32_t line, uint32_t col, bool project) {
    if (offset < 0 || max_bytes < 4) return 5;
    yv_input_handle fd;
    int status = yv_regular_open_mode(path, offset, &fd, code, line, col, project);
    if (status) return status;
    int64_t err = 0;
    int64_t limit = max_bytes < 65536 ? max_bytes : 65536;
    yv_grow_capped((void **)&out->ptr, &out->cap, 1, limit, limit, line, col);
    while (!err && out->len < limit) {
        size_t request = (size_t)(limit - out->len);
#ifdef _WIN32
        DWORD got = 0;
        if (!ReadFile(fd, out->ptr + out->len, (DWORD)request, &got, NULL)) {
            err = GetLastError();
            break;
        }
#else
        ssize_t got = read(fd, out->ptr + out->len, request);
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) {
            err = errno;
            break;
        }
#endif
        if (!got) break;
        out->len += (int64_t)got;
    }
#ifdef _WIN32
    if (!CloseHandle(fd) && !err) err = GetLastError();
    if (out->len > INT64_MAX - offset) err = ERROR_ARITHMETIC_OVERFLOW;
#else
    if (close(fd) < 0 && !err) err = errno;
    if (out->len > INT64_MAX - offset) err = EOVERFLOW;
#endif
    if (err) {
        yv_string_drop(out);
        *code = err;
        return 2;
    }
    int64_t bad = yv_utf8_check(out->ptr, (size_t)out->len);
    if (bad == 0) {
        yv_string_drop(out);
        *code = offset;
        return 1;
    }
    if (bad > 0) out->len = bad;
    return 0;
}

static int yv_fs_read_text_chunk(yv_str path, int64_t offset, int64_t max_bytes, yv_string *out,
                                 int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_read_text_chunk_mode(path, offset, max_bytes, out, code, line, col, false);
}

static int yv_fs_read_project_text_chunk(yv_str path, int64_t offset, int64_t max_bytes, yv_string *out,
                                         int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_read_text_chunk_mode(path, offset, max_bytes, out, code, line, col, true);
}

#if defined(__linux__) && defined(SYS_openat2) && defined(O_PATH)
/* Each operation borrows an explicitly opened directory.
 * Child slots start at -1. A live root is borrowed for the whole operation. */
typedef struct { int fd; } yv_dir_root;

static void yv_dir_close_root(yv_dir_root *root) {
    int fd = root->fd;
    root->fd = -1;
    if (fd >= 0) (void)close(fd); /* Linux: never retry close on EINTR. */
}

static int yv_dir_open_beneath(const yv_dir_root *root, yv_str rel, int flags) {
    char path[4096];
    if (!root || root->fd < 0) { errno = EBADF; return -1; }
    if (!rel.len || rel.len >= sizeof path) { errno = EINVAL; return -1; }
    size_t base = 0;
    for (size_t i = 0; i <= rel.len; ++i) {
        if (i < rel.len && rel.ptr[i] != '/') {
            if (!rel.ptr[i] || rel.ptr[i] == '\\' || rel.ptr[i] == ':') {
                errno = EINVAL; return -1;
            }
            continue;
        }
        size_t n = i - base;
        if (!n || (n == 1 && rel.ptr[base] == '.') ||
            (n == 2 && rel.ptr[base] == '.' && rel.ptr[base + 1] == '.')) {
            errno = EINVAL; return -1;
        }
        base = i + 1;
    }
    memcpy(path, rel.ptr, rel.len);
    path[rel.len] = 0;

    /* Linux open_how v0 layout, independent of the installed kernel headers. */
    enum { NO_XDEV = 0x01, NO_MAGICLINKS = 0x02,
           NO_SYMLINKS = 0x04, BENEATH = 0x08 };
    const struct { uint64_t flags, mode, resolve; } how = {
        (uint64_t)(flags | O_CLOEXEC), 0,
        BENEATH | NO_SYMLINKS | NO_MAGICLINKS | NO_XDEV
    };
    int fd;
    do fd = (int)syscall(SYS_openat2, root->fd, path, &how, sizeof how);
    while (fd < 0 && errno == EINTR);
    return fd; /* No fallback on ENOSYS, EINVAL, EXDEV or any other failure. */
}

/* Resolve an approved app/dependency directory once; no later path reopen.
 * out is a fresh slot. Returns 0 or errno. */
static int yv_dir_pin_child(const yv_dir_root *anchor, yv_str rel, yv_dir_root *out) {
    int fd = yv_dir_open_beneath(anchor, rel, O_PATH | O_DIRECTORY);
    if (fd < 0) return errno;
    out->fd = fd;
    return 0;
}

/* Fresh output slot. Reuses the runtime's limited-read status convention:
 * 1 invalid UTF-8 (byte offset), 2 OS/policy error (errno), 3 invalid path,
 * 4 too large, 5 invalid limit. Nothing is published until all checks pass. */
static int yv_dir_read_buffer(const yv_dir_root *root, yv_str rel, int64_t limit,
                             bool text_mode, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    if (limit < 0 || limit > (text_mode ? 2097152 : 16777216)) return 5;
    if (rel.len && memchr(rel.ptr, 0, rel.len)) return 3;
    /* Promoting fd 0 after open would race stdin reads. Yavo never closes
     * inherited stdin; also reject an already closed fd in a C caller. */
    int stdin_error = yv_dir_initial_stdin_error;
    if (!stdin_error) stdin_error = yv_dir_stdin_error();
    if (stdin_error) { *code = stdin_error; return 2; }
    int fd = yv_dir_open_beneath(root, rel, O_RDONLY | O_NOCTTY | O_NONBLOCK);
    if (fd < 0) { *code = errno; return 2; }

    yv_string text = {0};
    struct stat before, after;
    int error = 0, status = 0;
    if (fstat(fd, &before) < 0) error = errno;
    else if (!S_ISREG(before.st_mode) || before.st_nlink != 1) error = EINVAL;
    else if (before.st_size < 0 || before.st_size > limit) status = 4;

    char buf[8192];
    while (!error && !status) {
        ssize_t n = read(fd, buf, yv_read_request(limit - text.len, sizeof buf));
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) { error = errno; break; }
        if (!n) break;
        if (!yv_read_append(&text, buf, (size_t)n, limit, line, col)) status = 4;
    }
    if (!error && !status) {
        if (fstat(fd, &after) < 0) error = errno;
        else if (before.st_size != text.len || after.st_size != before.st_size ||
                 after.st_nlink != before.st_nlink ||
                 after.st_mtim.tv_sec != before.st_mtim.tv_sec ||
                 after.st_mtim.tv_nsec != before.st_mtim.tv_nsec ||
                 after.st_ctim.tv_sec != before.st_ctim.tv_sec ||
                 after.st_ctim.tv_nsec != before.st_ctim.tv_nsec) error = EAGAIN;
    }
    if (close(fd) < 0 && !error && !status) error = errno;
    if (error) { *code = error; status = 2; }
    if (!status && text_mode) status = yv_utf8_status(&text, code);
    if (status) { yv_string_drop(&text); return status; }
    *out = text;
    return 0;
}

static int yv_dir_read_text(const yv_dir_root *root, yv_str rel, int64_t limit,
                            yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    return yv_dir_read_buffer(root, rel, limit, true, out, code, line, col);
}
#endif

typedef struct { int64_t fd_plus_one; } yv_fs_dir;

#if defined(__linux__) && defined(SYS_openat2) && defined(O_PATH)
/* Consumes fd even if promotion fails. out is a fresh result slot. */
static int yv_fs_dir_publish(int fd, yv_fs_dir *out, int64_t *code) {
    if (fd <= STDERR_FILENO) {
        int next;
        do next = fcntl(fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
        while (next < 0 && errno == EINTR);
        int error = next < 0 ? errno : 0;
        (void)close(fd);
        if (error) { *code = error; return 2; }
        fd = next;
    }
    out->fd_plus_one = (int64_t)fd + 1;
    return 0;
}

static int yv_fs_open_dir(yv_str path, yv_fs_dir *out, int64_t *code) {
    if (path.len && memchr(path.ptr, 0, path.len)) return 3;
    int fd;
    do fd = open(".", O_PATH | O_DIRECTORY | O_CLOEXEC);
    while (fd < 0 && errno == EINTR);
    if (fd < 0) { *code = errno; return 2; }
    if (path.len == 1 && path.ptr[0] == '.') return yv_fs_dir_publish(fd, out, code);
    yv_dir_root anchor = { .fd = fd }, child = { .fd = -1 };
    int error = yv_dir_pin_child(&anchor, path, &child);
    yv_dir_close_root(&anchor);
    if (error) { *code = error; return 2; }
    return yv_fs_dir_publish(child.fd, out, code);
}

static int yv_fs_open_subdir(const yv_fs_dir *parent, yv_str path,
                             yv_fs_dir *out, int64_t *code) {
    if (path.len && memchr(path.ptr, 0, path.len)) return 3;
    if (!parent->fd_plus_one) { *code = EBADF; return 2; }
    const yv_dir_root root = { .fd = (int)(parent->fd_plus_one - 1) };
    yv_dir_root child = { .fd = -1 };
    int error = yv_dir_pin_child(&root, path, &child);
    if (error) { *code = error; return 2; }
    return yv_fs_dir_publish(child.fd, out, code);
}

static int yv_fs_read_dir_text(const yv_fs_dir *dir, yv_str path, int64_t limit,
                               yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    if (!dir->fd_plus_one) { *code = EBADF; return 2; }
    const yv_dir_root root = { .fd = (int)(dir->fd_plus_one - 1) };
    return yv_dir_read_text(&root, path, limit, out, code, line, col);
}

static int yv_fs_read_dir_bytes(const yv_fs_dir *dir, yv_str path, int64_t limit,
                                yv_vec *out, int64_t *code, uint32_t line, uint32_t col) {
    if (!dir->fd_plus_one) { *code = EBADF; return 2; }
    const yv_dir_root root = { .fd = (int)(dir->fd_plus_one - 1) };
    yv_string buffer = {0};
    int status = yv_dir_read_buffer(&root, path, limit, false, &buffer, code, line, col);
    if (status) return status;
    *out = (yv_vec){buffer.ptr, buffer.len, buffer.cap};
    return 0;
}
#endif

static void yv_fs_dir_drop(yv_fs_dir *dir) {
    int64_t token = dir->fd_plus_one;
    dir->fd_plus_one = 0;
#if defined(__linux__)
    if (token) (void)close((int)(token - 1));
#else
    (void)token; /* No successful acquisition on this platform. */
#endif
}

static int yv_fs_copy_new_executable(
    yv_str source, const yv_fs_dir *parent, yv_str name,
    int64_t *code, uint32_t line, uint32_t col)
{
    *code = 0;
    if (source.len == 0 || source.ptr[source.len - 1] == '/' ||
        memchr(source.ptr, 0, source.len) ||
        name.len == 0 || memchr(name.ptr, 0, name.len) ||
        memchr(name.ptr, '/', name.len) ||
        (name.len == 1 && name.ptr[0] == '.') ||
        (name.len == 2 && memcmp(name.ptr, "..", 2) == 0))
        return 3;

#if defined(__linux__) && defined(SYS_openat2) && defined(O_PATH) && defined(O_TMPFILE) && defined(AT_EMPTY_PATH)
    /* A real Dir is borrowed for the whole call. Never close its fd here. */
    if (!parent || parent->fd_plus_one < 4 ||
        parent->fd_plus_one - 1 > INT32_MAX) {
        *code = EBADF;
        return 2;
    }
    const int dirfd = (int)(parent->fd_plus_one - 1);
    /* Do not transiently expose either file on a closed standard descriptor.
     * As for readDirText, foreign concurrent stdio replacement is unsupported. */
    if (yv_dir_initial_stdio_error) { *code = yv_dir_initial_stdio_error; return 2; }
    for (int fd = 0; fd <= 2; ++fd) {
        int flags;
        do flags = fcntl(fd, F_GETFD); while (flags < 0 && errno == EINTR);
        if (flags < 0) { *code = errno; return 2; }
    }
    char *src = yv_path_copy(source, line, col);
    char *dst = yv_path_copy(name, line, col);
    int in = -1, out = -1, error = 0, rc;
    struct stat before, after;
    unsigned char buf[4096];

    do in = open(src, O_RDONLY | O_NOFOLLOW | O_NONBLOCK |
                      O_NOCTTY | O_CLOEXEC);
    while (in < 0 && errno == EINTR);
    if (in < 0) { error = errno; goto done; }
    if (in <= STDERR_FILENO) { error = EBADF; goto done; }

    do rc = fstat(in, &before); while (rc < 0 && errno == EINTR);
    if (rc < 0) { error = errno; goto done; }
    if (!S_ISREG(before.st_mode) || before.st_size < 0) {
        error = EINVAL;
        goto done;
    }

    /* Do not add O_EXCL: it would prohibit linking this anonymous inode. */
    do out = openat(dirfd, ".", O_TMPFILE | O_WRONLY | O_CLOEXEC, 0600);
    while (out < 0 && errno == EINTR);
    if (out < 0) { error = errno; goto done; }
    if (out <= STDERR_FILENO) { error = EBADF; goto done; }

    /* Bound the copy by the observed size; also require actual EOF. */
    off_t left = before.st_size;
    while (left > 0) {
        size_t want = left < (off_t)sizeof buf ? (size_t)left : sizeof buf;
        ssize_t n;
        do n = read(in, buf, want); while (n < 0 && errno == EINTR);
        if (n < 0) { error = errno; goto done; }
        if (n == 0) { error = ESTALE; goto done; }
        for (size_t off = 0; off < (size_t)n;) {
            ssize_t w = write(out, buf + off, (size_t)n - off);
            if (w < 0 && errno == EINTR) continue;
            if (w <= 0) { error = w < 0 ? errno : EIO; goto done; }
            off += (size_t)w;
        }
        left -= (off_t)n;
    }
    ssize_t tail;
    do tail = read(in, buf, 1); while (tail < 0 && errno == EINTR);
    if (tail < 0) { error = errno; goto done; }
    if (tail != 0) { error = ESTALE; goto done; }

    /* Set exact owner-only mode; do not copy source mode or xattrs. */
    do rc = fchmod(out, 0700); while (rc < 0 && errno == EINTR);
    if (rc < 0) { error = errno; goto done; }
    /* Surface delayed output errors before giving the inode a name. */
    do rc = fsync(out); while (rc < 0 && errno == EINTR);
    if (rc < 0) { error = errno; goto done; }

    do rc = fstat(in, &after); while (rc < 0 && errno == EINTR);
    if (rc < 0) { error = errno; goto done; }
    if (before.st_size != after.st_size ||
        before.st_mtim.tv_sec != after.st_mtim.tv_sec ||
        before.st_mtim.tv_nsec != after.st_mtim.tv_nsec ||
        before.st_ctim.tv_sec != after.st_ctim.tv_sec ||
        before.st_ctim.tv_nsec != after.st_ctim.tv_nsec) {
        error = ESTALE;
        goto done;
    }

    rc = close(in);
    in = -1;                         /* Linux: never retry close. */
    if (rc < 0) { error = errno; goto done; }

    /* The sole commit point. Existing entries, even dangling links, win. */
    if (linkat(out, "", dirfd, dst, AT_EMPTY_PATH) < 0) {
        error = errno;
        goto done;
    }

done:
    if (in >= 0) (void)close(in);
    if (out >= 0) (void)close(out);
    free(dst);
    free(src);
    *code = error;                   /* Cleanup never masks the primary error. */
    return error ? 2 : 0;
#else
    (void)parent; (void)line; (void)col;
# if defined(_WIN32)
    *code = ERROR_NOT_SUPPORTED;
# else
    *code = ENOTSUP;
# endif
    return 2;
#endif
}

/* Binary file contents. Reject invalid limits before even inspecting the path.
 * Short reads are not EOF: only a zero-byte read completes the input. */
static int yv_fs_read_buffer(yv_str path, int64_t max_bytes, yv_string *out, int64_t *code,
                             uint32_t line, uint32_t col) {
    if (max_bytes < 0) return 5;
    char *p = yv_path_copy(path, line, col);
    if (p == NULL) return 3;
    char buf[65536];
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (w == NULL) return 3;
    HANDLE h = CreateFileW(w, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD open_error = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    free(w);
    if (h == INVALID_HANDLE_VALUE) {
        *code = (int64_t)open_error;
        return 2;
    }
#else
    int fd;
    do fd = open(p, O_RDONLY);
    while (fd < 0 && errno == EINTR);
    int open_error = fd < 0 ? errno : 0;
    free(p);
    if (fd < 0) {
        *code = open_error;
        return 2;
    }
#endif
    int status = 0;
    for (;;) {
        size_t request = yv_read_request(max_bytes - out->len, sizeof buf);
#ifdef _WIN32
        DWORD got = 0;
        if (!ReadFile(h, buf, (DWORD)request, &got, NULL)) {
            *code = (int64_t)GetLastError();
            status = 2;
            break;
        }
#else
        ssize_t got = read(fd, buf, request);
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) {
            *code = errno;
            status = 2;
            break;
        }
#endif
        if (got == 0) break;
        if (!yv_read_append(out, buf, (size_t)got, max_bytes, line, col)) {
            status = 4;
            break;
        }
    }
#ifdef _WIN32
    CloseHandle(h);
#else
    close(fd);
#endif
    if (status) yv_string_drop(out);
    return status;
}

static int yv_fs_read_text_limited(yv_str path, int64_t max_bytes, yv_string *out, int64_t *code,
                                   uint32_t line, uint32_t col) {
    int status = yv_fs_read_buffer(path, max_bytes, out, code, line, col);
    return status ? status : yv_utf8_status(out, code);
}

static int yv_fs_read_bytes_limited(yv_str path, int64_t max_bytes, yv_vec *out, int64_t *code,
                                    uint32_t line, uint32_t col) {
    yv_string buffer = {0};
    int status = yv_fs_read_buffer(path, max_bytes, &buffer, code, line, col);
    if (status) return status;
    *out = (yv_vec){buffer.ptr, buffer.len, buffer.cap};
    return 0;
}

static int yv_fs_read_text(yv_str path, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_read_text_limited(path, INT64_MAX, out, code, line, col);
}

static int yv_fs_read_bytes(yv_str path, yv_vec *out, int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_read_bytes_limited(path, INT64_MAX, out, code, line, col);
}

/* Shared writer: exclusive creation is a single OS operation, never an existence check
 * followed by a truncating open. A failed write can leave the newly created file partial. */
static int yv_fs_write_text_mode(yv_str path, yv_str text, int64_t *code, bool exclusive, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col);
    if (p == NULL) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (w == NULL) return 3;
    HANDLE h = CreateFileW(w, GENERIC_WRITE, 0, NULL, exclusive ? CREATE_NEW : CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD open_error = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    free(w);
    if (h == INVALID_HANDLE_VALUE) {
        *code = (int64_t)open_error;
        return 2;
    }
    size_t done = 0;
    while (done < text.len) {
        DWORD chunk = text.len - done > 0x40000000 ? 0x40000000 : (DWORD)(text.len - done), put = 0;
        BOOL written = WriteFile(h, text.ptr + done, chunk, &put, NULL);
        if (!written || put == 0) {
            *code = written ? (int64_t)ERROR_WRITE_FAULT : (int64_t)GetLastError();
            CloseHandle(h);
            return 2;
        }
        done += put;
    }
    if (!CloseHandle(h)) {
        *code = (int64_t)GetLastError();
        return 2;
    }
#else
    int fd;
    do fd = open(p, O_WRONLY | O_CREAT | (exclusive ? O_EXCL : O_TRUNC), 0666);
    while (fd < 0 && errno == EINTR);
    int open_error = fd < 0 ? errno : 0;
    free(p);
    if (fd < 0) {
        *code = open_error;
        return 2;
    }
    size_t done = 0;
    while (done < text.len) {
        ssize_t put = write(fd, text.ptr + done, text.len - done);
        if (put < 0 && errno == EINTR) continue;
        if (put <= 0) {
            *code = put < 0 ? errno : EIO;
            close(fd);
            return 2;
        }
        done += (size_t)put;
    }
    if (close(fd) != 0) {
        *code = errno;
        return 2;
    }
#endif
    (void)line;
    (void)col;
    return 0;
}

/* `fs.writeText(path, text)`: creates or truncates the file. */
static int yv_fs_write_bytes(yv_str path, yv_vec data, int64_t *code, uint32_t line, uint32_t col) {
    yv_str bytes = {(const char *)data.ptr, (size_t)data.len};
    return yv_fs_write_text_mode(path, bytes, code, false, line, col);
}

static int yv_fs_write_text(yv_str path, yv_str text, int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_write_text_mode(path, text, code, false, line, col);
}

/* `fs.writeNewText(path, text)`: creates a new file; existing files, directories and
 * symbolic links are Io errors, with their content unchanged. */
static int yv_fs_write_new_text(yv_str path, yv_str text, int64_t *code, uint32_t line, uint32_t col) {
    return yv_fs_write_text_mode(path, text, code, true, line, col);
}

/* `os.args()`: converted and checked once at startup (S5, M5); the strings live until exit. */
/* ---- Small public system interface (stdlib contract §9). ---- */

static yv_str yv_os_host(void) {
#if defined(__aarch64__) || defined(_M_ARM64)
#define YV_HOST_ARCH "aarch64"
#elif defined(__x86_64__) || defined(_M_X64)
#define YV_HOST_ARCH "x86_64"
#else
#define YV_HOST_ARCH "unsupported"
#endif
#if defined(_WIN32)
#define YV_HOST_OS "windows"
#elif defined(__APPLE__)
#define YV_HOST_OS "macos"
#elif defined(__linux__)
#define YV_HOST_OS "linux"
#else
#define YV_HOST_OS "unsupported"
#endif
    static const char value[] = YV_HOST_ARCH "-" YV_HOST_OS;
    yv_str out = {value, sizeof value - 1};
#undef YV_HOST_ARCH
#undef YV_HOST_OS
    return out;
}

static int yv_os_env(yv_str name, yv_str fallback, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    if (name.len == 0 || memchr(name.ptr, '=', name.len) != NULL) return 3;
    char *n = yv_path_copy(name, line, col);
    if (n == NULL) return 3;
#ifdef _WIN32
    wchar_t *wn = yv_wide(n);
    free(n);
    if (wn == NULL) return 3;
    wchar_t *value = NULL;
    DWORD capacity = 0, length = 0;
    for (;;) {
        SetLastError(ERROR_SUCCESS);
        length = GetEnvironmentVariableW(wn, value, capacity);
        DWORD error = GetLastError();
        if (length == 0) {
            free(value);
            free(wn);
            if (error == ERROR_ENVVAR_NOT_FOUND) *out = yv_string_from(fallback, line, col);
            else if (error != ERROR_SUCCESS) { *code = error; return 2; }
            return 0;
        }
        if (length < capacity) break;
        capacity = length;
        free(value);
        value = (wchar_t *)malloc((size_t)capacity * sizeof(wchar_t));
        if (value == NULL) yv_panic("P-OOM", "out of memory", line, col);
    }
    free(wn);
    int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value, (int)length, NULL, 0, NULL, NULL);
    if (bytes <= 0) { *code = GetLastError(); free(value); return 2; }
    yv_grow((void **)&out->ptr, &out->cap, 1, bytes, line, col);
    int written = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value, (int)length, out->ptr, bytes, NULL, NULL);
    free(value);
    if (written != bytes) { *code = GetLastError(); return 2; }
    out->len = bytes;
#else
    const char *value = getenv(n);
    free(n);
    if (value == NULL) {
        *out = yv_string_from(fallback, line, col);
        return 0;
    }
    size_t length = strlen(value);
    int64_t bad = yv_utf8_check(value, length);
    if (bad >= 0) { *code = bad; return 1; }
    yv_str v = {value, length};
    *out = yv_string_from(v, line, col);
#endif
    return 0;
}

/* Parent is explicit. Prefix is a single portable ASCII component, not a path. */
static int yv_fs_temp_dir(yv_str parent, yv_str prefix, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    if (parent.len == 0 || prefix.len == 0 || prefix.len > 64 ||
        memchr(parent.ptr, 0, parent.len) != NULL) return 3;
    for (size_t i = 0; i < prefix.len; i++) {
        unsigned char c = (unsigned char)prefix.ptr[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '-' || c == '_')) return 3;
    }
    yv_string candidate = yv_string_from(parent, line, col);
    yv_string_push(&candidate, (yv_str){"/", 1}, line, col);
    yv_string_push(&candidate, prefix, line, col);
#ifdef _WIN32
    int64_t stem_length = candidate.len;
    static volatile LONG64 serial = 0;
    for (unsigned attempt = 0; attempt < 256; attempt++) {
        FILETIME stamp;
        GetSystemTimeAsFileTime(&stamp);
        unsigned long long tick = ((unsigned long long)stamp.dwHighDateTime << 32) | stamp.dwLowDateTime;
        char tail[96];
        int n = snprintf(tail, sizeof tail, "%lu-%llx-%llx", (unsigned long)GetCurrentProcessId(),
            tick, (unsigned long long)InterlockedIncrement64(&serial));
        candidate.len = stem_length;
        yv_string_push(&candidate, (yv_str){tail, (size_t)n}, line, col);
        char *p = yv_path_copy(yv_string_view(&candidate), line, col);
        wchar_t *w = yv_wide(p);
        free(p);
        if (w == NULL) { yv_string_drop(&candidate); return 3; }
        BOOL created = CreateDirectoryW(w, NULL);
        DWORD error = created ? 0 : GetLastError();
        free(w);
        if (created) { *out = candidate; return 0; }
        if (error != ERROR_ALREADY_EXISTS && error != ERROR_FILE_EXISTS) {
            *code = error;
            yv_string_drop(&candidate);
            return 2;
        }
    }
    *code = ERROR_ALREADY_EXISTS;
    yv_string_drop(&candidate);
    return 2;
#else
    yv_string_push(&candidate, (yv_str){"XXXXXX", 6}, line, col);
    char *p = yv_path_copy(yv_string_view(&candidate), line, col);
    if (mkdtemp(p) == NULL) {
        *code = errno;
        free(p);
        yv_string_drop(&candidate);
        return 2;
    }
    memcpy(candidate.ptr, p, (size_t)candidate.len);
    free(p);
    *out = candidate;
    return 0;
#endif
}

static int yv_fs_create_dir(yv_str path, int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col);
    if (!p) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (!w) return 3;
    *code = CreateDirectoryW(w, NULL) ? 0 : GetLastError();
    free(w);
#else
    *code = mkdir(p, 0700) == 0 ? 0 : errno;
    free(p);
#endif
    return *code ? 2 : 0;
}

/* Move only; never emulate replacement by removing the target or copying data. */
static int yv_fs_rename(yv_str from, yv_str to, int64_t *code, uint32_t line, uint32_t col) {
    char *src = yv_path_copy(from, line, col);
    if (!src) return 3;
    char *dst = yv_path_copy(to, line, col);
    if (!dst) { free(src); return 3; }
#ifdef _WIN32
    wchar_t *wsrc = yv_wide(src), *wdst = yv_wide(dst);
    free(src);
    free(dst);
    if (!wsrc || !wdst) { free(wsrc); free(wdst); return 3; }
    *code = MoveFileExW(wsrc, wdst, MOVEFILE_REPLACE_EXISTING) ? 0 : GetLastError();
    free(wsrc);
    free(wdst);
#else
    *code = rename(src, dst) == 0 ? 0 : errno;
    free(src);
    free(dst);
#endif
    return *code ? 2 : 0;
}

/* Opaque regular-file identity used by checked replacement. The final path
 * component is never followed when collecting the identity. */
#ifdef _WIN32
static int yv_stamp_handle(HANDLE h, char stamp[256], BY_HANDLE_FILE_INFORMATION *info) {
    if (!GetFileInformationByHandle(h, info)) return (int)GetLastError();
    if (GetFileType(h) != FILE_TYPE_DISK ||
        (info->dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)))
        return ERROR_INVALID_DATA;
    snprintf(stamp, 256, "%lx:%lx:%lx:%lx:%lx:%lx:%lx:%lx:%lx", (unsigned long)info->dwVolumeSerialNumber,
        (unsigned long)info->nFileIndexHigh, (unsigned long)info->nFileIndexLow, (unsigned long)info->nFileSizeHigh,
        (unsigned long)info->nFileSizeLow, (unsigned long)info->ftLastWriteTime.dwHighDateTime,
        (unsigned long)info->ftLastWriteTime.dwLowDateTime, (unsigned long)info->dwFileAttributes,
        (unsigned long)info->nNumberOfLinks);
    return 0;
}
static HANDLE yv_open_stamp(const wchar_t *name, DWORD access, DWORD sharing) {
    return CreateFileW(name, access, sharing, NULL, OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS, NULL);
}
#else
static int yv_stamp_stat(const struct stat *st, char stamp[256]) {
    if (!S_ISREG(st->st_mode)) return EINVAL;
#ifdef __APPLE__
    struct timespec mt = st->st_mtimespec, ct = st->st_ctimespec;
#else
    struct timespec mt = st->st_mtim, ct = st->st_ctim;
#endif
    snprintf(stamp, 256, "%llu:%llu:%llu:%llu:%llu:%lld:%ld:%lld:%ld",
        (unsigned long long)st->st_dev, (unsigned long long)st->st_ino, (unsigned long long)st->st_mode,
        (unsigned long long)st->st_nlink, (unsigned long long)st->st_size,
        (long long)mt.tv_sec, mt.tv_nsec, (long long)ct.tv_sec, ct.tv_nsec);
    return 0;
}
#endif
static int yv_fs_file_stamp(yv_str path, yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col), stamp[256];
    if (!p) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (!w) return 3;
    HANDLE h = yv_open_stamp(w, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE);
    free(w);
    BY_HANDLE_FILE_INFORMATION info;
    *code = h == INVALID_HANDLE_VALUE ? (int)GetLastError() : yv_stamp_handle(h, stamp, &info);
    if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
#else
    struct stat st;
    *code = lstat(p, &st) == 0 ? yv_stamp_stat(&st, stamp) : errno;
    free(p);
#endif
    if (*code) return 2;
    *out = yv_string_from((yv_str){stamp, strlen(stamp)}, line, col);
    return 0;
}
/* Inspect only the final directory entry; do not follow a symbolic link.
 * Windows junctions and other reparse tags are distinct from symbolic links. */
static int yv_fs_is_symlink(yv_str path, bool *out, int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col);
    if (!p) return 3;
    *out = false;
    *code = 0;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (!w) return 3;
    HANDLE h = yv_open_stamp(w, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE);
    free(w);
    if (h == INVALID_HANDLE_VALUE) { *code = GetLastError(); return 2; }
    FILE_ATTRIBUTE_TAG_INFO info;
    if (!GetFileInformationByHandleEx(h, FileAttributeTagInfo, &info, sizeof info)) *code = GetLastError();
    CloseHandle(h);
    if (*code) return 2;
    *out = (info.FileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) && info.ReparseTag == IO_REPARSE_TAG_SYMLINK;
#else
    struct stat st;
    if (lstat(p, &st) < 0) *code = errno;
    free(p);
    if (*code) return 2;
    *out = S_ISLNK(st.st_mode);
#endif
    return 0;
}
/* fs.pathKind: 1 regular file, 2 directory, 0 link or special object.
 * Inspect prefixes too, so "link/", "link/." and "link/child" do not traverse
 * a link on a static tree. This isn't a sandbox: ancestors can be replaced
 * after inspection and consumers open returned paths independently. */
#ifdef _WIN32
static bool yv_dir_sep(wchar_t c) { return c == L'/' || c == L'\\'; }
#else
#include <dirent.h>
#endif
static int yv_fs_path_kind(yv_str path, int64_t *out, int64_t *code, uint32_t line, uint32_t col) {
    *out = *code = 0;
    if (!path.len) return 3;
    char *p = yv_path_copy(path, line, col);
    if (!p) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (!w) return 3;
    size_t n = wcslen(w), start = 0;
    if (wcspbrk(w, L"*?") || (n >= 2 && w[1] == L':' && (n == 2 || !yv_dir_sep(w[2])))) {
        free(w);
        return 3;
    }
    if (n >= 2 && w[1] == L':') start = 3;
    else if (n >= 2 && yv_dir_sep(w[0]) && yv_dir_sep(w[1])) {
        /* Skip the network server prefix; do not accept a device namespace. */
        if (n > 3 && w[2] == L'.' && yv_dir_sep(w[3])) { free(w); return 3; }
        start = 2;
        while (start < n && !yv_dir_sep(w[start])) start++;
        if (start < n) start++;
    }
    for (size_t i = start; i <= n; ++i) {
        if (i < n && (!yv_dir_sep(w[i]) || i == 0 || yv_dir_sep(w[i - 1]))) continue;
        wchar_t save = w[i];
        w[i] = 0;
        DWORD attrs = GetFileAttributesW(w);
        w[i] = save;
        if (attrs == INVALID_FILE_ATTRIBUTES) { *code = GetLastError(); break; }
        if (attrs & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE)) break;
        if (i == n) *out = (attrs & FILE_ATTRIBUTE_DIRECTORY) ? 2 : 1;
        else if (!(attrs & FILE_ATTRIBUTE_DIRECTORY)) { *code = ERROR_DIRECTORY; break; }
    }
    free(w);
#else
    for (size_t i = 1; i <= path.len; ++i) {
        if (i < path.len && (p[i] != '/' || p[i - 1] == '/')) continue;
        char save = p[i];
        p[i] = 0;
        struct stat st;
        int rc;
        do rc = lstat(p, &st); while (rc < 0 && errno == EINTR);
        p[i] = save;
        if (rc < 0) { *code = errno; break; }
        if (S_ISLNK(st.st_mode)) break;
        if (i == path.len) *out = S_ISDIR(st.st_mode) ? 2 : S_ISREG(st.st_mode) ? 1 : 0;
        else if (!S_ISDIR(st.st_mode)) { *code = ENOTDIR; break; }
    }
    free(p);
#endif
    return *code ? 2 : 0;
}

/* Keep the least 1024 names strictly after the cursor in a bounded max-heap.
 * Native directory order is not stable and a directory need not fit in RAM.
 * Every additional page trades a rescan for bounded storage and no open
 * handle between calls. Comparison matches Yavo's String byte order. */
#define YV_DIR_PAGE 1024
static void yv_dir_offer(yv_vec *v, yv_str name, yv_str after, uint32_t line, uint32_t col) {
    if ((name.len == 1 && name.ptr[0] == '.') ||
        (name.len == 2 && name.ptr[0] == '.' && name.ptr[1] == '.') ||
        yv_str_cmp(name, after) <= 0) return;
    if (v->len < YV_DIR_PAGE) {
        yv_vec_push_slot(v, sizeof(yv_string), line, col);
        yv_string *a = (yv_string *)v->ptr;
        int64_t i = v->len - 1;
        while (i > 0) {
            int64_t parent = (i - 1) / 2;
            if (yv_str_cmp(name, yv_string_view(&a[parent])) <= 0) break;
            a[i] = a[parent];
            i = parent;
        }
        a[i] = yv_string_from(name, line, col);
        return;
    }
    yv_string *a = (yv_string *)v->ptr;
    if (yv_str_cmp(name, yv_string_view(&a[0])) >= 0) return;
    yv_string reuse = a[0];
    reuse.len = 0;
    yv_string_push(&reuse, name, line, col);
    int64_t i = 0;
    while (2 * i + 1 < v->len) {
        int64_t child = 2 * i + 1;
        if (child + 1 < v->len && yv_cmp_String(&a[child], &a[child + 1]) < 0) child++;
        if (yv_str_cmp(name, yv_string_view(&a[child])) >= 0) break;
        a[i] = a[child];
        i = child;
    }
    a[i] = reuse;
}

static int yv_fs_dir_page(yv_str path, yv_str after, yv_vec *out, int64_t *code,
                          uint32_t line, uint32_t col) {
    *out = (yv_vec){0};
    int64_t kind;
    int status = yv_fs_path_kind(path, &kind, code, line, col);
    if (status) return status;
#ifdef _WIN32
    if (kind != 2) { *code = ERROR_DIRECTORY; return 2; }
    yv_string pattern = yv_string_from(path, line, col);
    char last = path.ptr[path.len - 1];
    if (last != '/' && last != '\\') yv_string_push(&pattern, (yv_str){"\\", 1}, line, col);
    yv_string_push(&pattern, (yv_str){"*\0", 2}, line, col);
    wchar_t *w = yv_wide(pattern.ptr);
    yv_string_drop(&pattern);
    if (!w) return 3;
    WIN32_FIND_DATAW data;
    HANDLE h = FindFirstFileW(w, &data);
    DWORD err = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    free(w);
    if (h == INVALID_HANDLE_VALUE) {
        if (err == ERROR_FILE_NOT_FOUND) return 0;
        *code = err;
        return 2;
    }
    do {
        char buf[4 * MAX_PATH];
        int n = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, data.cFileName, -1,
                                    buf, sizeof buf, NULL, NULL);
        if (!n) { *code = GetLastError(); status = 2; break; }
        yv_dir_offer(out, (yv_str){buf, (size_t)n - 1}, after, line, col);
    } while (FindNextFileW(h, &data));
    err = GetLastError();
    if (!status && err != ERROR_NO_MORE_FILES) { *code = err; status = 2; }
    if (!FindClose(h) && !status) { *code = GetLastError(); status = 2; }
#else
    if (kind != 2) { *code = ENOTDIR; return 2; }
    char *p = yv_path_copy(path, line, col);
    if (!p) return 3;
    int fd;
    do fd = open(p, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    while (fd < 0 && errno == EINTR);
    if (fd < 0) *code = errno;
    free(p);
    if (fd < 0) return 2;
    DIR *dir = fdopendir(fd);
    if (!dir) { *code = errno; close(fd); return 2; }
    for (;;) {
        errno = 0;
        struct dirent *item = readdir(dir);
        if (!item) {
            if (errno == EINTR) continue;
            if (errno) { *code = errno; status = 2; }
            break;
        }
        yv_str name = {item->d_name, strlen(item->d_name)};
        int64_t bad = yv_utf8_check(name.ptr, name.len);
        if (bad >= 0) { *code = bad; status = 1; break; }
        yv_dir_offer(out, name, after, line, col);
    }
    if (closedir(dir) && !status) { *code = errno; status = 2; }
#endif
    if (status) {
        for (int64_t i = 0; i < out->len; ++i) yv_string_drop(&((yv_string *)out->ptr)[i]);
        yv_vec_free(out);
    } else if (out->len > 1) {
        qsort(out->ptr, (size_t)out->len, sizeof(yv_string), yv_cmp_String);
    }
    return status;
}

static bool yv_stamp_matches(char actual[256], yv_str expected) {
    return strlen(actual) == expected.len && memcmp(actual, expected.ptr, expected.len) == 0;
}

static int yv_fs_replace_checked(yv_str path, yv_str stamp, yv_str before, yv_str after,
                                 int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col), actual[256], bytes[8192];
    if (!p) return 3;
    size_t n = 0;
    *code = 0;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (!w) return 3;
    wchar_t *tmp = (wchar_t *)calloc(wcslen(w) + 64, sizeof(wchar_t));
    if (!tmp) yv_panic("P-OOM", "out of memory", line, col);
    HANDLE src = INVALID_HANDLE_VALUE, dst = INVALID_HANDLE_VALUE;
    HANDLE mutex = NULL;
    bool created = false, locked = false;
    BY_HANDLE_FILE_INFORMATION info;
    /* The file handle used for reading must close before ReplaceFileW. Keep
     * an identity-scoped mutex until publication to serialize that last step.
     * The probe shares all access and is closed before acquiring the mutex. */
    HANDLE probe = yv_open_stamp(w, FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE);
    if (probe == INVALID_HANDLE_VALUE) { *code = GetLastError(); goto finished; }
    *code = yv_stamp_handle(probe, actual, &info);
    CloseHandle(probe);
    if (*code) goto finished;
    if (!yv_stamp_matches(actual, stamp)) { *code = ERROR_INVALID_DATA; goto finished; }
    wchar_t mutex_name[80];
    swprintf(mutex_name, 80, L"Global\\YavoFix-%08lx-%08lx-%08lx",
        (unsigned long)info.dwVolumeSerialNumber, (unsigned long)info.nFileIndexHigh,
        (unsigned long)info.nFileIndexLow);
    mutex = CreateMutexW(NULL, FALSE, mutex_name);
    if (!mutex) { *code = GetLastError(); goto finished; }
    DWORD wait = WaitForSingleObject(mutex, 0);
    if (wait != WAIT_OBJECT_0 && wait != WAIT_ABANDONED) {
        *code = wait == WAIT_FAILED ? GetLastError() : ERROR_LOCK_VIOLATION;
        goto finished;
    }
    locked = true;
    src = yv_open_stamp(w, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE);
    if (src == INVALID_HANDLE_VALUE) { *code = GetLastError(); goto finished; }
    *code = yv_stamp_handle(src, actual, &info);
    if (*code) goto finished;
    if (!yv_stamp_matches(actual, stamp) || info.nNumberOfLinks != 1 ||
        (info.dwFileAttributes & FILE_ATTRIBUTE_READONLY)) { *code = ERROR_ACCESS_DENIED; goto finished; }
    for (;;) {
        DWORD got = 0;
        if (!ReadFile(src, bytes, sizeof(bytes), &got, NULL)) { *code = GetLastError(); goto finished; }
        if (!got) break;
        if (got > before.len - n || memcmp(bytes, before.ptr + n, got)) { *code = ERROR_INVALID_DATA; goto finished; }
        n += got;
    }
    if (n != before.len) { *code = ERROR_INVALID_DATA; goto finished; }
    const wchar_t *base = w;
    for (const wchar_t *it = w; *it; ++it) if (*it == L'/' || *it == L'\\' || *it == L':') base = it + 1;
    memcpy(tmp, w, (size_t)(base - w) * sizeof(wchar_t));
    for (DWORD i = 0; ; ++i) {
        swprintf(tmp + (base - w), 64, L".yavo-fix-%lu-%lu.tmp", (unsigned long)GetCurrentProcessId(), (unsigned long)i);
        dst = CreateFileW(tmp, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
        if (dst != INVALID_HANDLE_VALUE) { created = true; break; }
        *code = GetLastError();
        if (*code != ERROR_FILE_EXISTS && *code != ERROR_ALREADY_EXISTS) goto finished;
        *code = 0;
    }
    n = 0;
    while (n < after.len) {
        DWORD put = 0, chunk = after.len - n > 1048576 ? 1048576 : (DWORD)(after.len - n);
        if (!WriteFile(dst, after.ptr + n, chunk, &put, NULL)) { *code = GetLastError(); goto finished; }
        if (!put) { *code = ERROR_WRITE_FAULT; goto finished; }
        n += put;
    }
    if (!FlushFileBuffers(dst)) { *code = GetLastError(); goto finished; }
    if (!CloseHandle(dst)) { *code = GetLastError(); goto finished; }
    dst = INVALID_HANDLE_VALUE;
    HANDLE current = yv_open_stamp(w, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_DELETE);
    if (current == INVALID_HANDLE_VALUE) { *code = GetLastError(); goto finished; }
    *code = yv_stamp_handle(current, actual, &info);
    CloseHandle(current);
    if (*code || !yv_stamp_matches(actual, stamp)) { *code = ERROR_INVALID_DATA; goto finished; }
    CloseHandle(src); src = INVALID_HANDLE_VALUE;
    if (!ReplaceFileW(w, tmp, NULL, 0, NULL, NULL)) { *code = GetLastError(); goto finished; }
    created = false;
finished:
    if (dst != INVALID_HANDLE_VALUE) CloseHandle(dst);
    if (src != INVALID_HANDLE_VALUE) CloseHandle(src);
    if (created) DeleteFileW(tmp);
    if (locked) ReleaseMutex(mutex);
    if (mutex) CloseHandle(mutex);
    free(w); free(tmp);
#else
    struct stat st;
    int src = open(p, O_RDWR | O_NOFOLLOW | O_NONBLOCK);
    int dst = -1;
    char *tmp = NULL;
    bool created = false;
    if (src < 0) { *code = errno; goto finished; }
    if (fstat(src, &st) < 0) { *code = errno; goto finished; }
    if (yv_stamp_stat(&st, actual) || !yv_stamp_matches(actual, stamp) ||
        st.st_nlink != 1 || !(st.st_mode & 0222)) { *code = EACCES; goto finished; }
    /* Hold this open file description through rename. Separate opens contend
     * across both processes and threads publishing the same source snapshot. */
    if (flock(src, LOCK_EX | LOCK_NB) < 0) { *code = errno; goto finished; }
    for (;;) {
        ssize_t got = read(src, bytes, sizeof(bytes));
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) { *code = errno; goto finished; }
        if (!got) break;
        if ((size_t)got > before.len - n || memcmp(bytes, before.ptr + n, (size_t)got)) { *code = EINVAL; goto finished; }
        n += (size_t)got;
    }
    if (n != before.len) { *code = EINVAL; goto finished; }
    size_t prefix = strrchr(p, '/') ? (size_t)(strrchr(p, '/') + 1 - p) : 0;
    tmp = (char *)malloc(prefix + sizeof(".yavo-fix-XXXXXX"));
    if (!tmp) yv_panic("P-OOM", "out of memory", line, col);
    memcpy(tmp, p, prefix);
    strcpy(tmp + prefix, ".yavo-fix-XXXXXX");
    dst = mkstemp(tmp);
    if (dst < 0) { *code = errno; goto finished; }
    created = true;
    n = 0;
    while (n < after.len) {
        ssize_t put = write(dst, after.ptr + n, after.len - n > 1048576 ? 1048576 : after.len - n);
        if (put < 0 && errno == EINTR) continue;
        if (put <= 0) { *code = put < 0 ? errno : EIO; goto finished; }
        n += (size_t)put;
    }
    if (fchmod(dst, st.st_mode & 07777) < 0 || fsync(dst) < 0) { *code = errno; goto finished; }
    if (close(dst) != 0) { dst = -1; *code = errno; goto finished; }
    dst = -1;
    if (lstat(p, &st) < 0) { *code = errno; goto finished; }
    if (yv_stamp_stat(&st, actual) || !yv_stamp_matches(actual, stamp)) { *code = EINVAL; goto finished; }
    if (rename(tmp, p) < 0) { *code = errno; goto finished; }
    created = false;
finished:
    if (dst >= 0) close(dst);
    if (src >= 0) close(src);
    if (created) unlink(tmp);
    free(p); free(tmp);
#endif
    return *code ? 2 : 0;
}

static int yv_os_current_exe(yv_string *out, int64_t *code, uint32_t line, uint32_t col) {
#ifdef _WIN32
    for (DWORD capacity = 256; capacity <= 65536; capacity *= 2) {
        wchar_t *path = (wchar_t *)malloc(capacity * sizeof *path);
        if (!path) yv_panic("P-OOM", "out of memory", line, col);
        DWORD n = GetModuleFileNameW(NULL, path, capacity);
        if (!n) { *code = GetLastError(); free(path); return 2; }
        if (n == capacity) { free(path); continue; }
        int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, path, (int)n, NULL, 0, NULL, NULL);
        if (bytes <= 0) { *code = GetLastError(); free(path); return 2; }
        yv_grow((void **)&out->ptr, &out->cap, 1, bytes, line, col);
        int written = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, path, (int)n, out->ptr, bytes, NULL, NULL);
        if (written != bytes) { *code = GetLastError(); free(path); return 2; }
        free(path);
        out->len = bytes;
        return 0;
    }
    *code = ERROR_FILENAME_EXCED_RANGE;
    return 2;
#elif defined(__APPLE__)
    uint32_t size = 0;
    (void)_NSGetExecutablePath(NULL, &size);
    if (!size) { *code = EIO; return 2; }
    char *path = (char *)malloc(size);
    if (!path) yv_panic("P-OOM", "out of memory", line, col);
    if (_NSGetExecutablePath(path, &size) != 0) { *code = ENAMETOOLONG; free(path); return 2; }
    char *absolute = realpath(path, NULL);
    if (!absolute) { *code = errno; free(path); return 2; }
    free(path);
    *out = yv_string_from((yv_str){absolute, strlen(absolute)}, line, col);
    free(absolute);
    return yv_utf8_status(out, code);
#elif defined(__linux__)
    for (int64_t capacity = 256; ; capacity *= 2) {
        yv_grow((void **)&out->ptr, &out->cap, 1, capacity, line, col);
        ssize_t n = readlink("/proc/self/exe", out->ptr, (size_t)capacity);
        if (n < 0) { *code = errno; return 2; }
        if (n < capacity) {
            out->len = n;
            return yv_utf8_status(out, code);
        }
        if (capacity > INT64_MAX / 2) { *code = ENAMETOOLONG; return 2; }
    }
#else
    (void)out; (void)line; (void)col;
    *code = ENOSYS;
    return 2;
#endif
}

static int yv_fs_remove_file(yv_str path, int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col);
    if (p == NULL) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (w == NULL) return 3;
    BOOL ok = DeleteFileW(w);
    DWORD error = ok ? 0 : GetLastError();
    free(w);
    if (!ok) { *code = error; return 2; }
#else
    int rc = unlink(p);
    int error = errno;
    free(p);
    if (rc < 0) { *code = error; return 2; }
#endif
    return 0;
}

static int yv_fs_remove_dir(yv_str path, int64_t *code, uint32_t line, uint32_t col) {
    char *p = yv_path_copy(path, line, col);
    if (p == NULL) return 3;
#ifdef _WIN32
    wchar_t *w = yv_wide(p);
    free(p);
    if (w == NULL) return 3;
    BOOL ok = RemoveDirectoryW(w);
    DWORD error = ok ? 0 : GetLastError();
    free(w);
    if (!ok) { *code = error; return 2; }
#else
    int rc = rmdir(p);
    int error = errno;
    free(p);
    if (rc < 0) { *code = error; return 2; }
#endif
    return 0;
}

static int yv_fs_same_file(yv_str first, yv_str second, bool *out, int64_t *code, uint32_t line, uint32_t col) {
    yv_str paths[2] = {first, second};
    *out = false;
    /* Validate both inputs before querying either one. */
    if ((first.len > 0 && memchr(first.ptr, 0, first.len) != NULL) ||
        (second.len > 0 && memchr(second.ptr, 0, second.len) != NULL)) return 3;
#ifdef _WIN32
    BY_HANDLE_FILE_INFORMATION information[2];
#else
    struct stat information[2];
#endif
    for (unsigned i = 0; i < 2; i++) {
        char *p = yv_path_copy(paths[i], line, col);
#ifdef _WIN32
        wchar_t *w = yv_wide(p);
        free(p);
        if (w == NULL) return 3;
        HANDLE h = CreateFileW(w, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
        DWORD error = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
        free(w);
        if (h == INVALID_HANDLE_VALUE) {
            if (error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND || error == ERROR_DIRECTORY) return 0;
            *code = error;
            return 2;
        }
        BOOL ok = GetFileInformationByHandle(h, &information[i]);
        error = ok ? 0 : GetLastError();
        CloseHandle(h);
        if (!ok) { *code = error; return 2; }
#else
        int rc = stat(p, &information[i]);
        int error = errno;
        free(p);
        if (rc < 0) {
            if (error == ENOENT || error == ENOTDIR) return 0;
            *code = error;
            return 2;
        }
#endif
    }
#ifdef _WIN32
    *out = information[0].dwVolumeSerialNumber == information[1].dwVolumeSerialNumber &&
        information[0].nFileIndexHigh == information[1].nFileIndexHigh &&
        information[0].nFileIndexLow == information[1].nFileIndexLow;
#else
    *out = information[0].st_dev == information[1].st_dev && information[0].st_ino == information[1].st_ino;
#endif
    return 0;
}

#ifdef _WIN32
/* Microsoft CRT argv quoting: double every backslash before a quote or the closing
 * delimiter, and escape literal quotes. Every argument, including empty ones, is quoted.
 * https://learn.microsoft.com/cpp/c-language/parsing-c-command-line-arguments */
static void yv_process_quote(yv_string *command, yv_str arg, uint32_t line, uint32_t col) {
    yv_string_push(command, (yv_str){"\"", 1}, line, col);
    size_t backslashes = 0;
    for (size_t i = 0; i < arg.len; i++) {
        char c = arg.ptr[i];
        if (c == '\\') { backslashes++; continue; }
        size_t copies = c == '"' ? backslashes * 2 + 1 : backslashes;
        for (size_t j = 0; j < copies; j++) yv_string_push(command, (yv_str){"\\", 1}, line, col);
        backslashes = 0;
        yv_string_push(command, (yv_str){arg.ptr + i, 1}, line, col);
    }
    for (size_t j = 0; j < backslashes * 2; j++) yv_string_push(command, (yv_str){"\\", 1}, line, col);
    yv_string_push(command, (yv_str){"\"", 1}, line, col);
}
#endif

#ifndef _WIN32
/* Launches hold this only for creation/CLOEXEC/fork, so a concurrent launch can never
 * inherit another launch's briefly non-CLOEXEC error pipe. Never held while waiting. */
static pthread_mutex_t yv_spawn_lock = PTHREAD_MUTEX_INITIALIZER;
#endif

/* args excludes argv[0]. No shell, PATH search, environment mutation, or detached child.
 * Negative successful result means POSIX signal termination; errors describe failure
 * to launch/wait, never an ordinary nonzero child exit. */
static int yv_process_run(yv_str program, yv_vec args, bool stderr_only, int64_t *out, int64_t *code, uint32_t line, uint32_t col) {
    if (program.len == 0 || memchr(program.ptr, 0, program.len) != NULL) return 3;
    const yv_string *strings = (const yv_string *)args.ptr;
    for (int64_t i = 0; i < args.len; i++) {
        if (strings[i].len > 0 && memchr(strings[i].ptr, 0, (size_t)strings[i].len) != NULL) return 3;
    }
    char *p = yv_path_copy(program, line, col);
    yv_flush();
#ifdef _WIN32
    wchar_t *application = yv_wide(p);
    free(p);
    if (application == NULL) return 3;
    yv_string command = {0};
    yv_process_quote(&command, program, line, col);
    for (int64_t i = 0; i < args.len; i++) {
        yv_string_push(&command, (yv_str){" ", 1}, line, col);
        yv_process_quote(&command, yv_string_view(&strings[i]), line, col);
    }
    char *bytes = yv_path_copy(yv_string_view(&command), line, col);
    yv_string_drop(&command);
    int wide_length = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, bytes, -1, NULL, 0);
    if (wide_length <= 0 || wide_length > 32767) {
        free(bytes); free(application); return 3;
    }
    wchar_t *command_line = yv_wide(bytes);
    free(bytes);
    if (command_line == NULL) { free(application); return 3; }
    HANDLE handles[3] = {NULL, NULL, NULL};
    DWORD sources[3] = {STD_INPUT_HANDLE, stderr_only ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE, STD_ERROR_HANDLE};
    DWORD error = 0;
    for (unsigned i = 0; i < 3; i++) {
        HANDLE original = GetStdHandle(sources[i]);
        if (original == NULL || original == INVALID_HANDLE_VALUE) { error = ERROR_INVALID_HANDLE; break; }
        if (!DuplicateHandle(GetCurrentProcess(), original, GetCurrentProcess(), &handles[i], 0, TRUE, DUPLICATE_SAME_ACCESS)) {
            error = GetLastError(); break;
        }
    }
    STARTUPINFOEXW startup = {0};
    startup.StartupInfo.cb = sizeof startup;
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = handles[0];
    startup.StartupInfo.hStdOutput = handles[1];
    startup.StartupInfo.hStdError = handles[2];
    SIZE_T attribute_bytes = 0;
    bool attributes_initialized = false;
    if (error == 0) {
        InitializeProcThreadAttributeList(NULL, 1, 0, &attribute_bytes);
        startup.lpAttributeList = (LPPROC_THREAD_ATTRIBUTE_LIST)malloc(attribute_bytes);
        if (startup.lpAttributeList == NULL) yv_panic("P-OOM", "out of memory", line, col);
        if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &attribute_bytes)) error = GetLastError();
        else {
            attributes_initialized = true;
            if (!UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    handles, sizeof handles, NULL, NULL)) error = GetLastError();
        }
    }
    PROCESS_INFORMATION child = {0};
    if (error == 0 && !CreateProcessW(application, command_line, NULL, NULL, TRUE,
            EXTENDED_STARTUPINFO_PRESENT, NULL, NULL, &startup.StartupInfo, &child)) error = GetLastError();
    if (attributes_initialized) DeleteProcThreadAttributeList(startup.lpAttributeList);
    free(startup.lpAttributeList);
    for (unsigned i = 0; i < 3; i++) if (handles[i] != NULL) CloseHandle(handles[i]);
    free(command_line);
    free(application);
    if (error != 0) { *code = error; return 2; }
    CloseHandle(child.hThread);
    DWORD wait = WaitForSingleObject(child.hProcess, INFINITE);
    DWORD status = 0;
    if (wait != WAIT_OBJECT_0) error = GetLastError();
    else if (!GetExitCodeProcess(child.hProcess, &status)) error = GetLastError();
    CloseHandle(child.hProcess);
    if (error != 0) { *code = error; return 2; }
    *out = (int64_t)status;
#else
    if ((uint64_t)args.len > SIZE_MAX / sizeof(char *) - 2) yv_capacity_overflow(line, col);
    char **argv = (char **)calloc((size_t)args.len + 2, sizeof(char *));
    if (argv == NULL) yv_panic("P-OOM", "out of memory", line, col);
    argv[0] = p;
    for (int64_t i = 0; i < args.len; i++) argv[i + 1] = yv_path_copy(yv_string_view(&strings[i]), line, col);
    int errors[2] = {-1, -1};
    /* Serialize only creation/CLOEXEC/fork, so a concurrent launch cannot inherit
     * the briefly non-CLOEXEC error pipe. Never hold this mutex while waiting. */
    int failure = pthread_mutex_lock(&yv_spawn_lock);
    bool locked = failure == 0;
    if (failure == 0 && pipe(errors) < 0) failure = errno;
    /* Closed standard streams must not let the launch-error pipe occupy fd 0/1/2:
     * stdout redirection below must never replace our error-reporting descriptor. */
    for (unsigned i = 0; failure == 0 && i < 2; i++) {
        if (errors[i] <= STDERR_FILENO) {
            int moved = fcntl(errors[i], F_DUPFD, STDERR_FILENO + 1);
            if (moved < 0) failure = errno;
            else { close(errors[i]); errors[i] = moved; }
        }
    }
    if (failure == 0 && (fcntl(errors[0], F_SETFD, FD_CLOEXEC) < 0 ||
                        fcntl(errors[1], F_SETFD, FD_CLOEXEC) < 0)) failure = errno;
    pid_t pid = -1;
    if (failure == 0) {
        pid = fork();
        if (pid < 0) failure = errno;
        else if (pid == 0) {
            /* Only async-signal-safe calls between fork and exec, including failure reporting. */
            close(errors[0]);
            int error = 0;
            if (stderr_only) {
                int rc;
                do rc = dup2(STDERR_FILENO, STDOUT_FILENO); while (rc < 0 && errno == EINTR);
                if (rc < 0) error = errno;
            }
            if (error == 0) {
                extern char **environ;
                execve(p, argv, environ);
                error = errno;
            }
            const char *data = (const char *)&error;
            size_t left = sizeof error;
            while (left > 0) {
                ssize_t n = write(errors[1], data, left);
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) break;
                data += n;
                left -= (size_t)n;
            }
            _exit(127);
        }
    }
    if (locked) {
        int unlocked = pthread_mutex_unlock(&yv_spawn_lock);
        if (failure == 0 && unlocked != 0) failure = unlocked;
    }
    if (errors[1] >= 0) close(errors[1]);
    int status = 0, launch_error = 0;
    if (pid > 0) {
        size_t got = 0;
        while (got < sizeof launch_error) {
            ssize_t n = read(errors[0], (char *)&launch_error + got, sizeof launch_error - got);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) { failure = errno; break; }
            if (n == 0) break;
            got += (size_t)n;
        }
        if (got != 0 && got != sizeof launch_error && failure == 0) failure = EIO;
        if (got == sizeof launch_error) failure = launch_error;
        pid_t waited;
        do waited = waitpid(pid, &status, 0); while (waited < 0 && errno == EINTR);
        if (waited < 0 && failure == 0) failure = errno;
    }
    if (errors[0] >= 0) close(errors[0]);
    for (int64_t i = 0; i <= args.len; i++) free(argv[i]);
    free(argv);
    if (failure != 0) { *code = failure; return 2; }
    if (WIFEXITED(status)) *out = WEXITSTATUS(status);
    else if (WIFSIGNALED(status)) *out = -(int64_t)WTERMSIG(status);
    else { *code = EIO; return 2; }
#endif
    return 0;
}

/* ---- process.runWith: explicit environment, file-backed streams and a deadline. ----
 * env is the child's complete environment ("NAME=VALUE" entries; nothing is inherited).
 * An empty stream path means the null device; identical non-empty stdout/stderr paths
 * share one open file. Outputs are created or truncated. The child leads its own
 * process group (POSIX) or job (Windows); at the deadline, and again when the call
 * returns, every process still in that group/job is terminated. Results: exit_code is
 * the normal exit status or -1; signal_number is the POSIX terminating signal or 0;
 * a deadline reports timed_out with exit_code -1 and signal_number 0. */
static int64_t yv_monotonic_ms(void) {
#ifdef _WIN32
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (int64_t)(counter.QuadPart / frequency.QuadPart) * 1000 +
           (int64_t)(counter.QuadPart % frequency.QuadPart) * 1000 / (int64_t)frequency.QuadPart;
#else
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (int64_t)now.tv_sec * 1000 + (int64_t)(now.tv_nsec / 1000000);
#endif
}

static bool yv_process_env_valid(yv_str entry) {
    if (entry.len == 0 || memchr(entry.ptr, 0, entry.len) != NULL) return false;
    const char *equals = (const char *)memchr(entry.ptr, '=', entry.len);
    return equals != NULL && equals != entry.ptr;
}

/* runCapture shares validation, direct argv/env, group/job launch and status
 * decoding with runWith. Both read ends are serviced by the calling worker.
 * Keep draining after the per-stream limit; never wait for EOF from a
 * descendant. The vectors are reserved before launching (no live-child OOM). */
typedef struct {
    yv_vec *bytes[2];
    bool *truncated[2];
    int64_t limit;
    int stdin_fd_plus_one;
} yv_capture;

static void yv_capture_keep(yv_capture *capture, unsigned stream, const char *data, size_t n) {
    yv_vec *v = capture->bytes[stream];
    size_t room = (size_t)(capture->limit - v->len);
    if (n > room) {
        *capture->truncated[stream] = true;
        n = room;
    }
    if (n != 0) {
        memcpy((char *)v->ptr + v->len, data, n);
        v->len += (int64_t)n;
    }
}

#ifdef _WIN32
static DWORD yv_capture_error(void) {
    DWORD error = GetLastError();
    return error ? error : ERROR_GEN_FAILURE;
}

/* One chunk per stream per turn so a continuously producing stream cannot
 * starve the other stream or deadline. After termination consume a snapshot
 * of the queued bytes, not unbounded input from a surviving pipe writer. */
static DWORD yv_capture_pump(yv_capture *capture, HANDLE readers[2], bool final, bool *progress) {
    char data[16384];
    *progress = false;
    for (unsigned i = 0; i < 2; i++) {
        if (!readers[i]) continue;
        DWORD pending = 0;
        if (!PeekNamedPipe(readers[i], NULL, 0, NULL, &pending, NULL)) {
            DWORD e = GetLastError();
            if (e != ERROR_BROKEN_PIPE) return e ? e : ERROR_GEN_FAILURE;
            CloseHandle(readers[i]);
            readers[i] = NULL;
            continue;
        }
        while (pending) {
            DWORD n = 0;
            DWORD requested = pending < sizeof data ? pending : (DWORD)sizeof data;
            if (!ReadFile(readers[i], data, requested, &n, NULL)) {
                DWORD e = GetLastError();
                return e ? e : ERROR_GEN_FAILURE;
            }
            if (!n) return ERROR_READ_FAULT;
            *progress = true;
            yv_capture_keep(capture, i, data, n);
            if (!final) break;
            pending -= n;
        }
    }
    return 0;
}
#else
#include <poll.h>
#include <sys/ioctl.h>

/* Caller holds yv_spawn_lock. Keep both ends above fd 2, and only the
 * parent's end nonblocking. The child gets blocking stdout/stderr via dup2. */
static int yv_capture_pipe(int *reader, int *writer) {
    int fds[2];
    if (pipe(fds) != 0) return errno;
    int error = 0;
    for (unsigned i = 0; i < 2; i++) {
        if (fds[i] <= STDERR_FILENO) {
            int moved = fcntl(fds[i], F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
            if (moved < 0) { error = errno; break; }
            close(fds[i]);
            fds[i] = moved;
        } else if (fcntl(fds[i], F_SETFD, FD_CLOEXEC) < 0) { error = errno; break; }
    }
    if (!error && fcntl(fds[0], F_SETFL, O_NONBLOCK) < 0) error = errno;
    if (error) {
        close(fds[0]);
        close(fds[1]);
        return error;
    }
    *reader = fds[0];
    *writer = fds[1];
    return 0;
}

static int yv_capture_pump(yv_capture *capture, int readers[2], bool final, bool *progress) {
    char data[16384];
    *progress = false;
    for (unsigned i = 0; i < 2; i++) {
        if (readers[i] < 0) continue;
        /* The leader is gone on the final pass. Read only bytes already in
         * the pipe, even if a descendant escaped the group and kept it open. */
        int pending = (int)sizeof data;
        if (final && ioctl(readers[i], FIONREAD, &pending) < 0) return errno;
        while (pending > 0) {
            size_t want = (size_t)pending < sizeof data ? (size_t)pending : sizeof data;
            ssize_t n = read(readers[i], data, want);
            if (n < 0) {
                if (errno == EINTR && final) continue;
                if (!final && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) break;
                return errno;
            }
            if (n == 0) {
                close(readers[i]);
                readers[i] = -1;
                break;
            }
            *progress = true;
            yv_capture_keep(capture, i, data, (size_t)n);
            if (!final) break;
            pending -= (int)n;
        }
    }
    return 0;
}

#ifdef __APPLE__
/* XNU killpg skips zombies and reports EPERM when there was nobody to
 * signal. Confirm that case before reaping the leader; an inaccessible,
 * truncated or still-live group must remain a supervision failure. */
static bool yv_capture_group_exited(pid_t pid) {
    int mib[] = {CTL_KERN, KERN_PROC, KERN_PROC_PGRP, pid};
    struct kinfo_proc members[8];
    size_t size = sizeof members;
    if (sysctl(mib, 4, members, &size, NULL, 0) < 0 ||
        size > sizeof members || size % sizeof members[0]) return false;
    for (size_t i = 0; i < size / sizeof members[0]; ++i) {
        if (members[i].kp_proc.p_stat != SZOMB) return false;
    }
    return true;
}
#endif

/* Observe exit without reaping: the PID stays pinned until after killpg. */
static int yv_capture_watch(yv_capture *capture, int readers[2], pid_t pid, int64_t start,
                            int64_t timeout_ms, bool *timed_out) {
    for (;;) {
        siginfo_t info = {0};
        if (waitid(P_PID, (id_t)pid, &info, WEXITED | WNOHANG | WNOWAIT) < 0) {
            if (errno != EINTR) return errno;
        } else if (info.si_pid == pid) return 0;
        int64_t left = timeout_ms - (yv_monotonic_ms() - start);
        if (left <= 0) { *timed_out = true; return 0; }
        bool progress;
        int error = yv_capture_pump(capture, readers, false, &progress);
        if (error) return error;
        if (!progress) {
            struct pollfd fds[2] = {{readers[0], POLLIN, 0}, {readers[1], POLLIN, 0}};
            if (poll(fds, 2, left > 4 ? 4 : (int)left) < 0 && errno != EINTR) return errno;
        }
    }
}
#endif

static int yv_process_launch(yv_capture *capture, yv_str program, yv_vec args, yv_vec env, yv_str in_path, yv_str out_path,
                               yv_str err_path, int64_t timeout_ms, int64_t *exit_code, int64_t *signal_number,
                               bool *timed_out, int64_t *elapsed_ms, int64_t *code, uint32_t line, uint32_t col) {
    *exit_code = -1;
    *signal_number = 0;
    *timed_out = false;
    *elapsed_ms = 0;
    if (program.len == 0 || memchr(program.ptr, 0, program.len) != NULL || timeout_ms < 0) return 3;
    const yv_string *strings = (const yv_string *)args.ptr;
    for (int64_t i = 0; i < args.len; i++) {
        if (strings[i].len > 0 && memchr(strings[i].ptr, 0, (size_t)strings[i].len) != NULL) return 3;
    }
    const yv_string *entries = (const yv_string *)env.ptr;
    for (int64_t i = 0; i < env.len; i++) {
        if (!yv_process_env_valid(yv_string_view(&entries[i]))) return 3;
    }
    yv_str paths[3] = {in_path, out_path, err_path};
    for (unsigned i = 0; i < 3; i++) {
        if (paths[i].len > 0 && memchr(paths[i].ptr, 0, paths[i].len) != NULL) return 3;
    }
    if (capture) {
        for (unsigned i = 0; i < 2; i++) {
            yv_vec *v = capture->bytes[i];
            yv_grow_capped(&v->ptr, &v->cap, 1, capture->limit, capture->limit, line, col);
        }
    }
    bool shared = out_path.len > 0 && out_path.len == err_path.len && memcmp(out_path.ptr, err_path.ptr, out_path.len) == 0;
#ifdef _WIN32
    char *p = yv_path_copy(program, line, col);
    wchar_t *application = yv_wide(p);
    free(p);
    if (application == NULL) return 3;
    yv_string command = {0};
    yv_process_quote(&command, program, line, col);
    for (int64_t i = 0; i < args.len; i++) {
        yv_string_push(&command, (yv_str){" ", 1}, line, col);
        yv_process_quote(&command, yv_string_view(&strings[i]), line, col);
    }
    char *bytes = yv_path_copy(yv_string_view(&command), line, col);
    yv_string_drop(&command);
    int wide_length = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, bytes, -1, NULL, 0);
    wchar_t *command_line = wide_length > 0 && wide_length <= 32767 ? yv_wide(bytes) : NULL;
    free(bytes);
    if (command_line == NULL) { free(application); return 3; }
    /* The environment block: entries sorted by name, case-insensitively, then a final NUL. */
    wchar_t **wide_entries = (wchar_t **)calloc((size_t)env.len + 1, sizeof(wchar_t *));
    if (wide_entries == NULL) yv_panic("P-OOM", "out of memory", line, col);
    bool convertible = true;
    size_t block_units = 1;
    for (int64_t i = 0; i < env.len; i++) {
        char *entry = yv_path_copy(yv_string_view(&entries[i]), line, col);
        wide_entries[i] = yv_wide(entry);
        free(entry);
        if (wide_entries[i] == NULL) { convertible = false; break; }
        block_units += wcslen(wide_entries[i]) + 1;
    }
    for (int64_t i = 1; convertible && i < env.len; i++) {
        wchar_t *moving = wide_entries[i];
        int moving_name = (int)(wcschr(moving + 1, L'=') - moving);
        int64_t j = i;
        while (j > 0) {
            wchar_t *before = wide_entries[j - 1];
            int before_name = (int)(wcschr(before + 1, L'=') - before);
            if (CompareStringOrdinal(before, before_name, moving, moving_name, TRUE) != CSTR_GREATER_THAN) break;
            wide_entries[j] = before;
            j--;
        }
        wide_entries[j] = moving;
    }
    wchar_t *block = NULL;
    if (convertible) {
        if (env.len == 0) block_units = 2;
        block = (wchar_t *)calloc(block_units, sizeof(wchar_t));
        if (block == NULL) yv_panic("P-OOM", "out of memory", line, col);
        size_t at = 0;
        for (int64_t i = 0; i < env.len; i++) {
            size_t n = wcslen(wide_entries[i]) + 1;
            memcpy(block + at, wide_entries[i], n * sizeof(wchar_t));
            at += n;
        }
    }
    for (int64_t i = 0; i < env.len; i++) free(wide_entries[i]);
    free(wide_entries);
    if (block == NULL) { free(command_line); free(application); return 3; }
    HANDLE readers[2] = {NULL, NULL};
    HANDLE handles[3] = {NULL, NULL, NULL};
    DWORD error = 0;
    SECURITY_ATTRIBUTES inherit = {sizeof inherit, NULL, TRUE};
    for (unsigned i = 0; i < 3 && error == 0; i++) {
        if (capture && i > 0) {
            HANDLE reader, writer;
            if (!CreatePipe(&reader, &writer, &inherit, 65536)) error = yv_capture_error();
            else {
                readers[i - 1] = reader;
                handles[i] = writer;
                if (!SetHandleInformation(reader, HANDLE_FLAG_INHERIT, 0)) error = yv_capture_error();
            }
            continue;
        }
        if (i == 2 && shared) {
            if (!DuplicateHandle(GetCurrentProcess(), handles[1], GetCurrentProcess(), &handles[2], 0, TRUE,
                                 DUPLICATE_SAME_ACCESS)) { error = GetLastError(); handles[2] = NULL; }
            continue;
        }
        wchar_t *name = NULL;
        if (paths[i].len > 0) {
            char *path = yv_path_copy(paths[i], line, col);
            name = yv_wide(path);
            free(path);
            if (name == NULL) { error = ERROR_NO_UNICODE_TRANSLATION; break; }
        }
        DWORD access = i == 0 ? GENERIC_READ : GENERIC_WRITE;
        DWORD disposition = (i == 0 || name == NULL) ? OPEN_EXISTING : CREATE_ALWAYS;
        HANDLE h = CreateFileW(name ? name : L"NUL", access, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                               &inherit, disposition, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h == INVALID_HANDLE_VALUE) error = GetLastError();
        else handles[i] = h;
        free(name);
    }
    STARTUPINFOEXW startup = {0};
    startup.StartupInfo.cb = sizeof startup;
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = handles[0];
    startup.StartupInfo.hStdOutput = handles[1];
    startup.StartupInfo.hStdError = handles[2];
    SIZE_T attribute_bytes = 0;
    bool attributes_initialized = false;
    if (error == 0) {
        InitializeProcThreadAttributeList(NULL, 1, 0, &attribute_bytes);
        startup.lpAttributeList = (LPPROC_THREAD_ATTRIBUTE_LIST)malloc(attribute_bytes);
        if (startup.lpAttributeList == NULL) yv_panic("P-OOM", "out of memory", line, col);
        if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &attribute_bytes)) error = GetLastError();
        else {
            attributes_initialized = true;
            if (!UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    handles, sizeof handles, NULL, NULL)) error = GetLastError();
        }
    }
    HANDLE job = NULL;
    if (error == 0) {
        job = CreateJobObjectW(NULL, NULL);
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (job == NULL) error = GetLastError();
        else if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof limits)) error = GetLastError();
    }
    PROCESS_INFORMATION child = {0};
    int64_t start = yv_monotonic_ms();
    bool created = false;
    if (error == 0) {
        if (CreateProcessW(application, command_line, NULL, NULL, TRUE,
                           EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT | CREATE_SUSPENDED,
                           block, NULL, &startup.StartupInfo, &child)) created = true;
        else error = GetLastError();
    }
    if (created && !AssignProcessToJobObject(job, child.hProcess)) {
        error = GetLastError();
        TerminateProcess(child.hProcess, 1);
        WaitForSingleObject(child.hProcess, INFINITE);
    }
    if (created && error == 0 && ResumeThread(child.hThread) == (DWORD)-1) {
        error = GetLastError();
        TerminateJobObject(job, 1);
        WaitForSingleObject(child.hProcess, INFINITE);
    }
    if (attributes_initialized) DeleteProcThreadAttributeList(startup.lpAttributeList);
    free(startup.lpAttributeList);
    for (unsigned i = 0; i < 3; i++) if (handles[i] != NULL) CloseHandle(handles[i]);
    free(block);
    free(command_line);
    free(application);
    if (created) CloseHandle(child.hThread);
    bool launched = error == 0;
    if (launched && capture) {
        bool progress = false;
        for (;;) {
            DWORD wait = WaitForSingleObject(child.hProcess, 0);
            if (wait == WAIT_OBJECT_0) break;
            if (wait != WAIT_TIMEOUT) { error = yv_capture_error(); break; }
            if (yv_monotonic_ms() - start >= timeout_ms) { *timed_out = true; break; }
            error = yv_capture_pump(capture, readers, false, &progress);
            if (error) break;
            if (!progress) Sleep(1);
        }
        if (!TerminateJobObject(job, 1)) {
            if (!error) error = yv_capture_error();
            TerminateProcess(child.hProcess, 1);
        }
        if (WaitForSingleObject(child.hProcess, INFINITE) != WAIT_OBJECT_0 && !error) error = yv_capture_error();
        *elapsed_ms = yv_monotonic_ms() - start;
        if (!error && !*timed_out) {
            DWORD status = 0;
            if (GetExitCodeProcess(child.hProcess, &status)) *exit_code = (int64_t)status;
            else error = yv_capture_error();
        }
        if (!error) error = yv_capture_pump(capture, readers, true, &progress);
    } else if (error == 0) {
        DWORD wait = WaitForSingleObject(child.hProcess, timeout_ms > 0 ? (DWORD)(timeout_ms > 0x7FFFFFFF ? 0x7FFFFFFF : timeout_ms) : INFINITE);
        if (wait == WAIT_TIMEOUT) {
            *timed_out = true;
            TerminateJobObject(job, 1);
            if (WaitForSingleObject(child.hProcess, INFINITE) != WAIT_OBJECT_0) error = GetLastError();
        } else if (wait != WAIT_OBJECT_0) error = GetLastError();
        DWORD status = 0;
        if (error == 0 && !*timed_out) {
            if (GetExitCodeProcess(child.hProcess, &status)) *exit_code = (int64_t)status;
            else error = GetLastError();
        }
        *elapsed_ms = yv_monotonic_ms() - start;
    }
    if (created) CloseHandle(child.hProcess);
    if (job != NULL) { TerminateJobObject(job, 1); CloseHandle(job); }
    for (unsigned i = 0; i < 2; i++) if (readers[i]) CloseHandle(readers[i]);
    if (error != 0) { *code = capture && launched ? -(int64_t)error : (int64_t)error; return 2; }
#else
    int readers[2] = {-1, -1};
    int fds[3] = {-1, -1, -1};
    int failure = 0;
    for (unsigned i = 0; i < (capture ? 1u : 3u) && failure == 0; i++) {
        int fd;
        if (i == 0 && capture && capture->stdin_fd_plus_one != 0) {
            do fd = fcntl(capture->stdin_fd_plus_one - 1, F_DUPFD_CLOEXEC, 3);
            while (fd < 0 && errno == EINTR);
        } else if (i == 2 && shared) fd = fcntl(fds[1], F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
        else {
            char *path = paths[i].len > 0 ? yv_path_copy(paths[i], line, col) : NULL;
            int flags = (i == 0 ? O_RDONLY : (O_WRONLY | (path ? O_CREAT | O_TRUNC : 0))) | O_CLOEXEC;
            do fd = open(path ? path : "/dev/null", flags, 0666); while (fd < 0 && errno == EINTR);
            free(path);
            /* Keep every stream descriptor above 2 so the child's dup2 order cannot clobber one. */
            if (fd >= 0 && fd <= STDERR_FILENO) {
                int moved = fcntl(fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
                int saved = errno;
                close(fd);
                errno = saved;
                fd = moved;
            }
        }
        if (fd < 0) failure = errno;
        else fds[i] = fd;
    }
    char **argv = NULL, **envp = NULL;
    char *p = NULL;
    pid_t pid = -1;
    int errors[2] = {-1, -1};
    int64_t start = yv_monotonic_ms();
    if (failure == 0) {
        if ((uint64_t)args.len > SIZE_MAX / sizeof(char *) - 2 ||
            (uint64_t)env.len > SIZE_MAX / sizeof(char *) - 1) yv_capacity_overflow(line, col);
        p = yv_path_copy(program, line, col);
        argv = (char **)calloc((size_t)args.len + 2, sizeof(char *));
        envp = (char **)calloc((size_t)env.len + 1, sizeof(char *));
        if (argv == NULL || envp == NULL) yv_panic("P-OOM", "out of memory", line, col);
        argv[0] = p;
        for (int64_t i = 0; i < args.len; i++) argv[i + 1] = yv_path_copy(yv_string_view(&strings[i]), line, col);
        for (int64_t i = 0; i < env.len; i++) envp[i] = yv_path_copy(yv_string_view(&entries[i]), line, col);
        yv_flush();
        int locked_status = pthread_mutex_lock(&yv_spawn_lock);
        bool locked = locked_status == 0;
        failure = locked_status;
        for (unsigned i = 0; capture && failure == 0 && i < 2; i++) {
            failure = yv_capture_pipe(&readers[i], &fds[i + 1]);
        }
        if (failure == 0 && pipe(errors) < 0) failure = errno;
        for (unsigned i = 0; failure == 0 && i < 2; i++) {
            if (errors[i] <= STDERR_FILENO) {
                int moved = fcntl(errors[i], F_DUPFD, STDERR_FILENO + 1);
                if (moved < 0) failure = errno;
                else { close(errors[i]); errors[i] = moved; }
            }
        }
        if (failure == 0 && (fcntl(errors[0], F_SETFD, FD_CLOEXEC) < 0 ||
                            fcntl(errors[1], F_SETFD, FD_CLOEXEC) < 0)) failure = errno;
        start = yv_monotonic_ms();
        if (failure == 0) {
            pid = fork();
            if (pid < 0) failure = errno;
            else if (pid == 0) {
                /* Only async-signal-safe calls between fork and exec, including failure reporting. */
                close(errors[0]);
                int error = 0;
                /* The parent waits on the exec error pipe before it signals the group. */
                if (setpgid(0, 0) < 0) error = errno;
                for (int i = 0; error == 0 && i < 3; i++) {
                    int rc;
                    do rc = dup2(fds[i], i); while (rc < 0 && errno == EINTR);
                    if (rc < 0) error = errno;
                }
                if (error == 0) {
                    struct sigaction action;
                    memset(&action, 0, sizeof action);
                    action.sa_handler = SIG_DFL;
                    sigemptyset(&action.sa_mask);
                    (void)sigaction(SIGPIPE, &action, NULL);
                    sigset_t none;
                    sigemptyset(&none);
                    (void)pthread_sigmask(SIG_SETMASK, &none, NULL);
                    execve(p, argv, envp);
                    error = errno;
                }
                const char *data = (const char *)&error;
                size_t left = sizeof error;
                while (left > 0) {
                    ssize_t n = write(errors[1], data, left);
                    if (n < 0 && errno == EINTR) continue;
                    if (n <= 0) break;
                    data += n;
                    left -= (size_t)n;
                }
                _exit(127);
            }
        }
        if (locked) {
            int unlocked = pthread_mutex_unlock(&yv_spawn_lock);
            if (failure == 0 && unlocked != 0) failure = unlocked;
        }
    }
    if (errors[1] >= 0) close(errors[1]);
    for (unsigned i = 0; i < 3; i++) if (fds[i] >= 0) close(fds[i]);
    int status = 0;
    bool reaped = false, launched = false;
    if (pid > 0) {
        int launch_error = 0;
        size_t got = 0;
        while (got < sizeof launch_error) {
            if (capture) {
                int64_t left = timeout_ms - (yv_monotonic_ms() - start);
                struct pollfd launch = {errors[0], POLLIN, 0};
                int ready = poll(&launch, 1, left > 0 ? (int)left : 0);
                if (ready < 0 && errno == EINTR) continue;
                if (ready < 0) { failure = errno; break; }
                if (ready == 0) { *timed_out = true; break; }
            }
            ssize_t n = read(errors[0], (char *)&launch_error + got, sizeof launch_error - got);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) { failure = errno; break; }
            if (n == 0) break;
            got += (size_t)n;
        }
        if (got != 0 && got != sizeof launch_error && failure == 0) failure = EIO;
        if (got == sizeof launch_error) failure = launch_error;
        if (capture) {
            launched = !failure && !*timed_out;
            if (launched) failure = yv_capture_watch(capture, readers, pid, start, timeout_ms, timed_out);
            /* No group signal after reaping: the PID might have been reused.
             * A deadline in the launch handshake can precede setpgid. */
            if (!launched || failure != ECHILD) {
                if (kill(-pid, SIGKILL) < 0 && errno != ESRCH && !failure) {
                    int group_error = errno;
#ifdef __APPLE__
                    if (group_error == EPERM && launched && !*timed_out && yv_capture_group_exited(pid))
                        group_error = 0;
#endif
                    failure = group_error;
                }
                if (*timed_out || failure) (void)kill(pid, SIGKILL);
            }
            timeout_ms = 0; /* Drain/watch is over. Always join the direct child below. */
        }
        long pause_ns = 1000000;
        for (;;) {
            bool polling = failure == 0 && timeout_ms > 0;
            pid_t waited = waitpid(pid, &status, polling ? WNOHANG : 0);
            if (waited == pid) { reaped = true; break; }
            if (waited < 0) {
                if (errno == EINTR) continue;
                if (failure == 0) failure = errno;
                break;
            }
            if (yv_monotonic_ms() - start >= timeout_ms) {
                *timed_out = true;
                (void)kill(-pid, SIGKILL);
                (void)kill(pid, SIGKILL);
                timeout_ms = 0;
                continue;
            }
            struct timespec pause = {0, pause_ns};
            (void)nanosleep(&pause, NULL);
            if (pause_ns < 10000000) pause_ns *= 2;
        }
        *elapsed_ms = yv_monotonic_ms() - start;
        if (capture) {
            bool progress;
            if (!failure) failure = yv_capture_pump(capture, readers, true, &progress);
        } else {
            /* The group outlives its reaped leader only while members remain, so its id is not reused. */
            (void)kill(-pid, SIGKILL);
        }
    }
    for (unsigned i = 0; i < 2; i++) if (readers[i] >= 0) close(readers[i]);
    if (errors[0] >= 0) close(errors[0]);
    if (argv != NULL) for (int64_t i = 0; i <= args.len; i++) free(argv[i]);
    if (envp != NULL) for (int64_t i = 0; i < env.len; i++) free(envp[i]);
    free(argv);
    free(envp);
    if (failure != 0) { *code = launched ? -(int64_t)failure : (int64_t)failure; return 2; }
    if (!reaped) { *code = launched ? -EIO : EIO; return 2; }
    if (*timed_out) return 0;
    if (WIFEXITED(status)) *exit_code = WEXITSTATUS(status);
    else if (WIFSIGNALED(status)) *signal_number = WTERMSIG(status);
    else { *code = launched ? -EIO : EIO; return 2; }
#endif
    return 0;
}

static int yv_process_run_with(yv_str program, yv_vec args, yv_vec env, yv_str in_path, yv_str out_path,
                               yv_str err_path, int64_t timeout_ms, int64_t *exit_code, int64_t *signal_number,
                               bool *timed_out, int64_t *elapsed_ms, int64_t *code, uint32_t line, uint32_t col) {
    return yv_process_launch(NULL, program, args, env, in_path, out_path, err_path, timeout_ms,
                             exit_code, signal_number, timed_out, elapsed_ms, code, line, col);
}

/* runCapture alone uses negative Io payloads for post-launch supervision
 * errors, positive for setup/launch. A nonzero exit or timeout is still Exit. */
static int yv_process_run_capture(yv_str program, yv_vec args, yv_vec env, int64_t timeout_ms, int64_t limit,
                                  yv_vec *out, yv_vec *err, bool *out_truncated, bool *err_truncated,
                                  int64_t *exit_code, int64_t *signal_number, bool *timed_out,
                                  int64_t *elapsed_ms, int64_t *code, uint32_t line, uint32_t col) {
    out->len = err->len = 0;
    *out_truncated = *err_truncated = false;
    if (limit < 0 || limit > 8388608 || timeout_ms < 1 || timeout_ms > INT32_MAX ||
        out == err || out_truncated == err_truncated) return 3;
#ifdef _WIN32
    /* Require an explicit executable path, not a batch file or implicit search.
     * This restriction is local to runCapture; runWith keeps its legacy ABI. */
    if (program.len < 5 || (!memchr(program.ptr, '/', program.len) &&
                            !memchr(program.ptr, '\\', program.len))) return 3;
    const char *ext = program.ptr + program.len - 4;
    if (ext[0] != '.' || (ext[1] != 'e' && ext[1] != 'E') ||
        (ext[2] != 'x' && ext[2] != 'X') || (ext[3] != 'e' && ext[3] != 'E')) return 3;
#endif
    yv_capture capture = {{out, err}, {out_truncated, err_truncated}, limit, 0};
    yv_str null_path = {"", 0};
    int status = yv_process_launch(&capture, program, args, env, null_path, null_path, null_path, timeout_ms,
                                   exit_code, signal_number, timed_out, elapsed_ms, code, line, col);
    if (status != 0) {
        out->len = err->len = 0;
        *out_truncated = *err_truncated = false;
    }
    return status;
}

#if defined(__linux__) && defined(O_PATH) && defined(SO_DOMAIN) && defined(SO_PEERCRED)
enum { YV_DIR_PACKET_BYTES = 65536, YV_DIR_PACKET_FDS = 65 };

static int yv_dir_packet_is_dir(int fd) {
    struct stat st;
    int flags, rc;
    do flags = fcntl(fd, F_GETFL); while (flags < 0 && errno == EINTR);
    if (flags < 0) return errno;
    if (!(flags & O_PATH)) return EINVAL;
    do rc = fstat(fd, &st); while (rc < 0 && errno == EINTR);
    if (rc < 0) return errno;
    return S_ISDIR(st.st_mode) ? 0 : ENOTDIR;
}

/* Returns errno or 0. On success the caller owns *reader. */
static int yv_dir_packet_prepare(yv_str data, const yv_fs_dir *dirs,
                                 size_t count, int *reader) {
    *reader = -1;
    if (data.len == 0 || data.len > YV_DIR_PACKET_BYTES || count == 0 ||
        count > YV_DIR_PACKET_FDS) return EINVAL;
    int rights[YV_DIR_PACKET_FDS];
    for (size_t i = 0; i < count; ++i) {
        int64_t v = dirs[i].fd_plus_one;
        if (v < 4 || v - 1 > INT_MAX) return EBADF;
        rights[i] = (int)(v - 1);
        int error = yv_dir_packet_is_dir(rights[i]);
        if (error) return error;
    }
    int sv[2];
    if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, sv) < 0)
        return errno;

    union {
        struct cmsghdr align;
        unsigned char bytes[CMSG_SPACE(sizeof rights)];
    } control = {0};
    struct iovec iov = {(void *)data.ptr, data.len};
    struct msghdr msg = {0};
    msg.msg_iov = &iov;
    msg.msg_iovlen = 1;
    msg.msg_control = control.bytes;
    msg.msg_controllen = CMSG_SPACE(count * sizeof(int));
    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    c->cmsg_level = SOL_SOCKET;
    c->cmsg_type = SCM_RIGHTS;
    c->cmsg_len = CMSG_LEN(count * sizeof(int));
    memcpy(CMSG_DATA(c), rights, count * sizeof(int));

    ssize_t n;
    do n = sendmsg(sv[0], &msg, MSG_DONTWAIT | MSG_NOSIGNAL);
    while (n < 0 && errno == EINTR);
    int error = n < 0 ? errno : ((size_t)n == data.len ? 0 : EIO);
    if (!error) {
        int rc;
        do rc = shutdown(sv[0], SHUT_WR); while (rc < 0 && errno == EINTR);
        if (rc < 0) error = errno;
    }
    (void)close(sv[0]);
    if (error) {
        (void)close(sv[1]); /* Also releases rights queued but never received. */
        return error;
    }
    *reader = sv[1];
    return 0;
}

static int yv_packet_run_self(
    yv_vec args, yv_vec env, yv_str data, const yv_fs_dir *dirs, size_t count,
    int64_t timeout_ms, int64_t limit, yv_vec *out, yv_vec *err,
    bool *out_cut, bool *err_cut, int64_t *exit_code, int64_t *signal_number,
    bool *timed_out, int64_t *elapsed_ms, int64_t *code,
    uint32_t line, uint32_t col)
{
    out->len = err->len = 0;
    *out_cut = *err_cut = false;
    *exit_code = -1;
    *signal_number = *elapsed_ms = *code = 0;
    *timed_out = false;
    if (limit < 0 || limit > 8388608 || timeout_ms < 1 ||
        timeout_ms > INT32_MAX || out == err || out_cut == err_cut ||
        data.len > YV_DIR_PACKET_BYTES || count == 0 ||
        count > YV_DIR_PACKET_FDS) return 3;

    int reader, error = yv_dir_packet_prepare(data, dirs, count, &reader);
    if (error) { *code = error; return 2; }
    if (reader == INT_MAX) {
        (void)close(reader);
        *code = EMFILE;
        return 2;
    }
    yv_capture cap = {{out, err}, {out_cut, err_cut}, limit, reader + 1};
    yv_str self = {"/proc/self/exe", sizeof("/proc/self/exe") - 1};
    yv_str empty = {"", 0};
    int status = yv_process_launch(&cap, self, args, env, empty, empty, empty,
                                   timeout_ms, exit_code, signal_number,
                                   timed_out, elapsed_ms, code, line, col);
    (void)close(reader);
    if (status != 0) {
        out->len = err->len = 0;
        *out_cut = *err_cut = false;
    }
    return status;
}
static int yv_dir_packet_gate(void) {
    int type = 0, domain = 0;
    socklen_t n = sizeof type;
    if (getsockopt(0, SOL_SOCKET, SO_TYPE, &type, &n) < 0) return errno;
    if (n != sizeof type || type != SOCK_SEQPACKET) return EPROTO;
    n = sizeof domain;
    if (getsockopt(0, SOL_SOCKET, SO_DOMAIN, &domain, &n) < 0) return errno;
    if (n != sizeof domain || domain != AF_UNIX) return EPROTO;

    struct ucred peer;
    n = sizeof peer;
    if (getsockopt(0, SOL_SOCKET, SO_PEERCRED, &peer, &n) < 0) return errno;
    pid_t parent = getppid();
    if (n != sizeof peer || parent <= 0 || peer.pid != parent ||
        peer.uid != geteuid()) return EPERM;
    return 0;
}

/* Called only after the stdin channel passed gate(). */
static int yv_dir_packet_restore_stdin(int fd) {
    int rc;
    /* Under the single-consumer contract fd 0 is still the socket here. */
    do rc = dup2(fd, 0); while (rc < 0 && errno == EINTR);
    int error = rc < 0 ? errno : 0;
    (void)close(fd);
    if (error) (void)close(0);
    return error;
}

static int yv_packet_receive(
    unsigned char data[static YV_DIR_PACKET_BYTES], size_t *len,
    yv_fs_dir dirs[static YV_DIR_PACKET_FDS], size_t *count)
{
    *len = *count = 0;
    int error = yv_dir_packet_gate();
    if (error) return error; /* Do not read or change unrelated stdin. */

    /* Reserve the replacement before SCM_RIGHTS can exhaust the FD limit. */
    int nullfd;
    do nullfd = open("/dev/null", O_RDONLY | O_CLOEXEC);
    while (nullfd < 0 && errno == EINTR);
    if (nullfd < 0) return errno;
    int got[YV_DIR_PACKET_FDS];
    size_t used = 0, blocks = 0;
    union {
        struct cmsghdr align;
        unsigned char bytes[CMSG_SPACE(sizeof got)];
    } control = {0};
    struct iovec iov = {data, YV_DIR_PACKET_BYTES};
    struct msghdr msg = {0};
    msg.msg_iov = &iov;
    msg.msg_iovlen = 1;
    msg.msg_control = control.bytes;
    msg.msg_controllen = sizeof control.bytes;
    ssize_t n;
    do n = recvmsg(0, &msg, MSG_CMSG_CLOEXEC | MSG_DONTWAIT);
    while (n < 0 && errno == EINTR);
    if (n < 0) {
        error = errno;
    } else {
        if ((msg.msg_flags & (MSG_TRUNC | MSG_CTRUNC)) ||
            n == 0 || n > YV_DIR_PACKET_BYTES) error = EPROTO;
        /* Even on truncation, collect or close every FD actually installed. */
        for (struct cmsghdr *c = CMSG_FIRSTHDR(&msg); c;
             c = CMSG_NXTHDR(&msg, c)) {
            if (c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS) {
                /* Linux SCM_PIDFD (UAPI 0x04, absent in older libc headers)
                 * installs a descriptor even though we reject the packet. */
                if (c->cmsg_level == SOL_SOCKET && c->cmsg_type == 0x04 &&
                    c->cmsg_len >= CMSG_LEN(sizeof(int))) {
                    int pidfd;
                    memcpy(&pidfd, CMSG_DATA(c), sizeof pidfd);
                    if (pidfd >= 0) (void)close(pidfd);
                }
                error = EPROTO;
                continue;
            }
            ++blocks;
            if (c->cmsg_len < CMSG_LEN(0)) { error = EPROTO; continue; }
            size_t bytes = c->cmsg_len - CMSG_LEN(0);
            if (bytes % sizeof(int) != 0) error = EPROTO;
            for (size_t i = 0; i < bytes / sizeof(int); ++i) {
                int fd;
                memcpy(&fd, CMSG_DATA(c) + i * sizeof fd, sizeof fd);
                if (used < YV_DIR_PACKET_FDS) got[used++] = fd;
                else { (void)close(fd); error = EPROTO; }
            }
        }
        if (blocks != 1 || used == 0) error = EPROTO;
    }

    if (!error) {
        /* Require EOF, not EAGAIN. PASSCRED + no control buffer makes even
           an extra zero-byte packet set CTRUNC; true EOF has neither flag. */
        int one = 1;
        if (setsockopt(0, SOL_SOCKET, SO_PASSCRED, &one, sizeof one) < 0) {
            error = errno;
        } else {
            unsigned char byte;
            struct iovec extra_iov = {&byte, 1};
            struct msghdr extra = {0};
            extra.msg_iov = &extra_iov;
            extra.msg_iovlen = 1;
            ssize_t more;
            do more = recvmsg(0, &extra, MSG_CMSG_CLOEXEC | MSG_DONTWAIT);
            while (more < 0 && errno == EINTR);
            if (more != 0 || (extra.msg_flags & (MSG_TRUNC | MSG_CTRUNC)))
                error = EPROTO;
        }
    }
    for (size_t i = 0; !error && i < used; ++i)
        error = yv_dir_packet_is_dir(got[i]);

    int restored = yv_dir_packet_restore_stdin(nullfd);
    if (restored) error = restored;
    if (error) {
        for (size_t i = 0; i < used; ++i) (void)close(got[i]);
        return error;
    }

    /* stdin already held the socket. Normal capture also installed stdout
       and stderr; outside that path reject low slots rather than exporting. */
    for (size_t i = 0; i < used; ++i) {
        if (got[i] < 3) {
            for (size_t j = 0; j < used; ++j) (void)close(got[j]);
            return EBADF;
        }
    }
    for (size_t i = 0; i < used; ++i)
        dirs[i].fd_plus_one = (int64_t)got[i] + 1;
    *len = (size_t)n;
    *count = used;
    return 0;
}
#endif

static int yv_process_run_self_capture_dirs(
    yv_vec args, yv_vec env, yv_str data, yv_vec dirs, int64_t timeout_ms, int64_t limit,
    yv_vec *out, yv_vec *err, bool *out_cut, bool *err_cut,
    int64_t *exit_code, int64_t *signal_number, bool *timed_out,
    int64_t *elapsed_ms, int64_t *code, uint32_t line, uint32_t col) {
#if defined(__linux__) && defined(O_PATH) && defined(SO_DOMAIN) && defined(SO_PEERCRED)
    return yv_packet_run_self(args, env, data, dirs.ptr, dirs.len, timeout_ms, limit,
        out, err, out_cut, err_cut, exit_code, signal_number, timed_out, elapsed_ms, code, line, col);
#else
#ifdef _WIN32
    *code = ERROR_NOT_SUPPORTED;
#else
    *code = ENOTSUP;
#endif
    return 2;
#endif
}

/* Single consumer at worker startup only. Never discard existing owned roots. */
static int yv_process_receive_dirs(yv_vec *data, yv_vec *dirs, int64_t *code,
                                   uint32_t line, uint32_t col) {
    if (data == dirs || data->len || dirs->len) return 3;
#if defined(__linux__) && defined(O_PATH) && defined(SO_DOMAIN) && defined(SO_PEERCRED)
    yv_vec_reserve(data, 1, YV_DIR_PACKET_BYTES, line, col);
    yv_vec_reserve(dirs, sizeof(yv_fs_dir), YV_DIR_PACKET_FDS, line, col);
    size_t len, count;
    int error = yv_packet_receive(data->ptr, &len, dirs->ptr, &count);
    if (error) { *code = error; return 2; }
    data->len = (int64_t)len;
    dirs->len = (int64_t)count;
    return 0;
#else
#ifdef _WIN32
    *code = ERROR_NOT_SUPPORTED;
#else
    *code = ENOTSUP;
#endif
    return 2;
#endif
}

static yv_vec yv_args = {0};

YV_NORETURN static void yv_startup_utf8(int64_t index) {
    static const char msg[] = "yavo: YAVO-STARTUP-UTF8: command-line argument ";
    (void)yv_os_write(2, msg, sizeof msg - 1);
    yv_os_write_u32(2, (uint32_t)index);
    static const char tail[] = " is not valid UTF-8\n";
    (void)yv_os_write(2, tail, sizeof tail - 1);
    yv_exit_process(2);
}

static void yv_args_push(const char *s, size_t n) {
    if (yv_args.len == yv_args.cap) {
        int64_t cap = yv_args.cap ? yv_args.cap * 2 : 8;
        void *p = realloc(yv_args.ptr, (size_t)cap * sizeof(yv_str));
        if (p == NULL) yv_panic("P-OOM", "out of memory", 0, 0);
        yv_args.ptr = p;
        yv_args.cap = cap;
    }
    yv_str v = {s, n};
    ((yv_str *)yv_args.ptr)[yv_args.len++] = v;
}

#ifdef _WIN32
#include <shellapi.h>
static void yv_rt_args(int argc, char **argv) {
    (void)argc;
    (void)argv;
    int n = 0;
    LPWSTR *w = CommandLineToArgvW(GetCommandLineW(), &n);
    if (w == NULL) return;
    for (int i = 0; i < n; i++) {
        int len = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, w[i], -1, NULL, 0, NULL, NULL);
        if (len <= 0) yv_startup_utf8(i);
        char *s = (char *)malloc((size_t)len);
        if (s == NULL) yv_panic("P-OOM", "out of memory", 0, 0);
        WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, w[i], -1, s, len, NULL, NULL);
        yv_args_push(s, (size_t)len - 1);
    }
    LocalFree(w);
}
#else
static void yv_rt_args(int argc, char **argv) {
    for (int i = 0; i < argc; i++) {
        size_t n = strlen(argv[i]);
        if (yv_utf8_check(argv[i], n) >= 0) yv_startup_utf8(i);
        yv_args_push(argv[i], n);
    }
}
#endif


/* ---- Concurrency (semantic table P1-P8, stdlib contract §6). ----
 * OS threads only. Locks and condition variables are pthread on Unix and SRWLOCK /
 * CONDITION_VARIABLE on Windows. `Rc`, `Arc` and `Mutex` values point at their content, which
 * follows a `yv_hdr` in the same heap block; a `Guard` is the same pointer while the lock is
 * held. I/O locks also cover runtime flushes, termination and shared stdin. */
#ifdef _WIN32
typedef SRWLOCK yv_lockt;
typedef CONDITION_VARIABLE yv_condt;
typedef HANDLE yv_thread;
#define YV_LOCK_INIT SRWLOCK_INIT
static void yv_lock_init(yv_lockt *l) { InitializeSRWLock(l); }
static void yv_lock_acq(yv_lockt *l) { AcquireSRWLockExclusive(l); }
static bool yv_lock_try(yv_lockt *l) { return TryAcquireSRWLockExclusive(l) != 0; }
static void yv_lock_rel(yv_lockt *l) { ReleaseSRWLockExclusive(l); }
static void yv_lock_destroy(yv_lockt *l) { (void)l; }
static void yv_cond_init(yv_condt *c) { InitializeConditionVariable(c); }
static void yv_cond_wait(yv_condt *c, yv_lockt *l) { SleepConditionVariableSRW(c, l, INFINITE, 0); }
static void yv_cond_wake(yv_condt *c) { WakeAllConditionVariable(c); }
static void yv_cond_destroy(yv_condt *c) { (void)c; }
#else
#include <pthread.h>
typedef pthread_mutex_t yv_lockt;
typedef pthread_cond_t yv_condt;
typedef pthread_t yv_thread;
#define YV_LOCK_INIT PTHREAD_MUTEX_INITIALIZER
static void yv_lock_init(yv_lockt *l) {
    if (pthread_mutex_init(l, NULL) != 0) yv_panic("P-SYSTEM", "cannot create a lock", 0, 0);
}
static void yv_lock_acq(yv_lockt *l) {
    if (pthread_mutex_lock(l) != 0) yv_panic("P-SYSTEM", "cannot acquire a lock", 0, 0);
}
static bool yv_lock_try(yv_lockt *l) { return pthread_mutex_trylock(l) == 0; }
static void yv_lock_rel(yv_lockt *l) { (void)pthread_mutex_unlock(l); }
static void yv_lock_destroy(yv_lockt *l) { (void)pthread_mutex_destroy(l); }
static void yv_cond_init(yv_condt *c) {
    if (pthread_cond_init(c, NULL) != 0) yv_panic("P-SYSTEM", "cannot create a condition variable", 0, 0);
}
static void yv_cond_wait(yv_condt *c, yv_lockt *l) { (void)pthread_cond_wait(c, l); }
static void yv_cond_wake(yv_condt *c) { (void)pthread_cond_broadcast(c); }
static void yv_cond_destroy(yv_condt *c) { (void)pthread_cond_destroy(c); }
#endif

/* ---- Bounded file inputs: token zero borrows the shared stdin reader.
 * Positive tokens index only this registry, never native descriptors.
 * Invalidating before waiting and never wrapping the generation prevents
 * stale or duplicate closes from affecting a newly opened file. */
enum { YV_INPUT_CAP = 256 };
typedef struct {
    int64_t token;
    yv_input_handle fd;
    unsigned pins;
} yv_input_slot;
static yv_input_slot yv_inputs[YV_INPUT_CAP];
static int64_t yv_input_epoch;
static yv_lockt yv_input_lock = YV_LOCK_INIT;
#ifdef _WIN32
static yv_condt yv_input_idle = CONDITION_VARIABLE_INIT;
static int64_t yv_input_drop(yv_input_handle fd) {
    return CloseHandle(fd) ? 0 : (int64_t)GetLastError();
}
#else
static yv_condt yv_input_idle = PTHREAD_COND_INITIALIZER;
static int64_t yv_input_drop(yv_input_handle fd) {
    /* Never retry close on EINTR: another thread may already reuse fd. */
    return close(fd) == 0 ? 0 : errno;
}
#endif

static int yv_input_open(yv_str path, int64_t *out, int64_t *code, uint32_t line, uint32_t col) {
    yv_input_handle fd;
    int status = yv_regular_open(path, 0, &fd, code, line, col);
    if (status) return status;
    yv_lock_acq(&yv_input_lock);
    if (yv_input_epoch <= INT64_MAX - 2 * YV_INPUT_CAP) {
        for (int i = 0; i < YV_INPUT_CAP; ++i) {
            if (yv_inputs[i].token != 0) continue;
            yv_input_epoch += YV_INPUT_CAP;
            *out = yv_input_epoch + i;
            yv_inputs[i] = (yv_input_slot){*out, fd, 0};
            yv_lock_rel(&yv_input_lock);
            return 0;
        }
    }
    yv_lock_rel(&yv_input_lock);
    (void)yv_input_drop(fd);
#ifdef _WIN32
    *code = ERROR_TOO_MANY_OPEN_FILES;
#else
    *code = EMFILE;
#endif
    return 2;
}

static bool yv_input_acquire(int64_t token, yv_input_handle *out) {
    if (token <= 0) return false;
    yv_input_slot *s = &yv_inputs[token % YV_INPUT_CAP];
    yv_lock_acq(&yv_input_lock);
    bool valid = s->token == token;
    if (valid) { ++s->pins; *out = s->fd; }
    yv_lock_rel(&yv_input_lock);
    return valid;
}

static void yv_input_release(int64_t token) {
    yv_input_slot *s = &yv_inputs[token % YV_INPUT_CAP];
    yv_lock_acq(&yv_input_lock);
    if (--s->pins == 0 && s->token < 0) yv_cond_wake(&yv_input_idle);
    yv_lock_rel(&yv_input_lock);
}

static int yv_input_close(int64_t token, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (token == 0) return 0;
    if (token > 0) {
        yv_input_slot *s = &yv_inputs[token % YV_INPUT_CAP];
        yv_lock_acq(&yv_input_lock);
        if (s->token == token) {
            s->token = -token;
            while (s->pins) yv_cond_wait(&yv_input_idle, &yv_input_lock);
            yv_input_handle fd = s->fd;
            s->token = 0;
            yv_lock_rel(&yv_input_lock);
            *code = yv_input_drop(fd);
            return *code ? 2 : 0;
        }
        yv_lock_rel(&yv_input_lock);
    }
#ifdef _WIN32
    *code = ERROR_INVALID_HANDLE;
#else
    *code = EBADF;
#endif
    return 2;
}
/* One bounded raw read: no lookahead to fill a short block and no UTF-8
 * assumption at block boundaries. An empty success is EOF. Invalid limits
 * consume no input; errors never transfer an allocation. */
static int yv_input_read(int64_t handle, int64_t limit, yv_vec *out, int64_t *code,
                         uint32_t line, uint32_t col) {
    *out = (yv_vec){0};
    if (limit < 1 || limit > (int64_t)sizeof yv_in_buf) return 5;
    if (handle == 0) {
        /* Share the cursor: readLine or a failed readAllLimited may have
         * buffered bytes. Drain these first, even if the writer is idle. */
        int64_t err = 0;
        yv_in_lock();
        if (yv_in_pos < yv_in_len || yv_in_fill((size_t)limit, &err)) {
            size_t n = yv_in_len - yv_in_pos;
            if (n > (size_t)limit) n = (size_t)limit;
            yv_grow_capped(&out->ptr, &out->cap, 1, (int64_t)n, limit, line, col);
            memcpy(out->ptr, yv_in_buf + yv_in_pos, n);
            out->len = (int64_t)n;
            yv_in_pos += n;
        }
        yv_in_unlock();
        if (err) { *code = err; return 2; }
        return 0;
    }
    yv_input_handle fd;
    if (!yv_input_acquire(handle, &fd)) {
#ifdef _WIN32
        *code = ERROR_INVALID_HANDLE;
#else
        *code = EBADF;
#endif
        return 2;
    }
    yv_grow_capped(&out->ptr, &out->cap, 1, limit, limit, line, col);
    int64_t err = 0;
#ifdef _WIN32
    DWORD got = 0;
    if (ReadFile(fd, out->ptr, (DWORD)limit, &got, NULL)) out->len = (int64_t)got;
    else {
        DWORD e = GetLastError();
        if (e != ERROR_HANDLE_EOF) err = (int64_t)e;
    }
#else
    ssize_t got;
    do got = read(fd, out->ptr, (size_t)limit); while (got < 0 && errno == EINTR);
    if (got < 0) err = errno;
    else out->len = (int64_t)got;
#endif
    yv_input_release(handle);
    if (!out->len) yv_vec_free(out);
    if (err) { *code = err; return 2; }
    return 0;
}

/* ---- tcp: blocking, deadline-bounded stream operations. ----
 * 0 success, 1 InvalidArgument, 2 Io(code), 3 Timeout, 4 Closed.
 * Legacy openers remain IPv4 loopback only. Explicit endpoints take numeric IPs.
 * Never expose OS descriptors; do not resolve names here.
 * The caller owns each positive token and must explicitly close it. */
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
typedef SOCKET yv_tcp_fd;
typedef int yv_tcp_len;
#define YV_TCP_BAD INVALID_SOCKET
#define YV_TCP_FULL WSAEMFILE
/* The ordinary driver need not link Winsock for unrelated applications.
 * Load actual ANSI ws2_32 exports, not the InetPtonA/InetNtopA header aliases.
 * Stringizing an alias in GetProcAddress does not expand it. */
#define YV_TCP_FUNCTIONS(X) \
    X(WSAStartup) X(WSACleanup) X(WSAGetLastError) X(WSASocketW) X(ioctlsocket) \
    X(closesocket) X(accept) X(bind) X(listen) X(connect) X(getsockname) X(getpeername) \
    X(getsockopt) X(select) X(recv) X(send) X(htonl) X(htons) X(ntohs) \
    X(inet_pton) X(setsockopt) X(shutdown) X(inet_ntop) X(sendto) X(recvfrom) X(getaddrinfo) X(freeaddrinfo)
#define YV_TCP_DECLARE(name) static __typeof__(&name) yv_ws_##name;
YV_TCP_FUNCTIONS(YV_TCP_DECLARE)
#undef YV_TCP_DECLARE
#define YV_TCP_CALL(name) yv_ws_##name
static INIT_ONCE yv_tcp_init_once = INIT_ONCE_STATIC_INIT;
static int yv_tcp_init_error;
static void yv_tcp_cleanup(void) { yv_ws_WSACleanup(); }
static BOOL CALLBACK yv_tcp_load(PINIT_ONCE once, PVOID data, PVOID *context) {
    (void)once; (void)data; (void)context;
    HMODULE dll = LoadLibraryExW(L"ws2_32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!dll) { yv_tcp_init_error = (int)GetLastError(); return TRUE; }
#define YV_TCP_LOAD(name) \
    yv_ws_##name = (__typeof__(&name))GetProcAddress(dll, #name); \
    if (!yv_ws_##name) { yv_tcp_init_error = ERROR_PROC_NOT_FOUND; FreeLibrary(dll); return TRUE; }
    YV_TCP_FUNCTIONS(YV_TCP_LOAD)
#undef YV_TCP_LOAD
    WSADATA ws;
    yv_tcp_init_error = yv_ws_WSAStartup(MAKEWORD(2, 2), &ws);
    if (yv_tcp_init_error) FreeLibrary(dll);
    else if (atexit(yv_tcp_cleanup)) {
        yv_tcp_cleanup(); FreeLibrary(dll);
        yv_tcp_init_error = ERROR_NOT_ENOUGH_MEMORY;
    }
    return TRUE;
}
#undef YV_TCP_FUNCTIONS
static int yv_tcp_error(void) { return yv_ws_WSAGetLastError(); }
static int yv_tcp_drop(yv_tcp_fd fd) { return yv_ws_closesocket(fd); }
static bool yv_tcp_retry(int e) { return e == WSAEINTR || e == WSAEWOULDBLOCK; }
static yv_condt yv_tcp_idle = CONDITION_VARIABLE_INIT;
#else
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <netdb.h>
typedef int yv_tcp_fd;
typedef socklen_t yv_tcp_len;
#define YV_TCP_BAD (-1)
#define YV_TCP_FULL EMFILE
#define YV_TCP_CALL(name) name
static int yv_tcp_error(void) { return errno; }
static int yv_tcp_drop(yv_tcp_fd fd) { return close(fd); }
static bool yv_tcp_retry(int e) { return e == EINTR || e == EAGAIN || e == EWOULDBLOCK; }
static yv_condt yv_tcp_idle = PTHREAD_COND_INITIALIZER;
#endif

/* Short critical sections pin a socket across nonblocking I/O. Closing
 * invalidates the token, waits for active pins, then closes exactly once.
 * Tokens never wrap; an old copy cannot acquire a reused slot or descriptor. */
enum { YV_TCP_CAP = 256 };
typedef struct {
    int64_t token;
    yv_tcp_fd fd;
    int port; /* assigned local port on bound sockets, zero on connected streams */
    unsigned pins;
    int udp_family; /* zero for every legacy integer-token TCP operation */
} yv_tcp_slot;
static yv_tcp_slot yv_tcp_slots[YV_TCP_CAP];
static int64_t yv_tcp_epoch;
static yv_lockt yv_tcp_lock = YV_LOCK_INIT;

static int yv_socket_publish(yv_tcp_fd fd, int port, int udp_family, int64_t *out, int64_t *code) {
    yv_lock_acq(&yv_tcp_lock);
    if (yv_tcp_epoch <= INT64_MAX - 2 * YV_TCP_CAP) {
        for (int i = 0; i < YV_TCP_CAP; ++i) {
            if (yv_tcp_slots[i].token != 0) continue;
            yv_tcp_epoch += YV_TCP_CAP;
            *out = yv_tcp_epoch + i;
            yv_tcp_slots[i] = (yv_tcp_slot){*out, fd, port, 0, udp_family};
            yv_lock_rel(&yv_tcp_lock);
            return 0;
        }
    }
    yv_lock_rel(&yv_tcp_lock);
    yv_tcp_drop(fd);
    *code = YV_TCP_FULL;
    return 2;
}

enum { YV_STREAM = 0, YV_LISTENER = 1, YV_DATAGRAM = 2 };
static int yv_tcp_pin(int64_t token, int kind, yv_tcp_slot **slot) {
    if (token <= 0) return 4;
    yv_tcp_slot *s = &yv_tcp_slots[token % YV_TCP_CAP];
    yv_lock_acq(&yv_tcp_lock);
    int actual = s->udp_family ? YV_DATAGRAM : s->port ? YV_LISTENER : YV_STREAM;
    int status = s->token != token ? 4 : actual != kind ? 1 : 0;
    if (!status) { s->pins++; *slot = s; }
    yv_lock_rel(&yv_tcp_lock);
    return status;
}

static void yv_tcp_unpin(yv_tcp_slot *s) {
    yv_lock_acq(&yv_tcp_lock);
    if (--s->pins == 0 && s->token < 0) yv_cond_wake(&yv_tcp_idle);
    yv_lock_rel(&yv_tcp_lock);
}

static int yv_socket_close(int64_t token, bool datagram, int64_t *code) {
    if (token <= 0) return 4;
    yv_tcp_slot *s = &yv_tcp_slots[token % YV_TCP_CAP];
    yv_lock_acq(&yv_tcp_lock);
    if (s->token != token) { yv_lock_rel(&yv_tcp_lock); return 4; }
    if ((s->udp_family != 0) != datagram) { yv_lock_rel(&yv_tcp_lock); return 1; }
    s->token = -token;
    while (s->pins) yv_cond_wait(&yv_tcp_idle, &yv_tcp_lock);
    yv_tcp_fd fd = s->fd;
    s->token = 0;
    yv_lock_rel(&yv_tcp_lock);
    /* Never retry close: the descriptor may already have been reused. */
    if (yv_tcp_drop(fd)) { *code = yv_tcp_error(); return 2; }
    return 0;
}

static int yv_tcp_close(int64_t token, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    return yv_socket_close(token, false, code);
}

static int yv_tcp_port(int64_t token, int64_t *out, int64_t *code, uint32_t line, uint32_t col) {
    (void)code; (void)line; (void)col;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, true, &s);
    if (!status) { *out = s->port; yv_tcp_unpin(s); }
    return status;
}

/* Create or accept a nonblocking, noninheritable socket. On Unix, serialize
 * the brief CLOEXEC window with process launch. The listener is nonblocking;
 * never wait for readiness under the spawn lock. */
static int yv_tcp_ready(void) {
#ifdef _WIN32
    if (!InitOnceExecuteOnce(&yv_tcp_init_once, yv_tcp_load, NULL, NULL)) return (int)GetLastError();
    return yv_tcp_init_error;
#else
    return 0;
#endif
}

static int yv_socket_open(int family, int kind, yv_tcp_slot *listener, yv_tcp_fd *out) {
#ifdef _WIN32
    yv_tcp_fd fd = listener ? yv_ws_accept(listener->fd, NULL, NULL) :
        yv_ws_WSASocketW(family, kind, kind == SOCK_DGRAM ? IPPROTO_UDP : IPPROTO_TCP, NULL, 0,
                         WSA_FLAG_NO_HANDLE_INHERIT | WSA_FLAG_OVERLAPPED);
    if (fd == YV_TCP_BAD) return yv_tcp_error();
    u_long mode = 1;
    int error = 0;
    if (!SetHandleInformation((HANDLE)fd, HANDLE_FLAG_INHERIT, 0)) error = (int)GetLastError();
    else if (yv_ws_ioctlsocket(fd, FIONBIO, &mode)) error = yv_tcp_error();
#else
    int error = pthread_mutex_lock(&yv_spawn_lock);
    if (error) return error;
    int fd = listener ? accept(listener->fd, NULL, NULL) : socket(family, kind, 0);
    if (fd < 0) error = errno;
    /* Do not accidentally alias a closed stdin/out/err. */
    else if (fd <= STDERR_FILENO) {
        int moved = fcntl(fd, F_DUPFD, STDERR_FILENO + 1);
        if (moved < 0) error = errno;
        close(fd);
        fd = moved;
    }
    if (!error && fcntl(fd, F_SETFD, FD_CLOEXEC) < 0) error = errno;
    if (error && fd >= 0) close(fd);
    pthread_mutex_unlock(&yv_spawn_lock);
    if (error) return error;
    int flags = fcntl(fd, F_GETFL);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) error = errno;
#ifdef SO_NOSIGPIPE
    int one = 1;
    if (!error && setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one)) error = errno;
#endif
#endif
    if (error) { yv_tcp_drop(fd); return error; }
    *out = fd;
    return 0;
}

/* The native conversion can accept legacy or lossy spellings (for
 * example, leading-zero IPv4 components or IPv6 scope suffixes). Validate
 * decimal components independently before accepting a numeric identity.
 * A dotted tail in an IPv6 literal uses the same IPv4 spelling contract. */
static bool yv_ipv4_decimal(const char *s) {
    for (int part = 0; part < 4; ++part) {
        const char *start = s;
        unsigned value = 0;
        while (*s >= '0' && *s <= '9') {
            if (s - start == 3) return false;
            value = value * 10 + (unsigned)(*s++ - '0');
        }
        if (s == start || value > 255 || (s - start > 1 && *start == '0')) return false;
        if (part == 3) return *s == 0;
        if (*s++ != '.') return false;
    }
    return false;
}

static bool yv_numeric_spelling(const char *text, int family) {
    if (strchr(text, '%')) return false;
    if (family == AF_INET) return yv_ipv4_decimal(text);
    if (strchr(text, '.')) {
        const char *tail = strrchr(text, ':');
        return tail && yv_ipv4_decimal(tail + 1);
    }
    return true;
}

/* Scope identifiers, bracketed URI literals, host names, embedded NUL and
 * abbreviated/legacy IPv4 numbers are not endpoints. Parse before opening.
 * No DNS. inet_pton uses bounded, private NUL-terminated storage. */
static int yv_tcp_address(yv_str ip, int64_t port, bool binding,
                          struct sockaddr_storage *out, yv_tcp_len *n, int64_t *code) {
    char text[INET6_ADDRSTRLEN];
    if (port < (binding ? 0 : 1) || port > 65535 || ip.len < 1 ||
        ip.len >= (int64_t)sizeof text || memchr(ip.ptr, 0, (size_t)ip.len)) return 1;
    int e = yv_tcp_ready();
    if (e) { *code = e; return 2; }
    memcpy(text, ip.ptr, (size_t)ip.len);
    text[ip.len] = 0;
    int family = strchr(text, ':') ? AF_INET6 : AF_INET;
    if (!yv_numeric_spelling(text, family)) return 1;
    void *dst;
    memset(out, 0, sizeof *out);
    if (family == AF_INET6) {
        struct sockaddr_in6 *a = (struct sockaddr_in6 *)out;
        a->sin6_family = AF_INET6;
        a->sin6_port = YV_TCP_CALL(htons)((uint16_t)port);
        *n = sizeof *a;
#ifdef __APPLE__
        a->sin6_len = *n;
#endif
        dst = &a->sin6_addr;
    } else {
        struct sockaddr_in *a = (struct sockaddr_in *)out;
        a->sin_family = AF_INET;
        a->sin_port = YV_TCP_CALL(htons)((uint16_t)port);
        *n = sizeof *a;
#ifdef __APPLE__
        a->sin_len = *n;
#endif
        dst = &a->sin_addr;
    }
#ifdef _WIN32
    int parsed = yv_ws_inet_pton(family, text, dst);
#else
    int parsed = inet_pton(family, text, dst);
#endif
    if (!parsed) return 1;
    if (parsed < 0) { *code = yv_tcp_error(); return 2; }
    if (!binding) {
        const unsigned char zero[16] = {0};
        if (memcmp(dst, zero, family == AF_INET6 ? 16 : 4) == 0) return 1;
    }
    return 0;
}

/* Snapshot numeric local/peer address on a pinned TCP stream. No DNS or new
 * socket; outputs change only after the native operation and formatting pass.
 * Scoped IPv6 addresses cannot be represented by Endpoint. */
static int yv_tcp_stream_endpoint(int64_t token, bool peer, yv_string *ip, int64_t *port,
                                  int64_t *code, uint32_t line, uint32_t col) {
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, YV_STREAM, &s);
    if (status) return status;
    struct sockaddr_storage address = {0};
    yv_tcp_len n = sizeof address;
    int rc = peer ? YV_TCP_CALL(getpeername)(s->fd, (struct sockaddr *)&address, &n)
                  : YV_TCP_CALL(getsockname)(s->fd, (struct sockaddr *)&address, &n);
    int e = rc ? yv_tcp_error() : 0;
    yv_tcp_unpin(s);
    if (rc) { *code = e; return 2; }
    if (n > (yv_tcp_len)sizeof address) return 1;
    const void *bytes;
    uint16_t number;
    if (address.ss_family == AF_INET && n >= (yv_tcp_len)sizeof(struct sockaddr_in)) {
        const struct sockaddr_in *a = (const struct sockaddr_in *)&address;
        bytes = &a->sin_addr; number = a->sin_port;
    } else if (address.ss_family == AF_INET6 && n >= (yv_tcp_len)sizeof(struct sockaddr_in6)) {
        const struct sockaddr_in6 *a = (const struct sockaddr_in6 *)&address;
        if (a->sin6_scope_id) return 1;
        bytes = &a->sin6_addr; number = a->sin6_port;
    } else return 1;
    char text[INET6_ADDRSTRLEN];
#ifdef _WIN32
    const char *rendered = yv_ws_inet_ntop(address.ss_family, (void *)bytes, text, sizeof text);
#else
    const char *rendered = inet_ntop(address.ss_family, bytes, text, sizeof text);
#endif
    if (!rendered) { *code = yv_tcp_error(); return 2; }
    ip->len = 0;
    yv_string_push(ip, (yv_str){text, (int64_t)strlen(text)}, line, col);
    *port = YV_TCP_CALL(ntohs)(number);
    return 0;
}

/* Explicit, synchronous system resolver. Numeric-only network operations above
 * do not call this. Only the returned endpoints and our scratch are bounded;
 * the OS controls its own storage, NSS/DNS configuration and blocking time. */
enum { YV_RESOLVE_LIMIT = 64, YV_RESOLVE_NODES = 4096 };
static bool yv_resolve_hex(char c) {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}
/* Reject legacy numeric spellings (including hex/octal components) instead
 * of letting different OS resolvers interpret them as different addresses. */
static bool yv_resolve_name(const char *s, size_t len) {
    if (len && s[len - 1] == '.') --len;
    if (!len || len > 253 || s[len - 1] == '.') return false;
    bool legacy = true;
    for (size_t i = 0; i < len;) {
        size_t start = i;
        bool decimal = true;
        while (i < len && s[i] != '.') {
            char c = s[i++];
            if (c >= '0' && c <= '9') continue;
            decimal = false;
            if (c != '-' && !(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z')) return false;
        }
        if (i == start || i - start > 63 || s[start] == '-' || s[i - 1] == '-') return false;
        if (!decimal) {
            bool hex = i - start > 2 && s[start] == '0' && (s[start + 1] == 'x' || s[start + 1] == 'X');
            for (size_t j = start + 2; hex && j < i; ++j) hex = yv_resolve_hex(s[j]);
            if (!hex) legacy = false;
        }
        if (i < len) ++i;
    }
    return !legacy;
}

static int yv_resolve_ips(yv_str host, yv_vec *out, int64_t *code, uint32_t line, uint32_t col) {
    char name[255], answers[YV_RESOLVE_LIMIT][INET6_ADDRSTRLEN];
    *out = (yv_vec){0};
    if (!host.len || host.len >= sizeof name || memchr(host.ptr, 0, host.len)) return 1;
    memcpy(name, host.ptr, host.len); name[host.len] = 0;
    int rc = yv_tcp_ready();
    if (rc) { *code = rc; return 2; }
    int family = strchr(name, ':') ? AF_INET6 : AF_INET;
    /* Scope is never representable; don't let a permissive parser erase it. */
    if (strchr(name, '%') || (family == AF_INET6 && !yv_numeric_spelling(name, family))) return 1;
    struct in6_addr numeric;
#ifdef _WIN32
    int literal = yv_ws_inet_pton(family, name, &numeric);
    const int overflow = WSAENOBUFS;
#else
    int literal = inet_pton(family, name, &numeric);
    const int overflow = EAI_OVERFLOW;
#endif
    if (literal < 0) { *code = yv_tcp_error(); return 2; }
    /* Preserve ordinary DNS labels. This stricter decimal spelling applies
     * only to an IPv4 value that the OS identified as a numeric literal. */
    if (literal && family == AF_INET && !yv_numeric_spelling(name, family)) return 1;
    if (!literal && (family == AF_INET6 || !yv_resolve_name(name, host.len))) return 1;
    struct addrinfo hint = {0}, *list = NULL;
    hint.ai_family = AF_UNSPEC;
    hint.ai_socktype = SOCK_STREAM; /* One address per transport, no service-name lookup. */
    hint.ai_flags = literal ? AI_NUMERICHOST : 0;
    rc = YV_TCP_CALL(getaddrinfo)(name, NULL, &hint, &list);
    if (rc == EAI_NONAME
#ifdef EAI_NODATA
        || rc == EAI_NODATA
#endif
    ) return 0; /* An empty successful list means no usable address. */
    if (rc) { *code = rc; return 2; }
    int count = 0, nodes = 0;
    for (const struct addrinfo *a = list; a; a = a->ai_next) {
        if (++nodes > YV_RESOLVE_NODES) { rc = overflow; break; }
        void *bytes;
        size_t min_len;
        if (a->ai_family == AF_INET) min_len = sizeof(struct sockaddr_in);
        else if (a->ai_family == AF_INET6) min_len = sizeof(struct sockaddr_in6);
        else continue;
        if (!a->ai_addr || a->ai_addrlen < min_len || a->ai_addr->sa_family != a->ai_family) {
            rc = EAI_FAIL; break;
        }
        if (a->ai_family == AF_INET) bytes = &((struct sockaddr_in *)a->ai_addr)->sin_addr;
        else {
            struct sockaddr_in6 *v6 = (struct sockaddr_in6 *)a->ai_addr;
            if (v6->sin6_scope_id) continue; /* Endpoint cannot carry an interface index. */
            bytes = &v6->sin6_addr;
        }
        char text[INET6_ADDRSTRLEN];
#ifdef _WIN32
        const char *ip = yv_ws_inet_ntop(a->ai_family, bytes, text, sizeof text);
#else
        const char *ip = inet_ntop(a->ai_family, bytes, text, sizeof text);
#endif
        if (!ip) { rc = yv_tcp_error(); if (!rc) rc = EAI_FAIL; break; }
        int i = 0;
        while (i < count && strcmp(answers[i], text)) ++i;
        if (i != count) continue;
        if (count == YV_RESOLVE_LIMIT) { rc = overflow; break; }
        memcpy(answers[count++], text, strlen(text) + 1);
    }
    if (list) YV_TCP_CALL(freeaddrinfo)(list);
    if (rc) { *code = rc; return 2; }
    /* Release the native list before allocating a single Yavo result. No
     * error or truncation can publish a prefix; Yavo OOM remains fatal. */
    yv_vec_reserve(out, sizeof(yv_string), count, line, col);
    for (int i = 0; i < count; ++i) {
        yv_string *slot = (yv_string *)yv_vec_push_slot(out, sizeof(yv_string), line, col);
        *slot = yv_string_from((yv_str){answers[i], strlen(answers[i])}, line, col);
    }
    return 0;
}

static struct sockaddr_in yv_tcp_local(int port) {
    struct sockaddr_in addr = {0};
    addr.sin_family = AF_INET;
#ifdef __APPLE__
    addr.sin_len = sizeof addr;
#endif
    addr.sin_addr.s_addr = YV_TCP_CALL(htonl)(INADDR_LOOPBACK);
    addr.sin_port = YV_TCP_CALL(htons)((uint16_t)port);
    return addr;
}

static int yv_socket_bind(struct sockaddr *addr, yv_tcp_len n, int kind,
                               int64_t *out, int64_t *code) {
    yv_tcp_fd fd;
    int error = yv_socket_open(addr->sa_family, kind, NULL, &fd);
    if (error) { *code = error; return 2; }
    int one = 1;
    if ((addr->sa_family == AF_INET6 &&
         YV_TCP_CALL(setsockopt)(fd, IPPROTO_IPV6, IPV6_V6ONLY, (const char *)&one, sizeof one)) ||
        YV_TCP_CALL(bind)(fd, addr, n) ||
        (kind == SOCK_STREAM && YV_TCP_CALL(listen)(fd, 32)) ||
        YV_TCP_CALL(getsockname)(fd, addr, &n)) {
        *code = yv_tcp_error(); yv_tcp_drop(fd); return 2;
    }
    uint16_t assigned = addr->sa_family == AF_INET6
        ? ((struct sockaddr_in6 *)addr)->sin6_port : ((struct sockaddr_in *)addr)->sin_port;
    return yv_socket_publish(fd, YV_TCP_CALL(ntohs)(assigned), kind == SOCK_DGRAM ? addr->sa_family : 0, out, code);
}

static int yv_tcp_listen_ip(yv_str ip, int64_t port, int64_t *out, int64_t *code,
                            uint32_t line, uint32_t col) {
    (void)line; (void)col;
    struct sockaddr_storage addr;
    yv_tcp_len n;
    int status = yv_tcp_address(ip, port, true, &addr, &n, code);
    return status ? status : yv_socket_bind((struct sockaddr *)&addr, n, SOCK_STREAM, out, code);
}

static int yv_tcp_listen(int64_t *out, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    int e = yv_tcp_ready();
    if (e) { *code = e; return 2; }
    struct sockaddr_in addr = yv_tcp_local(0);
    return yv_socket_bind((struct sockaddr *)&addr, sizeof addr, SOCK_STREAM, out, code);
}

/* Poll in short slices only for a published token, so concurrent close
 * does not wait for the caller's entire budget. Interrupted polls, spurious
 * wakeups and partial writes all spend the original monotonic deadline. */
static int yv_tcp_wait(yv_tcp_fd fd, yv_tcp_slot *s, bool writing, int64_t deadline, int64_t *code) {
    for (;;) {
        if (s) {
            yv_lock_acq(&yv_tcp_lock);
            bool closed = s->token < 0;
            yv_lock_rel(&yv_tcp_lock);
            if (closed) return 4;
        }
        int64_t left = deadline - yv_monotonic_ms();
        if (left <= 0) return 3;
        int ms = s && left > 20 ? 20 : (int)left;
#ifdef _WIN32
        fd_set ready, failed;
        FD_ZERO(&ready); FD_SET(fd, &ready);
        FD_ZERO(&failed); FD_SET(fd, &failed);
        struct timeval delay = {ms / 1000, (ms % 1000) * 1000};
        int n = yv_ws_select(0, writing ? NULL : &ready, writing ? &ready : NULL, &failed, &delay);
#else
        struct pollfd p = {fd, writing ? POLLOUT : POLLIN, 0};
        int n = poll(&p, 1, ms);
#endif
        if (n > 0) return yv_monotonic_ms() < deadline ? 0 : 3;
        if (n < 0) {
            int e = yv_tcp_error();
            if (!yv_tcp_retry(e)) { *code = e; return 2; }
        }
    }
}

static int yv_tcp_accept(int64_t token, int64_t timeout_ms, int64_t *out, int64_t *code,
                         uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, true, &s);
    if (status) return status;
    yv_tcp_fd fd;
    while (!(status = yv_tcp_wait(s->fd, s, false, deadline, code))) {
        int e = yv_socket_open(AF_UNSPEC, SOCK_STREAM, s, &fd);
        if (!e) break;
        if (!yv_tcp_retry(e)) { *code = e; status = 2; break; }
    }
    yv_tcp_unpin(s);
    return status ? status : yv_socket_publish(fd, 0, 0, out, code);
}

static int yv_tcp_connect_address(const struct sockaddr *addr, yv_tcp_len n,
                                  int64_t timeout_ms, int64_t *out, int64_t *code) {
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    yv_tcp_fd fd;
    int error = yv_socket_open(addr->sa_family, SOCK_STREAM, NULL, &fd);
    if (error) { *code = error; return 2; }
    if (YV_TCP_CALL(connect)(fd, addr, n)) {
        error = yv_tcp_error();
#ifdef _WIN32
        bool pending = error == WSAEWOULDBLOCK || error == WSAEINPROGRESS;
#else
        bool pending = error == EINPROGRESS || error == EINTR;
#endif
        if (pending) {
            int status = yv_tcp_wait(fd, NULL, true, deadline, code);
            if (status) { yv_tcp_drop(fd); return status; }
            yv_tcp_len n = sizeof error;
            if (YV_TCP_CALL(getsockopt)(fd, SOL_SOCKET, SO_ERROR, (void *)&error, &n))
                error = yv_tcp_error();
        }
        if (error) { *code = error; yv_tcp_drop(fd); return 2; }
    }
    return yv_socket_publish(fd, 0, 0, out, code);
}

static int yv_tcp_connect_ip(yv_str ip, int64_t port, int64_t timeout_ms, int64_t *out,
                             int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    struct sockaddr_storage addr;
    yv_tcp_len n;
    int status = yv_tcp_address(ip, port, false, &addr, &n, code);
    return status ? status : yv_tcp_connect_address((struct sockaddr *)&addr, n, timeout_ms, out, code);
}

static int yv_tcp_connect(int64_t port, int64_t timeout_ms, int64_t *out, int64_t *code,
                          uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (port < 1 || port > 65535 || timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    int e = yv_tcp_ready();
    if (e) { *code = e; return 2; }
    struct sockaddr_in addr = yv_tcp_local((int)port);
    return yv_tcp_connect_address((struct sockaddr *)&addr, sizeof addr, timeout_ms, out, code);
}

/* A write-half close does not drop the stream or its read half. */
static int yv_tcp_shutdown_write(int64_t token, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, false, &s);
    if (status) return status;
#ifdef _WIN32
    int how = SD_SEND;
#else
    int how = SHUT_WR;
#endif
    if (YV_TCP_CALL(shutdown)(s->fd, how)) { *code = yv_tcp_error(); status = 2; }
    yv_tcp_unpin(s);
    return status;
}

/* Receive directly into an exclusively borrowed byte vector. Only a successful
 * recv publishes length; EOF and every error leave no readable bytes. Delay
 * any growth until readiness, keep the allocation on all normal returns. */
static int yv_tcp_read_into(int64_t token, yv_vec *out, int64_t limit, int64_t timeout_ms,
                            int64_t *count, int64_t *code, uint32_t line, uint32_t col) {
    out->len = 0;
    *count = 0;
    if (limit < 1 || limit > 65536 || timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, false, &s);
    if (status) return status;
    while (!(status = yv_tcp_wait(s->fd, s, false, deadline, code))) {
        /* A caller may bring an odd capacity (e.g. bounded file input).
         * Don't double that past the maximum socket read when growing it. */
        yv_grow_capped(&out->ptr, &out->cap, 1, limit, 65536, line, col);
        int n = (int)YV_TCP_CALL(recv)(s->fd, out->ptr, (int)limit, 0);
        if (n >= 0) { *count = out->len = n; break; }
        int e = yv_tcp_error();
        if (!yv_tcp_retry(e)) { *code = e; status = 2; break; }
    }
    yv_tcp_unpin(s);
    return status;
}

/* Preserve the owned-result API, including a null vector on EOF or error. */
static int yv_tcp_read(int64_t token, int64_t limit, int64_t timeout_ms, yv_vec *out,
                       int64_t *code, uint32_t line, uint32_t col) {
    *out = (yv_vec){0};
    int64_t count;
    int status = yv_tcp_read_into(token, out, limit, timeout_ms, &count, code, line, col);
    if (!count) yv_vec_free(out);
    return status;
}

/* All bytes on success. On error a prefix may already have reached the peer;
 * close the stream rather than repeating a frame. */
static int yv_tcp_write(int64_t token, yv_vec data, int64_t timeout_ms, int64_t *code,
                        uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(token, false, &s);
    if (status) return status;
    int flags = 0;
#ifdef MSG_NOSIGNAL
    flags = MSG_NOSIGNAL;
#endif
    int64_t pos = 0;
    while (pos < data.len && !(status = yv_tcp_wait(s->fd, s, true, deadline, code))) {
        int count = data.len - pos > 65536 ? 65536 : (int)(data.len - pos);
        int n = (int)YV_TCP_CALL(send)(s->fd, (const char *)data.ptr + pos, count, flags);
        if (n > 0) { pos += n; continue; }
        if (!n) { status = 4; break; }
        int e = yv_tcp_error();
        if (!yv_tcp_retry(e)) { *code = e; status = 2; break; }
    }
    yv_tcp_unpin(s);
    return status;
}
/* Datagram owners are typed even at the low-level binding. Legacy int tokens
 * cannot pin or close datagrams even if the numeric value happened to match.
 * Share the same 256 slots, deadlines and noninheritable socket setup. */
typedef struct { int64_t token; } yv_datagram;

static int yv_datagram_bind(yv_str ip, int64_t port, yv_datagram *out, int64_t *code,
                            uint32_t line, uint32_t col) {
    (void)line; (void)col;
    struct sockaddr_storage addr;
    yv_tcp_len n;
    int status = yv_tcp_address(ip, port, true, &addr, &n, code);
    return status ? status : yv_socket_bind((struct sockaddr *)&addr, n, SOCK_DGRAM, &out->token, code);
}

static int yv_datagram_close(yv_datagram *owner, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    int64_t token = owner->token;
    owner->token = 0; /* disarm even if OS close fails */
    return token ? yv_socket_close(token, true, code) : 0;
}
static void yv_datagram_drop(yv_datagram *owner) {
    int64_t ignored;
    (void)yv_datagram_close(owner, &ignored, 0, 0);
}
static int yv_datagram_port(const yv_datagram *owner, int64_t *out, int64_t *code,
                            uint32_t line, uint32_t col) {
    (void)code; (void)line; (void)col;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(owner->token, YV_DATAGRAM, &s);
    if (!status) { *out = s->port; yv_tcp_unpin(s); }
    return status;
}

static int yv_datagram_send(const yv_datagram *owner, yv_str ip, int64_t port, yv_vec payload,
                            int64_t timeout_ms, int64_t *code, uint32_t line, uint32_t col) {
    (void)line; (void)col;
    if (timeout_ms < 1 || timeout_ms > INT32_MAX || payload.len < 0 || payload.len > 65507) return 1;
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    struct sockaddr_storage peer;
    yv_tcp_len peer_len;
    int status = yv_tcp_address(ip, port, false, &peer, &peer_len, code);
    if (status) return status;
    yv_tcp_slot *s;
    status = yv_tcp_pin(owner->token, YV_DATAGRAM, &s);
    if (status) return status;
    if (s->udp_family != peer.ss_family) status = 1;
    else while (!(status = yv_tcp_wait(s->fd, s, true, deadline, code))) {
        /* Do not skip zero bytes: it is a real message. Never split or resend
         * a short positive send as a second independent datagram. */
        int n = (int)YV_TCP_CALL(sendto)(s->fd, payload.len ? (const char *)payload.ptr : "",
            (int)payload.len, 0, (struct sockaddr *)&peer, peer_len);
        if (n == payload.len) break;
        if (n >= 0) {
#ifdef _WIN32
            *code = WSAEMSGSIZE;
#else
            *code = EMSGSIZE;
#endif
            status = 2; break;
        }
        int e = yv_tcp_error();
        if (!yv_tcp_retry(e)) { *code = e; status = 2; break; }
    }
    yv_tcp_unpin(s);
    return status;
}

/* The extra byte distinguishes an exact fit from silent POSIX truncation,
 * including at limit zero. Winsock reports WSAEMSGSIZE on a larger packet;
 * do not inspect its partial buffer or rely on the sender address on error.
 * Both paths consume one message and publish no prefix on truncation. */
static int yv_datagram_receive(const yv_datagram *owner, yv_vec *dst, yv_string *ip, int64_t *port,
                               int64_t limit, int64_t timeout_ms, bool *whole, int64_t *code,
                               uint32_t line, uint32_t col) {
    dst->len = 0; ip->len = 0; *port = 0; *whole = false;
    if (limit < 0 || limit > 65535 || timeout_ms < 1 || timeout_ms > INT32_MAX) return 1;
    int64_t deadline = yv_monotonic_ms() + timeout_ms;
    yv_tcp_slot *s;
    int status = yv_tcp_pin(owner->token, YV_DATAGRAM, &s);
    if (status) return status;
    while (!(status = yv_tcp_wait(s->fd, s, false, deadline, code))) {
        yv_grow_capped(&dst->ptr, &dst->cap, 1, limit + 1, 65536, line, col);
        struct sockaddr_storage peer = {0};
        yv_tcp_len len = sizeof peer;
        int n = (int)YV_TCP_CALL(recvfrom)(s->fd, (char *)dst->ptr, (int)(limit + 1), 0,
                                           (struct sockaddr *)&peer, &len);
        if (n < 0) {
            int e = yv_tcp_error();
#ifdef _WIN32
            if (e == WSAEMSGSIZE) break;
#endif
            if (yv_tcp_retry(e)) continue;
            *code = e; status = 2; break;
        }
        if (n > limit) break;
        char text[INET6_ADDRSTRLEN];
        void *addr; uint16_t number;
        if (peer.ss_family == AF_INET && len >= (yv_tcp_len)sizeof(struct sockaddr_in)) {
            struct sockaddr_in *a = (struct sockaddr_in *)&peer;
            addr = &a->sin_addr; number = a->sin_port;
        } else if (peer.ss_family == AF_INET6 && len >= (yv_tcp_len)sizeof(struct sockaddr_in6)) {
            struct sockaddr_in6 *a = (struct sockaddr_in6 *)&peer;
            if (a->sin6_scope_id) { status = 1; break; } /* Endpoint has no scope identifier. */
            addr = &a->sin6_addr; number = a->sin6_port;
        } else { status = 1; break; }
#ifdef _WIN32
        const char *rendered = yv_ws_inet_ntop(peer.ss_family, addr, text, sizeof text);
#else
        const char *rendered = inet_ntop(peer.ss_family, addr, text, sizeof text);
#endif
        if (!rendered) { *code = yv_tcp_error(); status = 2; break; }
        yv_string_push(ip, (yv_str){text, (int64_t)strlen(text)}, line, col);
        *port = YV_TCP_CALL(ntohs)(number);
        dst->len = n;
        *whole = true;
        break;
    }
    yv_tcp_unpin(s);
    return status;
}
#undef YV_TCP_CALL
#undef YV_TCP_BAD
#undef YV_TCP_FULL

/* Small per-thread ids; 0 means "nobody". */
static uint64_t yv_next_tid = 1;
static _Thread_local uint64_t yv_tid = 0;
static uint64_t yv_thread_id(void) {
    if (yv_tid == 0) yv_tid = __atomic_fetch_add(&yv_next_tid, 1, __ATOMIC_RELAXED);
    return yv_tid;
}

/* Lock every access, including before the first spawn. Generated print
 * statements take the outer lock only after evaluating their expressions;
 * yv_write/yv_flush also take it so runtime callers cannot bypass it. The
 * thread-local depth makes these nested calls and fatal paths reentrant.
 * No code holding the output lock acquires the input lock. */
static yv_lockt yv_out_lk = YV_LOCK_INIT;
static yv_lockt yv_in_lk = YV_LOCK_INIT;
static _Thread_local unsigned yv_out_depth = 0;
static void yv_out_lock(void) {
    if (yv_out_depth++ == 0) {
#ifdef _WIN32
        AcquireSRWLockExclusive(&yv_out_lk);
#else
        /* Lock failure itself cannot recurse into the buffered panic path. */
        if (pthread_mutex_lock(&yv_out_lk) != 0) yv_output_failure(yv_io_line, yv_io_col);
#endif
    }
}
static void yv_out_unlock(void) {
    if (--yv_out_depth == 0) yv_lock_rel(&yv_out_lk);
}
static void yv_in_lock(void) { yv_lock_acq(&yv_in_lk); }
static void yv_in_unlock(void) { yv_lock_rel(&yv_in_lk); }

/* ---- Header blocks for Rc, Arc and Mutex. ---- */
typedef struct {
    yv_lockt lk;
    uint64_t owner;  /* Mutex: the thread holding the lock, 0 if free */
    int64_t count;   /* Rc/Arc: number of handles */
} yv_hdr;
#define YV_HDR_SIZE ((sizeof(yv_hdr) + 15) & ~(size_t)15)

static void *yv_hdr_alloc(size_t size, bool with_lock, uint32_t line, uint32_t col) {
    char *base = (char *)yv_box_alloc(YV_HDR_SIZE + size, line, col);
    yv_hdr *h = (yv_hdr *)base;
    if (with_lock) yv_lock_init(&h->lk);
    h->owner = 0;
    h->count = 1;
    return base + YV_HDR_SIZE;
}
static yv_hdr *yv_hdr_of(const void *p) { return (yv_hdr *)((char *)p - YV_HDR_SIZE); }
static void yv_hdr_free(void *p, bool with_lock) {
    yv_hdr *h = yv_hdr_of(p);
    if (with_lock) yv_lock_destroy(&h->lk);
    yv_box_free(h);
}

/* Rc: plain counts (never shared between threads). Arc: atomic counts. Release returns
 * true when the last handle is gone and the content must be dropped. */
static void *yv_rc_retain(void *p) {
    yv_hdr_of(p)->count++;
    return p;
}
static bool yv_rc_release(void *p) { return --yv_hdr_of(p)->count == 0; }
static void *yv_arc_retain(void *p) {
    __atomic_add_fetch(&yv_hdr_of(p)->count, 1, __ATOMIC_RELAXED);
    return p;
}
static bool yv_arc_release(void *p) { return __atomic_sub_fetch(&yv_hdr_of(p)->count, 1, __ATOMIC_ACQ_REL) == 0; }

/* Mutex: `lock` blocks; locking again on the holding thread panics (P8). `tryLock` fails on
 * any contention, the holding thread included. */
static void *yv_mutex_lock(void *m, uint32_t line, uint32_t col) {
    yv_hdr *h = yv_hdr_of(m);
    uint64_t me = yv_thread_id();
    if (__atomic_load_n(&h->owner, __ATOMIC_RELAXED) == me) {
        yv_panic("P-LOCK-REENTRANT", "this thread already holds the lock", line, col);
    }
    yv_lock_acq(&h->lk);
    __atomic_store_n(&h->owner, me, __ATOMIC_RELAXED);
    return m;
}
static void *yv_mutex_try_lock(void *m) {
    yv_hdr *h = yv_hdr_of(m);
    if (__atomic_load_n(&h->owner, __ATOMIC_RELAXED) == yv_thread_id()) return NULL;
    if (!yv_lock_try(&h->lk)) return NULL;
    __atomic_store_n(&h->owner, yv_thread_id(), __ATOMIC_RELAXED);
    return m;
}
static void yv_mutex_unlock(void *m) {
    yv_hdr *h = yv_hdr_of(m);
    __atomic_store_n(&h->owner, 0, __ATOMIC_RELAXED);
    yv_lock_rel(&h->lk);
}

/* ---- Channel[T]: a bounded queue of `esz`-byte values. ---- */
typedef struct yv_chan {
    yv_lockt lk;
    yv_condt nonempty, nonfull;
    int64_t refs;
    bool closed;
    int64_t cap, head, len;
    size_t esz;
    char *buf;
    void (*drop)(void *);
} yv_chan;

static yv_chan *yv_chan_new(int64_t cap, size_t esz, void (*drop)(void *), uint32_t line, uint32_t col) {
    if (cap <= 0) yv_panic("P-CHANNEL-CAP", "channel capacity must be positive", line, col);
    size_t bytes;
    if (__builtin_mul_overflow((size_t)cap, esz ? esz : 1, &bytes) || bytes > (size_t)PTRDIFF_MAX) yv_capacity_overflow(line, col);
    yv_chan *c = (yv_chan *)yv_box_alloc(sizeof(yv_chan), line, col);
    c->buf = (char *)yv_box_alloc(bytes, line, col);
    yv_lock_init(&c->lk);
    yv_cond_init(&c->nonempty);
    yv_cond_init(&c->nonfull);
    c->refs = 1;
    c->closed = false;
    c->cap = cap;
    c->head = c->len = 0;
    c->esz = esz;
    c->drop = drop;
    return c;
}
/* Moves `*v` into the queue (true), or leaves it with the caller when closed (false). */
static bool yv_chan_send(yv_chan *c, const void *v) {
    yv_lock_acq(&c->lk);
    while (c->len == c->cap && !c->closed) yv_cond_wait(&c->nonfull, &c->lk);
    if (c->closed) {
        yv_lock_rel(&c->lk);
        return false;
    }
    memcpy(c->buf + (size_t)((c->head + c->len) % c->cap) * c->esz, v, c->esz);
    c->len++;
    yv_cond_wake(&c->nonempty);
    yv_lock_rel(&c->lk);
    return true;
}
/* Moves the oldest value into `*out` (true); false once closed and empty. */
static bool yv_chan_recv(yv_chan *c, void *out) {
    yv_lock_acq(&c->lk);
    while (c->len == 0 && !c->closed) yv_cond_wait(&c->nonempty, &c->lk);
    if (c->len == 0) {
        yv_lock_rel(&c->lk);
        return false;
    }
    memcpy(out, c->buf + (size_t)c->head * c->esz, c->esz);
    c->head = (c->head + 1) % c->cap;
    c->len--;
    yv_cond_wake(&c->nonfull);
    yv_lock_rel(&c->lk);
    return true;
}
static void yv_chan_close(yv_chan *c) {
    yv_lock_acq(&c->lk);
    c->closed = true;
    yv_cond_wake(&c->nonempty);
    yv_cond_wake(&c->nonfull);
    yv_lock_rel(&c->lk);
}
static yv_chan *yv_chan_clone(yv_chan *c) {
    __atomic_add_fetch(&c->refs, 1, __ATOMIC_RELAXED);
    return c;
}
static void yv_chan_drop(yv_chan **p) {
    yv_chan *c = *p;
    *p = NULL;
    if (c == NULL || __atomic_sub_fetch(&c->refs, 1, __ATOMIC_ACQ_REL) != 0) return;
    if (c->drop) {
        for (int64_t i = 0; i < c->len; i++) c->drop(c->buf + (size_t)((c->head + i) % c->cap) * c->esz);
    }
    yv_box_free(c->buf);
    yv_lock_destroy(&c->lk);
    yv_cond_destroy(&c->nonempty);
    yv_cond_destroy(&c->nonfull);
    yv_box_free(c);
}

/* ---- Threads: `scope` and `spawn`. ----
 * Every spawned thread has a join record owned by its scope; dropping the scope (normal end,
 * `return`, `break`, `try`) waits for the threads that were not joined, drops results nobody
 * took and frees the records (P3). */
typedef struct yv_join_base {
    yv_thread th;
    bool joined, taken;
    void (*drop_ret)(void *);
    void *ret;
    void (*run)(void *);
    void *args;
} yv_join_base;

typedef struct {
    yv_join_base **items;
    int64_t len, cap;
} yv_scope;

#ifdef _WIN32
static DWORD WINAPI yv_thread_main(LPVOID p) {
    yv_join_base *j = (yv_join_base *)p;
    yv_stack_guard_thread();
    j->run(j->args);
    yv_release_done();
    return 0;
}
#else
static void *yv_thread_main(void *p) {
    yv_join_base *j = (yv_join_base *)p;
    yv_stack_guard_thread();
    j->run(j->args);
    yv_release_done();
    yv_stack_guard_release();
    return NULL;
}
#endif

/* Starts `run(args)` on a new thread for the record `j` and adds it to scope `s`. */
static void yv_spawn(yv_scope *s, yv_join_base *j, void (*run)(void *), void *args, uint32_t line, uint32_t col) {
    if (s->len == s->cap) {
        int64_t ncap = s->cap ? s->cap * 2 : 4;
        yv_join_base **items = (yv_join_base **)realloc(s->items, (size_t)ncap * sizeof *items);
        if (items == NULL) yv_panic("P-OOM", "out of memory", line, col);
        if (s->items == NULL) YV_COUNT_ALLOC();
        s->items = items;
        s->cap = ncap;
    }
    s->items[s->len++] = j;
    j->run = run;
    j->args = args;
#ifdef _WIN32
    j->th = CreateThread(NULL, 0, yv_thread_main, j, 0, NULL);
    if (j->th == NULL) yv_panic("P-THREAD-SPAWN", "cannot start a thread", line, col);
#else
    if (pthread_create(&j->th, NULL, yv_thread_main, j) != 0) yv_panic("P-THREAD-SPAWN", "cannot start a thread", line, col);
#endif
}

static void yv_join_wait(yv_join_base *j) {
    if (j->joined) return;
#ifdef _WIN32
    WaitForSingleObject(j->th, INFINITE);
    CloseHandle(j->th);
#else
    (void)pthread_join(j->th, NULL);
#endif
    j->joined = true;
}

static void yv_drop_Scope(yv_scope *s) {
    for (int64_t i = 0; i < s->len; i++) yv_join_wait(s->items[i]);
    for (int64_t i = 0; i < s->len; i++) {
        yv_join_base *j = s->items[i];
        if (!j->taken && j->drop_ret) j->drop_ret(j->ret);
        yv_box_free(j);
    }
    if (s->items) yv_box_free(s->items);
    s->items = NULL;
    s->len = s->cap = 0;
}

#endif
