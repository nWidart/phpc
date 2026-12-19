// CLI diagnostic for the bounded synchronous workloads in timings.py.
// Keep samples in memory until shutdown so writes cannot dominate self time.
#include <php.h>
#include <Zend/zend_observer.h>
#include <inttypes.h>
#include <time.h>

typedef struct sample {
    zend_execute_data *frame;
    struct sample *parent;
    zend_string *file, *scope, *name;
    uint32_t line, iteration;
    const char *kind;
    uint64_t start, children, elapsed;
} sample;

static sample samples[65536], *top;
static size_t used;
static uint32_t iteration;
static bool failed;

static uint64_t now_ns(void) {
#ifdef __APPLE__
    // CLOCK_MONOTONIC is quantized to microseconds on some macOS releases.
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
#else
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) {
        failed = true;
        return 0;
    }
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
#endif
}

static void enter(zend_execute_data *frame) {
    const zend_function *f = frame->func;
    if (failed || used == sizeof(samples) / sizeof(samples[0])) {
        failed = true;
        return;
    }
    bool root = !top && !f->common.scope &&
        zend_string_equals_literal(f->common.function_name, "phpcProfileIteration");
    if (root) {
        ++iteration;
    }
    sample *s = &samples[used++];
    s->frame = frame;
    s->parent = top;
    s->iteration = top ? top->iteration : (root ? iteration : 0);
    s->file = zend_string_copy(f->op_array.filename);
    s->line = f->op_array.line_start;
    s->scope = f->common.scope ? zend_string_copy(f->common.scope->name) : NULL;
    s->name = zend_string_copy(f->common.function_name);
    s->kind = f->common.fn_flags & ZEND_ACC_CLOSURE ? "closure" : !s->scope ? "function" :
        f->common.fn_flags & ZEND_ACC_STATIC ? "static" : "instance";
    top = s;
    s->start = now_ns();
}

static void leave(zend_execute_data *frame, zval *result) {
    uint64_t end = now_ns();
    if (failed || !top || top->frame != frame || end < top->start) {
        failed = true;
        return;
    }
    top->elapsed = end - top->start;
    if (top->children > top->elapsed) failed = true;
    if (top->parent) top->parent->children += top->elapsed;
    top = top->parent;
}

static zend_observer_fcall_handlers observe(zend_execute_data *frame) {
    const zend_function *f = frame->func;
    if (f->type != ZEND_USER_FUNCTION || !f->common.function_name) {
        return (zend_observer_fcall_handlers){NULL, NULL};
    }
    return (zend_observer_fcall_handlers){enter, leave};
}

PHP_MINIT_FUNCTION(phpc_profile) {
    zend_observer_fcall_register(observe);
    return SUCCESS;
}

PHP_RSHUTDOWN_FUNCTION(phpc_profile) {
    if (failed || top) fprintf(stderr, "profile overflow or unbalanced stack\n");
    for (size_t i = 0; i < used; ++i) {
        sample *s = &samples[i];
        fprintf(stderr, "%u\t%s\t%s\t%u\t%s%s%s\t%" PRIu64 "\t%" PRIu64 "\n",
                s->iteration, s->kind, ZSTR_VAL(s->file), s->line,
                s->scope ? ZSTR_VAL(s->scope) : "", s->scope ? "::" : "",
                !strcmp(s->kind, "closure") ? "{closure}" : ZSTR_VAL(s->name),
                s->elapsed, s->elapsed - s->children);
        zend_string_release(s->file);
        if (s->scope) zend_string_release(s->scope);
        zend_string_release(s->name);
    }
    return SUCCESS;
}

zend_module_entry phpc_profile_module_entry = {
    STANDARD_MODULE_HEADER, "phpc_profile", NULL, PHP_MINIT(phpc_profile), NULL, NULL,
    PHP_RSHUTDOWN(phpc_profile), NULL, "1.0", STANDARD_MODULE_PROPERTIES
};
ZEND_GET_MODULE(phpc_profile)
