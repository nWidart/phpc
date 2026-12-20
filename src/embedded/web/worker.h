// Opt-in persistent request handling for one web worker process.
//
// An entry that calls phpc_handle_request($handler) boots once and then
// serves many requests inside one PHP request lifecycle. Each call runs the
// handler for exactly one request, finishes that response the way request
// shutdown would and resets the request state this SAPI owns. State the
// worker cannot reset is detected after the handler returns. The call then
// returns false without finishing the response, so the script ends, ordinary
// request shutdown completes that one response and the next request boots a
// new lifecycle. A request is never handed to a second handler. The optional
// second argument names INI settings the application sets to the same value
// before every use: the worker keeps the first value a request gives each one.
//
// Included once by web.c after the SAPI callbacks it reuses.
#include <ext/standard/basic_functions.h>
#include <main/php_output.h>
#include <Zend/zend_ini.h>
#include <Zend/zend_stack.h>

typedef struct {
    web_context *context;  // Open request, NULL between requests
    web_context *slot;     // Storage reused for each request of this lifecycle
    bool booted;           // Baseline captured by the first call
    bool handling;         // Inside the handler
    bool retired;          // Ending this lifecycle after the open request
    bool stopped;          // The host asked the worker to stop
    bool failed;           // A callback or the transport failed
    int cwd;
    uint32_t shutdown_functions;
    uint32_t error_handlers, exception_handlers;
    zval error_handler, exception_handler;
    bool locale_changed;
    HashTable globals, ini;
    HashTable adopted;     // Listed settings whose request value became the baseline
} web_worker;

static web_worker worker = {.cwd = -1};

static bool superglobal(zend_string *name)
{
    return zend_hash_exists(CG(auto_globals), name) || zend_string_equals_literal(name, "_SESSION");
}

static uint32_t shutdown_count(void)
{
    return BG(user_shutdown_function_names)
        ? zend_hash_num_elements(BG(user_shutdown_function_names)) : 0;
}

static zval *global_value(zval *value)
{
    if (Z_TYPE_P(value) == IS_INDIRECT) value = Z_INDIRECT_P(value);
    return Z_TYPE_P(value) == IS_UNDEF ? NULL : value;
}

static void capture_ini(HashTable *ini)
{
    zend_hash_init(ini, 8, NULL, ZVAL_PTR_DTOR, 0);
    if (!EG(modified_ini_directives)) return;
    zend_ini_entry *entry;
    ZEND_HASH_MAP_FOREACH_PTR(EG(modified_ini_directives), entry) {
        zval value;
        if (entry->value) ZVAL_STR_COPY(&value, entry->value);
        else ZVAL_NULL(&value);
        zend_hash_update(ini, entry->name, &value);
    } ZEND_HASH_FOREACH_END();
}

static void release_worker(void)
{
    if (worker.booted) {
        zend_hash_destroy(&worker.globals);
        zend_hash_destroy(&worker.ini);
        zend_hash_destroy(&worker.adopted);
        zval_ptr_dtor(&worker.error_handler);
        zval_ptr_dtor(&worker.exception_handler);
    }
    if (worker.cwd >= 0) close(worker.cwd);
    worker = (web_worker){.cwd = -1};
}

// The application's state after boot. Later requests must leave it as found.
static bool capture_baseline(void)
{
    worker.cwd = open(".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (worker.cwd < 0) return false;
    worker.shutdown_functions = shutdown_count();
    worker.error_handlers = zend_stack_count(&EG(user_error_handlers));
    worker.exception_handlers = zend_stack_count(&EG(user_exception_handlers));
    ZVAL_COPY(&worker.error_handler, &EG(user_error_handler));
    ZVAL_COPY(&worker.exception_handler, &EG(user_exception_handler));
    worker.locale_changed = BG(locale_changed);
    zend_hash_init(&worker.globals, 8, NULL, ZVAL_PTR_DTOR, 0);
    zend_string *name;
    zval *value;
    ZEND_HASH_MAP_FOREACH_STR_KEY_VAL(&EG(symbol_table), name, value) {
        if (!name || superglobal(name) || !(value = global_value(value))) continue;
        Z_TRY_ADDREF_P(value);
        zend_hash_add_new(&worker.globals, name, value);
    } ZEND_HASH_FOREACH_END();
    capture_ini(&worker.ini);
    zend_hash_init(&worker.adopted, 8, NULL, NULL, 0);
    worker.booted = true;
    // A session or user save handler from boot belongs to its first request.
    zend_string *handler = zend_ini_str_ex(ZEND_STRL("session.save_handler"), false, NULL);
    zval status;
    zend_string *function = ZSTR_INIT_LITERAL("session_status", 0);
    bool active = false;
    if (zend_hash_exists(EG(function_table), function)) {
        zval callable;
        ZVAL_STR(&callable, function);
        if (call_user_function(NULL, NULL, &callable, &status, 0, NULL) == SUCCESS) {
            active = Z_TYPE(status) == IS_LONG && Z_LVAL(status) != 1;
        }
    }
    zend_string_release(function);
    return !active && !(handler && zend_string_equals_literal(handler, "user"));
}

static zend_string *setting(zval *value)
{
    return Z_TYPE_P(value) == IS_NULL ? NULL : Z_STR_P(value);
}

static bool same_setting(zend_string *value, zend_string *expected)
{
    return value == expected || (value && expected && zend_string_equals(value, expected));
}

static bool listed(HashTable *settings, zend_string *name)
{
    zval *value;
    ZEND_HASH_FOREACH_VAL(settings, value) {
        if (zend_string_equals(Z_STR_P(value), name)) return true;
    } ZEND_HASH_FOREACH_END();
    return false;
}

// A listed setting that a request changed for the first time, kept as part of
// the baseline instead of restored: a long-lived object may depend on it.
static bool adoptable(HashTable *settings, zend_string *name)
{
    return zend_hash_num_elements(settings) && listed(settings, name) &&
        !zend_hash_exists(&worker.adopted, name);
}

static bool same_stack(zend_stack *stack, uint32_t count, zval *top, zval *current)
{
    // An unset handler is UNDEF, which zend_is_identical() never matches.
    return zend_stack_count(stack) == count && Z_TYPE_P(top) == Z_TYPE_P(current) &&
        (Z_ISUNDEF_P(top) || zend_is_identical(top, current));
}

// Changes that ordinary request shutdown would discard but this SAPI cannot
// undo in place. Static properties and objects reachable from boot are the
// application's responsibility.
static bool dirty(HashTable *settings)
{
    if (!same_stack(&EG(user_error_handlers), worker.error_handlers,
                    &worker.error_handler, &EG(user_error_handler)) ||
        !same_stack(&EG(user_exception_handlers), worker.exception_handlers,
                    &worker.exception_handler, &EG(user_exception_handler)) ||
        BG(locale_changed) != worker.locale_changed || EG(exception)) return true;
    uint32_t count = 0;
    zend_string *name;
    zval *value;
    ZEND_HASH_MAP_FOREACH_STR_KEY_VAL(&EG(symbol_table), name, value) {
        if (!name || superglobal(name) || !(value = global_value(value))) continue;
        zval *before = zend_hash_find(&worker.globals, name);
        if (!before || !zend_is_identical(before, value)) return true;
        ++count;
    } ZEND_HASH_FOREACH_END();
    if (count != zend_hash_num_elements(&worker.globals)) return true;
    // Request shutdown would restore every setting, but a long-lived object
    // may depend on a setting it changed once, so a worker cannot restore it.
    // Compare values: the @ operator registers error_reporting unchanged.
    zend_ini_entry *entry;
    if (EG(modified_ini_directives)) {
        ZEND_HASH_MAP_FOREACH_PTR(EG(modified_ini_directives), entry) {
            zval *before = zend_hash_find(&worker.ini, entry->name);
            if (!same_setting(entry->value, before ? setting(before) : entry->orig_value) &&
                !adoptable(settings, entry->name)) return true;
        } ZEND_HASH_FOREACH_END();
    }
    ZEND_HASH_MAP_FOREACH_STR_KEY_VAL(&worker.ini, name, value) {
        entry = zend_hash_find_ptr(EG(ini_directives), name);
        if (!entry || (!entry->modified && !same_setting(entry->value, setting(value)))) return true;
    } ZEND_HASH_FOREACH_END();
    // php://input keeps a raw pointer to the request body.
    zend_resource *resource;
    ZEND_HASH_FOREACH_PTR(&EG(regular_list), resource) {
        if (resource->type == php_file_le_stream()) {
            php_stream *stream = resource->ptr;
            if (stream && stream->ops && !strcmp(stream->ops->label, "Input")) return true;
        }
    } ZEND_HASH_FOREACH_END();
    return false;
}

// Make the first changed value of each listed setting part of the baseline.
static void adopt_settings(HashTable *settings)
{
    if (!zend_hash_num_elements(settings) || !EG(modified_ini_directives)) return;
    zend_ini_entry *entry;
    ZEND_HASH_MAP_FOREACH_PTR(EG(modified_ini_directives), entry) {
        zval *before = zend_hash_find(&worker.ini, entry->name);
        if (same_setting(entry->value, before ? setting(before) : entry->orig_value) ||
            !adoptable(settings, entry->name)) continue;
        zval value;
        if (entry->value) ZVAL_STR_COPY(&value, entry->value);
        else ZVAL_NULL(&value);
        zend_hash_update(&worker.ini, entry->name, &value);
        zend_hash_add_empty_element(&worker.adopted, entry->name);
    } ZEND_HASH_FOREACH_END();
}

// Run and forget shutdown functions registered by this request, in order.
static bool request_shutdown_functions(void)
{
    HashTable *functions = BG(user_shutdown_function_names);
    while (functions && zend_hash_num_elements(functions) > worker.shutdown_functions) {
        zend_ulong index = 0;
        zval *entry = NULL;
        uint32_t position = 0;
        ZEND_HASH_FOREACH_NUM_KEY_VAL(functions, index, entry) {
            if (position++ == worker.shutdown_functions) break;
            entry = NULL;
        } ZEND_HASH_FOREACH_END();
        if (!entry) return false;
        php_shutdown_function_entry *function = Z_PTR_P(entry);
        zval result;
        function->fci.retval = &result;
        zend_call_function(&function->fci, &function->fci_cache);
        zval_ptr_dtor(&result);
        zend_hash_index_del(functions, index);
        if (EG(exception)) return false;
    }
    return true;
}

static zend_module_entry *loaded_module(const char *name)
{
    return zend_hash_str_find_ptr(&module_registry, name, strlen(name));
}

static void reset_superglobals(void)
{
    // The filter extension keeps raw copies of the request input for
    // filter_input(). sapi_activate() forgets them without freeing them, so
    // release them as filter's request shutdown would.
    zend_module_entry *filter = loaded_module("filter");
    if (filter && filter->request_shutdown_func)
        filter->request_shutdown_func(filter->type, filter->module_number);
    for (int i = 0; i < NUM_TRACK_VARS; ++i) {
        zval_ptr_dtor(&PG(http_globals)[i]);
        ZVAL_UNDEF(&PG(http_globals)[i]);
    }
    zend_string *name;
    ZEND_HASH_MAP_FOREACH_STR_KEY(CG(auto_globals), name) {
        if (zend_string_equals_literal(name, "GLOBALS")) continue;
        zval empty;
        ZVAL_EMPTY_ARRAY(&empty);
        zend_hash_update(&EG(symbol_table), name, &empty);
    } ZEND_HASH_FOREACH_END();
    zend_hash_str_del(&EG(symbol_table), ZEND_STRL("_SESSION"));
}

// Mirror the parts of php_request_shutdown that belong to one request.
static bool finish_request(void)
{
    web_context *context = worker.context;
    zend_try {
        php_output_end_all();
    } zend_end_try();
    zend_unset_timeout();
    zend_module_entry *session = loaded_module("session");
    if (session && session->request_shutdown_func)
        session->request_shutdown_func(session->type, session->module_number);
    zend_try {
        php_output_deactivate();
    } zend_end_try();
    php_output_activate();
    if (session && session->request_startup_func)
        session->request_startup_func(session->type, session->module_number);
    int status = EG(exit_status);
    bool complete = context->sent && !context->failed &&
        context->callbacks->complete(context->host, status);
    if (SG(request_info).request_body) {
        php_stream_close(SG(request_info).request_body);
        SG(request_info).request_body = NULL;
    }
    sapi_deactivate_module();
    sapi_deactivate_destroy();
    SG(server_context) = NULL;
    worker.context = NULL;
    reset_superglobals();
    if (PG(last_error_message)) {
        zend_string_release(PG(last_error_message));
        PG(last_error_message) = NULL;
    }
    if (PG(last_error_file)) {
        zend_string_release(PG(last_error_file));
        PG(last_error_file) = NULL;
    }
    PG(last_error_type) = 0;
    PG(last_error_lineno) = 0;
    PG(connection_status) = PHP_CONNECTION_NORMAL;
    PG(header_is_being_sent) = 0;
    EG(exit_status) = 0;
    zend_memory_reset_peak_usage();
    if (fchdir(worker.cwd) != 0) complete = false;
    if (!complete) worker.failed = true;
    return complete;
}

// Mirror the request part of php_request_startup for the next exchange.
static bool start_request(void)
{
    web_context *context = worker.slot;
    phpc_request request;
    int next = context->callbacks->next(context->host, &request);
    if (next == 0) {
        worker.stopped = true;
        return false;
    }
    if (next != 1 || request.body_size > ZEND_LONG_MAX) {
        worker.failed = true;
        return false;
    }
    *context = (web_context){
        .callbacks = context->callbacks, .host = context->host, .request = request
    };
    prepare(context);
    worker.context = context;
    sapi_activate();
    SG(sapi_started) = 1;
    SG(request_info).proto_num = !strcmp(context->request.protocol, "HTTP/1.0") ? 1000 : 1001;
    zend_set_timeout(EG(timeout_seconds), 0);
    if (PG(expose_php))
        sapi_add_header(SAPI_PHP_VERSION_HEADER, sizeof(SAPI_PHP_VERSION_HEADER) - 1, 1);
    if (PG(output_handler) && PG(output_handler)[0]) {
        zval handler;
        ZVAL_STRING(&handler, PG(output_handler));
        php_output_start_user(&handler, 0, PHP_OUTPUT_HANDLER_STDFLAGS);
        zval_ptr_dtor(&handler);
    } else if (PG(output_buffering)) {
        php_output_start_user(NULL, PG(output_buffering) > 1 ? PG(output_buffering) : 0,
                              PHP_OUTPUT_HANDLER_STDFLAGS);
    } else if (PG(implicit_flush)) {
        php_output_set_implicit_flush(1);
    }
    php_hash_environment();
    // Compiled code no longer arms just-in-time superglobals.
    zend_is_auto_global_str(ZEND_STRL("_SERVER"));
    zend_is_auto_global_str(ZEND_STRL("_ENV"));
    zend_is_auto_global_str(ZEND_STRL("_REQUEST"));
    return true;
}

static PHP_FUNCTION(phpc_handle_request)
{
    zend_fcall_info fci;
    zend_fcall_info_cache fcc;
    HashTable *settings = (HashTable *)&zend_empty_array;
    ZEND_PARSE_PARAMETERS_START(1, 2)
        Z_PARAM_FUNC(fci, fcc)
        Z_PARAM_OPTIONAL
        Z_PARAM_ARRAY_HT(settings)
    ZEND_PARSE_PARAMETERS_END();
    zval *name;
    ZEND_HASH_FOREACH_VAL(settings, name) {
        if (Z_TYPE_P(name) != IS_STRING) {
            zend_argument_type_error(2, "must contain only setting names");
            RETURN_THROWS();
        }
    } ZEND_HASH_FOREACH_END();
    if (worker.handling) {
        zend_throw_error(NULL, "phpc_handle_request() cannot be called from a request handler");
        RETURN_THROWS();
    }
    if (worker.retired || worker.stopped || worker.failed) RETURN_FALSE;
    if (!worker.slot) {
        zend_throw_error(NULL, "phpc_handle_request() requires a web request");
        RETURN_THROWS();
    }
    if (!worker.booted) {
        // Boot output and headers would belong to the first request only.
        zval length;
        if (SG(headers_sent) || (php_output_get_length(&length) == SUCCESS && Z_LVAL(length))) {
            zend_throw_error(NULL, "phpc_handle_request() must be called before any output");
            RETURN_THROWS();
        }
        // Without a baseline, serve the first request and boot again.
        if (!capture_baseline()) worker.retired = true;
    } else if (!worker.context && !start_request()) {
        RETURN_FALSE;
    }
    worker.handling = true;
    zval result;
    fci.retval = &result;
    zend_call_function(&fci, &fcc);
    zval_ptr_dtor(&result);
    worker.handling = false;
    if (EG(exception)) RETURN_THROWS();
    if (worker.retired || !request_shutdown_functions() || dirty(settings)) {
        worker.retired = true;
        if (EG(exception)) RETURN_THROWS();
        RETURN_FALSE;
    }
    adopt_settings(settings);
    RETURN_BOOL(finish_request());
}
