    // The executable owns immutable images. Copy only the requested module
    // into Zend's request arena, where upstream OPcache can fix up pointers.
    extern const unsigned char *phpc_image(const char *, size_t, size_t *, size_t *);
    size_t length = 0, stored = 0;
    const unsigned char *image = phpc_image(ZSTR_VAL(full_path), ZSTR_LEN(full_path), &length, &stored);
    if (!image) return NULL; // e.g. an external script

    unsigned char *expanded = NULL;
    if (stored != length) {
        uLongf actual = length;
        expanded = emalloc(length);
        if (uncompress(expanded, &actual, image, stored) != Z_OK || actual != length) {
            zend_error_noreturn(E_ERROR, "phpc: invalid compressed VM image");
        }
        image = expanded;
    }
    if (length < sizeof(info)) {
        zend_error_noreturn(E_ERROR, "phpc: truncated VM header");
    }
    memcpy(&info, image, sizeof(info));
    image += sizeof(info);
    length -= sizeof(info);
    if (!file_cache_only || memcmp(info.magic, "OPCACHE", 8) ||
        memcmp(info.system_id, zend_system_id, 32) ||
        info.mem_size > length || info.str_size != length - info.mem_size ||
        info.script_offset > info.mem_size ||
        sizeof(*script) > info.mem_size - info.script_offset ||
        info.script_offset % _Alignof(zend_persistent_script) || length > UINT32_MAX) {
        zend_error_noreturn(E_ERROR, "phpc: invalid embedded VM image");
    }
    filename = estrdup(ZSTR_VAL(full_path));
    checkpoint = zend_arena_checkpoint(CG(arena));
#if defined(__AVX__) || defined(__SSE2__)
    // Preserve OPcache's file loader alignment on x86.
    mem = zend_arena_alloc(&CG(arena), length + 64);
    mem = (void *)(((uintptr_t)mem + 63) & ~(uintptr_t)63);
#else
    mem = zend_arena_alloc(&CG(arena), length);
#endif
    memcpy(mem, image, length);
    if (expanded) efree(expanded);
    if (zend_adler32(ADLER32_INIT, mem, (uint32_t)length) != info.checksum) {
        zend_error_noreturn(E_ERROR, "phpc: invalid embedded VM checksum");
    }

    if (getenv("PHPC_VM_TRACE")) {
        fprintf(stderr, "phpc_vm %s\n", filename + sizeof("/__phpc__/") - 1);
    }
