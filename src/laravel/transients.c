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
