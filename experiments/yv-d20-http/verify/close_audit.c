// Linux, test-only. Link the native probe with -Wl,--wrap=close.
// Inject an error *after* the real close released this IPv4 stream socket.
// This is intentionally single-threaded, just like the probe.
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <netinet/in.h>

extern int __real_close(int);
static unsigned released, failed, injected;

int __wrap_close(int fd) {
    int saved = errno, type;
    struct sockaddr_in local;
    socklen_t n = sizeof(local), m = sizeof(type);
    int tcp = getsockname(fd, (struct sockaddr *)&local, &n) == 0 &&
              n == sizeof(local) && local.sin_family == AF_INET &&
              getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &m) == 0 &&
              type == SOCK_STREAM;
    errno = saved;
    int result = __real_close(fd);
    if (result != 0) {
        ++failed;
    } else if (tcp) {
        ++released;
        if (getenv("YV_D20_CLOSE_EIO")) {
            ++injected;
            errno = EIO;
            return -1;
        }
    }
    return result;
}

__attribute__((destructor)) static void report_counts(void) {
    fprintf(stderr, "socket_closes=%u failed_closes=%u injections=%u\n",
            released, failed, injected);
}
