/* Linux maintenance witness for the real runtime. Test-only synchronization
 * waits for the receive pin rather than guessing when the thread has started. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#include <dirent.h>
#include <sys/resource.h>

#if !defined(__linux__) || !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error needs a Linux build with assertions and live allocation accounting
#endif

#define LC 1, 1
static const yv_str loopback = {"127.0.0.1", 9};
static int64_t code;

static int numfd(void) {
    DIR *d = opendir("/proc/self/fd");
    assert(d);
    int n = 0;
    while (readdir(d)) ++n;
    assert(!closedir(d));
    return n;
}

static void *waiter(void *p) {
    yv_vec dst = {0}; yv_string ip = {0}; bool whole = true;
    int64_t port = -1, err = 0;
    int status = yv_datagram_receive((const yv_datagram *)p, &dst, &ip, &port, 31, 5000, &whole, &err, LC);
    assert(status == 4 && !whole && !dst.len && !ip.len && !port && !dst.ptr && !ip.ptr);
    return NULL;
}

static void pin_close(void) {
    yv_datagram owner = {0};
    assert(!yv_datagram_bind(loopback, 0, &owner, &code, LC));
    int64_t original = owner.token, n = 0;
    yv_tcp_slot *slot = &yv_tcp_slots[original % YV_TCP_CAP];
    assert(fcntl(slot->fd, F_GETFD) & FD_CLOEXEC);
    assert(fcntl(slot->fd, F_GETFL) & O_NONBLOCK);
    assert(yv_tcp_port(original, &n, &code, LC) == 1);
    assert(yv_tcp_close(original, &code, LC) == 1);
    yv_datagram witness = owner; /* native audit only, NOT a second Yavo owner */
    pthread_t thread;
    assert(!pthread_create(&thread, NULL, waiter, &witness));
    int64_t end = yv_monotonic_ms() + 2000;
    for (;;) {
        yv_lock_acq(&yv_tcp_lock);
        bool pinned = slot->pins != 0;
        yv_lock_rel(&yv_tcp_lock);
        if (pinned) break;
        assert(yv_monotonic_ms() < end);
        usleep(200);
    }
    int64_t start = yv_monotonic_ms();
    assert(!yv_datagram_close(&owner, &code, LC) && !owner.token);
    assert(!pthread_join(thread, NULL) && yv_monotonic_ms() - start < 1500);
    assert(yv_datagram_port(&witness, &n, &code, LC) == 4);
    assert(!yv_datagram_bind(loopback, 0, &owner, &code, LC));
    assert(yv_socket_close(original, true, &code) == 4);
    assert(!yv_datagram_port(&owner, &n, &code, LC) && n > 0);
    yv_datagram_drop(&owner); yv_datagram_drop(&owner);
}

/* Both TCP and UDP compete for the SAME 256 slots. Runtime-full closes the
 * just-opened OS fd; subsequent ordinary Drop releases the live half-set. */
static void table(void) {
    yv_datagram owners[YV_TCP_CAP/2] = {{0}}, spare = {0};
    int64_t others[YV_TCP_CAP/2];
    for (int i=0; i<YV_TCP_CAP/2; ++i) {
        assert(!yv_tcp_listen(&others[i], &code, LC));
        assert(!yv_datagram_bind(loopback, 0, &owners[i], &code, LC));
    }
    int full=numfd();
    assert(yv_datagram_bind(loopback, 0, &spare, &code, LC) == 2 && code == EMFILE && !spare.token);
    assert(full == numfd());
    assert(!yv_tcp_close(others[0], &code, LC));
    assert(!yv_datagram_bind(loopback, 0, &spare, &code, LC));
    yv_datagram_drop(&spare);
    yv_datagram_drop(&owners[0]);
    for (int i=1; i<YV_TCP_CAP/2; ++i) {
        yv_datagram_drop(&owners[i]);
        assert(!yv_tcp_close(others[i], &code, LC));
    }
}

static void low_fd(void) {
    struct rlimit lim;
    assert(!getrlimit(RLIMIT_NOFILE, &lim) && lim.rlim_cur <= 64);
    int held[64], n=0;
    while (n<64) {
        int fd=open("/dev/null", O_RDONLY|O_CLOEXEC);
        if (fd<0) { assert(errno==EMFILE); break; }
        held[n++]=fd;
    }
    yv_datagram d={0};
    assert(yv_datagram_bind(loopback,0,&d,&code,LC)==2 && code==EMFILE && !d.token);
    while (n) assert(!close(held[--n]));
    assert(!yv_datagram_bind(loopback,0,&d,&code,LC));
    yv_datagram_drop(&d);
    puts("real OS EMFILE before publish, recovery and final FD count OK");
}

int main(int argc, char **argv) {
    int initial=numfd();
    if (argc==2 && !strcmp(argv[1],"table")) {
        table();
        puts("128 TCP + 128 UDP: shared bound, failed publish and reuse OK");
    } else {
        if (argc==2 && !strcmp(argv[1],"low")) low_fd();
        for (int i=0; i<48; ++i) pin_close();
        puts("48 pinned receive/close/reuse cycles; no integer TCP aliases; nonblocking and CLOEXEC OK");
    }
    assert(initial==numfd() && !yv_live_blocks);
}
