#include <php.h>
#include <stdlib.h>

ZEND_BEGIN_ARG_WITH_RETURN_TYPE_INFO_EX(phpc_args, 0, 2, IS_LONG, 1)
    ZEND_ARG_TYPE_INFO(0, left, IS_LONG, 0)
    ZEND_ARG_TYPE_INFO(0, right, IS_LONG, 0)
ZEND_END_ARG_INFO()

#define PHPC_KERNEL(name, operation)                                      \
    PHP_FUNCTION(name) {                                                 \
        zend_long left, right, result;                                   \
        ZEND_PARSE_PARAMETERS_START(2, 2)                                \
            Z_PARAM_LONG(left)                                           \
            Z_PARAM_LONG(right)                                          \
        ZEND_PARSE_PARAMETERS_END();                                     \
        bool overflow = operation(left, right, &result);                  \
        if (getenv("PHPC_TRACE")) {                                      \
            fprintf(stderr, #name " %s\n", overflow ? "fallback" : "native"); \
        }                                                                \
        if (overflow) { RETURN_NULL(); }                                 \
        RETURN_LONG(result);                                             \
    }

/* kernels */

static const zend_function_entry functions[] = {
    /* entries */
    PHP_FE_END
};

zend_module_entry phpc_module_entry = {
    STANDARD_MODULE_HEADER,
    "phpc", functions,
    NULL, NULL, NULL, NULL, NULL,
    "0.1.0", STANDARD_MODULE_PROPERTIES
};

ZEND_GET_MODULE(phpc)
