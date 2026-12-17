#include <php.h>
#include <stdlib.h>

ZEND_BEGIN_ARG_WITH_RETURN_TYPE_INFO_EX(phpc_args, 0, 2, IS_LONG, 1)
    ZEND_ARG_TYPE_INFO(0, left, IS_LONG, 0)
    ZEND_ARG_TYPE_INFO(0, right, IS_LONG, 0)
ZEND_END_ARG_INFO()

static bool trace_enabled;

#define PHPC_KERNEL(name, operation)                                      \
    PHP_FUNCTION(name) {                                                 \
        zend_long left, right, result;                                   \
        ZEND_PARSE_PARAMETERS_START(2, 2)                                \
            Z_PARAM_LONG(left)                                           \
            Z_PARAM_LONG(right)                                          \
        ZEND_PARSE_PARAMETERS_END();                                     \
        bool overflow = operation(left, right, &result);                  \
        if (trace_enabled) {                                             \
            fprintf(stderr, #name " %s\n", overflow ? "fallback" : "native"); \
        }                                                                \
        if (overflow) { RETURN_NULL(); }                                 \
        RETURN_LONG(result);                                             \
    }

/* kernels */
/* vm loader */

static const zend_function_entry functions[] = {
    /* entries */
    PHP_FE_END
};

#ifdef PHPC_RUN_SOURCE
static zend_op_array *(*previous_compile_file)(zend_file_handle *, int);

static zend_op_array *phpc_compile_file(zend_file_handle *file, int type)
{
    if (!file->primary_script) {
        return previous_compile_file(file, type);
    }
    zend_compile_file = previous_compile_file;
    if (file->buf != NULL) {
        // Leave an already buffered entry to its original compiler.
        return previous_compile_file(file, type);
    }

    // Keep the CLI handle's filename, opened_path and include-once identity.
    // Transfer only the scanner buffer, including Zend's required read-ahead.
    zend_file_handle snapshot;
    zend_stream_init_filename(&snapshot, PHPC_RUN_SOURCE);
    char *buf;
    size_t len;
    if (zend_stream_fixup(&snapshot, &buf, &len) == FAILURE) {
        zend_destroy_file_handle(&snapshot);
        zend_error(E_ERROR, "phpc: failed to load rewritten entry script");
        return NULL;
    }
    file->buf = buf;
    file->len = len;
    snapshot.buf = NULL;
    zend_destroy_file_handle(&snapshot);
    return previous_compile_file(file, type);
}

#endif

PHP_RINIT_FUNCTION(phpc)
{
    /* vm startup */
    trace_enabled = getenv("PHPC_TRACE") != NULL;
#ifdef PHPC_RUN_SOURCE
    previous_compile_file = zend_compile_file;
    zend_compile_file = phpc_compile_file;
#endif
    return SUCCESS;
}

zend_module_entry phpc_module_entry = {
    STANDARD_MODULE_HEADER,
    "phpc", functions,
    NULL, NULL, PHP_RINIT(phpc), NULL, NULL,
    "0.1.0", STANDARD_MODULE_PROPERTIES
};

ZEND_GET_MODULE(phpc)
