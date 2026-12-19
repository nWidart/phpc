// Diagnostic binaries only. One supervisor, one worker and a serial request stream.
// Both processes map the same tmpfs file. Each owns different columns in each row.
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <zlib.h>

enum { LOADER_NS = 6, INFLATE_NS, LOADS, INFLATIONS, CHUNKS, HOOK, WIDTH };
typedef uint64_t row[WIDTH];
static row *samples;
static size_t index_now;
static uint64_t *request;
static bool loading;
#if PHPC_PROBE_STREAMING
static z_streamp active;
static uint64_t started;
#endif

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
    if (stage == 1) {
        samples[0][0] = 2;  // Wire schema. Only the worker writes the header.
        request = samples[index_now];
        request[HOOK] = PHPC_PROBE_STREAMING ? 2 : 1;
        loading = false;
    } else if (stage == 4) {
        // A Zend bailout can skip the loader's return. Reject this sample
        // without changing PHP's error path or poisoning the next request.
        if (loading) request[HOOK] = 0;
        request = NULL;
        loading = false;
    }
    samples[index_now][stage] = now();
}

extern void *__real_zend_file_cache_script_load(void *);
void *__wrap_zend_file_cache_script_load(void *file) {
    if (!request) return __real_zend_file_cache_script_load(file);
    if (loading) request[HOOK] = 0;
    loading = true;
#if PHPC_PROBE_STREAMING
    active = NULL;
#endif
    uint64_t before = request[INFLATIONS], chunks = request[CHUNKS];
    uint64_t start = now();
    void *result = __real_zend_file_cache_script_load(file);
    request[LOADER_NS] += now() - start;
    request[LOADS]++;
    loading = false;
#if PHPC_PROBE_STREAMING
    if (active) request[HOOK] = 0;
#endif
    // Each module is raw or has one complete decompression interval.
    uint64_t count = request[INFLATIONS] - before;
    if (count > 1 || request[CHUNKS] - chunks != (PHPC_PROBE_STREAMING ? 2 * count : 0))
        request[HOOK] = 0;
    return result;
}

#if PHPC_PROBE_STREAMING
extern int __real_inflateInit_(z_streamp, const char *, int);
int __wrap_inflateInit_(z_streamp stream, const char *version, int size) {
    if (loading) {
        if (active) request[HOOK] = 0;
        active = stream;
        started = now();
    }
    return __real_inflateInit_(stream, version, size);
}

extern int __real_inflate(z_streamp, int);
int __wrap_inflate(z_streamp stream, int flush) {
    if (loading) {
        if (stream != active) request[HOOK] = 0;
        request[CHUNKS]++;
    }
    return __real_inflate(stream, flush);
}

extern int __real_inflateEnd(z_streamp);
int __wrap_inflateEnd(z_streamp stream) {
    int result = __real_inflateEnd(stream);
    if (loading) {
        if (stream != active) request[HOOK] = 0;
        request[INFLATE_NS] += now() - started;
        request[INFLATIONS]++;
        active = NULL;
    }
    return result;
}
#else
// Do not also wrap the inflate calls made inside uncompress.
extern int __real_uncompress(Bytef *, uLongf *, const Bytef *, uLong);
int __wrap_uncompress(Bytef *dest, uLongf *size, const Bytef *src, uLong length) {
    if (!loading) return __real_uncompress(dest, size, src, length);
    uint64_t start = now();
    int result = __real_uncompress(dest, size, src, length);
    request[INFLATE_NS] += now() - start;
    request[INFLATIONS]++;
    return result;
}
#endif
