// Compiled into the application alongside the private SAPI and native.c.
#include <limits.h>
#include <time.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int phpc_cli_main(int argc, char **argv);
extern const unsigned char phpc_images[];
typedef struct { const char *name; size_t offset, stored, length; int asset; } module;
static const module modules[] = {
#include "images.h"
};
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define ROOT "/__phpc__/"

const char *phpc_path(size_t i) {
    return i < COUNT(modules) ? modules[i].name : NULL;
}

// The Rust writer orders file names by their UTF-8 bytes. Descendants
// form a contiguous range under the full, slash-terminated directory key.
size_t phpc_lower_bound(const char *key) {
    size_t lo = 0, hi = COUNT(modules);
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (strcmp(modules[mid].name, key) < 0) lo = mid + 1;
        else hi = mid;
    }
    return lo;
}

static const module *find(const char *name) {
    size_t i = phpc_lower_bound(name);
    return i < COUNT(modules) && !strcmp(modules[i].name, name) ? &modules[i] : NULL;
}

int phpc_file_kind(const char *name) {
    const module *item = find(name);
    return item ? item->asset : -1;
}

int phpc_profile_enabled;
static uint64_t loads, stored_bytes, image_bytes;
uint64_t phpc_now(void) {
#ifdef __APPLE__
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
#else
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
#endif
}

void phpc_profile_report(uint64_t index_ns, uint64_t load_ns, unsigned directories) {
    fprintf(stderr, "phpc_modules {\"index_ns\":%" PRIu64 ",\"load_ns\":%" PRIu64
            ",\"loads\":%" PRIu64 ",\"stored_bytes\":%" PRIu64
            ",\"image_bytes\":%" PRIu64 ",\"directories\":%u}\n",
            index_ns, load_ns, loads, stored_bytes, image_bytes, directories);
}

const unsigned char *phpc_asset(const char *name, size_t *size) {
    const module *item = find(name);
    if (!item || !item->asset) return NULL;
    *size = item->length;
    return phpc_images + item->offset;
}

const unsigned char *phpc_image(const char *path, size_t length, size_t *size, size_t *stored) {
    if (length < sizeof(ROOT) || memcmp(path, ROOT, sizeof(ROOT) - 1) ||
        memchr(path, 0, length)) return NULL;
    const module *item = find(path + sizeof(ROOT) - 1);
    if (!item || item->asset) return NULL;
    if (phpc_profile_enabled) {
        ++loads;
        stored_bytes += item->stored;
        image_bytes += item->length;
    }
    *stored = item->stored;
    *size = item->length;
    return phpc_images + item->offset;
}

#ifdef PHPC_WEB
#include <php.h>
#include <ext/hash/php_hash.h>
#include <ext/hash/php_hash_sha.h>
#include "integrity.h"

bool phpc_verify_images(void) {
    PHP_SHA256_CTX hash;
    unsigned char actual[32];
    PHP_SHA256Init(&hash);
    PHP_SHA256Update(&hash, (const unsigned char *)PHPC_ENTRY, sizeof(PHPC_ENTRY));
    size_t end = 0;
    for (size_t i = 0; i < COUNT(modules); ++i) {
        const module *m = modules + i;
        if (m->offset != end || m->stored > IMAGE_SIZE - end ||
            m->stored > m->length || (m->asset != 0 && m->asset != 1) ||
            (i && strcmp(m[-1].name, m->name) >= 0)) return false;
        unsigned char asset = m->asset;
        PHP_SHA256Update(&hash, (const unsigned char *)m->name, strlen(m->name) + 1);
        PHP_SHA256Update(&hash, &asset, sizeof(asset));
        PHP_SHA256Update(&hash, (const unsigned char *)&m->length, sizeof(m->length));
        PHP_SHA256Update(&hash, (const unsigned char *)&m->stored, sizeof(m->stored));
        PHP_SHA256Update(&hash, phpc_images + end, m->stored);
        end += m->stored;
    }
    const module *entry = find(PHPC_ENTRY);
    if (end != IMAGE_SIZE || !entry || entry->asset) return false;
    PHP_SHA256Update(&hash, phpc_images + end, PUBLIC_SIZE);
    PHP_SHA256Final(actual, &hash);
    return !memcmp(actual, expected, sizeof(actual));
}
#else
int main(int argc, char **argv) {
    const char *profile = getenv("PHPC_MODULE_PROFILE");
    phpc_profile_enabled = profile && !strcmp(profile, "1");
    char *options[] = {
        "-n", "-d", "opcache.enable_cli=1", "-d", "opcache.file_cache_only=1",
        "-d", "opcache.file_cache=memory", "-d", "opcache.validate_timestamps=0",
        "-d", "opcache.file_update_protection=0", "-d", "opcache.file_cache_consistency_checks=1",
        "-d", "phpc.system_id=" PHPC_ID, "-d", "phpc.entry=" ROOT PHPC_ENTRY,
#include "settings.h"
        "-f", ROOT PHPC_ENTRY, "--"
    };
    if (argc < 1 || argc > INT_MAX - (int)COUNT(options)) return 1;
    char **args = calloc(argc + COUNT(options) + 1, sizeof(char *));
    if (!args) return 1;
    args[0] = argv[0];
    memcpy(args + 1, options, sizeof(options));
    memcpy(args + 1 + COUNT(options), argv + 1, (argc - 1) * sizeof(char *));
    return phpc_cli_main(argc + (int)COUNT(options), args);
}
#endif
