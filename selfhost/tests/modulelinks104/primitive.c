#include "yavo_rt.h"
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

int main(int argc, char **argv) {
#ifdef _WIN32
    /* Preserve the LF bytes required by the native helper contract. */
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) return 97;
#endif
    if (argc != 2) return 90;
    const char invalid[] = {'b', 'a', 'd', '\0', 'p', 'a', 't', 'h'};
    yv_str path = {argv[1], strlen(argv[1])};
    if (!strcmp(argv[1], "--invalid-path")) path = (yv_str){invalid, sizeof invalid};
    bool value = false;
    int64_t code = 0;
    int status = yv_fs_is_symlink(path, &value, &code, 1, 1);
    printf("%d %d %lld\n", status, value ? 1 : 0, (long long)code);
    return 0;
}
