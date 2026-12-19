// VM loader. OPcache indexes bytecode by system ID and opened_path.
// Use the same logical names during compilation and after moving the bundle.
#include <Zend/zend_system_id.h>
#include <Zend/Optimizer/zend_optimizer.h>
#include <main/fopen_wrappers.h>
#include <main/SAPI.h>
#define PHPC_VM_LOADER
#define VM_ROOT "/__phpc__/"

static zend_op_array *(*previous_compile)(zend_file_handle *, int);
static zend_result (*previous_open)(zend_file_handle *);
static zend_string *(*previous_resolve)(zend_string *);

#ifdef PHPC_EMBEDDED
extern int phpc_profile_enabled;
extern uint64_t phpc_now(void);
extern void phpc_profile_report(uint64_t, uint64_t, unsigned);
static uint64_t index_ns, load_ns;
#endif

static bool hooks_active;
static bool paths_active;
static bool vm_known(zend_string *name);
static zend_string *vm_sibling(zend_string *name);

// In local mode only the exact filenames registered by the launcher are
// compiled modules. Data streams and other scripts retain normal PHP lookup.
static HashTable *local_modules;

static zend_string *vm_module_path(zend_string *name)
{
    if (local_modules) {
        if (zend_hash_exists(local_modules, name)) return zend_string_copy(name);
        if (!IS_ABSOLUTE_PATH(ZSTR_VAL(name), ZSTR_LEN(name))) {
            // Leave streams (including php://filter) to their own wrappers.
            if (strstr(ZSTR_VAL(name), "://")) return NULL;
            zend_string *resolved = previous_resolve(name);
            if (resolved && zend_hash_exists(local_modules, resolved)) return resolved;
            if (resolved) zend_string_release(resolved);
            return NULL;
        }
        char path[MAXPATHLEN];
        if (ZSTR_LEN(name) < sizeof(path) &&
            expand_filepath_with_mode(ZSTR_VAL(name), path, NULL, 0, CWD_EXPAND) &&
            zend_hash_str_exists(local_modules, path, strlen(path))) {
            return zend_string_init(path, strlen(path), 0);
        }
        return NULL;
    }
    if (!zend_string_starts_with_literal(name, VM_ROOT)) return NULL;
    // Composer class maps use paths such as vendor/composer/../../src.
    char path[MAXPATHLEN];
    if (ZSTR_LEN(name) >= sizeof(path) ||
        !expand_filepath_with_mode(ZSTR_VAL(name), path, NULL, 0, CWD_EXPAND) ||
        strncmp(path, VM_ROOT, sizeof(VM_ROOT) - 1) != 0) {
        zend_error(E_ERROR, "phpc: invalid virtual path");
    }
    return zend_string_init(path, strlen(path), 0);
}

static zend_string *vm_resolve(zend_string *name)
{
    if (local_modules && !IS_ABSOLUTE_PATH(ZSTR_VAL(name), ZSTR_LEN(name))) {
        return previous_resolve(name);
    }
    zend_string *path = vm_module_path(name);
    if (path) return path;
    zend_string *resolved = previous_resolve(name);
    if (!resolved && paths_active) return vm_sibling(name);
    return resolved;
}

static bool vm_prepare(zend_file_handle *file)
{
    if (file->opened_path) return false;
    zend_string *path = vm_module_path(file->filename);
    if (!path) return false;
    if (paths_active && !vm_known(path)) {
        zend_string_release(path);
        return false;
    }
    file->opened_path = path;
    // The cache must supply the module. Never silently parse a local file
    // or execute an empty module on a miss.
    static const char miss[] = "<?php throw new \\Error('phpc: VM module unavailable');";
    file->len = sizeof(miss) - 1;
    file->buf = ecalloc(1, file->len + ZEND_MMAP_AHEAD);
    memcpy(file->buf, miss, file->len);
    return true;
}

static zend_result vm_open(zend_file_handle *file)
{
    return vm_prepare(file) ? SUCCESS : previous_open(file);
}

// Only *_once opens the script before invoking the compiler. Other callers
// (notably parse_ini_file) need a real stream with a reader and a size
// callback. A prefilled compiler buffer is not a successful stream open.
static zend_result vm_stream_open(zend_file_handle *file)
{
    // CGI opens the primary script through PHP's stream wrapper, which
    // reinitializes the handle. Preserve its identity for vm_compile().
    if (file->primary_script && cfg_get_entry(ZEND_STRL("phpc.entry"))) {
        zend_result result = previous_open(file);
        if (result == SUCCESS) file->primary_script = 1;
        return result;
    }
    zend_execute_data *frame = EG(current_execute_data);
    if (frame && frame->func && ZEND_USER_CODE(frame->func->common.type) && frame->opline &&
        frame->opline->opcode == ZEND_INCLUDE_OR_EVAL &&
        (frame->opline->extended_value == ZEND_INCLUDE_ONCE ||
         frame->opline->extended_value == ZEND_REQUIRE_ONCE)) {
        return vm_open(file);
    }
    return previous_open(file);
}

#ifndef PHPC_WEB
// The CLI has already recorded the physical launcher before asking Zend
// to compile it. Replace that identity without adding a PHP require frame.
static void vm_set_argv(zval *args, zend_string *name)
{
    if (args && Z_TYPE_P(args) == IS_ARRAY) {
        SEPARATE_ARRAY(args);
        zval first;
        ZVAL_STR_COPY(&first, name);
        zend_hash_index_update(Z_ARRVAL_P(args), 0, &first);
    }
}
#endif

static void vm_set_entry(zend_file_handle *file, const char *entry)
{
    zend_hash_del(&EG(included_files), file->opened_path ? file->opened_path : file->filename);
    zend_string_release(file->filename);
    if (file->opened_path) zend_string_release(file->opened_path);
    file->filename = zend_string_init(entry, strlen(entry), 0);
    file->opened_path = NULL;
#ifndef PHPC_WEB
    // The web SAPI supplies its own public script name and document root.
    vm_set_argv(zend_hash_str_find_ind(&EG(symbol_table), ZEND_STRL("argv")), file->filename);
    zend_is_auto_global_str(ZEND_STRL("_SERVER"));
    zval *server = zend_hash_str_find_ind(&EG(symbol_table), ZEND_STRL("_SERVER"));
    if (server && Z_TYPE_P(server) == IS_ARRAY) {
        SEPARATE_ARRAY(server);
        HashTable *vars = Z_ARRVAL_P(server);
        vm_set_argv(zend_hash_str_find(vars, ZEND_STRL("argv")), file->filename);
        // The CLI omits these fields when variables_order excludes S.
        // Replace the launcher's identity only where the SAPI supplied it.
        const char *keys[] = {"SCRIPT_FILENAME", "SCRIPT_NAME", "PHP_SELF", "PATH_TRANSLATED"};
        for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
            size_t len = strlen(keys[i]);
            if (!zend_hash_str_exists(vars, keys[i], len)) continue;
            zval value;
            ZVAL_STR_COPY(&value, file->filename);
            zend_hash_str_update(vars, keys[i], len, &value);
        }
    }
#endif
}

static void vm_check_system_id(void)
{
    char *expected;
    if (cfg_get_string("phpc.system_id", &expected) == FAILURE ||
        strlen(expected) != sizeof(zend_system_id) ||
        memcmp(expected, zend_system_id, sizeof(zend_system_id)) != 0) {
        PG(display_errors) = PHP_DISPLAY_ERRORS_STDERR;
        zend_error(E_ERROR, "phpc: Zend system ID mismatch");
    }
}

// Zend may call the compile hook without first calling zend_resolve_path.
static void vm_lookup(zend_file_handle *file) {
    if (!paths_active || file->opened_path || !ZSTR_LEN(file->filename) ||
        ZSTR_VAL(file->filename)[0] == '/' || strstr(ZSTR_VAL(file->filename), "://")) return;
    zend_string *name = vm_resolve(file->filename);
    if (!name) return;
    if (zend_string_starts_with_literal(name, VM_ROOT)) {
        zend_string_release(file->filename);
        file->filename = name;
    } else {
        zend_string_release(name);
    }
}

static zend_op_array *vm_compile(zend_file_handle *file, int type)
{
    if (file->primary_script) {
        char *entry;
        vm_check_system_id();
        if (cfg_get_string("phpc.entry", &entry) == FAILURE ||
            (local_modules ? !zend_hash_str_exists(local_modules, entry, strlen(entry))
                           : strncmp(entry, VM_ROOT, sizeof(VM_ROOT) - 1) != 0)) {
            zend_error(E_ERROR, "phpc: missing VM entry");
        }
        vm_set_entry(file, entry);
    } else {
        // phpdbg opens and reads the script for its source listing, then
        // compiles the registered filename as an include, without a CLI stub.
        if (local_modules && file->buf && file->opened_path &&
            strcmp(sapi_module.name, "phpdbg") == 0 &&
            cfg_get_entry(ZEND_STRL("phpc.entry")) &&
            zend_hash_exists(local_modules, file->opened_path)) {
            vm_check_system_id();
        }
        vm_lookup(file);
    }
    // Files outside the packed set should compile with normal Zend error
    // handling. OPcache changes the delivery of include-time warnings.
    if (local_modules && !file->buf && !vm_prepare(file)) {
        return compile_file(file, type);
    }
    if (!local_modules && !vm_prepare(file) && paths_active && zend_string_starts_with_literal(file->filename, VM_ROOT) &&
        !vm_known(file->filename)) return compile_file(file, type);
#ifdef PHPC_EMBEDDED
    // Include OPcache lookup, expansion, checksum and pointer relocation.
    // Exclude the module's subsequent PHP execution and caller path search.
    if (phpc_profile_enabled && file->opened_path &&
        zend_string_starts_with_literal(file->opened_path, VM_ROOT)) {
        uint64_t start = phpc_now();
        zend_op_array *op = previous_compile(file, type);
        load_ns += phpc_now() - start;
        return op;
    }
#endif
    return previous_compile(file, type);
}

ZEND_BEGIN_ARG_INFO_EX(module_args, 0, 0, 2)
    ZEND_ARG_TYPE_INFO(0, source, IS_STRING, 0)
    ZEND_ARG_TYPE_INFO(0, name, IS_STRING, 0)
ZEND_END_ARG_INFO()

// OPcache's dead-code pass can replace a local assignment with FREE,
// destroying objects before the function returns (even before a fiber
// suspends). Preserve CLI lifetimes while building the cache. Respect
// explicit optimization levels and leave the application INI untouched.
static bool vm_preserve_lifetimes(void)
{
    static const char key[] = "opcache.optimization_level";
    if (cfg_get_entry(ZEND_STRL(key))) return true;
    zend_long level = INI_INT(key);
    if (!(level & ZEND_OPTIMIZER_PASS_14)) return true;
    zend_string *name = zend_string_init(ZEND_STRL(key), 0);
    zend_string *value = zend_long_to_str(level & ~ZEND_OPTIMIZER_PASS_14);
    zend_result result = zend_alter_ini_entry(name, value, PHP_INI_SYSTEM, PHP_INI_STAGE_RUNTIME);
    zend_string_release(value);
    zend_string_release(name);
    return result == SUCCESS;
}

// Called by the packer in an isolated CLI process, before any application code.
PHP_FUNCTION(phpc_compile_module)
{
    zend_string *source, *name;
    ZEND_PARSE_PARAMETERS_START(2, 2)
        Z_PARAM_PATH_STR(source)
        Z_PARAM_PATH_STR(name)
    ZEND_PARSE_PARAMETERS_END();
    char *entry;
    if (cfg_get_string("phpc.entry", &entry) == SUCCESS ||
        cfg_get_string("phpc.project", &entry) == SUCCESS ||
        (local_modules ? !zend_hash_exists(local_modules, name)
                       : (!zend_string_starts_with_literal(name, VM_ROOT) || strstr(ZSTR_VAL(name), "..")))) {
        RETURN_FALSE;
    }
    if (!vm_preserve_lifetimes()) RETURN_FALSE;
    zend_file_handle file;
    zend_stream_init_filename_ex(&file, source);
    if (zend_stream_open(&file) == FAILURE) {
        zend_destroy_file_handle(&file);
        RETURN_FALSE;
    }
    zend_string_release(file.filename);
    if (file.opened_path) zend_string_release(file.opened_path);
    file.filename = zend_string_copy(name);
    file.opened_path = zend_string_copy(name);
    zend_op_array *op;
    if (strcmp(sapi_module.name, "phpdbg") == 0) {
        // phpdbg installs a second hook after RINIT. It retains the op_array
        // for its source listing. Bypassing it leaves an uninitialized entry
        // for phpdbg to destroy at shutdown. Match its pre-read file handle.
        char *buf;
        size_t len;
        op = zend_stream_fixup(&file, &buf, &len) == SUCCESS
            ? zend_compile_file(&file, ZEND_INCLUDE) : NULL;
    } else {
        op = previous_compile(&file, ZEND_INCLUDE);
    }
    zend_destroy_file_handle(&file);
    if (!op) RETURN_FALSE;
    destroy_op_array(op);
    efree(op);
    RETURN_TRUE;
}

/* composer loader */

// Only undo hooks we still own. A later extension may have interposed
// its own handler. The web worker also checks the entire chain before reuse.
static void vm_stop(void)
{
    if (hooks_active) {
        if (zend_compile_file == vm_compile || zend_compile_file == project_compile)
            zend_compile_file = previous_compile;
        if (zend_stream_open_function == vm_stream_open)
            zend_stream_open_function = previous_open;
        if (zend_resolve_path == vm_resolve || zend_resolve_path == project_resolve)
            zend_resolve_path = previous_resolve;
        hooks_active = false;
    }
    paths_shutdown();
    project_shutdown();
    local_modules = NULL;
}

PHP_RSHUTDOWN_FUNCTION(phpc_vm)
{
    vm_stop();
    return SUCCESS;
}

#ifdef PHPC_WEB
// php_request_startup skips RSHUTDOWN on a bailout in RINIT.
void phpc_vm_abort_startup(void)
{
    vm_stop();
}
#endif

static void vm_start(void)
{
    if (hooks_active) zend_error_noreturn(E_ERROR, "phpc: VM hooks already active");
    zval *modules = cfg_get_entry(ZEND_STRL("phpc.modules"));
    local_modules = modules && Z_TYPE_P(modules) == IS_ARRAY ? Z_ARRVAL_P(modules) : NULL;
    if (!local_modules) paths_init();
    previous_open = zend_stream_open_function;
    previous_compile = zend_compile_file;
    previous_resolve = zend_resolve_path;
    hooks_active = true;
    zend_stream_open_function = vm_stream_open;
    zend_compile_file = vm_compile;
    zend_resolve_path = vm_resolve;
    if (cfg_get_string("phpc.project", &project_root) == SUCCESS) {
        project_init();
        zend_compile_file = project_compile;
        zend_resolve_path = project_resolve;
        return;
    }
    char *entry;
    if (cfg_get_string("phpc.entry", &entry) == FAILURE) {
        zend_register_stringl_constant("PHPC_SYSTEM_ID", sizeof("PHPC_SYSTEM_ID") - 1,
            zend_system_id, sizeof(zend_system_id), CONST_CS, 0);
    }
}
