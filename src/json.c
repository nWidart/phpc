// Included after php.h. The compiler supplies distinct ASCII identifier keys,
// nonnegative integer ranges and 1 <= min_rows <= max_rows <= 1000.
typedef struct {
    const char *name;
    size_t len;
    zend_long min, max;
} phpc_json_field;

typedef struct {
    const char *list;
    size_t list_len;
    size_t min_rows, max_rows;
    phpc_json_field fields[2];
    phpc_json_field option;
    zend_long default_option;
} phpc_json_schema;

typedef struct {
    const char *p, *end;
} phpc_json_cursor;

static inline void phpc_json_space(phpc_json_cursor *c) {
    while (c->p < c->end) {
        char ch = *c->p;
        if (ch != ' ' && ch != '\t' && ch != '\n' && ch != '\r') break;
        ++c->p;
    }
}

static inline bool phpc_json_take(phpc_json_cursor *c, char ch) {
    phpc_json_space(c);
    if (c->p == c->end || *c->p != ch) return false;
    ++c->p;
    return true;
}

// On mismatch leave the key untouched so the other ordering can be tried.
static inline bool phpc_json_key(phpc_json_cursor *c, const char *name, size_t len) {
    phpc_json_space(c);
    size_t left = (size_t)(c->end - c->p);
    if (left < 2 || len > left - 2 || c->p[0] != '"' || c->p[len + 1] != '"' ||
        memcmp(c->p + 1, name, len) != 0) {
        return false;
    }
    c->p += len + 2;
    return true;
}

static inline bool phpc_json_integer(phpc_json_cursor *c, const phpc_json_field *field,
                                     zend_long *out) {
    if (!phpc_json_take(c, ':')) return false;
    phpc_json_space(c);
    const char *p = c->p;
    if (p == c->end) return false;
    // The only in-range integer with a minus sign is -0.
    if (*p == '-' && (++p == c->end || *p != '0')) return false;
    if (*p < '0' || *p > '9') return false;
    zend_long n = *p++ - '0';
    // After a zero the enclosing grammar must see a delimiter, never a digit.
    if (n != 0) {
        while (p < c->end && *p >= '0' && *p <= '9') {
            int digit = *p++ - '0';
            if (n > ZEND_LONG_MAX / 10 ||
                (n == ZEND_LONG_MAX / 10 && digit > ZEND_LONG_MAX % 10)) {
                return false;
            }
            n = n * 10 + digit;
        }
    }
    if (n < field->min || n > field->max) return false;
    c->p = p;
    *out = n;
    return true;
}

static inline bool phpc_json_row(phpc_json_cursor *c, const phpc_json_field *fields,
                                 zend_long *values) {
    if (!phpc_json_take(c, '{')) return false;
    size_t first = 0;
    if (!phpc_json_key(c, fields[0].name, fields[0].len)) {
        if (!phpc_json_key(c, fields[1].name, fields[1].len)) return false;
        first = 1;
    }
    size_t second = 1 - first;
    return phpc_json_integer(c, &fields[first], &values[first]) &&
           phpc_json_take(c, ',') &&
           phpc_json_key(c, fields[second].name, fields[second].len) &&
           phpc_json_integer(c, &fields[second], &values[second]) &&
           phpc_json_take(c, '}');
}

// Only consume the caller's scratch values on success. Any miss replays in PHP.
static bool phpc_json_read(zend_string *json, const phpc_json_schema *schema,
                           zend_long *values, size_t *count, zend_long *option) {
    phpc_json_cursor c = {ZSTR_VAL(json), ZSTR_VAL(json) + ZSTR_LEN(json)};
    const phpc_json_field *opt = &schema->option;
    zend_long result = schema->default_option;
    if (!phpc_json_take(&c, '{')) return false;
    bool option_first = phpc_json_key(&c, opt->name, opt->len);
    if (option_first && (!phpc_json_integer(&c, opt, &result) || !phpc_json_take(&c, ','))) {
        return false;
    }
    if (!phpc_json_key(&c, schema->list, schema->list_len) ||
        !phpc_json_take(&c, ':') || !phpc_json_take(&c, '[')) {
        return false;
    }
    size_t rows = 0;
    do {
        if (rows == schema->max_rows || !phpc_json_row(&c, schema->fields, values + 2 * rows)) {
            return false;
        }
        ++rows;
    } while (phpc_json_take(&c, ','));
    if (rows < schema->min_rows || !phpc_json_take(&c, ']')) return false;
    if (!option_first && phpc_json_take(&c, ',')) {
        if (!phpc_json_key(&c, opt->name, opt->len) || !phpc_json_integer(&c, opt, &result)) {
            return false;
        }
    }
    if (!phpc_json_take(&c, '}')) return false;
    phpc_json_space(&c);
    if (c.p != c.end) return false;
    *count = rows;
    *option = result;
    return true;
}

// A reusable build can run with functions disabled or replaced in userland.
// In that case even a well-shaped record must execute the original body.
static bool phpc_json_ready;
static void phpc_json_startup(void) {
    static const char *const names[] = {
        "json_decode", "property_exists", "is_int", "count", "is_array", NULL
    };
    phpc_json_ready = false;
    for (size_t i = 0; names[i]; ++i) {
        zend_function *f = zend_hash_str_find_ptr(EG(function_table), names[i], strlen(names[i]));
        if (!f || f->type != ZEND_INTERNAL_FUNCTION) return;
    }
    phpc_json_ready = true;
}
