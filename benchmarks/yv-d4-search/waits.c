/* Linux/glibc elapsed time at public pthread entries only. Never preload
 * this shim during the uninstrumented wall/RSS trials or D3 count trials. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

struct call { uint64_t n, ns, ge10us; };
struct slot { _Alignas(64) struct call lock, cond; };
static struct slot slots[32];
static _Atomic unsigned next = 1;
static _Thread_local struct slot *mine;
static int sink = -1;
static int (*lock_fn)(pthread_mutex_t *);
static int (*wait_fn)(pthread_cond_t *, pthread_mutex_t *);

__attribute__((constructor)) static void init(void) {
    lock_fn = dlsym(RTLD_NEXT, "pthread_mutex_lock");
    wait_fn = dlsym(RTLD_NEXT, "pthread_cond_wait");
    const char *fd = getenv("YV_PROFILE_FD");
    if (!lock_fn || !wait_fn || !fd || (sink = atoi(fd)) < 3) _exit(120);
    mine = &slots[0];
}

static inline struct slot *get_slot(void) {
    if (!mine) {
        unsigned k = atomic_fetch_add_explicit(&next, 1, memory_order_relaxed);
        if (k >= sizeof slots / sizeof *slots) _exit(121);
        mine = &slots[k];
    }
    return mine;
}

static inline uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) _exit(122);
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}

static inline void record(struct call *c, uint64_t start) {
    uint64_t ns = now() - start;
    ++c->n;
    c->ns += ns;
    c->ge10us += ns >= 10000;
}

int pthread_mutex_lock(pthread_mutex_t *m) {
    struct call *c = &get_slot()->lock;
    uint64_t start = now();
    int status = lock_fn(m);
    record(c, start);
    return status;
}

int pthread_cond_wait(pthread_cond_t *cond, pthread_mutex_t *m) {
    struct call *c = &get_slot()->cond;
    uint64_t start = now();
    int status = wait_fn(cond, m);
    record(c, start);
    return status;
}

static void emit(unsigned k, const char *label, struct call c) {
    if (dprintf(sink, "%u %s_n %lu\n%u %s_ns %lu\n%u %s_ge10us %lu\n",
                k, label, (unsigned long)c.n, k, label, (unsigned long)c.ns,
                k, label, (unsigned long)c.ge10us) < 0) _exit(123);
}

/* At normal application exit all scoped threads have joined. */
__attribute__((destructor)) static void finish(void) {
    unsigned end = atomic_load_explicit(&next, memory_order_relaxed);
    for (unsigned i = 0; i < end; ++i) {
        emit(i, "mutex_lock", slots[i].lock);
        emit(i, "cond_wait", slots[i].cond);
    }
}
