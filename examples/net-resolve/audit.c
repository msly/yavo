/* Linux link-time resolver fixture. No libc resolver calls in this binary;
 * provide a synthetic addrinfo list and observe release directly. */
#include "../../compiler/runtime/yavo_rt.h"
#include <assert.h>
#if !defined(__linux__) || !defined(YV_ALLOC_CHECK) || defined(NDEBUG)
#error requires Linux and active assertions/allocation accounting
#endif
static struct addrinfo answer[70];
static struct sockaddr_storage address[70];
static int mode, calls, releases, outstanding;
static int flags;
static void entry(int i, int family, const char *ip, unsigned scope) {
    struct sockaddr *p = (struct sockaddr *)&address[i];
    memset(&address[i], 0, sizeof address[i]);
    p->sa_family = family;
    size_t length = sizeof *p;
    if (family == AF_INET) {
        struct sockaddr_in *v = (struct sockaddr_in *)p;
        assert(inet_pton(family, ip, &v->sin_addr) == 1); length = sizeof *v;
    } else if (family == AF_INET6) {
        struct sockaddr_in6 *v = (struct sockaddr_in6 *)p;
        assert(inet_pton(family, ip, &v->sin6_addr) == 1);
        v->sin6_scope_id = scope; length = sizeof *v;
    }
    answer[i] = (struct addrinfo){.ai_family = family, .ai_addrlen = length, .ai_addr = p};
    if (i) answer[i - 1].ai_next = &answer[i];
}
int __wrap_getaddrinfo(const char *name, const char *service, const struct addrinfo *hints, struct addrinfo **out) {
    assert(name && *name && !service && !outstanding && !*out);
    assert(hints->ai_family == AF_UNSPEC && hints->ai_socktype == SOCK_STREAM && !hints->ai_protocol);
#ifdef NET05_CLI_FIXTURE
    if (!strcmp(name, "order.test")) mode = 0;
    else if (!strcmp(name, "missing.test")) mode = 1;
    else if (!strcmp(name, "temporary.test")) mode = 2;
    else if (!strcmp(name, "full.test")) mode = 7;
    else if (!strcmp(name, "over.test")) mode = 8;
    else if (!strcmp(name, "scoped.test")) mode = 11;
    else abort();
#endif
    ++calls; flags = hints->ai_flags;
    if (mode == 1) return EAI_NONAME;
    if (mode == 2) return EAI_AGAIN;
    if (mode == 3) return EAI_FAIL;
    if (mode == 4) return EAI_SYSTEM;
    if (mode == 5) return EAI_MEMORY;
#ifdef EAI_NODATA
    if (mode == 6) return EAI_NODATA;
#endif
    *out = answer; ++outstanding;
    if (mode == 7 || mode == 8) {
        for (int i = 0; i < (mode == 7 ? 64 : 65); ++i) {
            char text[32]; snprintf(text, sizeof text, "127.0.0.%d", i + 1); entry(i, AF_INET, text, 0);
        }
    } else if (mode == 9) {
        entry(0, AF_INET, "127.0.0.1", 0); entry(1, AF_INET6, "::1", 0); answer[1].ai_addrlen--;
    } else if (mode == 10) {
        entry(0, AF_INET, "127.0.0.1", 0); answer[0].ai_next = answer; /* raw-node limit */
    } else if (mode == 11) {
        entry(0, AF_INET6, "fe80::1", 17); entry(1, AF_UNIX, NULL, 0);
    } else if (mode == 12) {
        entry(0, AF_INET, "127.0.0.1", 0); answer[0].ai_family = AF_INET6;answer[0].ai_addrlen=sizeof(struct sockaddr_in6);
    } else {
        entry(0, AF_INET6, "::1", 0); entry(1, AF_INET, "127.0.0.2", 0);
        entry(2, AF_INET6, "0:0:0:0:0:0:0:1", 0); entry(3, AF_INET6, "fe80::1", 3);
        entry(4, AF_INET, "127.0.0.1", 0); entry(5, AF_INET, "127.0.0.2", 0);
    }
    return 0;
}
void __wrap_freeaddrinfo(struct addrinfo *p) { assert(p == answer && outstanding == 1); ++releases; --outstanding; }
#ifndef NET05_CLI_FIXTURE
static void expect(int m, yv_str name, int status, int64_t code, int len, int lookup, int freed, int expected_flags) {
    mode = m; int before = calls, rel = releases; yv_vec result = {0}; int64_t os = 0;
    assert(yv_resolve_ips(name,&result,&os,1,1) == status);
    assert(calls - before == lookup && releases - rel == freed && outstanding == 0);
    assert(!lookup || flags == expected_flags); assert(result.len == len && os == code);
    if (!len) assert(!result.ptr && !result.cap);
    yv_string *ips = result.ptr;
    const char *ordered[] = {"::1", "127.0.0.2", "127.0.0.1"};
    for (int i = 0; i < len; ++i) {
        char ipv4[24]; snprintf(ipv4, sizeof ipv4, "127.0.0.%d", i+1);
        const char *ip = m == 7 ? ipv4 : ordered[i];
        assert(ips[i].len == (int64_t)strlen(ip) && !memcmp(ips[i].ptr, ip, strlen(ip))); yv_string_drop(&ips[i]);
    }
    yv_vec_free(&result); assert(yv_live_blocks == 0);
}
#define STR(s) ((yv_str){(s), sizeof(s)-1})
int main(void) {
    yv_str good = STR("two-hosts.test.");
    for (int n=0; n<128; ++n) {
        expect(0,good,0,0,3,1,1,0);
        expect(0,STR("127.0.0.1"),0,0,3,1,1,AI_NUMERICHOST);
        expect(0,STR("::1"),0,0,3,1,1,AI_NUMERICHOST);
        expect(1,good,0,0,0,1,0,0); expect(2,good,2,EAI_AGAIN,0,1,0,0);
        expect(3,good,2,EAI_FAIL,0,1,0,0); expect(4,good,2,EAI_SYSTEM,0,1,0,0); expect(5,good,2,EAI_MEMORY,0,1,0,0);
#ifdef EAI_NODATA
        expect(6,good,0,0,0,1,0,0);
#endif
        expect(7,good,0,0,64,1,1,0); expect(8,good,2,EAI_OVERFLOW,0,1,1,0);
        expect(9,good,2,EAI_FAIL,0,1,1,0); expect(10,good,2,EAI_OVERFLOW,0,1,1,0);
        expect(11,good,0,0,0,1,1,0); expect(12,good,2,EAI_FAIL,0,1,1,0);
        expect(0,STR("host\0hidden"),1,0,0,0,0,0); expect(0,STR("0x7f000001"),1,0,0,0,0,0);
    }
    /* The injected provider handles valid mixed labels; malformed numeric
     * spellings and scope identity never reach it. No real DNS call. */
    expect(0,STR("alpha123.example."),0,0,3,1,1,0);
    expect(0,STR("127.00.0.1"),1,0,0,0,0,0);
    expect(0,STR("0177.0.0.1"),1,0,0,0,0,0);
    expect(0,STR("::ffff:127.00.0.1"),1,0,0,0,0,0);
    expect(0,STR("fe80::1%lo"),1,0,0,0,0,0);
    char edge[256]; memset(edge,'a',sizeof edge);
    for (int i=63; i<254; i+=64) edge[i]='.';
    edge[253]='.';
    expect(0,(yv_str){edge,254},0,0,3,1,1,0);
    edge[253]='a'; expect(0,(yv_str){edge,254},1,0,0,0,0,0);
    expect(0,(yv_str){edge,255},1,0,0,0,0,0);
    printf("controlled: 128 rounds; provider calls=%d lists_released=%d outstanding=%d Yavo_live=%lld\n",calls,releases,outstanding,(long long)yv_live_blocks);
}

#endif
