// Exercise the SDK splice with real zlib and a bounded stand-in for Zend.
// The linked tests cover the actual PHP ABI, relocation and request shutdown.
#include <assert.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#define PHP_VERSION_ID 80429
#define ZEND_MODULE_API_NO 20240924
#define USING_ZTS 0
#define ZEND_DEBUG 0
#define ZSTR_VAL(s) (s)
#define ZSTR_LEN(s) strlen(s)
#define estrdup(s) (s)
#define CG(name) name
#define ADLER32_INIT 1
#define zend_adler32 adler32
typedef struct { uint64_t words[8]; } zend_persistent_script;
typedef struct { uint64_t word; } zend_string;
typedef struct {
    char magic[8], system_id[32];
    size_t mem_size, str_size, script_offset;
    uint64_t timestamp;
    uint32_t checksum;
} header;

enum { BODY = 65536 };
static const char zend_system_id[] = "0123456789abcdef0123456789abcdef";
static bool file_cache_only = true;
static const unsigned char *source;
static size_t expanded, packed;
static unsigned char encoded[BODY];
static struct {
    header info;
    unsigned char body[BODY];
} module;

const unsigned char *phpc_image(const char *path, size_t len, size_t *size, size_t *stored) {
    assert(len == strlen(path));
    *size = expanded;
    *stored = packed;
    return source;
}

static jmp_buf fatal, oom;
static const char *error;
#define zend_error_noreturn(level, msg) do { error = msg; longjmp(fatal, 1); } while (0)
#define zend_try if (!setjmp(oom))
#define zend_catch else
#define zend_end_try()
#define zend_bailout() longjmp(fatal, 1)

// Start off a cache line. Leave room for the oversized output test.
static _Alignas(64) unsigned char storage[2 * (BODY + 64) + 16];
static unsigned char *arena = storage + 8;
static bool fail_alloc;
static size_t allocations, copied, streams;
static unsigned char *destination;

static void *zend_arena_alloc(unsigned char **cursor, size_t size) {
    if (fail_alloc) {
        error = "memory_limit";
        longjmp(oom, 1);
    }
    assert(size <= (size_t)(storage + sizeof(storage) - *cursor));
    allocations++;
    unsigned char *start = *cursor;
    *cursor += size;
    return start;
}
#define zend_arena_checkpoint(cursor) (cursor)
#define zend_arena_release(cursor, point) (*(cursor) = (point))

static int observed_inflate(z_stream *stream, int flush) {
    if (flush == Z_NO_FLUSH) streams++;
    if (flush == Z_FINISH) destination = stream->next_out;
    return inflate(stream, flush);
}

static int observed_end(z_stream *stream) {
    assert(streams);
    streams--;
    return inflateEnd(stream);
}

static void *observed_copy(void *dest, const void *src, size_t len) {
    copied += len;
    return memcpy(dest, src, len);
}

static void *load(void) {
    char *full_path = "/__phpc__/main.php", *filename;
    zend_persistent_script *script;
    header info;
    void *mem, *checkpoint;
#undef memcpy
#define memcpy observed_copy
#define inflate observed_inflate
#define inflateEnd observed_end
#include "../../experiments/embedded/load.inc"
#undef inflateEnd
#undef inflate
#undef memcpy
    return mem;
}

static void prepare(bool compress_image) {
    expanded = sizeof(module);
    if (compress_image) {
        uLongf len = sizeof(encoded);
        assert(compress(encoded, &len, (Bytef *)&module, expanded) == Z_OK);
        packed = len;
        source = encoded;
    } else {
        source = (Bytef *)&module;
        packed = expanded;
    }
}

static void reject(const char *expected, size_t count) {
    unsigned char *before = arena;
    error = NULL;
    allocations = 0;
    if (setjmp(fatal) == 0) {
        load();
        abort();
    }
    assert(error && !strcmp(error, expected));
    assert(!streams && arena == before && allocations == count);
}

static void invalid_header(void) {
    for (int compressed = 0; compressed <= 1; compressed++) {
        prepare(compressed);
        reject("phpc: invalid embedded VM image", 0);
    }
}

static unsigned char *accept(bool compressed) {
    prepare(compressed);
    allocations = copied = 0;
    destination = NULL;
    unsigned char *before = arena;
    unsigned char *out = load();
    assert(allocations == 1 && !streams && out >= before && out + BODY <= arena);
#if defined(__AVX__) || defined(__SSE2__)
    assert((uintptr_t)out % 64 == 0 && arena - before == BODY + 64);
#else
    assert((uintptr_t)out % _Alignof(zend_persistent_script) == 0 && arena - before == BODY);
#endif
    assert(!memcmp(out, module.body, BODY));
    assert(compressed ? destination == out && !copied : !destination && copied == sizeof(module));
    return out;
}

static void check_headers(header valid) {
    prepare(false);
    expanded = packed = sizeof(header) - 1;
    reject("phpc: truncated VM header", 0);
    // The fields agree, but a 4 GiB body would truncate the checksum length.
    expanded = packed = sizeof(header) + (size_t)UINT32_MAX + 1;
    module.info.mem_size = expanded - sizeof(header) - valid.str_size;
    reject("phpc: invalid embedded VM image", 0);
    module.info = valid;
    file_cache_only = false;
    invalid_header();
    file_cache_only = true;
    module.info.magic[7] = 'x';
    invalid_header();
    module.info = valid;
    module.info.system_id[31] ^= 1;
    invalid_header();
    module.info = valid;
    module.info.mem_size = SIZE_MAX;
    invalid_header();
    module.info = valid;
    module.info.str_size += 8;
    invalid_header();
    module.info.str_size = valid.str_size + 1;
    module.info.mem_size--;
    invalid_header();
    module.info = valid;
    module.info.script_offset = SIZE_MAX;
    invalid_header();
    module.info.script_offset = valid.mem_size - sizeof(zend_persistent_script) + 8;
    invalid_header();
    module.info.script_offset = 1;
    invalid_header();
    module.info = valid;
    module.info.checksum++;
    for (int compressed = 0; compressed <= 1; compressed++) {
        prepare(compressed);
        reject("phpc: invalid embedded VM checksum", 1);
    }

    module.info = valid;
}

static void check_streams(header valid) {
    const char *bad = "phpc: invalid compressed VM image";
    prepare(true);
    expanded = SIZE_MAX;
    reject(bad, 0);
    prepare(true);
    packed = expanded + 1;
    reject(bad, 0);
    packed = 0;
    reject(bad, 0);
    packed = 2;
    reject(bad, 0);
    prepare(true);
    encoded[packed - 1] ^= 1;
    reject(bad, 1);
    prepare(true);
    packed--;
    reject(bad, 1);
    packed += 2; // trailing data
    reject(bad, 1);

    // Valid stream and consistent header, but too few or too many output bytes.
    for (int delta = -8; delta <= 8; delta += 16) {
        module.info.mem_size = valid.mem_size + delta;
        prepare(true);
        expanded += delta;
        reject(bad, 1);
    }
    module.info = valid;
    prepare(true);
    fail_alloc = true;
    reject("memory_limit", 0);
    fail_alloc = false;
}

int main(void) {
    assert(load() == NULL); // no embedded module
    header valid = { .magic = "OPCACHE", .mem_size = BODY - 32, .str_size = 32 };
    memcpy(valid.system_id, zend_system_id, 32);
    for (size_t i = 0; i < BODY; i++) module.body[i] = i % 251;
    valid.checksum = adler32(ADLER32_INIT, module.body, BODY);
    module.info = valid;
    unsigned char *first = accept(true);
    first[0] = 77; // stand in for OPcache relocation

    check_headers(valid);
    check_streams(valid);
    module.info.script_offset = valid.mem_size - sizeof(zend_persistent_script);
    accept(false);
    assert(first[0] == 77); // all failures left the previous image intact
    return 0;
}
