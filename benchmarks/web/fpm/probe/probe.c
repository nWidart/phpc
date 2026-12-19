// Diagnostic binaries only. One supervisor, one worker and a serial request stream.
// Both processes map the same tmpfs file. Each owns different columns in each row.
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <zlib.h>

typedef uint64_t row[10];
static row *samples;
static size_t index_now;

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

void probe_stamp(unsigned stage) {
    if (!samples) {
        size_t bytes = 8192 * sizeof(row);
        int fd = open("/tmp/spans", O_CREAT | O_RDWR, 0600);
        if (fd < 0 || ftruncate(fd, bytes)) abort();
        samples = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (samples == MAP_FAILED) abort();
        close(fd);
    }
    if (stage <= 1 && ++index_now >= 8192) abort();
    samples[index_now][stage] = now();
}

extern void *__real_zend_file_cache_script_load(void *);
void *__wrap_zend_file_cache_script_load(void *file) {
    uint64_t start = now();
    void *result = __real_zend_file_cache_script_load(file);
    samples[index_now][6] += now() - start;
    samples[index_now][8]++;
    return result;
}

extern int __real_uncompress(Bytef *, uLongf *, const Bytef *, uLong);
int __wrap_uncompress(Bytef *dest, uLongf *size, const Bytef *src, uLong length) {
    uint64_t start = now();
    int result = __real_uncompress(dest, size, src, length);
    samples[index_now][7] += now() - start;
    samples[index_now][9]++;
    return result;
}
