/* Linux x86-64 test launcher, NOT part of the compiler/runtime. Install an
 * inherited, unprivileged filter before running the actual libc/hosts test.
 * It forbids new sockets (including nscd) rather than relying on DNS being
 * unreachable. Fail closed if the filter is unavailable. */
#define _GNU_SOURCE
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>
#if !defined(__x86_64__) || defined(__ILP32__)
#error this test launcher is for native Linux x86-64
#endif
#define DENY(n) BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, __NR_##n, 0, 1), BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_ERRNO|EPERM)
int main(int argc,char **argv) {
    struct sock_filter code[]={
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,arch)),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,AUDIT_ARCH_X86_64,1,0), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)),
        BPF_JUMP(BPF_JMP|BPF_JGE|BPF_K,0x40000000,0,1), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
        DENY(socket),DENY(connect),DENY(sendto),DENY(sendmsg),DENY(sendmmsg),
        DENY(bind),DENY(listen),DENY(accept),DENY(accept4),DENY(io_uring_setup),
        BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW)
    };
    struct sock_fprog p={(unsigned short)(sizeof code/sizeof *code),code};
    if (argc < 2 || prctl(PR_SET_NO_NEW_PRIVS,1L,0L,0L,0L) || prctl(PR_SET_SECCOMP,SECCOMP_MODE_FILTER,&p)) { perror("no_network setup"); return 125; }
    if (socket(AF_INET,SOCK_DGRAM,0) != -1 || errno != EPERM) return 125;
    execv(argv[1],argv+1); perror("execv"); return 125;
}
