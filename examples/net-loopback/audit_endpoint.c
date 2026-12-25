/* Linux control for stream endpoint snapshots. Only this test executable
 * wraps native calls; neither generated C nor runtime sources are changed. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#include <dirent.h>
#if !defined(__linux__) || !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error needs Linux, YV_ALLOC_CHECK and enabled assertions
#endif
static int64_t code;
#define LC 1, 1
static int inject, reallocs, calls;
static bool observe;
void *__real_realloc(void *, size_t);
void *__wrap_realloc(void *old, size_t size) {
    if (observe) ++reallocs;
    return __real_realloc(old, size);
}
int __real_getpeername(int, struct sockaddr *, socklen_t *);
int __wrap_getpeername(int fd, struct sockaddr *out, socklen_t *n) {
    ++calls;
    if (inject == 1) { errno = EIO; return -1; }
    int rc = __real_getpeername(fd, out, n);
    assert(!rc);
    if (inject == 2) *n = 1;
    if (inject == 3) {
        assert(out->sa_family == AF_INET6);
        ((struct sockaddr_in6 *)out)->sin6_scope_id = 1;
    }
    if (inject == 4) out->sa_family = AF_UNSPEC;
    return rc;
}
static int fdcount(void) {
    DIR *d = opendir("/proc/self/fd");
    assert(d); int n = 0;
    struct dirent *entry;
    while ((entry = readdir(d))) if (entry->d_name[0] != '.') ++n;
    assert(!closedir(d)); return n;
}
static void eq(const yv_string *s, const char *text) {
    assert(s->len == (int64_t)strlen(text) && !memcmp(s->ptr,text,s->len));
}
static void run(const char *text, bool faults) {
    yv_str ip = {text, strlen(text)};
    int64_t listener, client, accepted, listener_port, port, local_port;
    assert(!yv_tcp_listen_ip(ip, 0, &listener, &code, LC));
    assert(!yv_tcp_port(listener, &listener_port, &code, LC));
    assert(!yv_tcp_connect_ip(ip, listener_port, 1000, &client, &code, LC));
    assert(!yv_tcp_accept(listener, 1000, &accepted, &code, LC));
    yv_string dst = {0};
    observe = true; reallocs = 0;
    assert(!yv_tcp_stream_endpoint(client, false, &dst, &local_port, &code, LC));
    eq(&dst, text);
    assert(local_port > 0 && local_port <= 65535);
    void *ptr = dst.ptr; int64_t cap = dst.cap;
    for (int i = 0; i < 128; ++i) {
        assert(!yv_tcp_stream_endpoint(client, true, &dst, &port, &code, LC));
        eq(&dst, text); assert(port == listener_port);
        assert(!yv_tcp_stream_endpoint(accepted, true, &dst, &port, &code, LC));
        eq(&dst, text); assert(port == local_port && dst.ptr == ptr && dst.cap == cap);
    }
    observe = false;
    assert(reallocs == 1);
    int before = calls;
    assert(yv_tcp_stream_endpoint(listener, true, &dst, &port, &code, LC) == 1 && calls == before);
    if (faults) {
        for (inject = 1; inject <= 4; ++inject) {
            int status = yv_tcp_stream_endpoint(client, true, &dst, &port, &code, LC);
            assert(status == (inject == 1 ? 2 : 1));
            if (inject == 1) assert(code == EIO);
            eq(&dst,text); assert(dst.ptr == ptr && dst.cap == cap && port == local_port);
            assert(!yv_tcp_slots[client % YV_TCP_CAP].pins);
        }
        inject = 0;
    }
    assert(!yv_tcp_shutdown_write(client, &code, LC));
    assert(!yv_tcp_stream_endpoint(client, false, &dst, &port, &code, LC) && port == local_port);
    assert(!yv_tcp_close(client, &code, LC));
    before = calls;
    assert(yv_tcp_stream_endpoint(client, true, &dst, &port, &code, LC) == 4 && calls == before);
    assert(!yv_tcp_close(accepted, &code, LC) && !yv_tcp_close(listener, &code, LC));
    yv_string_drop(&dst);
    assert(!yv_live_blocks);
}
int main(void) {
    int start = fdcount();
    for (int n = 0; n < 32; ++n) {
        run("127.0.0.1", false);
        run("::1", true);
    }
    assert(start == fdcount() && !yv_live_blocks);
    printf("64 pairs, 16384 repeated peer queries, 256 fault/wrong-kind/closed checks; FD %d -> %d; tracked live blocks=0\n", start, fdcount());
}
