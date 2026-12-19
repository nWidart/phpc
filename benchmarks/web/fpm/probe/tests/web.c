// Link the caller separately so GNU ld sees the same references as in the SDK.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <zlib.h>

extern void run_request(unsigned scenario);
#ifdef TIMED
extern void probe_stamp(unsigned);
#else
#define probe_stamp(stage) ((void)0)
#endif

int main(void) {
    for (unsigned scenario = 0; scenario < 6; scenario++) {
        probe_stamp(1);
        // zlib work outside module loading must not enter the counters.
        Bytef output[16];
        uLongf length = sizeof(output);
        assert(uncompress(output, &length, (const Bytef *)"bad", 3) == Z_DATA_ERROR);
        run_request(scenario);
        probe_stamp(2);
        probe_stamp(4);
    }
}

extern void *zend_file_cache_script_load(void *);
void *call_loader(void) {
    return zend_file_cache_script_load(NULL);
}
