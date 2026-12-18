// Composer mode keeps resources and path-sensitive code on the filesystem.
// The launcher checks both archive files before starting the private CLI.
#ifdef __APPLE__
#include <zlib.h>
#endif

static char *project_root;
static HashTable project_index;

static void project_free_range(zval *value)
{
    efree(Z_PTR_P(value));
}

static bool project_trace;
static FILE *project_archive;
static bool project_index_active;
typedef struct { size_t offset, stored, size; } project_range;

static void project_init(void)
{
    vm_check_system_id();
    project_trace = getenv("PHPC_VM_TRACE") != NULL;
    zend_hash_init(&project_index, 1024, NULL, project_free_range, 0);
    project_index_active = true;
    char path[MAXPATHLEN], name[1024];
    if (snprintf(path, sizeof(path), "%s/modules.idx", project_root) >= sizeof(path)) {
        zend_error(E_ERROR, "phpc: project path too long");
    }
    FILE *index = fopen(path, "rb");
    if (!index) zend_error(E_ERROR, "phpc: missing VM module index");
    project_range range;
    while (fscanf(index, "%zu %zu %zu %1023s", &range.offset, &range.stored, &range.size, name) == 4) {
        if (!range.stored || range.stored > range.size) zend_error(E_ERROR, "phpc: invalid VM record");
        zend_hash_str_add_mem(&project_index, name, strlen(name), &range, sizeof(range));
    }
    if (!feof(index) || !zend_hash_num_elements(&project_index)) zend_error(E_ERROR, "phpc: invalid VM index");
    fclose(index);
    if (snprintf(path, sizeof(path), "%s/modules.bin", project_root) >= sizeof(path) ||
        !(project_archive = fopen(path, "rb"))) zend_error(E_ERROR, "phpc: missing VM archive");
}

/* virtual paths */

static void project_shutdown(void)
{
    if (project_archive) {
        fclose(project_archive);
        project_archive = NULL;
    }
    if (project_index_active) {
        zend_hash_destroy(&project_index);
        project_index_active = false;
    }
    project_root = NULL;
}

// Normalize Composer paths without requiring the removed source to exist.
static zend_string *project_name(zend_string *name)
{
    char path[MAXPATHLEN];
    size_t n = strlen(project_root);
    if (zend_string_starts_with_literal(name, VM_ROOT)) return vm_resolve(name);
    if (ZSTR_LEN(name) >= sizeof(path) || ZSTR_LEN(name) <= n + 5 ||
        memcmp(ZSTR_VAL(name), project_root, n) ||
        !expand_filepath_with_mode(ZSTR_VAL(name), path, NULL, 0, CWD_EXPAND) ||
        strncmp(path, project_root, n) || strncmp(path+n, "/app/", 5)) return NULL;
    const char *relative = path + n + 5;
    if (!zend_hash_str_exists(&project_index, relative, strlen(relative))) return NULL;
    return strpprintf(0, VM_ROOT "%s", relative);
}

static zend_string *project_resolve(zend_string *name)
{
    zend_string *mapped = project_name(name);
    return mapped ? mapped : previous_resolve(name);
}

static void project_stage(const char *name, project_range *range)
{
    char *cache, path[MAXPATHLEN];
    if (cfg_get_string("opcache.file_cache", &cache) == FAILURE ||
        snprintf(path, sizeof(path), "%s/%.*s" VM_ROOT "%s.bin", cache, (int)sizeof(zend_system_id),
                 zend_system_id, name) >= sizeof(path)) {
        zend_error(E_ERROR, "phpc: invalid VM cache path");
    }
    // A cached module was already compared with the embedded archive by
    // the launcher under an exclusive lock. Only stage new demand.
    if (access(path, F_OK) == 0) return;
    char *slash = strrchr(path, '/');
    *slash = '\0';
    if (access(path, F_OK) != 0) php_stream_mkdir(path, 0700, PHP_STREAM_MKDIR_RECURSIVE, NULL);
    *slash = '/';
    if (fseek(project_archive, range->offset, SEEK_SET)) zend_error(E_ERROR, "phpc: cannot seek VM archive");
    char *bytes = emalloc(range->size);
    char *input = range->stored == range->size ? bytes : emalloc(range->stored);
    if (fread(input, 1, range->stored, project_archive) != range->stored) {
        zend_error(E_ERROR, "phpc: truncated VM module");
    }
    if (input != bytes) {
#ifdef __APPLE__
        uLongf length = range->size;
        if (uncompress((Bytef *)bytes, &length, (const Bytef *)input, range->stored) != Z_OK ||
            length != range->size) zend_error(E_ERROR, "phpc: invalid compressed VM module");
#else
        zend_error(E_ERROR, "phpc: unsupported compressed VM module");
#endif
        efree(input);
    }
    FILE *output = fopen(path, "wbx");
    if (!output || fwrite(bytes, 1, range->size, output) != range->size || fclose(output)) {
        zend_error(E_ERROR, "phpc: cannot stage VM module");
    }
    efree(bytes);
}

static zend_op_array *project_compile(zend_file_handle *file, int type)
{
    if (file->primary_script && paths_active) {
        char *entry;
        if (cfg_get_string("phpc.entry", &entry) == FAILURE ||
            strncmp(entry, VM_ROOT, sizeof(VM_ROOT) - 1)) zend_error(E_ERROR, "phpc: missing entry");
        vm_set_entry(file, entry);
    } else { vm_lookup(file); }
    zend_string *mapped = project_name(file->filename);
    // Do not populate the file cache from dynamic PHP, such as generated Blade.
    if (!mapped) return compile_file(file, type);
    const char *name = ZSTR_VAL(mapped) + sizeof(VM_ROOT) - 1;
    project_range *range = zend_hash_str_find_ptr(&project_index, name, strlen(name));
    if (!range) {
        zend_string_release(mapped);
        if (paths_active) return compile_file(file, type);
        zend_error(E_ERROR, "phpc: unknown VM module");
    }
    project_stage(name, range);
    zend_string_release(file->filename);
    file->filename = zend_string_copy(mapped);
    if (!file->buf) {
        if (file->opened_path) zend_string_release(file->opened_path);
        file->opened_path = NULL;
        vm_open(file);
    }
    zend_op_array *op = previous_compile(file, type);
    if (op && project_trace) fprintf(stderr, "phpc_vm %s\n", name);
    zend_string_release(mapped);
    return op;
}
