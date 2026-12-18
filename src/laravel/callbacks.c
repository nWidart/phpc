// Laravel Container::getCallbacksForType tests the abstract name and then
// instanceof for each registered type. Look up live names without autoloading.
// Unknown classes can become aliases later, so never memoize a negative match.
static bool phpc_callbacks_clear(HashTable *callbacks, zend_class_entry *ce)
{
    if (zend_hash_num_elements(callbacks) > 64) return false;
    zend_string *name;
    ZEND_HASH_FOREACH_STR_KEY(callbacks, name) {
        if (!name || !ZSTR_LEN(name) || zend_string_equals(name, ce->name)) return false;
        zend_class_entry *type = zend_lookup_class_ex(name, NULL, ZEND_FETCH_CLASS_NO_AUTOLOAD);
        if (type && (!(type->ce_flags & ZEND_ACC_LINKED) || instanceof_function(ce, type))) return false;
    } ZEND_HASH_FOREACH_END();
    return true;
}
