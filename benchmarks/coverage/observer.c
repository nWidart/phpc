// Diagnostic only. Observe PHP functions without wrapping or timing calls.
// Never log arguments, object state, return values or application data.
#include <php.h>
#include <Zend/zend_observer.h>

static void record_call(zend_execute_data *frame) {
    const zend_function *fn = frame->func;
    const zend_class_entry *scope = fn->common.scope;
    const char *name = (fn->common.fn_flags & ZEND_ACC_CLOSURE)
        ? "{closure}" : ZSTR_VAL(fn->common.function_name);
    fprintf(stderr, "coverage\t%s\t%u\t%s%s%s\n",
            ZSTR_VAL(fn->op_array.filename), fn->op_array.line_start,
            scope ? ZSTR_VAL(scope->name) : "", scope ? "::" : "", name);
}

static zend_observer_fcall_handlers observe(zend_execute_data *frame) {
    const zend_function *fn = frame->func;
    if (fn->type != ZEND_USER_FUNCTION || !fn->common.function_name) {
        return (zend_observer_fcall_handlers){NULL, NULL};
    }
    return (zend_observer_fcall_handlers){record_call, NULL};
}

PHP_MINIT_FUNCTION(phpc_coverage) {
    zend_observer_fcall_register(observe);
    return SUCCESS;
}

zend_module_entry phpc_coverage_module_entry = {
    STANDARD_MODULE_HEADER,
    "phpc_coverage", NULL, PHP_MINIT(phpc_coverage),
    NULL, NULL, NULL, NULL, "1.0", STANDARD_MODULE_PROPERTIES
};
ZEND_GET_MODULE(phpc_coverage)
