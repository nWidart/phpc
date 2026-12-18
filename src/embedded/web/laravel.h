// Called once per verified worker, before advertising readiness. Only the
// runtime receives credentials. Never open an application database here.
#include "integrity.h"
#include <errno.h>
#include <limits.h>
#include <sys/stat.h>

static bool state_directory(const char *path)
{
    struct stat st;
    if (mkdir(path, 0700) && errno != EEXIST) return false;
    return lstat(path, &st) == 0 && S_ISDIR(st.st_mode) && st.st_uid == geteuid()
        && !(st.st_mode & 0022) && access(path, W_OK | X_OK) == 0;
}

static bool laravel_state(void)
{
    const char *root = getenv("PHPC_STATE_DIR");
    const char *key = getenv("APP_KEY");
    if (!key || !*key || !root || root[0] != '/' || !root[1]) return false;
    // A trailing slash would make lstat follow a final symlink.
    size_t size = strlen(root);
    char base[PATH_MAX];
    while (size && root[size - 1] == '/') --size;
    if (!size || size >= sizeof(base)) return false;
    memcpy(base, root, size);
    base[size] = '\0';
    if (!state_directory(base)) return false;
    char path[PATH_MAX];
    const char *dirs[] = {"storage", "storage/app", "storage/app/private", "storage/app/public",
        "storage/logs", "storage/framework", "storage/framework/cache",
        "storage/framework/cache/data", "storage/framework/sessions", "releases"};
    for (size_t i = 0; i < sizeof(dirs) / sizeof(*dirs); ++i) {
        if (snprintf(path, sizeof(path), "%s/%s", base, dirs[i]) >= (int)sizeof(path)
            || !state_directory(path)) return false;
        if (i == 0 && setenv("LARAVEL_STORAGE_PATH", path, 1)) return false;
    }
    // Only generated code is release specific. Preserve sessions and storage
    // when the application image changes.
    char hash[sizeof(expected) * 2 + 1], release[PATH_MAX];
    for (size_t i = 0; i < sizeof(expected); ++i)
        snprintf(hash + 2*i, 3, "%02x", expected[i]);
    if (snprintf(release, sizeof(release), "%s/releases/%s", base, hash) >= (int)sizeof(release)
        || !state_directory(release)) return false;
    const struct { const char *name, *file; } paths[] = {
        {"APP_PACKAGES_CACHE", "packages.php"}, {"APP_SERVICES_CACHE", "services.php"},
        {"APP_CONFIG_CACHE", "config.php"}, {"APP_EVENTS_CACHE", "events.php"},
        {"APP_ROUTES_CACHE", "routes.php"}, {"VIEW_COMPILED_PATH", "views"},
    };
    for (size_t i = 0; i < sizeof(paths) / sizeof(*paths); ++i) {
        if (snprintf(path, sizeof(path), "%s/%s", release, paths[i].file) >= (int)sizeof(path)
            || setenv(paths[i].name, path, 1)) return false;
    }
    return state_directory(getenv("VIEW_COMPILED_PATH"));
}
