// Read the tables directly. Never trigger loading, linking or __callStatic.
static inline bool phpc_static_bound(zend_string *name, zend_string *method,
                                     const char *helper, size_t size) {
    zend_class_entry *ce = zend_hash_find_ptr(EG(class_table), name);
    if (!ce || ce->type != ZEND_USER_CLASS || !(ce->ce_flags & ZEND_ACC_LINKED) ||
        (ce->ce_flags & (ZEND_ACC_INTERFACE | ZEND_ACC_TRAIT | ZEND_ACC_ENUM)) ||
        !zend_string_equals_ci(ce->name, name)) return false;
    zend_function *fn = zend_hash_find_ptr(&ce->function_table, method);
    return fn && fn->common.scope == ce &&
           (fn->common.fn_flags & (ZEND_ACC_PPP_MASK | ZEND_ACC_STATIC | ZEND_ACC_ABSTRACT |
                                   ZEND_ACC_DEPRECATED)) == (ZEND_ACC_PUBLIC | ZEND_ACC_STATIC) &&
           zend_string_equals_ci(fn->common.function_name, method) &&
           phpc_wrapper(fn, helper, size);
}
