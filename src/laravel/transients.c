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

ZEND_BEGIN_ARG_INFO_EX(phpc_unobserved_args, 0, 0, 4)
    ZEND_ARG_INFO(0, abstract)
    ZEND_ARG_INFO(0, object)
    ZEND_ARG_INFO(0, resolving)
    ZEND_ARG_INFO(0, after)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_unobserved)
{
    zval *abstract, *object;
    HashTable *resolving, *after;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 4, 4)
        Z_PARAM_ZVAL(abstract)
        Z_PARAM_ZVAL(object)
        Z_PARAM_ARRAY_HT(resolving)
        Z_PARAM_ARRAY_HT(after)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_FALSE);

    if (Z_TYPE_P(abstract) != IS_STRING || Z_TYPE_P(object) != IS_OBJECT) RETURN_FALSE;
    zend_class_entry *ce = Z_OBJCE_P(object);
    RETURN_BOOL(zend_string_equals(ce->name, Z_STR_P(abstract)) &&
        phpc_callbacks_clear(resolving, ce) && phpc_callbacks_clear(after, ce));
}
