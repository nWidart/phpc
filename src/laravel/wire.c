// Bounded HttpFoundation operations on plain strings only. Conversion,
// unusual keys, references and authentication remain with Symfony.
static bool phpc_wire_trace, phpc_wire_read, phpc_wire_format, phpc_wire_normalize;

static bool phpc_builtin(const char *name) {
    zend_function *f = zend_hash_str_find_ptr(EG(function_table), name, strlen(name));
    return f && f->type == ZEND_INTERNAL_FUNCTION;
}

static void phpc_wire_startup(void) {
    const char *trace = getenv("PHPC_WIRE_TRACE");
    phpc_wire_trace = trace && strcmp(trace, "1") == 0;
    phpc_wire_read = phpc_builtin("str_starts_with") && phpc_builtin("substr") && phpc_builtin("in_array");
    phpc_wire_normalize = phpc_builtin("strtr");
    phpc_wire_format = phpc_builtin("max") && phpc_builtin("array_map") && phpc_builtin("array_keys")
        && phpc_builtin("strlen") && phpc_builtin("ucwords") && phpc_builtin("sprintf");
}

ZEND_BEGIN_ARG_INFO_EX(phpc_header_args, 0, 0, 1)
    ZEND_ARG_INFO(0, fields)
ZEND_END_ARG_INFO()

// Restrict names to ordinary nonnumeric headers. This also keeps PHP's
// automatic conversion of numeric keys out of the native subset.
static bool phpc_header_name(const char *s, size_t len) {
    if (!len || len > 128 || !((*s >= 'A' && *s <= 'Z') || (*s >= 'a' && *s <= 'z'))) return false;
    for (size_t i = 1; i < len; ++i) {
        char c = s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
            || (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
    }
    return true;
}

PHP_FUNCTION(phpc_server_headers)
{
    HashTable *fields;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 1, 1)
        Z_PARAM_ARRAY_HT(fields)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_NULL());
    if (!phpc_wire_read || zend_hash_num_elements(fields) > 64) RETURN_NULL();

    zend_string *key;
    zval *value;
    zval result;
    array_init_size(&result, 8);
    ZEND_HASH_FOREACH_STR_KEY_VAL(fields, key, value) {
        if (!key || Z_ISREF_P(value)) goto fallback;
        if (!zend_string_starts_with_literal(key, "HTTP_")) {
            if (zend_string_starts_with_literal(key, "CONTENT_")
                || zend_string_starts_with_literal(key, "PHP_AUTH_")
                || zend_string_equals_literal(key, "REDIRECT_HTTP_AUTHORIZATION")) goto fallback;
            continue;
        }
        const char *name = ZSTR_VAL(key) + 5;
        size_t n = ZSTR_LEN(key) - 5;
        if (!phpc_header_name(name, n) || Z_TYPE_P(value) != IS_STRING
            || zend_string_equals_literal(key, "HTTP_AUTHORIZATION")
            || zend_string_starts_with_literal(key, "HTTP_PHP_AUTH_")) goto fallback;
        add_assoc_str_ex(&result, name, n, zend_string_copy(Z_STR_P(value)));
    } ZEND_HASH_FOREACH_END();
    if (phpc_wire_trace) fprintf(stderr, "phpc_wire server\n");
    RETURN_COPY_VALUE(&result);
fallback:
    zval_ptr_dtor(&result);
    RETURN_NULL();
}

PHP_FUNCTION(phpc_header_map)
{
    HashTable *fields;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 1, 1)
        Z_PARAM_ARRAY_HT(fields)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_NULL());
    if (!phpc_wire_normalize || zend_hash_num_elements(fields) > 64) RETURN_NULL();

    zend_string *key;
    zval *value, result;
    array_init_size(&result, zend_hash_num_elements(fields));
    ZEND_HASH_FOREACH_STR_KEY_VAL(fields, key, value) {
        if (!key || !phpc_header_name(ZSTR_VAL(key), ZSTR_LEN(key)) || Z_TYPE_P(value) != IS_STRING) goto fallback;
        char name[128];
        for (size_t i = 0; i < ZSTR_LEN(key); ++i) {
            char c = ZSTR_VAL(key)[i];
            name[i] = c == '_' ? '-' : (c >= 'A' && c <= 'Z' ? c + 32 : c);
        }
        if (ZSTR_LEN(key) == 13 && !memcmp(name, "cache-control", 13)) goto fallback;
        zval list;
        array_init_size(&list, 1);
        add_next_index_str(&list, zend_string_copy(Z_STR_P(value)));
        // HeaderBag::set replaces a previous value with the same normalized name.
        add_assoc_zval_ex(&result, name, ZSTR_LEN(key), &list);
    } ZEND_HASH_FOREACH_END();
    if (phpc_wire_trace) fprintf(stderr, "phpc_wire map\n");
    RETURN_COPY_VALUE(&result);
fallback:
    zval_ptr_dtor(&result);
    RETURN_NULL();
}

PHP_FUNCTION(phpc_header_lines)
{
    HashTable *fields;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 1, 1)
        Z_PARAM_ARRAY_HT(fields)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_NULL());
    if (!phpc_wire_format || zend_hash_num_elements(fields) > 64) RETURN_NULL();

    // Symfony has already collected cookies and sorted the keys. Compute the
    // exact padded size before writing. At most 128 lines and 64 KiB of values.
    size_t width = 0, bytes = 0, lines = 0;
    zend_string *key;
    zval *values, *value;
    ZEND_HASH_FOREACH_STR_KEY_VAL(fields, key, values) {
        if (!key || !phpc_header_name(ZSTR_VAL(key), ZSTR_LEN(key)) || Z_TYPE_P(values) != IS_ARRAY) RETURN_NULL();
        if (width < ZSTR_LEN(key)) width = ZSTR_LEN(key);
        ZEND_HASH_FOREACH_VAL(Z_ARRVAL_P(values), value) {
            if (++lines > 128 || Z_TYPE_P(value) != IS_STRING || Z_STRLEN_P(value) > 65536 - bytes) RETURN_NULL();
            bytes += Z_STRLEN_P(value);
        } ZEND_HASH_FOREACH_END();
    } ZEND_HASH_FOREACH_END();
    zend_string *result = zend_string_alloc(bytes + (width + 4) * lines, 0);
    char *out = ZSTR_VAL(result);
    ZEND_HASH_FOREACH_STR_KEY_VAL(fields, key, values) {
        ZEND_HASH_FOREACH_VAL(Z_ARRVAL_P(values), value) {
            for (size_t i = 0; i < ZSTR_LEN(key); ++i) {
                char c = ZSTR_VAL(key)[i];
                if ((!i || ZSTR_VAL(key)[i-1] == '-') && c >= 'a' && c <= 'z') c -= 32;
                *out++ = c;
            }
            *out++ = ':';
            size_t padding = width + 1 - ZSTR_LEN(key);
            memset(out, ' ', padding);
            out += padding;
            memcpy(out, Z_STRVAL_P(value), Z_STRLEN_P(value));
            out += Z_STRLEN_P(value);
            *out++ = '\r';
            *out++ = '\n';
        } ZEND_HASH_FOREACH_END();
    } ZEND_HASH_FOREACH_END();
    *out = 0;
    if (phpc_wire_trace) fprintf(stderr, "phpc_wire lines\n");
    RETURN_STR(result);
}
