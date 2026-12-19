    // The executable owns immutable images. Only the requested module needs
    // writable request memory for OPcache's pointer fixups.
    extern const unsigned char *phpc_image(const char *, size_t, size_t *, size_t *);
    size_t length = 0, stored = 0;
    const unsigned char *image = phpc_image(ZSTR_VAL(full_path), ZSTR_LEN(full_path), &length, &stored);
    if (!image) return NULL; // e.g. an external script

    _Static_assert(PHP_VERSION_ID == 80429 && ZEND_MODULE_API_NO == 20240924 &&
        !USING_ZTS && !ZEND_DEBUG && sizeof(size_t) == 8, "unexpected phpc runtime ABI");
    if (length < sizeof(info)) {
        zend_error_noreturn(E_ERROR, "phpc: truncated VM header");
    }

    // The packer only compresses images up to UINT32_MAX and only if smaller.
    // Read the header first so no unvalidated size drives an arena allocation.
    bool compressed = stored != length;
    z_stream stream = {0};
    if (compressed) {
        if (!stored || stored > length || length > UINT32_MAX || inflateInit(&stream) != Z_OK) {
            zend_error_noreturn(E_ERROR, "phpc: invalid compressed VM image");
        }
        stream.next_in = (Bytef *)image;
        stream.avail_in = (uInt)stored;
        stream.next_out = (Bytef *)&info;
        stream.avail_out = sizeof(info);
        if (inflate(&stream, Z_NO_FLUSH) != Z_OK || stream.avail_out) {
            inflateEnd(&stream);
            zend_error_noreturn(E_ERROR, "phpc: invalid compressed VM image");
        }
    } else {
        memcpy(&info, image, sizeof(info));
    }
    length -= sizeof(info);
    if (!file_cache_only || memcmp(info.magic, "OPCACHE", 8) ||
        memcmp(info.system_id, zend_system_id, 32) ||
        info.mem_size > length || info.str_size != length - info.mem_size ||
        info.mem_size % _Alignof(zend_string) || info.str_size % _Alignof(zend_string) ||
        info.script_offset > info.mem_size ||
        sizeof(*script) > info.mem_size - info.script_offset ||
        info.script_offset % _Alignof(zend_persistent_script) || length > UINT32_MAX) {
        if (compressed) inflateEnd(&stream);
        zend_error_noreturn(E_ERROR, "phpc: invalid embedded VM image");
    }

    checkpoint = zend_arena_checkpoint(CG(arena));
    size_t arena_size = length;
#if defined(__AVX__) || defined(__SSE2__)
    arena_size += 64;
#endif
    if (compressed) {
        // The Zend allocator can bail out at memory_limit. zlib owns its
        // working state outside the request heap, even on that path.
        zend_try {
            mem = zend_arena_alloc(&CG(arena), arena_size);
        } zend_catch {
            inflateEnd(&stream);
            zend_bailout();
        } zend_end_try();
    } else {
        mem = zend_arena_alloc(&CG(arena), arena_size);
    }
#if defined(__AVX__) || defined(__SSE2__)
    mem = (void *)(((uintptr_t)mem + 63) & ~(uintptr_t)63);
#endif
    if (compressed) {
        stream.next_out = mem;
        stream.avail_out = (uInt)length;
        int result = inflate(&stream, Z_FINISH);
        inflateEnd(&stream);
        if (result != Z_STREAM_END || stream.avail_in || stream.avail_out) {
            zend_arena_release(&CG(arena), checkpoint);
            zend_error_noreturn(E_ERROR, "phpc: invalid compressed VM image");
        }
    } else {
        memcpy(mem, image + sizeof(info), length);
    }
    if (zend_adler32(ADLER32_INIT, mem, (uint32_t)length) != info.checksum) {
        zend_arena_release(&CG(arena), checkpoint);
        zend_error_noreturn(E_ERROR, "phpc: invalid embedded VM checksum");
    }

    filename = estrdup(ZSTR_VAL(full_path));
    if (getenv("PHPC_VM_TRACE")) {
        fprintf(stderr, "phpc_vm %s\n", filename + sizeof("/__phpc__/") - 1);
    }
