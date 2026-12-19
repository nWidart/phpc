// Reuse the bounded Zend stand-in, including real zlib and the SDK splice.
// The previous loader also needs a temporary buffer on the request heap.
#define main unused_loader_suite
static unsigned char scratch[128 * 1024];
#define emalloc(size) (assert((size) <= sizeof(scratch)), scratch)
#define efree(ptr) ((void)0)
#include "tests/fixtures/embedded_loader.c"
#undef main

// observed_inflate marks the stream live before the header call and
// observed_end clears it at cleanup. No per-chunk clocks belong inside.
#include <time.h>
extern int __real_clock_gettime(clockid_t, struct timespec *);
int __wrap_clock_gettime(clockid_t clock, struct timespec *time) {
    assert(!streams);
    return __real_clock_gettime(clock, time);
}

void *zend_file_cache_script_load(void *file) {
    return load();
}

extern void *call_loader(void);

void run_request(unsigned scenario) {
    arena = storage + 8;
    module.info = (header){ .magic = "OPCACHE", .mem_size = BODY - 32, .str_size = 32 };
    memcpy(module.info.system_id, zend_system_id, 32);
    for (size_t i = 0; i < BODY; i++) module.body[i] = i % 251;
    module.info.checksum = adler32(ADLER32_INIT, module.body, BODY);
    error = NULL;
    if (setjmp(fatal)) {
        puts(error);
        assert(!streams);
        return;
    }
    int modules = scenario == 1 ? 2 : 1;
    for (int i = 0; i < modules; i++) {
        prepare(scenario != 0 && scenario != 4);
        if (scenario == 2) encoded[packed - 1] ^= 1;
        if (scenario == 4) module.body[0] ^= 1;
        unsigned char *out = call_loader();
        assert(out && !memcmp(out, module.body, BODY) && !streams);
        printf("%lu\n", adler32(ADLER32_INIT, out, BODY));
    }
}
