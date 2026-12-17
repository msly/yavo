/* Linux-only white-box audit. All endpoints are owned by this process and
 * bound exclusively to 127.0.0.1:0. Assertions are part of the test. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#include <sys/time.h>

#if !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error compile the TCP audit with -DYV_ALLOC_CHECK and assertions enabled
#endif

static _Thread_local int64_t code;
#define RESULT &code, 1, 1
static unsigned char payload[2 * 1024 * 1024];
static yv_vec bytes = {payload, sizeof payload, sizeof payload};
static int initial;

static int descriptors(void) {
    DIR *dir = opendir("/proc/self/fd");
    assert(dir);
    int total = 0;
    while (readdir(dir)) ++total;
    assert(!closedir(dir));
    return total - 3;
}

static void clean(void) {
    assert(descriptors() == initial && yv_live_blocks == 0);
    for (int i = 0; i < YV_TCP_CAP; ++i) {
        assert(!yv_tcp_slots[i].token && !yv_tcp_slots[i].pins);
    }
}

static int fd(int64_t token) {
    yv_tcp_slot *s = &yv_tcp_slots[token % YV_TCP_CAP];
    assert(s->token == token);
    assert(fcntl(s->fd, F_GETFD) & FD_CLOEXEC);
    assert(fcntl(s->fd, F_GETFL) & O_NONBLOCK);
    return s->fd;
}

static int64_t listener(int64_t *port) {
    int64_t token;
    assert(!yv_tcp_listen(&token, RESULT));
    assert(!yv_tcp_port(token, port, RESULT) && *port > 0 && *port <= 65535);
    struct sockaddr_in addr;
    socklen_t len = sizeof addr;
    assert(!getsockname(fd(token), (struct sockaddr *)&addr, &len));
    assert(ntohl(addr.sin_addr.s_addr) == INADDR_LOOPBACK && ntohs(addr.sin_port) == *port);
    return token;
}

static void drop(int64_t token) {
    assert(!yv_tcp_close(token, RESULT));
    assert(yv_tcp_close(token, RESULT) == 4);
}

static void pair(int64_t *c, int64_t *s) {
    int64_t port, l = listener(&port);
    assert(!yv_tcp_connect(port, 2000, c, RESULT));
    assert(!yv_tcp_accept(l, 2000, s, RESULT));
    assert(fd(*c) != fd(*s));
    drop(l);
}

/* Deliver SIGALRM while polling. An interrupted syscall cannot restart the
 * relative timeout; a broken implementation would hit the outer watchdog. */
static volatile sig_atomic_t interrupted;
static void alarm_handler(int sig) { (void)sig; interrupted = 1; }

static void deadlines(void) {
    int64_t port, spare, l = listener(&port);
    assert(yv_tcp_accept(l, 0, &spare, RESULT) == 1);
    assert(yv_tcp_connect(0, 10, &spare, RESULT) == 1);
    assert(yv_tcp_connect(65536, 10, &spare, RESULT) == 1);
    assert(yv_tcp_connect(port, INT64_MAX, &spare, RESULT) == 1);
    assert(yv_tcp_write(l, bytes, 10, RESULT) == 1);
    assert(yv_tcp_close(INT64_MIN, RESULT) == 4 && yv_tcp_close(0, RESULT) == 4);
    struct sigaction alarm_action = {.sa_handler = alarm_handler};
    assert(!sigemptyset(&alarm_action.sa_mask));
    assert(!sigaction(SIGALRM, &alarm_action, NULL));
    struct itimerval timer = {{0, 3000}, {0, 3000}}, off = {0};
    int64_t t = yv_monotonic_ms();
    assert(!setitimer(ITIMER_REAL, &timer, NULL));
    assert(yv_tcp_accept(l, 50, &spare, RESULT) == 3);
    assert(!setitimer(ITIMER_REAL, &off, NULL));
    int64_t elapsed = yv_monotonic_ms() - t;
    assert(interrupted && elapsed >= 49 && elapsed < 1000);
    drop(l);

    /* Saturate only our own listen queue, without accepting. Linux with
     * tcp_abort_on_overflow=0 silently drops the excess connection. */
    l = listener(&port);
    assert(!listen(fd(l), 1));
    int64_t queued[8];
    int pending = 0;
    while (pending < 8) {
        t = yv_monotonic_ms();
        int status = yv_tcp_connect(port, 50, &queued[pending], RESULT);
        if (status) {
            elapsed = yv_monotonic_ms() - t;
            assert(status == 3 && elapsed >= 49 && elapsed < 1000);
            break;
        }
        ++pending;
    }
    assert(pending && pending < 8);
    while (pending) drop(queued[--pending]);
    drop(l);
    clean();

    /* Keep the ephemeral port exclusively reserved, without listening. */
    int reserved = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in addr = yv_tcp_local(0);
    socklen_t n = sizeof addr;
    assert(reserved >= 0 && !bind(reserved, (struct sockaddr *)&addr, n));
    assert(!getsockname(reserved, (struct sockaddr *)&addr, &n));
    assert(yv_tcp_connect(ntohs(addr.sin_port), 1000, &spare, RESULT) == 2 && code == ECONNREFUSED);
    assert(!close(reserved));

    int64_t c, s;
    pair(&c, &s);
    assert(yv_tcp_port(c, &port, RESULT) == 1);
    assert(yv_tcp_accept(s, 10, &spare, RESULT) == 1);
    assert(yv_tcp_write(c, bytes, -1, RESULT) == 1);
    assert(!yv_tcp_write(c, (yv_vec){0}, 10, RESULT));
    yv_vec got;
    assert(yv_tcp_read(s, 1, INT64_MAX, &got, RESULT) == 1 && !got.ptr);
    assert(yv_tcp_read(s, 0, 10, &got, RESULT) == 1 && !got.ptr);
    assert(yv_tcp_read(s, 65537, 10, &got, RESULT) == 1 && !got.ptr);
    t = yv_monotonic_ms();
    assert(yv_tcp_read(s, 65536, 50, &got, RESULT) == 3 && !got.ptr);
    elapsed = yv_monotonic_ms() - t;
    assert(elapsed >= 49 && elapsed < 1000);
    int small = 4096;
    assert(!setsockopt(fd(c), SOL_SOCKET, SO_SNDBUF, &small, sizeof small));
    assert(!setsockopt(fd(s), SOL_SOCKET, SO_RCVBUF, &small, sizeof small));
    t = yv_monotonic_ms();
    assert(yv_tcp_write(c, bytes, 50, RESULT) == 3);
    elapsed = yv_monotonic_ms() - t;
    assert(elapsed >= 49 && elapsed < 1000);
    assert(!yv_tcp_read(s, 65536, 1000, &got, RESULT) && got.len > 0);
    yv_vec_free(&got);
    drop(c); drop(s);
    clean();
}

typedef struct { int64_t token; int op; } work;
static void *blocked(void *opaque) {
    work *w = opaque;
    if (w->op == 0) {
        int64_t tmp;
        assert(yv_tcp_accept(w->token, 15000, &tmp, RESULT) == 4);
    } else if (w->op == 1) {
        yv_vec got;
        assert(yv_tcp_read(w->token, 1, 15000, &got, RESULT) == 4 && !got.ptr);
    } else {
        assert(yv_tcp_write(w->token, bytes, 15000, RESULT) == 4);
    }
    return NULL;
}

static void cancel(int64_t token, int op) {
    pthread_t thread;
    work w = {token, op};
    assert(!pthread_create(&thread, NULL, blocked, &w));
    int64_t start = yv_monotonic_ms();
    for (;;) {
        yv_lock_acq(&yv_tcp_lock);
        unsigned pins = yv_tcp_slots[token % YV_TCP_CAP].pins;
        yv_lock_rel(&yv_tcp_lock);
        if (pins) break;
        assert(yv_monotonic_ms() - start < 2000);
        sched_yield();
    }
    start = yv_monotonic_ms();
    drop(token);
    assert(!pthread_join(thread, NULL) && yv_monotonic_ms() - start < 1000);
}

static void cancellation(void) {
    int64_t port, c, s;
    cancel(listener(&port), 0);
    pair(&c, &s);
    cancel(c, 1);
    drop(s);
    pair(&c, &s);
    int small = 4096;
    assert(!setsockopt(fd(c), SOL_SOCKET, SO_SNDBUF, &small, sizeof small));
    assert(!setsockopt(fd(s), SOL_SOCKET, SO_RCVBUF, &small, sizeof small));
    cancel(c, 2);
    drop(s);
    clean();
}

static void stale_and_reset(void) {
    int64_t c, s;
    pair(&c, &s);
    int64_t old = c;
    int oldfd = fd(c);
    drop(c); drop(s);
    pair(&c, &s);
    assert(oldfd == fd(c) && old != c);
    yv_vec got;
    assert(yv_tcp_close(old, RESULT) == 4);
    assert(yv_tcp_write(old, bytes, 1000, RESULT) == 4);
    assert(yv_tcp_read(old, 10, 1000, &got, RESULT) == 4);
    assert(!yv_tcp_write(c, (yv_vec){payload, 1, 1}, 1000, RESULT));
    assert(!yv_tcp_read(s, 1, 1000, &got, RESULT) && got.len == 1);
    yv_vec_free(&got);
    struct linger reset = {1, 0};
    assert(!setsockopt(fd(s), SOL_SOCKET, SO_LINGER, &reset, sizeof reset));
    drop(s);
    assert(yv_tcp_read(c, 1, 1000, &got, RESULT) == 2 && code == ECONNRESET && !got.ptr);
    assert(yv_tcp_write(c, bytes, 1000, RESULT) == 2 && code == EPIPE);
    drop(c);
    clean();
}

static void *repeat(void *unused) {
    (void)unused;
    for (int i = 0; i < 64; ++i) {
        int64_t c, s;
        pair(&c, &s);
        assert(!yv_tcp_write(c, (yv_vec){payload, 256, 256}, 2000, RESULT));
        drop(c);
        yv_vec got;
        int64_t done = 0;
        for (;;) {
            assert(!yv_tcp_read(s, 17, 2000, &got, RESULT));
            if (!got.len) { assert(!got.ptr); break; }
            assert(got.len <= 17 && done + got.len <= 256);
            assert(!memcmp(got.ptr, payload + done, (size_t)got.len));
            done += got.len;
            yv_vec_free(&got);
        }
        assert(done == 256);
        drop(s);
    }
    return NULL;
}

int main(void) {
    assert(signal(SIGPIPE, SIG_DFL) != SIG_ERR);
    initial = descriptors();
    for (unsigned i = 0; i < sizeof payload; ++i) payload[i] = (unsigned char)i;
    deadlines();
    cancellation();
    stale_and_reset();
    pthread_t workers[4];
    for (int i = 0; i < 4; ++i) assert(!pthread_create(&workers[i], NULL, repeat, NULL));
    for (int i = 0; i < 4; ++i) assert(!pthread_join(workers[i], NULL));
    clean();
    int64_t tokens[YV_TCP_CAP], spare;
    for (int i = 0; i < YV_TCP_CAP; ++i) assert(!yv_tcp_listen(&tokens[i], RESULT));
    assert(yv_tcp_listen(&spare, RESULT) == 2 && code == EMFILE);
    assert(descriptors() == initial + YV_TCP_CAP);
    for (int i = 0; i < YV_TCP_CAP; ++i) drop(tokens[i]);
    clean();
    yv_tcp_epoch = INT64_MAX - YV_TCP_CAP;
    assert(yv_tcp_listen(&spare, RESULT) == 2 && code == EMFILE);
    clean();
    printf("peers=256 cap=%d fd=%d->%d yv=0 deadlines=4 eintr=ok blocked_close=3 stale=ok sigpipe=ok\n",
           YV_TCP_CAP, initial, descriptors());
}
