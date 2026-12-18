// Included only by the disposable CLI diagnostic module.
#include <php.h>
#include <Zend/zend_hrtime.h>
#include <inttypes.h>

#if defined(ZTS) || !ZEND_HRTIME_AVAILABLE
#error "Timing requires NTS PHP and a monotonic clock"
#endif

typedef struct {
    uint64_t native, native_ns, fallback, fallback_ns, replay;
} helper_stats;

static helper_stats helpers[HELPER_COUNT ? HELPER_COUNT : 1];
static uint64_t started;
static bool active;

static uint64_t tick(void) {
    uint64_t now = zend_hrtime();
    if (!now) zend_error_noreturn(E_ERROR, "clock unavailable");
    return now;
}

static uint64_t elapsed(uint64_t start) {
    uint64_t end = tick();
    if (end < start) zend_error_noreturn(E_ERROR, "clock moved backwards");
    return end - start;
}

static void record(helper_stats *row, zval *result, bool replay, uint64_t ns) {
    if (EG(exception) || (replay && Z_TYPE_P(result) != IS_NULL)) {
        zend_error_noreturn(E_ERROR, "unexpected helper exit");
    }
    if (replay) {
        row->replay++;
    } else if (Z_TYPE_P(result) == IS_NULL) {
        row->fallback++;
        row->fallback_ns += ns;
    } else if (Z_TYPE_P(result) == IS_LONG || Z_TYPE_P(result) == IS_STRING) {
        row->native++;
        row->native_ns += ns;
    } else {
        zend_error_noreturn(E_ERROR, "unexpected helper result");
    }
}

// Preserve Zend's call frame. Include argument parsing and return construction,
// then classify the result outside the bracket. Refuse overlapping intervals.
#define TIMED_HELPER(id)                                                        \
    static void body_##id(INTERNAL_FUNCTION_PARAMETERS, bool *replayed);         \
    PHP_FUNCTION(phpc_native_##id) {                                            \
        if (!started || active) zend_error_noreturn(E_ERROR, "invalid nesting"); \
        active = true;                                                          \
        bool replayed = false;                                                  \
        uint64_t start = tick();                                                \
        body_##id(INTERNAL_FUNCTION_PARAM_PASSTHRU, &replayed);                 \
        uint64_t ns = elapsed(start);                                           \
        active = false;                                                         \
        record(&helpers[id], return_value, replayed, ns);                       \
    }                                                                           \
    static void body_##id(INTERNAL_FUNCTION_PARAMETERS, bool *replayed)

ZEND_BEGIN_ARG_INFO_EX(probe_args, 0, 0, 0)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_timing_start) {
    if (started || getenv("PHPC_TRACE")) zend_error_noreturn(E_ERROR, "invalid start");
    started = tick();
}

PHP_FUNCTION(phpc_timing_stop) {
    uint64_t total = elapsed(started);
    if (!started || active) zend_error_noreturn(E_ERROR, "invalid stop");
    started = 0;

    // Measure both the empty interval and the loop cost of taking the pair.
    const unsigned samples = 10000;
    uint64_t empty = 0;
    uint64_t begin = tick();
    for (unsigned i = 0; i < samples; i++) {
        uint64_t start = tick();
        empty += elapsed(start);
    }
    uint64_t batch = elapsed(begin);
    fprintf(stderr, "window %" PRIu64 " %u %" PRIu64 " %" PRIu64 "\n",
            total, samples, empty, batch);
    for (unsigned i = 0; i < HELPER_COUNT; i++) {
        const helper_stats *row = &helpers[i];
        fprintf(stderr, "helper %u %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                i, row->native, row->native_ns, row->fallback, row->fallback_ns, row->replay);
    }
}
