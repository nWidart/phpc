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

// Skip ignored values only after validating their entire JSON grammar.
// Keys cannot contain escapes: an escaped name could alias a schema field,
// or decode to a property starting with NUL (illegal for PHP objects).
static bool phpc_json_hex4(phpc_json_cursor *c, unsigned *out) {
    if (c->end - c->p < 4) return false;
    unsigned n = 0;
    for (int i = 0; i < 4; ++i) {
        unsigned char ch = *c->p++;
        n <<= 4;
        if (ch >= '0' && ch <= '9') n += ch - '0';
        else if (ch >= 'a' && ch <= 'f') n += ch - 'a' + 10;
        else if (ch >= 'A' && ch <= 'F') n += ch - 'A' + 10;
        else return false;
    }
    *out = n;
    return true;
}

static bool phpc_json_escape(phpc_json_cursor *c) {
    if (c->p == c->end) return false;
    char ch = *c->p++;
    if (ch != 'u') return ch != 0 && strchr("\"\\/bfnrt", ch) != NULL;
    unsigned code;
    if (!phpc_json_hex4(c, &code)) return false;
    if (code < 0xd800 || code > 0xdfff) return true;
    return code < 0xdc00 && c->end - c->p >= 2 &&
           *c->p++ == '\\' && *c->p++ == 'u' &&
           phpc_json_hex4(c, &code) && code >= 0xdc00 && code <= 0xdfff;
}

static bool phpc_json_utf8(phpc_json_cursor *c, unsigned char lead) {
    if (lead < 0xc2 || lead > 0xf4) return false;
    int trailing = lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
    if (c->end - c->p < trailing) return false;
    // Exclude overlong sequences, surrogates and values above U+10FFFF.
    unsigned char second = *c->p;
    if ((lead == 0xe0 && second < 0xa0) || (lead == 0xed && second > 0x9f) ||
        (lead == 0xf0 && second < 0x90) || (lead == 0xf4 && second > 0x8f)) return false;
    while (trailing--) {
        if ((*c->p++ & 0xc0) != 0x80) return false;
    }
    return true;
}

static bool phpc_json_string(phpc_json_cursor *c, bool key) {
    if (!phpc_json_take(c, '"')) return false;
    while (c->p < c->end) {
        unsigned char ch = *c->p++;
        if (ch == '"') return true;
        if (ch < 0x20) return false;
        if (ch == '\\' && (key || !phpc_json_escape(c))) return false;
        if (ch >= 0x80 && !phpc_json_utf8(c, ch)) return false;
    }
    return false;
}

static bool phpc_json_digits(phpc_json_cursor *c) {
    const char *start = c->p;
    while (c->p < c->end && *c->p >= '0' && *c->p <= '9') ++c->p;
    return c->p != start;
}

// A discarded number needs valid syntax, but no conversion or range limit.
static bool phpc_json_number(phpc_json_cursor *c) {
    if (*c->p == '-') ++c->p;
    if (c->p < c->end && *c->p == '0') ++c->p;
    else if (!phpc_json_digits(c)) return false;
    if (c->p < c->end && *c->p == '.') {
        ++c->p;
        if (!phpc_json_digits(c)) return false;
    }
    if (c->p < c->end && (*c->p == 'e' || *c->p == 'E')) {
        ++c->p;
        if (c->p < c->end && (*c->p == '+' || *c->p == '-')) ++c->p;
        if (!phpc_json_digits(c)) return false;
    }
    return true;
}

static bool phpc_json_skip(phpc_json_cursor *c, unsigned depth) {
    phpc_json_space(c);
    if (c->p == c->end) return false;
    char ch = *c->p;
    if (ch == '"') return phpc_json_string(c, false);
    if (ch == '{' || ch == '[') {
        // json_decode(..., 16, ...) permits at most 15 open containers.
        if (depth >= 15) return false;
        ++c->p;
        char close = ch == '{' ? '}' : ']';
        if (phpc_json_take(c, close)) return true;
        do {
            if (ch == '{' && (!phpc_json_string(c, true) || !phpc_json_take(c, ':'))) return false;
            if (!phpc_json_skip(c, depth + 1)) return false;
        } while (phpc_json_take(c, ','));
        return phpc_json_take(c, close);
    }
    if (ch == '-' || (ch >= '0' && ch <= '9')) return phpc_json_number(c);
    const char *literal = ch == 'n' ? "null" : ch == 't' ? "true" : "false";
    size_t len = strlen(literal);
    if ((size_t)(c->end - c->p) < len || memcmp(c->p, literal, len)) return false;
    c->p += len;
    return true;
}

// Call only after testing every known name, including those already seen.
static bool phpc_json_extra(phpc_json_cursor *c, unsigned depth) {
    return phpc_json_string(c, true) && phpc_json_take(c, ':') && phpc_json_skip(c, depth);
}

static inline bool phpc_json_row(phpc_json_cursor *c, const phpc_json_field *fields,
                                 zend_long *values) {
    if (!phpc_json_take(c, '{')) return false;
    unsigned seen = 0;
    do {
        unsigned index;
        if (phpc_json_key(c, fields[0].name, fields[0].len)) index = 0;
        else if (phpc_json_key(c, fields[1].name, fields[1].len)) index = 1;
        else {
            if (!phpc_json_extra(c, 3)) return false;
            continue;
        }
        unsigned bit = 1u << index;
        if ((seen & bit) || !phpc_json_integer(c, &fields[index], &values[index])) return false;
        seen |= bit;
    } while (phpc_json_take(c, ','));
    return seen == 3 && phpc_json_take(c, '}');
}

// Only consume the caller's scratch values on success. Any miss replays in PHP.
static bool phpc_json_read(zend_string *json, const phpc_json_schema *schema,
                           zend_long *values, size_t *count, zend_long *option) {
    phpc_json_cursor c = {ZSTR_VAL(json), ZSTR_VAL(json) + ZSTR_LEN(json)};
    const phpc_json_field *opt = &schema->option;
    zend_long result = schema->default_option;
    bool has_option = false;
    size_t rows = 0;
    if (!phpc_json_take(&c, '{')) return false;
    do {
        if (phpc_json_key(&c, schema->list, schema->list_len)) {
            if (rows || !phpc_json_take(&c, ':') || !phpc_json_take(&c, '[')) return false;
            do {
                if (rows == schema->max_rows ||
                    !phpc_json_row(&c, schema->fields, values + 2 * rows)) return false;
                ++rows;
            } while (phpc_json_take(&c, ','));
            if (rows < schema->min_rows || !phpc_json_take(&c, ']')) return false;
        } else if (phpc_json_key(&c, opt->name, opt->len)) {
            if (has_option || !phpc_json_integer(&c, opt, &result)) return false;
            has_option = true;
        } else if (!phpc_json_extra(&c, 1)) {
            return false;
        }
    } while (phpc_json_take(&c, ','));
    if (!rows || !phpc_json_take(&c, '}')) return false;
    phpc_json_space(&c);
    if (c.p != c.end) return false;
    *count = rows;
    *option = result;
    return true;
}

// The prefix includes the opening brace, quoted ASCII key and colon.
// Zend's signed formatter also handles ZEND_LONG_MIN without negating it.
static inline zend_string *phpc_json_line(const char *prefix, size_t len, zend_long total) {
    char digits[MAX_LENGTH_OF_LONG + 1];
    char *end = digits + sizeof(digits) - 1;
    char *start = zend_print_long_to_buf(end, total);
    size_t n = end - start;
    zend_string *line = zend_string_alloc(len + n + 2, false);
    char *out = ZSTR_VAL(line);
    memcpy(out, prefix, len);
    memcpy(out + len, start, n);
    memcpy(out + len + n, "}\n", 3);
    return line;
}

// A reusable build can run with functions disabled or replaced in userland.
// In that case even a well-shaped record must execute the original body.
static bool phpc_json_ready;
static bool phpc_has_encoder;
static void phpc_json_startup(void) {
    static const char *const names[] = {
        "json_decode", "property_exists", "is_int", "count", "is_array", NULL
    };
    zend_function *encode = zend_hash_str_find_ptr(EG(function_table), ZEND_STRL("json_encode"));
    phpc_has_encoder = encode && encode->type == ZEND_INTERNAL_FUNCTION;
    phpc_json_ready = false;
    for (size_t i = 0; names[i]; ++i) {
        zend_function *f = zend_hash_str_find_ptr(EG(function_table), names[i], strlen(names[i]));
        if (!f || f->type != ZEND_INTERNAL_FUNCTION) return;
    }
    phpc_json_ready = true;
}
