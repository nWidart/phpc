// A request-local view of the paths verified by the launcher. Files have no
// source stream. Only non-code resources can be read from the project cache.
static HashTable paths;
static php_stream_wrapper overlay;
static php_stream_wrapper_ops overlay_ops;
#define VROOT "/__phpc__"

static const char *local_path(const char *url) {
    return strncasecmp(url, "file://", 7) == 0 ? url + 7 : url;
}

static bool virtual_path(const char *path) {
    size_t n = sizeof(VROOT) - 1;
    return !strncmp(path, VROOT, n) && (path[n] == '/' || path[n] == '\0');
}

#ifdef PHPC_EMBEDDED
extern int phpc_file_kind(const char *name);
extern size_t phpc_lower_bound(const char *key);
extern const char *phpc_path(size_t i);
static zval module_node, asset_node, directory_node;

// Return the first descendant of an existing directory. Append the
// separator before searching so a sibling like "lib-old" cannot match.
static size_t first_child(const char *name, char *prefix) {
    if (!*name) { *prefix = 0; return 0; }
    int n = snprintf(prefix, MAXPATHLEN, "%s/", name);
    if (n < 0 || n >= MAXPATHLEN) return SIZE_MAX;
    size_t i = phpc_lower_bound(prefix);
    const char *child = phpc_path(i);
    return child && !strncmp(child, prefix, n) ? i : SIZE_MAX;
}

static zval *embedded_node(const char *name) {
    int kind = phpc_file_kind(name);
    if (kind >= 0) return kind ? &asset_node : &module_node;
    char prefix[MAXPATHLEN];
    return first_child(name, prefix) == SIZE_MAX ? NULL : &directory_node;
}

// Materialize only a requested listing, once per request. Iterators own
// independent positions. Stat, realpath and require never build listings.
static zend_array *listing(const char *name) {
    size_t len = strlen(name);
    zval *cached = zend_hash_str_find(&paths, name, len);
    if (cached) return Z_ARR_P(cached);
    char prefix[MAXPATHLEN];
    size_t i = first_child(name, prefix);
    size_t base = strlen(prefix);
    zval result;
    array_init(&result);
    add_next_index_string(&result, ".");
    add_next_index_string(&result, "..");
    const char *last_dir = NULL;
    size_t last_len = 0;
    for (const char *path; (path = phpc_path(i)) && !strncmp(path, prefix, base); ++i) {
        const char *child = path + base;
        if (last_dir && !strncmp(child, last_dir, last_len)) continue;
        const char *end = strchr(child, '/');
        if (end) {
            last_dir = child;
            last_len = (size_t)(end - child) + 1;
            add_next_index_stringl(&result, child, last_len - 1);
        } else {
            add_next_index_string(&result, child);
        }
    }
    zend_hash_str_add_new(&paths, name, len, &result);
    return Z_ARR(result);
}
#endif

// Embedded files use immutable markers. Physical bundles use their
// existing request-local directory tree and separate resource inventory.
static zval *path_node(const char *path, char *relative) {
    char canonical[MAXPATHLEN];
    if (strlen(path) >= sizeof(canonical) ||
        !expand_filepath_with_mode(path, canonical, NULL, 0, CWD_EXPAND) ||
        !virtual_path(canonical)) return NULL;
    const char *name = canonical + sizeof(VROOT) - 1;
    if (*name) ++name;
    size_t len = strlen(name);
    if (len && name[len-1] == '/') canonical[strlen(canonical)-1] = 0;
    strcpy(relative, name);
#ifdef PHPC_EMBEDDED
    zval *node = embedded_node(name);
#else
    zval *node = zend_hash_str_find(&paths, name, strlen(name));
#endif
    if (node && Z_TYPE_P(node) != IS_ARRAY && path[strlen(path)-1] == '/') return NULL;
    return node;
}

#ifdef PHPC_EMBEDDED
#include <main/php_memory_streams.h>
extern const unsigned char *phpc_asset(const char *name, size_t *size);
#endif

static bool vm_known(zend_string *name) {
    char relative[MAXPATHLEN];
    zval *node = path_node(ZSTR_VAL(name), relative);
    return node && Z_TYPE_P(node) == IS_TRUE &&
        (!project_archive || zend_hash_str_exists(&project_index, relative, strlen(relative)));
}

// PHP searches include_path before falling back to the executing script's
// directory. Dot-relative paths explicitly address the caller's working directory.
static zend_string *vm_sibling(zend_string *name) {
    const char *path = ZSTR_VAL(name);
    if (!*path || *path == '/' || !strncmp(path, "./", 2) ||
        !strncmp(path, "../", 3) || strstr(path, "://")) return NULL;
    zend_string *caller = zend_get_executed_filename_ex();
    if (!caller || !zend_string_starts_with_literal(caller, VM_ROOT)) return NULL;
    const char *base = ZSTR_VAL(caller);
    zend_string *candidate = strpprintf(0, "%.*s/%s", (int)(strrchr(base, '/') - base), base, path);
    zend_string *result = vm_known(candidate) ? vm_resolve(candidate) : NULL;
    zend_string_release(candidate);
    return result;
}

static bool asset_path(const char *name, char *physical) {
    return project_archive && !zend_hash_str_exists(&project_index, name, strlen(name))
        && snprintf(physical, MAXPATHLEN, "%s/app/%s", project_root, name) < MAXPATHLEN;
}

static int path_stat(php_stream_wrapper *wrapper, const char *url, int flags,
                     php_stream_statbuf *ssb, php_stream_context *ctx) {
    php_stream_wrapper *plain = &php_plain_files_wrapper;
    const char *path = local_path(url);
    if (!paths_active || !virtual_path(path)) return plain->wops->url_stat(plain, url, flags, ssb, ctx);
    char name[MAXPATHLEN], physical[MAXPATHLEN];
    zval *node = path_node(path, name);
    if (!node) return -1;
    bool dir = Z_TYPE_P(node) == IS_ARRAY;
    if (!dir && asset_path(name, physical)) {
        return plain->wops->url_stat(plain, physical, flags, ssb, ctx);
    }
    memset(ssb, 0, sizeof(*ssb));
    ssb->sb.st_mode = dir ? (S_IFDIR | 0555) : (S_IFREG | 0444);
#ifdef PHPC_EMBEDDED
    size_t size;
    if (!dir && phpc_asset(name, &size)) ssb->sb.st_size = size;
#endif
    ssb->sb.st_nlink = 1;
    ssb->sb.st_ino = zend_hash_func(name, strlen(name));
    return 0;
}

static php_stream *path_open(php_stream_wrapper *wrapper, const char *url, const char *mode,
        int options, zend_string **opened, php_stream_context *ctx STREAMS_DC) {
    php_stream_wrapper *plain = &php_plain_files_wrapper;
    const char *path = local_path(url);
    if (!paths_active || !virtual_path(path)) {
        return plain->wops->stream_opener(plain, url, mode, options, opened, ctx STREAMS_CC);
    }
    char name[MAXPATHLEN], physical[MAXPATHLEN];
    zval *node = path_node(path, name);
    if (!node || Z_TYPE_P(node) == IS_ARRAY || mode[0] != 'r' || strchr(mode, '+')) return NULL;
#ifdef PHPC_EMBEDDED
    size_t size;
    const unsigned char *data = phpc_asset(name, &size);
    if (!data || (options & STREAM_OPEN_FOR_INCLUDE)) return NULL;
    zend_string *bytes = zend_string_init((const char *)data, size, 0);
    php_stream *stream = php_stream_memory_open(TEMP_STREAM_READONLY, bytes);
    zend_string_release(bytes);
    if (stream && opened) *opened = zend_string_init(url, strlen(url), 0);
    return stream;
#else
    if (!asset_path(name, physical)) return NULL;
    return plain->wops->stream_opener(plain, physical, mode, options, opened, ctx STREAMS_CC);
#endif
}

typedef struct { zend_array *names; size_t position; } path_iter;
static ssize_t path_read(php_stream *stream, char *buffer, size_t count) {
    path_iter *it = stream->abstract;
    if (count != sizeof(php_stream_dirent)) return -1;
    zval *child = zend_hash_index_find(it->names, it->position);
    if (!child) return 0;
    php_stream_dirent *entry = (php_stream_dirent *)buffer;
    if (Z_STRLEN_P(child) >= sizeof(entry->d_name)) return -1;
    memset(entry, 0, sizeof(*entry));
    memcpy(entry->d_name, Z_STRVAL_P(child), Z_STRLEN_P(child));
    ++it->position;
    return sizeof(*entry);
}
static int path_close(php_stream *stream, int close_handle) {
    path_iter *it = stream->abstract;
    zend_array_release(it->names);
    efree(it);
    return 0;
}
static int path_seek(php_stream *stream, zend_off_t offset, int whence, zend_off_t *pos) {
    if (offset || whence != SEEK_SET) return -1;
    ((path_iter *)stream->abstract)->position = 0;
    *pos = 0;
    return 0;
}
static const php_stream_ops path_ops = {
    .read = path_read, .close = path_close, .seek = path_seek, .label = "phpc directory"
};
static php_stream *path_dir(php_stream_wrapper *wrapper, const char *url, const char *mode,
        int options, zend_string **opened, php_stream_context *ctx STREAMS_DC) {
    php_stream_wrapper *plain = &php_plain_files_wrapper;
    const char *path = local_path(url);
    if (!paths_active || !virtual_path(path)) {
        return plain->wops->dir_opener(plain, url, mode, options, opened, ctx STREAMS_CC);
    }
    char name[MAXPATHLEN];
    zval *node = path_node(path, name);
    if (!node || Z_TYPE_P(node) != IS_ARRAY) return NULL;
    path_iter *it = ecalloc(1, sizeof(*it));
#ifdef PHPC_EMBEDDED
    it->names = listing(name);
#else
    it->names = Z_ARR_P(node);
#endif
    GC_ADDREF(it->names);
    return php_stream_alloc(&path_ops, it, NULL, "r");
}

#ifndef PHPC_EMBEDDED
static void add_path(const char *path) {
    size_t parent_len = 0;
    for (const char *child = path; ; ) {
        char *end = strchr(child, '/');
        size_t length = end ? (size_t)(end-path) : strlen(path);
        if (!zend_hash_str_exists(&paths, path, length)) {
            zval *parent = zend_hash_str_find(&paths, path, parent_len);
            if (!parent || Z_TYPE_P(parent) != IS_ARRAY) zend_error(E_ERROR, "phpc: invalid path index");
            add_next_index_stringl(parent, child, length - (child-path));
            zval node;
            if (end) {
                array_init(&node);
                add_next_index_string(&node, ".");
                add_next_index_string(&node, "..");
            } else {
                ZVAL_TRUE(&node);
            }
            zend_hash_str_add_new(&paths, path, length, &node);
        }
        if (!end) break;
        child = end + 1;
        parent_len = length;
    }
}

#endif

// realpath() bypasses streams. Keep non-virtual calls and argument
// handling in the original implementation. Only active in the private VM loader.
static zend_internal_function *realpath_fn;
static zif_handler host_realpath;
static ZEND_NAMED_FUNCTION(phpc_realpath) {
    if (ZEND_NUM_ARGS() == 1) {
        zval *arg = ZEND_CALL_ARG(execute_data, 1);
        ZVAL_DEREF(arg);
        if (Z_TYPE_P(arg) == IS_STRING && !memchr(Z_STRVAL_P(arg), 0, Z_STRLEN_P(arg))
            && virtual_path(Z_STRVAL_P(arg))) {
            char relative[MAXPATHLEN];
            if (!path_node(Z_STRVAL_P(arg), relative)) RETURN_FALSE;
            if (!*relative) RETURN_STRING(VROOT);
            RETURN_STR(strpprintf(0, VM_ROOT "%s", relative));
        }
    }
    host_realpath(INTERNAL_FUNCTION_PARAM_PASSTHRU);
}

// SPL resolves physical paths internally, bypassing both realpath() and
// the stream wrapper. Read the internal pathname without calling a subclass
// override. Directory iterators expose the current (not cached) entry.
#include <ext/spl/spl_directory.h>
static zif_handler host_spl_realpath;
static ZEND_NAMED_FUNCTION(phpc_spl_realpath) {
    if (paths_active && ZEND_NUM_ARGS() == 0 && ZEND_THIS) {
        spl_filesystem_object *info = (spl_filesystem_object *)
            ((char *) Z_OBJ_P(ZEND_THIS) - XtOffsetOf(spl_filesystem_object, std));
        bool iter = info->type == SPL_FS_DIR;
        zend_string *base = iter ? info->path : info->file_name;
        if (base && virtual_path(ZSTR_VAL(base))) {
            char relative[MAXPATHLEN], path[MAXPATHLEN];
            const char *name = ZSTR_VAL(base);
            if (iter) {
                if (!info->u.dir.entry.d_name[0] ||
                    snprintf(path, sizeof(path), "%s/%s", name, info->u.dir.entry.d_name)
                        >= sizeof(path)) RETURN_FALSE;
                name = path;
            }
            if (!path_node(name, relative)) RETURN_FALSE;
            if (!*relative) RETURN_STRING(VROOT);
            RETURN_STR(strpprintf(0, VM_ROOT "%s", relative));
        }
    }
    host_spl_realpath(INTERNAL_FUNCTION_PARAM_PASSTHRU);
}

static void spl_realpath_hook(bool enable) {
    zend_class_entry *classes[] = {spl_ce_SplFileInfo, spl_ce_DirectoryIterator,
        spl_ce_FilesystemIterator, spl_ce_RecursiveDirectoryIterator, spl_ce_GlobIterator,
        spl_ce_SplFileObject, spl_ce_SplTempFileObject};
    for (size_t i = 0; i < sizeof(classes)/sizeof(*classes); ++i) {
        zend_function *fn = zend_hash_str_find_ptr(&classes[i]->function_table, ZEND_STRL("getrealpath"));
        if (!fn || fn->type != ZEND_INTERNAL_FUNCTION || fn->common.scope != spl_ce_SplFileInfo) continue;
        zif_handler *handler = &fn->internal_function.handler;
        if (enable) {
            if (i == 0) host_spl_realpath = *handler;
            if (*handler == host_spl_realpath) *handler = phpc_spl_realpath;
        } else if (*handler == phpc_spl_realpath) {
            *handler = host_spl_realpath;
        }
    }
}

#ifdef HAVE_GLOB
#include <glob.h>
#endif
#ifdef GLOB_ALTDIRFUNC
#include <dirent.h>
#include <errno.h>

// Use the same libc matcher as PHP, but give it only the launcher's index.
// The private runtime is NTS. No PHP code runs during the libc callbacks.
static zend_internal_function *glob_fn;
static zif_handler host_glob;
static zend_long glob_allowed, glob_onlydir;
static unsigned glob_budget;
typedef struct { path_iter it; struct dirent entry; } glob_dir;

static zval *glob_node(const char *path, bool metadata) {
    char relative[MAXPATHLEN];
    // The root listing contains "..". It can match as a directory entry,
    // but glob_open must never enumerate the host parent (or alias it to /).
    if (metadata && (!strcmp(path, VM_ROOT "..") || !strcmp(path, VM_ROOT "../"))) {
        return path_node(VROOT, relative);
    }
    zval *node = virtual_path(path) ? path_node(path, relative) : NULL;
    if (!node) errno = ENOENT;
    return node;
}

static int glob_stat(const char *path, struct stat *sb) {
    if (!glob_budget) return -1;
    --glob_budget;
    zval *node = glob_node(path, true);
    if (!node) return -1;
    memset(sb, 0, sizeof(*sb));
    sb->st_mode = Z_TYPE_P(node) == IS_ARRAY ? S_IFDIR | 0555 : S_IFREG | 0444;
    return 0;
}

static void *glob_open(const char *path) {
    if (!glob_budget) return NULL;
    --glob_budget;
    char relative[MAXPATHLEN];
    zval *node = virtual_path(path) ? path_node(path, relative) : NULL;
    if (!node) errno = ENOENT;
    if (!node) return NULL;
    if (Z_TYPE_P(node) != IS_ARRAY) {
        errno = ENOTDIR;
        return NULL;
    }
    glob_dir *dir = ecalloc(1, sizeof(*dir));
#ifdef PHPC_EMBEDDED
    dir->it.names = listing(relative);
#else
    dir->it.names = Z_ARR_P(node);
#endif
    return dir;
}

static struct dirent *glob_read(void *handle) {
    glob_dir *dir = handle;
    if (!glob_budget) return NULL;
    --glob_budget;
    zval *name = zend_hash_index_find(dir->it.names, dir->it.position++);
    if (!name) return NULL;
    if (Z_STRLEN_P(name) >= sizeof(dir->entry.d_name)) {
        glob_budget = 0;
        return NULL;
    }
    dir->entry.d_ino = dir->it.position;
#ifdef __APPLE__
    dir->entry.d_namlen = Z_STRLEN_P(name);
#endif
    memcpy(dir->entry.d_name, Z_STRVAL_P(name), Z_STRLEN_P(name) + 1);
    return &dir->entry;
}

static void glob_close(void *handle) {
    efree(handle);
}

// Bound recursion and expansion before libc starts, including alternatives
// that never open a directory. Eight commas allow at most 256 expansions.
static bool glob_bounded(const char *pattern, int flags) {
    unsigned levels = 0, groups = 0, commas = 0;
    for (const char *p = pattern; *p; ++p) {
        if (*p == '/' && ++levels > 64) return false;
#ifdef GLOB_BRACE
        if (flags & GLOB_BRACE) {
            if (*p == '{' && ++groups > 8) return false;
            if (*p == ',' && ++commas > 8) return false;
        }
#endif
    }
    return true;
}

static ZEND_NAMED_FUNCTION(phpc_glob) {
    zval *arg = ZEND_NUM_ARGS() ? ZEND_CALL_ARG(execute_data, 1) : NULL;
    if (arg) ZVAL_DEREF(arg);
    if (!paths_active || !arg || Z_TYPE_P(arg) != IS_STRING || !virtual_path(Z_STRVAL_P(arg))) {
        host_glob(INTERNAL_FUNCTION_PARAM_PASSTHRU);
        return;
    }
    zend_string *pattern;
    zend_long flags = 0;
    ZEND_PARSE_PARAMETERS_START(1, 2)
        Z_PARAM_PATH_STR(pattern)
        Z_PARAM_OPTIONAL
        Z_PARAM_LONG(flags)
    ZEND_PARSE_PARAMETERS_END();
    if (ZSTR_LEN(pattern) >= MAXPATHLEN || (flags & ~glob_allowed)) {
        // Let PHP issue its normal diagnostics for invalid arguments.
        host_glob(INTERNAL_FUNCTION_PARAM_PASSTHRU);
        return;
    }
    if (!glob_bounded(ZSTR_VAL(pattern), flags)) RETURN_FALSE;
    // glibc can probe the parent of a literal directory. The virtual root
    // always exists, but its host parent is intentionally inaccessible.
    if (zend_string_equals_literal(pattern, VROOT) || zend_string_equals_literal(pattern, VM_ROOT)) {
        array_init(return_value);
        if ((flags & GLOB_MARK) || zend_string_equals_literal(pattern, VM_ROOT)) {
            add_next_index_string(return_value, VM_ROOT);
        } else {
            add_next_index_string(return_value, VROOT);
        }
        return;
    }
    glob_t matches = {
        .gl_opendir = glob_open, .gl_readdir = glob_read, .gl_closedir = glob_close,
        .gl_stat = glob_stat, .gl_lstat = glob_stat
    };
    glob_budget = 100000;
    // PHP emulates ONLYDIR on platforms such as macOS. Apply it uniformly
    // below, including for non-matches returned by GLOB_NOCHECK.
    int status = glob(ZSTR_VAL(pattern), (flags & ~glob_onlydir) | GLOB_ALTDIRFUNC, NULL, &matches);
    if (!glob_budget || (status && status != GLOB_NOMATCH)) {
        globfree(&matches);
        RETURN_FALSE;
    }
    array_init(return_value);
    for (size_t i = 0; i < matches.gl_pathc; ++i) {
        const char *path = matches.gl_pathv[i];
        if (flags & glob_onlydir) {
            zval *node = glob_node(path, true);
            if (!node || Z_TYPE_P(node) != IS_ARRAY) continue;
        }
        add_next_index_string(return_value, path);
    }
    globfree(&matches);
}
#endif

static void paths_shutdown(void) {
    if (!paths_active) return;
    if (realpath_fn && realpath_fn->handler == phpc_realpath) realpath_fn->handler = host_realpath;
#ifdef GLOB_ALTDIRFUNC
    if (glob_fn && glob_fn->handler == phpc_glob) glob_fn->handler = host_glob;
#endif
    spl_realpath_hook(false);
    realpath_fn = NULL;
#ifdef GLOB_ALTDIRFUNC
    glob_fn = NULL;
#endif
    paths_active = false;
#ifdef PHPC_EMBEDDED
    if (phpc_profile_enabled) phpc_profile_report(index_ns, load_ns, zend_hash_num_elements(&paths));
#endif
    zend_hash_destroy(&paths);
}

static void paths_init(void) {
#ifdef PHPC_EMBEDDED
    uint64_t start = phpc_profile_enabled ? phpc_now() : 0;
    zend_hash_init(&paths, 8, NULL, ZVAL_PTR_DTOR, 0);
    paths_active = true;
    ZVAL_TRUE(&module_node);
    ZVAL_FALSE(&asset_node);
    ZVAL_EMPTY_ARRAY(&directory_node);
#else
    char *index, line[1026];
    if (cfg_get_string("phpc.paths", &index) == FAILURE) return;
    FILE *input = fopen(index, "rb");
    if (!input) zend_error(E_ERROR, "phpc: missing path index");
    zend_hash_init(&paths, 128, NULL, ZVAL_PTR_DTOR, 0);
    paths_active = true;
    zval root;
    array_init(&root);
    add_next_index_string(&root, ".");
    add_next_index_string(&root, "..");
    zend_hash_str_add_new(&paths, "", 0, &root);
    while (fgets(line, sizeof(line), input)) {
        line[strcspn(line, "\n")] = 0;
        if (!*line || strlen(line) >= 1024) zend_error(E_ERROR, "phpc: invalid virtual path");
        add_path(line);
    }
    if (ferror(input)) zend_error(E_ERROR, "phpc: cannot read path index");
    fclose(input);
#endif
    overlay = php_plain_files_wrapper;
    overlay_ops = *overlay.wops;
    overlay_ops.url_stat = path_stat;
    overlay_ops.stream_opener = path_open;
    overlay_ops.dir_opener = path_dir;
    overlay.wops = &overlay_ops;
    zend_string *protocol = zend_string_init("file", 4, 0);
    if (php_unregister_url_stream_wrapper_volatile(protocol) == FAILURE ||
        php_register_url_stream_wrapper_volatile(protocol, &overlay) == FAILURE) {
        zend_error(E_ERROR, "phpc: cannot install virtual paths");
    }
    zend_string_release(protocol);
    zend_function *fn = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("realpath"));
    if (fn && fn->type == ZEND_INTERNAL_FUNCTION) {
        realpath_fn = &fn->internal_function;
        host_realpath = realpath_fn->handler;
        realpath_fn->handler = phpc_realpath;
    }
#ifdef GLOB_ALTDIRFUNC
    fn = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("glob"));
    zval *allowed = zend_get_constant_str(ZEND_STRL("GLOB_AVAILABLE_FLAGS"));
    zval *onlydir = zend_get_constant_str(ZEND_STRL("GLOB_ONLYDIR"));
    if (fn && fn->type == ZEND_INTERNAL_FUNCTION && allowed && onlydir) {
        glob_allowed = Z_LVAL_P(allowed);
        glob_onlydir = Z_LVAL_P(onlydir);
        glob_fn = &fn->internal_function;
        host_glob = glob_fn->handler;
        glob_fn->handler = phpc_glob;
    }
#endif
    spl_realpath_hook(true);
#ifdef PHPC_EMBEDDED
    if (phpc_profile_enabled) index_ns = phpc_now() - start;
#endif
}
