#include <ext/json/php_json.h>

// Recognize only the compact, unescaped JSON shape produced by Laravel's CBC
// encrypter. This is a codec, not a validator. Laravel authenticates every MAC
// and checks the IV, tag and cookie prefix after decoding as usual.
static const char env_start[] = "{\"iv\":\"";
static const char env_value[] = "\",\"value\":\"";
static const char env_mac[] = "\",\"mac\":\"";
static const char env_end[] = "\",\"tag\":\"\"}";
enum {
    ENV_IV = 24, ENV_MAC = 64, ENV_LIMIT = 8192,
    ENV_FIXED = sizeof(env_start) + sizeof(env_value) + sizeof(env_mac) + sizeof(env_end)
        - 4 + ENV_IV + ENV_MAC
};

static bool phpc_envelope_trace;
static bool phpc_can_pack, phpc_can_unpack;

static void phpc_envelope_startup(void)
{
    const char *trace = getenv("PHPC_ENVELOPE_TRACE");
    phpc_envelope_trace = trace && strcmp(trace, "1") == 0;
    zend_function *encode = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("json_encode"));
    zend_function *decode = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("json_decode"));
    phpc_can_pack = encode && encode->type == ZEND_INTERNAL_FUNCTION;
    phpc_can_unpack = decode && decode->type == ZEND_INTERNAL_FUNCTION;
}

// Printable ASCII excluding JSON escapes and delimiters is its own encoding.
// The slash stays literal with JSON_UNESCAPED_SLASHES.
static bool phpc_literal(const char *s, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        unsigned char c = s[i];
        if (c < 32 || c > 126 || c == '"' || c == '\\') return false;
    }
    return true;
}

ZEND_BEGIN_ARG_INFO_EX(phpc_unpack_args, 0, 0, 1)
    ZEND_ARG_INFO(0, json)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_unpack)
{
    zval *json;
    ZEND_PARSE_PARAMETERS_START(1, 1)
        Z_PARAM_ZVAL(json)
    ZEND_PARSE_PARAMETERS_END();
    if (!phpc_can_unpack || Z_TYPE_P(json) != IS_STRING ||
        Z_STRLEN_P(json) < ENV_FIXED || Z_STRLEN_P(json) > ENV_LIMIT ||
        zend_hash_str_exists(EG(function_table), ZEND_STRL("illuminate\\encryption\\json_decode"))) RETURN_NULL();

    const char *s = Z_STRVAL_P(json);
    size_t n = Z_STRLEN_P(json) - ENV_FIXED;
    const char *iv = s + sizeof(env_start) - 1;
    const char *value = iv + ENV_IV + sizeof(env_value) - 1;
    const char *mac = value + n + sizeof(env_mac) - 1;
    if (memcmp(s, env_start, sizeof(env_start)-1) ||
        memcmp(iv + ENV_IV, env_value, sizeof(env_value)-1) ||
        memcmp(value + n, env_mac, sizeof(env_mac)-1) ||
        memcmp(mac + ENV_MAC, env_end, sizeof(env_end)-1) ||
        !phpc_literal(iv, ENV_IV) || !phpc_literal(value, n) || !phpc_literal(mac, ENV_MAC)) RETURN_NULL();

    array_init_size(return_value, 4);
    add_assoc_stringl(return_value, "iv", iv, ENV_IV);
    add_assoc_stringl(return_value, "value", value, n);
    add_assoc_stringl(return_value, "mac", mac, ENV_MAC);
    add_assoc_stringl(return_value, "tag", "", 0);
    JSON_G(error_code) = PHP_JSON_ERROR_NONE;
    if (phpc_envelope_trace) fprintf(stderr, "phpc_envelope unpack\n");
}

ZEND_BEGIN_ARG_INFO_EX(phpc_pack_args, 0, 0, 4)
    ZEND_ARG_INFO(0, iv)
    ZEND_ARG_INFO(0, value)
    ZEND_ARG_INFO(0, mac)
    ZEND_ARG_INFO(0, tag)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_pack)
{
    zval *iv, *value, *mac, *tag;
    ZEND_PARSE_PARAMETERS_START(4, 4)
        Z_PARAM_ZVAL(iv)
        Z_PARAM_ZVAL(value)
        Z_PARAM_ZVAL(mac)
        Z_PARAM_ZVAL(tag)
    ZEND_PARSE_PARAMETERS_END();
    if (!phpc_can_pack || Z_TYPE_P(iv) != IS_STRING || Z_STRLEN_P(iv) != ENV_IV ||
        Z_TYPE_P(mac) != IS_STRING || Z_STRLEN_P(mac) != ENV_MAC ||
        Z_TYPE_P(tag) != IS_STRING || Z_STRLEN_P(tag) != 0 ||
        Z_TYPE_P(value) != IS_STRING || Z_STRLEN_P(value) > ENV_LIMIT - ENV_FIXED ||
        zend_hash_str_exists(EG(function_table), ZEND_STRL("illuminate\\encryption\\json_encode")) ||
        !phpc_literal(Z_STRVAL_P(iv), ENV_IV) || !phpc_literal(Z_STRVAL_P(mac), ENV_MAC) ||
        !phpc_literal(Z_STRVAL_P(value), Z_STRLEN_P(value))) RETURN_NULL();

    size_t n = Z_STRLEN_P(value);
    zend_string *json = zend_string_alloc(ENV_FIXED + n, 0);
    char *p = ZSTR_VAL(json);
    memcpy(p, env_start, sizeof(env_start)-1);
    p += sizeof(env_start)-1;
    memcpy(p, Z_STRVAL_P(iv), ENV_IV);
    p += ENV_IV;
    memcpy(p, env_value, sizeof(env_value)-1);
    p += sizeof(env_value)-1;
    memcpy(p, Z_STRVAL_P(value), n);
    p += n;
    memcpy(p, env_mac, sizeof(env_mac)-1);
    p += sizeof(env_mac)-1;
    memcpy(p, Z_STRVAL_P(mac), ENV_MAC);
    p += ENV_MAC;
    memcpy(p, env_end, sizeof(env_end)); // includes the terminating NUL
    JSON_G(error_code) = PHP_JSON_ERROR_NONE;
    if (phpc_envelope_trace) fprintf(stderr, "phpc_envelope pack\n");
    RETURN_STR(json);
}
