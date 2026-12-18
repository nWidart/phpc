// Inspect an already loaded class. Never autoload a candidate or a callback
// type during speculation. SelfBuilding may use an arbitrary static factory.
ZEND_BEGIN_ARG_INFO_EX(phpc_plain_factory_args, 0, 0, 3)
    ZEND_ARG_INFO(0, abstract)
    ZEND_ARG_INFO(0, resolving)
    ZEND_ARG_INFO(0, after)
    ZEND_ARG_INFO(0, file)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_plain_factory)
{
    zval *name;
    zend_string *file = NULL;
    HashTable *resolving, *after;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 3, 4)
        Z_PARAM_ZVAL(name)
        Z_PARAM_ARRAY_HT(resolving)
        Z_PARAM_ARRAY_HT(after)
        Z_PARAM_OPTIONAL
        Z_PARAM_STR_OR_NULL(file)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_FALSE);

    if (Z_TYPE_P(name) != IS_STRING || !Z_STRLEN_P(name)) RETURN_FALSE;
    zend_class_entry *ce = zend_lookup_class_ex(Z_STR_P(name), NULL, ZEND_FETCH_CLASS_NO_AUTOLOAD);
    if (!ce || ce->type != ZEND_USER_CLASS || !(ce->ce_flags & ZEND_ACC_LINKED)
        || ce->destructor || ce->create_object || ce->attributes
        || !(ce->ce_flags & ZEND_ACC_CONSTANTS_UPDATED)
        || (ce->ce_flags & (ZEND_ACC_INTERFACE | ZEND_ACC_TRAIT | ZEND_ACC_ABSTRACT | ZEND_ACC_ENUM))
        || !zend_string_equals(ce->name, Z_STR_P(name))
        || (!zend_hash_str_exists(&ce->function_table, ZEND_STRL("handle"))
            && !(file && zend_string_equals_literal(ce->name, "Fruitcake\\Cors\\CorsService")))) RETURN_FALSE;
    // An application may define a class with the expected name before Composer.
    // Only the audited class in this staged framework can use injected arguments.
    if (file) {
        if (!ce->constructor || ce->constructor->common.scope != ce ||
            !zend_string_equals(ce->info.user.filename, file)) RETURN_FALSE;
    } else if (ce->constructor) {
        RETURN_FALSE;
    }
    if (ce->num_interfaces) {
        zend_class_entry *self = zend_hash_str_find_ptr(EG(class_table),
            ZEND_STRL("illuminate\\contracts\\container\\selfbuilding"));
        if (self && (!(self->ce_flags & ZEND_ACC_LINKED) || instanceof_function(ce, self))) RETURN_FALSE;
    }
    RETURN_BOOL(phpc_callbacks_clear(resolving, ce) && phpc_callbacks_clear(after, ce));
}
