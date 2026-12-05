/* Pause the first publisher after its final identity check and just before its
 * rename. A competing publisher opens the same inode from a second thread. */
#define rename pause_before_rename
#include "yavo_rt.h"
#undef rename

static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static _Thread_local bool first_writer;
static bool ready, release_first;

int pause_before_rename(const char *from, const char *to) {
    if (first_writer) {
        pthread_mutex_lock(&mutex);
        ready = true;
        pthread_cond_broadcast(&changed);
        while (!release_first) pthread_cond_wait(&changed, &mutex);
        pthread_mutex_unlock(&mutex);
    }
    return renameat(AT_FDCWD, from, AT_FDCWD, to);
}

struct trial {
    yv_str path, stamp;
    int status;
};

static int publish(struct trial *trial, const char *replacement) {
    int64_t code = 0;
    return yv_fs_replace_checked(trial->path, trial->stamp, (yv_str){"initial", 7},
        (yv_str){replacement, strlen(replacement)}, &code, 1, 1);
}

static void *first(void *arg) {
    struct trial *trial = arg;
    first_writer = true;
    trial->status = publish(trial, "first");
    pthread_mutex_lock(&mutex);
    ready = true; /* Also wake the test on an unexpected early runtime error. */
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&mutex);
    return NULL;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    yv_str path = {argv[1], strlen(argv[1])};
    yv_string stamp = {0};
    int64_t code = 0;
    if (yv_fs_file_stamp(path, &stamp, &code, 1, 1)) return 3;
    struct trial trial = {path, yv_string_view(&stamp), -1};
    pthread_t publisher;
    if (pthread_create(&publisher, NULL, first, &trial)) return 4;
    pthread_mutex_lock(&mutex);
    while (!ready) pthread_cond_wait(&changed, &mutex);
    pthread_mutex_unlock(&mutex);

    int competing = publish(&trial, "second");
    pthread_mutex_lock(&mutex);
    release_first = true;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&mutex);
    pthread_join(publisher, NULL);
    yv_string_drop(&stamp);
    if (trial.status != 0 || competing == 0) {
        fprintf(stderr, "first writer returned %d, competing writer returned %d\n", trial.status, competing);
        return 1;
    }
    return 0;
}
