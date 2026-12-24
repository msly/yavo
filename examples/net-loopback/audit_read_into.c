/* Linux-only byte-buffer and backpressure witness. Link --wrap on this test
 * binary only; production sources, generated C and default calls are unpatched. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#if !defined(__linux__) || !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error needs Linux, YV_ALLOC_CHECK and enabled assertions
#endif
static int active, calls, recv_error, send_limit;
static size_t sizes, sent_total;
static int sends;
void *__real_realloc(void *, size_t);
void *__wrap_realloc(void *p, size_t n) {
    if (active) { ++calls; sizes += n; }
    return __real_realloc(p, n);
}
ssize_t __real_recv(int, void *, size_t, int);
ssize_t __wrap_recv(int fd, void *p, size_t n, int flags) {
    if (recv_error) { errno = recv_error; recv_error = 0; return -1; }
    return __real_recv(fd, p, n, flags);
}
ssize_t __real_send(int, const void *, size_t, int);
ssize_t __wrap_send(int fd, const void *p, size_t n, int flags) {
    if (send_limit && n > (size_t)send_limit) n = send_limit;
    ssize_t got = __real_send(fd, p, n, flags);
    if (got > 0) { ++sends; sent_total += got; }
    return got;
}

static int64_t code;
#define ERR &code, 1, 1
static int64_t a, b;
static void open_pair(void) {
    int64_t l, port;
    assert(!yv_tcp_listen(&l, ERR) && !yv_tcp_port(l, &port, ERR));
    assert(!yv_tcp_connect(port, 2000, &a, ERR));
    assert(!yv_tcp_accept(l, 2000, &b, ERR));
    assert(!yv_tcp_close(l, ERR));
}
static void close_pair(void) {
    assert(!yv_tcp_close(a, ERR) && !yv_tcp_close(b, ERR));
    assert(yv_live_blocks == 0);
}
static void allocations(int mode) {
    unsigned char packet;
    yv_vec data = {&packet, 1, 1}, dst = {0};
    open_pair();
    if (mode == 2) yv_vec_reserve(&dst, 1, 64, 1, 1);
    void *start = dst.ptr;
    calls = 0; sizes = 0;
    for (int i = 0; i < 256; ++i) {
        packet = (unsigned char)i;
        assert(!yv_tcp_write(a, data, 2000, ERR));
        int64_t n;
        active = 1;
        if (!mode) { assert(!yv_tcp_read(b, 64, 2000, &dst, ERR)); n = dst.len; }
        else { assert(!yv_tcp_read_into(b, &dst, 64, 2000, &n, ERR)); }
        active = 0;
        assert(n == 1 && dst.len == n && *(unsigned char *)dst.ptr == packet);
        if (!mode) yv_vec_free(&dst);
        else { if (!start) start = dst.ptr; assert(dst.ptr == start && dst.cap == 64); }
    }
    assert(calls == (mode == 0 ? 256 : mode == 1 ? 1 : 0));
    assert(sizes == (size_t)calls * 64);
    printf("read mode=%d messages=256 realloc_calls=%d requested_bytes=%zu\n", mode, calls, sizes);
    yv_vec_free(&dst);
    close_pair();
}
static void faults(void) {
    unsigned char packet = 247;
    yv_vec data = {&packet, 1, 1}, dst = {0};
    int64_t n;
    open_pair();
    yv_vec_reserve(&dst, 1, 16, 1, 1);
    void *ptr = dst.ptr;
    assert(!yv_tcp_write(a, data, 2000, ERR));
    recv_error = EIO;
    dst.len = 1;
    assert(yv_tcp_read_into(b, &dst, 16, 2000, &n, ERR) == 2 && code == EIO);
    assert(!n && !dst.len && dst.cap == 16 && dst.ptr == ptr);
    recv_error = EINTR; // A retry of the same data, not an EOF.
    assert(!yv_tcp_read_into(b, &dst, 16, 2000, &n, ERR) && n == 1);
    assert(!recv_error && dst.ptr == ptr && *(unsigned char *)dst.ptr == packet);
    assert(yv_tcp_read_into(b, &dst, 16, 5, &n, ERR) == 3);
    assert(!n && !dst.len && dst.ptr == ptr);
    assert(!yv_tcp_shutdown_write(a, ERR));
    assert(!yv_tcp_read_into(b, &dst, 16, 2000, &n, ERR));
    assert(!n && !dst.len && dst.ptr == ptr);
    yv_vec_free(&dst);
    close_pair();
}
/* Bounded file/process APIs may supply a non-power-of-two capacity. */
static void odd_capacity(void) {
    unsigned char packet = 182;
    yv_vec data = {&packet, 1, 1}, dst = {0};
    int64_t n;
    yv_grow_capped(&dst.ptr, &dst.cap, 1, 40001, 40001, 1, 1);
    assert(dst.cap == 40001);
    open_pair();
    assert(!yv_tcp_write(a, data, 2000, ERR));
    assert(!yv_tcp_read_into(b, &dst, 65536, 2000, &n, ERR));
    assert(n == 1 && *(unsigned char *)dst.ptr == packet && dst.cap == 65536);
    printf("odd initial cap=40001 grown cap=%lld bound=65536\n", (long long)dst.cap);
    yv_vec_free(&dst);
    close_pair();
}
static unsigned char payload[2 * 1024 * 1024];
static void write_progress(int stalled) {
    open_pair();
    size_t size = stalled ? sizeof payload : 8192;
    for (size_t i = 0; i < size; ++i) payload[i] = (unsigned char)(i * 17);
    yv_vec data = {payload, size, size}, dst = {0};
    if (stalled) {
        int small = 4096;
        assert(!setsockopt(yv_tcp_slots[a % YV_TCP_CAP].fd, SOL_SOCKET, SO_SNDBUF, &small, sizeof small));
        assert(!setsockopt(yv_tcp_slots[b % YV_TCP_CAP].fd, SOL_SOCKET, SO_RCVBUF, &small, sizeof small));
    }
    send_limit = stalled ? 0 : 1024;
    sent_total = 0; sends = 0;
    int status = yv_tcp_write(a, data, stalled ? 70 : 2000, ERR);
    send_limit = 0;
    assert(stalled ? status == 3 && sent_total > 0 && sent_total < size : !status && sent_total == size && sends >= 8);
    assert(!yv_tcp_shutdown_write(a, ERR));
    size_t seen = 0;
    for (;;) {
        int64_t n;
        assert(!yv_tcp_read_into(b, &dst, 4096, 2000, &n, ERR) && n == dst.len);
        if (!n) break;
        assert(seen + n <= sent_total && !memcmp(dst.ptr, payload + seen, (size_t)n));
        seen += (size_t)n;
    }
    assert(seen == sent_total);
    printf("write stalled=%d status=%d sends=%d requested=%zu peer_verified=%zu\n", stalled, status, sends, size, seen);
    yv_vec_free(&dst);
    close_pair();
}
int main(void) {
    for (int i = 0; i < 3; ++i) allocations(i);
    faults();
    odd_capacity();
    write_progress(0);
    write_progress(1);
    puts("faults=EIO+EINTR+Timeout+EOF, final tracked live blocks=0");
}
