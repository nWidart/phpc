static inline bool phpc_bound(zend_string *name, const char *helper, size_t size) {
    return phpc_wrapper(zend_hash_find_ex_ptr(EG(function_table), name, true), helper, size);
}
