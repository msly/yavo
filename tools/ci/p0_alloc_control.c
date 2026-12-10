/* Allocation counter capability controls; no actual invalid free is performed. */
#include "yavo_rt.h"
int main(int argc, char **argv) {
    yv_rt_init("p0-alloc-control");
    if (argc != 2) return 3;
    if (strcmp(argv[1], "underflow") == 0) {
        YV_COUNT_FREE();
        return yv_rt_exit();
    }
    yv_string text = yv_string_from((yv_str){"probe", 5}, 1, 1);
    if (strcmp(argv[1], "clean") == 0) yv_string_drop(&text);
    return yv_rt_exit();
}
