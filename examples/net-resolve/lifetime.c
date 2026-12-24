/* Linux real-libc witness (not the injected provider in audit.c). Run only
 * under the offline guard with a local hosts fixture. Observe the underlying
 * lists and descriptor count in the SAME process across many resolutions. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#include <sys/resource.h>
#if !defined(__linux__) || !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error requires Linux and active assertions/allocation accounting
#endif
int __real_getaddrinfo(const char *, const char *, const struct addrinfo *, struct addrinfo **);
void __real_freeaddrinfo(struct addrinfo *);
static int queries, frees;
static struct addrinfo *pending;
int __wrap_getaddrinfo(const char *name, const char *service, const struct addrinfo *hints, struct addrinfo **out) {
    assert(!pending && !strcmp(name,"localhost") && !service);
    ++queries;
    int rc = __real_getaddrinfo(name,service,hints,out);
    if (!rc) pending = *out;
    return rc;
}
void __wrap_freeaddrinfo(struct addrinfo *list) {
    assert(list && list == pending);
    pending = NULL; ++frees; __real_freeaddrinfo(list);
}
static int fd_count(void) {
    int n = 0;
    for (int i=0; i<24; ++i) {
        if (fcntl(i,F_GETFD) >= 0) ++n;
        else assert(errno == EBADF);
    }
    return n;
}
int main(void) {
    struct rlimit limit; assert(!getrlimit(RLIMIT_NOFILE,&limit) && limit.rlim_cur == 24);
    int before = fd_count();
    for (int round=1; round<=128; ++round) {
        yv_vec out={0}; int64_t code=0;
        assert(!yv_resolve_ips((yv_str){"localhost",9},&out,&code,1,1) && out.len>0 && out.len<=64);
        assert(!pending && queries==round && frees==round);
        yv_string *ips=out.ptr;
        for (int i=0; i<out.len; ++i) yv_string_drop(&ips[i]);
        yv_vec_free(&out); assert(!yv_live_blocks && fd_count()==before);
    }
    printf("real hosts: queries=%d frees=%d FDs=%d->%d Yavo_live=%lld\n",queries,frees,before,fd_count(),(long long)yv_live_blocks);
}
