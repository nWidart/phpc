/* Exercise the web executable's real entry point without an embedded SDK. */
#define _POSIX_C_SOURCE 200809L
#include "web.h"
#include "integrity.h"
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

const unsigned char phpc_images[] = TEST_ASSET;

static void record(const char *event)
{
    FILE *log = fopen("events", "a");
    if (!log) _exit(2);
    fprintf(log, "%ld %s\n", (long)getpid(), event);
    fclose(log);
}

static void wait_for_release(void)
{
    while (access("release", F_OK) != 0)
        nanosleep(&(struct timespec){0, 10000000}, NULL);
}

int phpc_web_run(const char *exe, const phpc_callbacks *cb, void *host)
{
    (void)exe;
    record("boot");
    if (access("deny", F_OK) == 0) return 1;
    if (access("delay", F_OK) == 0) wait_for_release();
    if (!cb->ready(host)) return 1;
    phpc_request req;
    while (cb->next(host, &req) == 1) {
        record(req.target);
        if (!strcmp(req.target, "/crash")) _exit(42);
        if (!strcmp(req.target, "/hold")) wait_for_release();
        if (!cb->status(host, 200) || !cb->chunk(host, req.target, strlen(req.target)))
            return 1;
        if (!strcmp(req.target, "/partial")) {
            wait_for_release();
            _exit(1);
        }
        if (!cb->complete(host, 0)) return 1;
    }
    return 0;
}
