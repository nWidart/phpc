static inline bool phpc_bound(const char *name, size_t length, const char *helper, size_t size) {
    return phpc_wrapper(zend_hash_str_find_ptr(EG(function_table), name, length), helper, size);
}
