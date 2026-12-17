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
    // A fractional or exponential token is a float even if its value is integral.
    if (p < c->end && (*p == '.' || (*p | 0x20) == 'e')) return false;
    if (n < field->min || n > field->max) return false;
    c->p = p;
    *out = n;
    return true;
}

// Skip ignored values only after validating their entire JSON grammar.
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

// We only need to distinguish ASCII identifier characters and NUL.
// Every valid short escape and surrogate pair is outside that alphabet.
static bool phpc_json_escape(phpc_json_cursor *c, unsigned *code) {
    if (c->p == c->end) return false;
    char ch = *c->p++;
    if (ch != 'u') {
        *code = 0x80;
        return ch != 0 && strchr("\"\\/bfnrt", ch) != NULL;
    }
    if (!phpc_json_hex4(c, code)) return false;
    if (*code < 0xd800 || *code > 0xdfff) return true;
    return *code < 0xdc00 && c->end - c->p >= 2 &&
           *c->p++ == '\\' && *c->p++ == 'u' &&
           phpc_json_hex4(c, code) && *code >= 0xdc00 && *code <= 0xdfff;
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

typedef enum {
    PHPC_INVALID, PHPC_OTHER, PHPC_FIRST, PHPC_SECOND
} phpc_json_match;

// On a literal lookup miss, validate and compare the decoded name in one
// pass. Only the two NUL-terminated ASCII schema names are candidates.
// A NUL inside a name is legal, but cannot terminate a candidate early.
static phpc_json_match phpc_json_string(phpc_json_cursor *c, bool key,
                                        const char *a, const char *b) {
    if (!phpc_json_take(c, '"')) return PHPC_INVALID;
    const char *start = c->p;
    while (c->p < c->end) {
        unsigned code = (unsigned char)*c->p++;
        if (code == '"') {
            if (a && !*a) return PHPC_FIRST;
            if (b && !*b) return PHPC_SECOND;
            return PHPC_OTHER;
        }
        if (code < 0x20) return PHPC_INVALID;
        if (code == '\\') {
            bool leading = c->p == start + 1;
            if (!phpc_json_escape(c, &code)) return PHPC_INVALID;
            // Decoding to stdClass forbids property names starting with NUL.
            if (key && leading && !code) return PHPC_INVALID;
        } else if (code >= 0x80 && !phpc_json_utf8(c, code)) {
            return PHPC_INVALID;
        }
        if (a) a = *a && (unsigned char)*a == code ? a + 1 : NULL;
        if (b) b = *b && (unsigned char)*b == code ? b + 1 : NULL;
    }
    return PHPC_INVALID;
}

// Inline the literal probes so the compiler can specialize both key lengths.
static zend_always_inline phpc_json_match phpc_json_member(phpc_json_cursor *c,
        const char *a, size_t alen, const char *b, size_t blen) {
    if (phpc_json_key(c, a, alen)) return PHPC_FIRST;
    if (phpc_json_key(c, b, blen)) return PHPC_SECOND;
    return phpc_json_string(c, true, a, b);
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
    if (ch == '"') return phpc_json_string(c, false, NULL, NULL) != PHPC_INVALID;
    if (ch == '{' || ch == '[') {
        // json_decode(..., 16, ...) permits at most 15 open containers.
        if (depth >= 15) return false;
        ++c->p;
        char close = ch == '{' ? '}' : ']';
        if (phpc_json_take(c, close)) return true;
        do {
            if (ch == '{' && (phpc_json_string(c, true, NULL, NULL) == PHPC_INVALID ||
                              !phpc_json_take(c, ':'))) return false;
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

// A later member can replace a schema mismatch, never a JSON syntax error.
// All supported ranges are nonnegative, so -1 means the latest value failed
// validation. The integer probe leaves the token untouched on a miss.
static inline bool phpc_json_field_value(phpc_json_cursor *c, const phpc_json_field *field,
                                         zend_long *out, unsigned depth) {
    if (phpc_json_integer(c, field, out)) return true;
    *out = -1;
    return phpc_json_skip(c, depth);
}

static inline bool phpc_json_row(phpc_json_cursor *c, const phpc_json_field *fields,
                                 zend_long *values, bool *valid) {
    values[0] = values[1] = -1;
    if (!phpc_json_take(c, '}')) {
        do {
            phpc_json_match key = phpc_json_member(c, fields[0].name, fields[0].len,
                                                   fields[1].name, fields[1].len);
            if (key == PHPC_INVALID || !phpc_json_take(c, ':')) return false;
            if (key == PHPC_OTHER) {
                if (!phpc_json_skip(c, 3)) return false;
                continue;
            }
            unsigned index = key == PHPC_SECOND;
            if (!phpc_json_field_value(c, &fields[index], &values[index], 3)) return false;
        } while (phpc_json_take(c, ','));
        if (!phpc_json_take(c, '}')) return false;
    }
    *valid = values[0] >= 0 && values[1] >= 0;
    return true;
}

// Reuse the same bounded storage for every occurrence. Once a row makes
// this list unusable, check only JSON syntax until the next list property.
static inline bool phpc_json_list(phpc_json_cursor *c, const phpc_json_schema *schema,
                                  zend_long *values, size_t *rows) {
    *rows = 0;
    if (!phpc_json_take(c, '[')) return phpc_json_skip(c, 1);
    if (phpc_json_take(c, ']')) return true;
    size_t n = 0;
    do {
        bool valid = false;
        if (n < schema->max_rows && phpc_json_take(c, '{')) {
            if (!phpc_json_row(c, schema->fields, values + 2 * n, &valid)) return false;
        } else if (!phpc_json_skip(c, 2)) {
            return false;
        }
        if (!valid) {
            // Only a later array can replace this invalid list. If none can
            // follow, let PHP diagnose it without walking all remaining rows.
            if (!memchr(c->p, '[', (size_t)(c->end - c->p))) return false;
            while (phpc_json_take(c, ',')) {
                if (!phpc_json_skip(c, 2)) return false;
            }
            return phpc_json_take(c, ']');
        }
        ++n;
    } while (phpc_json_take(c, ','));
    if (n >= schema->min_rows) *rows = n;
    return phpc_json_take(c, ']');
}

// Only consume the caller's scratch values on success. Any miss replays in PHP.
static bool phpc_json_read(zend_string *json, const phpc_json_schema *schema,
                           zend_long *values, size_t *count, zend_long *option) {
    phpc_json_cursor c = {ZSTR_VAL(json), ZSTR_VAL(json) + ZSTR_LEN(json)};
    const phpc_json_field *opt = &schema->option;
    zend_long result = schema->default_option;
    size_t rows = 0;
    if (!phpc_json_take(&c, '{')) return false;
    do {
        phpc_json_match key = phpc_json_member(&c, schema->list, schema->list_len,
                                               opt->name, opt->len);
        if (key == PHPC_INVALID || !phpc_json_take(&c, ':')) return false;
        if (key == PHPC_FIRST) {
            if (!phpc_json_list(&c, schema, values, &rows)) return false;
        } else if (key == PHPC_SECOND) {
            if (!phpc_json_field_value(&c, opt, &result, 1)) return false;
        } else if (!phpc_json_skip(&c, 1)) {
            return false;
        }
    } while (phpc_json_take(&c, ','));
    if (!rows || result < 0 || !phpc_json_take(&c, '}')) return false;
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

// A response reaches its original PHP decoder call only when the shared
// computation failed or the encoder was unavailable. In the latter case the
// decoder has not been tried. Keep this decision local to the live call chain:
// no retained input, request-wide miss flag or assumptions about the next call.
static inline zend_string *phpc_json_caller(const zend_execute_data *helper) {
    if (!phpc_has_encoder) return NULL;
    const zend_execute_data *decoder = helper->prev_execute_data;
    if (!decoder || !decoder->func || decoder->func->type != ZEND_USER_FUNCTION) return NULL;
    const zend_execute_data *caller = decoder->prev_execute_data;
    if (!caller || !caller->func || caller->func->type != ZEND_USER_FUNCTION ||
        caller->func->common.scope || !caller->func->common.function_name ||
        !caller->func->op_array.filename || !decoder->func->op_array.filename ||
        !zend_string_equals(caller->func->op_array.filename, decoder->func->op_array.filename)) {
        return NULL;
    }
    return caller->func->common.function_name;
}
