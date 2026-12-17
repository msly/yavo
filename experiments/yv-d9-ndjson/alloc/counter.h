/* Test-only, single-threaded Linux CLI. Included in a private copy of
 * yavo_rt.h after its declarations, before any allocator calls. */
typedef struct {
    uint32_t line, col;
    uint64_t fresh, resize, requested;
} d9_site;
static d9_site d9_sites[128];
static uint64_t d9_mallocs, d9_callocs, d9_first, d9_resizes, d9_frees, d9_requested, d9_argv;

static void d9_site_add(uint32_t line, uint32_t col, bool fresh, size_t n) {
    for (size_t i = 0; i < sizeof d9_sites / sizeof *d9_sites; i++) {
        d9_site *s = &d9_sites[i];
        if ((s->fresh || s->resize) && (s->line != line || s->col != col)) continue;
        s->line = line;
        s->col = col;
        if (fresh) ++s->fresh;
        else ++s->resize;
        s->requested += n;
        return;
    }
    abort();  /* never silently drop a site */
}
static void *d9_malloc(size_t n) {
    void *p = malloc(n);
    if (!p || !n) abort();
    ++d9_mallocs;
    d9_requested += n;
    return p;
}
static void *d9_calloc(size_t count, size_t size) {
    void *p = calloc(count, size);
    if (!p || !size || !count) abort();
    ++d9_callocs;
    d9_requested += count * size;
    return p;
}
static void *d9_realloc(void *p, size_t n) {
    bool fresh = !p;
    void *q = realloc(p, n);
    if (!q || !n) abort();
    if (fresh) ++d9_first;
    else ++d9_resizes;
    d9_requested += n;
    return q;
}
static void d9_free(void *p) {
    if (p) ++d9_frees;
    free(p);
}

/* A separate inherited descriptor keeps stdout and stderr unmodified.
 * Report from both normal return and explicit os.exit (which calls _exit). */
static void d9_report(void) {
    const char *env = getenv("D9_COUNTS_FD");
    if (!env) abort();
    int fd = atoi(env);
    if (fd < 3) abort();
    dprintf(fd, "%lu %lu %lu %lu %lu %lu %lu\n",
            d9_mallocs, d9_callocs, d9_first, d9_resizes, d9_frees, d9_requested, d9_argv);
    for (size_t i = 0; i < sizeof d9_sites / sizeof *d9_sites; i++) {
        d9_site s = d9_sites[i];
        if (!s.fresh && !s.resize) break;
        const char *file = yv_source_location(&s.line);
        dprintf(fd, "%s:%u:%u %lu %lu %lu\n",
                file, s.line, s.col, s.fresh, s.resize, s.requested);
    }
}
#define malloc d9_malloc
#define calloc d9_calloc
#define realloc d9_realloc
#define free d9_free
