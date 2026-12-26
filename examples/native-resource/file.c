/* Independent real file-owned fixture; no global state or handle registry. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
typedef struct { int a, b; unsigned mode; } files;
int32_t yavo_native_file_open(const uint8_t *in, uint64_t n, void **out) {
    if (n != 1 || in[0] == 0) return -31;
    files *f = malloc(sizeof *f); if (!f) return -32;
    *f = (files){-1,-1,in[0]}; *out=f;
    f->a = open("payload.bin",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (f->a < 0) return -errno;
    fprintf(stderr,"F:one:%u\n",f->mode);
    if (f->mode == 2) return -33;
    f->b = open("payload.bin",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (f->b < 0) return -errno;
    fprintf(stderr,"F:two:%u\n",f->mode);
    if (f->mode == 3) return -34;
    return 0;
}
int32_t yavo_native_file_apply(void *state,const uint8_t *in,uint64_t n,uint8_t *out,uint64_t cap,uint64_t *written) {
    files *f=state; if (!f || f->a<0 || f->b<0) abort();
    if (n!=1 || in[0]>1) return -35;
    int fd=in[0]?f->b:f->a;
    ssize_t got;
    do got=read(fd,out,(size_t)cap); while(got<0 && errno==EINTR);
    if(got<0) return -errno;
    *written=(uint64_t)got; return 0;
}
void yavo_native_file_drop(void *state) {
    files *f=state; if (!f) abort();
    int count=0;
    if(f->a>=0) { if (close(f->a)!=0) abort(); count++; }
    if(f->b>=0) { if (close(f->b)!=0) abort(); count++; }
    fprintf(stderr,"F:drop:%u:%d\n",f->mode,count);
    free(f);
}
