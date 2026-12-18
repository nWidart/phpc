// Compiled into the application alongside the private SAPI and native.c.
#include <limits.h>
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

static int compare(const void *key, const void *value) {
    return strcmp(key, ((const module *)value)->name);
}

static const module *find(const char *name) {
    return bsearch(name, modules, COUNT(modules), sizeof(module), compare);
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
