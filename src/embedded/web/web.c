#include "web.h"
#include "profile.h"
#include <main/php_variables.h>
#include <ext/standard/url.h>
#include <Zend/zend_system_id.h>
#include <fcntl.h>
#include <unistd.h>
#ifdef PHPC_LARAVEL
#include "laravel.h"
#endif

extern zend_module_entry phpc_module_entry;
extern bool phpc_verify_images(void);
extern void phpc_vm_abort_startup(void);
#define ENTRY "/__phpc__/" PHPC_ENTRY

typedef struct {
    const phpc_callbacks *callbacks;
    void *host;
    phpc_request request;
    HashTable headers;
    size_t offset;
    bool sent, failed, deactivated;
} web_context;

static char *header_value(web_context *context, const char *key)
{
    zval *value = zend_hash_str_find(&context->headers, key, strlen(key));
    return value ? Z_STRVAL_P(value) : NULL;
}

static void prepare(web_context *context)
{
    const phpc_request *request = &context->request;
    // Like FPM, reset the process-wide exit code before each script.
    EG(exit_status) = 0;
    SG(server_context) = context;
    SG(sapi_headers).http_response_code = 200;
    SG(request_info) = (sapi_request_info){0};
    zend_hash_init(&context->headers, 16, NULL, ZVAL_PTR_DTOR, 0);
    for (size_t i = 0; i < request->header_count; ++i) {
        const phpc_header *field = &request->headers[i];
        zend_string *key = zend_string_init(field->name, strlen(field->name), 0);
        zend_str_toupper(ZSTR_VAL(key), ZSTR_LEN(key));
        zval *previous = zend_hash_find(&context->headers, key);
        zval value;
        if (previous) {
            const char *separator = zend_string_equals_literal(key, "COOKIE") ? "; " : ", ";
            ZVAL_STR(&value, strpprintf(0, "%s%s%s", Z_STRVAL_P(previous), separator, field->value));
        } else {
            ZVAL_STRING(&value, field->value);
        }
        zend_hash_update(&context->headers, key, &value);
        zend_string_release(key);
    }
    const char *query = strchr(request->target, '?');
    SG(request_info).request_method = request->method;
    SG(request_info).request_uri = estrdup(request->target);
    SG(request_info).query_string = estrdup(query ? query + 1 : "");
    SG(request_info).path_translated = estrdup(ENTRY);
    SG(request_info).content_type = header_value(context, "CONTENT-TYPE");
    SG(request_info).content_length = request->body_size;
    php_handle_auth_data(header_value(context, "AUTHORIZATION"));
}

static int deactivate(void)
{
    web_context *context = SG(server_context);
    if (context) {
        zend_hash_destroy(&context->headers);
        efree(SG(request_info).request_uri);
        efree(SG(request_info).query_string);
        efree(SG(request_info).path_translated);
        SG(request_info) = (sapi_request_info){0};
        context->deactivated = true;
    }
    return SUCCESS;
}

static size_t read_body(char *buffer, size_t count)
{
    web_context *context = SG(server_context);
    size_t remaining = context->request.body_size - context->offset;
    if (count > remaining) count = remaining;
    if (count) memcpy(buffer, context->request.body + context->offset, count);
    context->offset += count;
    return count;
}

static char *cookies(void)
{
    return header_value(SG(server_context), "COOKIE");
}

static void variable(zval *vars, const char *key, const char *value)
{
    char *filtered = (char *)value;
    size_t length;
    if (value && sapi_module.input_filter(PARSE_SERVER, key, &filtered, strlen(value), &length))
        php_register_variable_safe(key, filtered, length, vars);
}

// Model a front controller in its own document root. Decode and normalize
// only the public path. No component is used for a filesystem lookup.
static void script_variables(zval *vars, const char *target)
{
    const char *entry = ENTRY;
    const char *script = strrchr(entry, '/');
#ifdef PHPC_DOCUMENT_ROOT
    variable(vars, "DOCUMENT_ROOT", PHPC_DOCUMENT_ROOT);
#else
    char *root = estrndup(entry, script - entry);
    variable(vars, "DOCUMENT_ROOT", root);
    efree(root);
#endif
    variable(vars, "SCRIPT_FILENAME", ENTRY);
    variable(vars, "SCRIPT_NAME", script);

    // The host guarantees origin form. Keep a leading slash available for
    // every segment even if a different callback host violates the contract.
    if (*target != '/') {
        variable(vars, "PHP_SELF", script);
        return;
    }
    size_t length = strcspn(target, "?");
    char *path = estrndup(target, length);
    php_raw_url_decode(path, length);
    bool trailing = false;
    char *write = path;
    for (char *p = path; *p; ) {
        while (*p == '/') ++p;
        if (!*p) break;
        size_t n = strcspn(p, "/");
        if (n == 2 && !memcmp(p, "..", 2)) {
            while (write > path && *--write != '/') {}
            trailing = true;
        } else if (n != 1 || *p != '.') {
            *write++ = '/';
            memmove(write, p, n);
            write += n;
            trailing = p[n] == '/';
        }
        p += n;
    }
    if (write > path && trailing) *write++ = '/';
    *write = '\0';
    const char *info = path;
    size_t prefix = strlen(script);
    if (!strncmp(info, script, prefix) && (!info[prefix] || info[prefix] == '/'))
        info += prefix;
    if (*info) {
        variable(vars, "PATH_INFO", info);
        char *self;
        spprintf(&self, 0, "%s%s", script, info);
        variable(vars, "PHP_SELF", self);
        efree(self);
    } else {
        variable(vars, "PHP_SELF", script);
    }
    efree(path);
}

static void server_variables(zval *vars)
{
    web_context *context = SG(server_context);
    const phpc_request *request = &context->request;
    char number[32];
#ifdef PHPC_LARAVEL
    // Application::storagePath() checks superglobals directly.
    variable(vars, "LARAVEL_STORAGE_PATH", getenv("LARAVEL_STORAGE_PATH"));
#endif
    variable(vars, "SERVER_SOFTWARE", "phpc");
    variable(vars, "SERVER_NAME", request->server_name);
    variable(vars, "SERVER_PROTOCOL", request->protocol);
    variable(vars, "SERVER_ADDR", request->server.address);
    snprintf(number, sizeof(number), "%u", request->server.port);
    variable(vars, "SERVER_PORT", number);
    variable(vars, "REMOTE_ADDR", request->peer.address);
    snprintf(number, sizeof(number), "%u", request->peer.port);
    variable(vars, "REMOTE_PORT", number);
    variable(vars, "REQUEST_METHOD", request->method);
    variable(vars, "REQUEST_URI", request->target);
    if (*SG(request_info).query_string) variable(vars, "QUERY_STRING", SG(request_info).query_string);
    variable(vars, "REQUEST_SCHEME", request->scheme);
    if (!strcmp(request->scheme, "https")) variable(vars, "HTTPS", "on");
    script_variables(vars, request->target);
    variable(vars, "CONTENT_TYPE", SG(request_info).content_type);
    if (request->body_size || header_value(context, "CONTENT-LENGTH")) {
        snprintf(number, sizeof(number), "%zu", request->body_size);
        variable(vars, "CONTENT_LENGTH", number);
    }
    zend_string *key;
    zval *value;
    ZEND_HASH_FOREACH_STR_KEY_VAL(&context->headers, key, value) {
        if (zend_string_equals_literal(key, "PROXY") ||
            zend_string_equals_literal(key, "CONTENT-LENGTH") ||
            zend_string_equals_literal(key, "CONTENT-TYPE")) continue;
        char *name;
        spprintf(&name, 0, "HTTP_%s", ZSTR_VAL(key));
        for (char *p = name; *p; ++p) if (*p == '-') *p = '_';
        variable(vars, name, Z_STRVAL_P(value));
        efree(name);
    } ZEND_HASH_FOREACH_END();
}

static int send_headers(sapi_headers_struct *headers)
{
    web_context *context = SG(server_context);
    if (!context) return SAPI_HEADER_SENT_SUCCESSFULLY;
    if (context->sent || context->failed ||
        !context->callbacks->status(context->host, headers->http_response_code)) goto failed;
    context->sent = true;
    zend_llist_position pos;
    for (sapi_header_struct *h = zend_llist_get_first_ex(&headers->headers, &pos); h;
         h = zend_llist_get_next_ex(&headers->headers, &pos)) {
        const char *colon = memchr(h->header, ':', h->header_len);
        if (!colon) continue;
        const char *value = colon + 1, *end = h->header + h->header_len;
        while (value < end && (*value == ' ' || *value == '\t')) ++value;
        if (!context->callbacks->header(context->host, h->header, colon - h->header,
                                        value, end - value)) goto failed;
    }
    return SAPI_HEADER_SENT_SUCCESSFULLY;
failed:
    context->failed = true;
    return SAPI_HEADER_SEND_FAILED;
}

static size_t write_body(const char *data, size_t length)
{
    web_context *context = SG(server_context);
    if (!context) return fwrite(data, 1, length, stderr);
    if (context->failed || SG(request_info).headers_only) return length;
    if (!context->callbacks->chunk(context->host, data, length)) {
        context->failed = true;
        php_handle_aborted_connection();
    }
    return length;
}

static void flush(void *context)
{
    if (context) sapi_send_headers();
}

#include "worker.h"

typedef enum { EXECUTED_FAILED, EXECUTED, EXECUTED_STOP } executed;

static executed execute(web_context *context, int cwd)
{
    // Snapshot the process hooks independently of the loader. Never feed
    // another client to a worker left with a dangling request hook.
    zend_op_array *(*compile)(zend_file_handle *, int) = zend_compile_file;
    zend_result (*open_stream)(zend_file_handle *) = zend_stream_open_function;
    zend_string *(*resolve)(zend_string *) = zend_resolve_path;
    bool started, open = true, stopped = false, failed = false;
    worker.context = worker.slot = context;
    zend_first_try {
        prepare(context);
        started = php_request_startup() == SUCCESS;
        if (started) {
            // sapi_activate() defaults to HTTP/1.0. PHP uses this for Location.
            SG(request_info).proto_num = !strcmp(context->request.protocol, "HTTP/1.0") ? 1000 : 1001;
            SG(options) |= SAPI_OPTION_NO_CHDIR;
            zend_file_handle file;
            zend_stream_init_filename(&file, ENTRY);
            file.primary_script = 1;
            php_execute_script(&file);
            zend_destroy_file_handle(&file);
            // A persistent entry may have finished its last request. Drop its
            // baseline before shutdown releases request memory.
            open = worker.context != NULL;
            stopped = worker.stopped;
            failed = worker.failed;
            release_worker();
            php_request_shutdown(NULL);
        } else {
            // As in CGI, never run general shutdown after a partial RINIT.
            phpc_vm_abort_startup();
            deactivate();
            release_worker();
        }
    } zend_catch {
        // PHP handles ordinary script errors and exit inside php_execute_script.
        // An escaping bailout here means initialization or teardown failed.
        fprintf(stderr, "phpc: unrecoverable web request bailout\n");
        _Exit(EXIT_FAILURE);
    } zend_end_try();
    SG(server_context) = NULL;
    if (zend_compile_file != compile || zend_stream_open_function != open_stream ||
        zend_resolve_path != resolve || !context->deactivated || fchdir(cwd) != 0) {
        fprintf(stderr, "phpc: could not restore web worker state\n");
        _Exit(EXIT_FAILURE);
    }
    if (!started) {
        fprintf(stderr, "phpc: web request startup failed\n");
        _Exit(EXIT_FAILURE);
    }
    if (failed) return EXECUTED_FAILED;
    if (!open) return stopped ? EXECUTED_STOP : EXECUTED;
    return context->sent && !context->failed &&
        context->callbacks->complete(context->host, EG(exit_status)) ? EXECUTED : EXECUTED_FAILED;
}

int phpc_web_run(const char *executable, const phpc_callbacks *callbacks, void *host)
{
    static bool started;
    if (started) return EXIT_FAILURE;
    started = true;
    web_sapi.deactivate = deactivate;
    web_sapi.read_post = read_body;
    web_sapi.read_cookies = cookies;
    web_sapi.register_server_variables = server_variables;
    web_sapi.send_headers = send_headers;
    web_sapi.ub_write = write_body;
    web_sapi.flush = flush;
    struct php_ini_builder ini;
    php_ini_builder_init(&ini);
    const char *options[] = {
        "opcache.file_cache_only=1", "opcache.file_cache=memory",
        "opcache.validate_timestamps=0", "opcache.file_update_protection=0",
        "opcache.file_cache_consistency_checks=1",
        "phpc.system_id=" PHPC_ID, "phpc.entry=" ENTRY,
        "display_errors=0", "log_errors=1", "register_argc_argv=0",
    };
    for (size_t i = 0; i < sizeof(options)/sizeof(*options); ++i)
        php_ini_builder_define(&ini, options[i]);
    const char *settings[] = {
#include "settings.h"
        NULL
    };
    for (size_t i = 0; settings[i]; i += 2) php_ini_builder_define(&ini, settings[i+1]);
    // A worker can be killed before request shutdown. Give its supervisor
    // ownership of multipart scratch space without relocating file sessions.
    if (getenv("PHPC_UPLOAD_DIR"))
        php_ini_builder_define(&ini, "upload_tmp_dir=${PHPC_UPLOAD_DIR}");
    if (web_start(executable, &ini, &phpc_module_entry) == FAILURE) return EXIT_FAILURE;
    int result = EXIT_FAILURE;
    int cwd = open(".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (memcmp(zend_system_id, PHPC_ID, sizeof(zend_system_id))) {
        fprintf(stderr, "phpc: Zend system ID mismatch\n");
    } else if (!phpc_verify_images()) {
        fprintf(stderr, "phpc: invalid embedded VM images\n");
#ifdef PHPC_LARAVEL
    } else if (!laravel_state()) {
        fprintf(stderr, "phpc: Laravel needs APP_KEY and a private writable absolute PHPC_STATE_DIR\n");
#endif
    } else if (cwd >= 0 && callbacks->ready(host)) {
        for (;;) {
            web_context context = {.callbacks = callbacks, .host = host};
            int next = callbacks->next(host, &context.request);
            if (!next) {
                result = EXIT_SUCCESS;
                break;
            }
            if (next != 1 || context.request.body_size > ZEND_LONG_MAX) break;
            executed outcome = execute(&context, cwd);
            if (outcome == EXECUTED_STOP) {
                result = EXIT_SUCCESS;
                break;
            }
            if (outcome == EXECUTED_FAILED) break;
        }
    }
    if (cwd >= 0) close(cwd);
    zend_first_try {
        php_module_shutdown();
        sapi_shutdown();
    } zend_catch {
        _Exit(EXIT_FAILURE);
    } zend_end_try();
    php_ini_builder_deinit(&ini);
    return result;
}
