/* Linux only, outside the Yavo program. Test the actual emitted functions
 * after constructing inputs. A freed heap block must count as well. */
#define main yavo_demo_main
#include "demo.c"
#undef main

static volatile unsigned calls;
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);
void *__wrap_malloc(size_t bytes) { ++calls; return __real_malloc(bytes); }
void *__wrap_calloc(size_t n, size_t bytes) { ++calls; return __real_calloc(n, bytes); }
void *__wrap_realloc(void *p, size_t bytes) { ++calls; return __real_realloc(p, bytes); }

int main(void) {
    yv_rt_init("A3 allocation probe");
    static int64_t data[1000000] = {2, 5, 9, 99};
    yv_vec items = {data, 1000000, 1000000};
    CURSOR pos = {0};
    calls = 0;
    SEEK_RESULT hit = SEEK(items, &pos, 9);
    if (!hit.has || hit.val != 9 || pos.f_0 != 2 || calls) return 81;
    WINDOW_RESULT tail = WINDOW(items, &pos);
    if (!tail.has || tail.val.len != 2 || tail.val.ptr != &data[2] ||
        pos.f_0 != 3 || calls) return 82;
    /* Now exhaust the same input; its number of windows is N-1, not N. */
    if (SEEK(items, &pos, 100).has || pos.f_0 != 999999 || calls) return 83;
    if (WINDOW(items, &pos).has || pos.f_0 != 999999 || calls) return 84;

    /* Positive control: real Yavo vector construction must trip the wrappers. */
    yv_vec rows = {0};
    yv_vec row = {0};
    *(int64_t *)yv_vec_push_slot(&row, sizeof(int64_t), 1, 1) = 42;
    *(yv_vec *)yv_vec_push_slot(&rows, sizeof(yv_vec), 1, 1) = row;
    if (!calls) return 85;
    calls = 0;
    ROW_RESULT owned = ROW(&rows);
    if (!owned.has || owned.val.ptr != row.ptr || rows.len != 0 || calls) return 86;
    if (ROW(&rows).has || calls) return 87;
    yv_vec_free(&owned.val);
    yv_vec_free(&rows);
    return yv_rt_exit();
}
