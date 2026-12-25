/* This library judged by zenoh-pico, the C implementation:
 *
 *     pico-judge BATCHES ANSWERS SECTIONS
 *
 * BATCHES and ANSWERS are what conformance/judge/src/main.rs describes. Each batch, and what the
 * testee wrote of it, is read by zenoh-pico's own functions into a plain record of its fields, and
 * the two records must be the same bytes. SECTIONS takes the counts, as JSON.
 *
 * zenoh-pico keeps only one kind of extension, so a message's extensions are read a second time,
 * by its reader of one extension, and compared whole: header and body.
 *
 * It takes some messages upstream's Rust crate and this library refuse, and reads no extension
 * after a Close (README, "Where it differs from others"). A batch is judged as far as the first
 * such message; there this library must refuse with the reason that names it, and the batch is
 * counted as skipped, since the two do not agree. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "zenoh-pico/protocol/codec/ext.h"
#include "zenoh-pico/protocol/codec/transport.h"
#include "zenoh-pico/protocol/definitions/transport.h"
#include "zenoh-pico/protocol/ext.h"
#include "zenoh-pico/protocol/iobuf.h"

/* This library's codes (cinch-zenoh.cinch). */
enum { NOT_READ_HERE = 3, BAD_ROLE = 4, ZERO_ID = 5, RESERVED_BODY = 6, TOO_LONG = 8 };
enum { LONGEST = 65535, EXT_ENC = 0x60 };

typedef struct {
    uint8_t *at;
    size_t len, cap;
} Record;

static void put(Record *r, const void *from, size_t n) {
    if (r->len + n > r->cap) {
        r->cap = 2 * (r->len + n) + 64;
        r->at = realloc(r->at, r->cap);
        if (r->at == NULL) {
            exit(3);
        }
    }
    if (n != 0) {
        memcpy(r->at + r->len, from, n);
    }
    r->len += n;
}

static void put_number(Record *r, uint64_t v) { put(r, &v, sizeof v); }

static void put_slice(Record *r, const _z_slice_t *s) {
    put_number(r, s->len);
    put(r, s->start, s->len);
}

typedef enum { END, REFUSED, ELSEWHERE, CLOSE_EXTENSIONS, TAKEN_THERE_ONLY } Stop;

/* A message's extensions onto `r`; a reserved body sets its bit in `codes`. */
static bool extensions(Record *r, _z_zbuf_t *z, unsigned *codes) {
    bool more = true;
    while (more) {
        _z_msg_ext_t e = _z_msg_ext_make_unit(0);
        if (_z_msg_ext_decode(&e, z, &more) != _Z_RES_OK) {
            return false;
        }
        put_number(r, e._header);
        switch (_Z_EXT_ENC(e._header)) {
            case _Z_MSG_EXT_ENC_ZINT:
                put_number(r, e._body._zint._val);
                break;
            case _Z_MSG_EXT_ENC_ZBUF:
                put_slice(r, &e._body._zbuf._val);
                break;
            case EXT_ENC:
                *codes |= 1u << RESERVED_BODY;
                break;
            default:
                break;
        }
        _z_msg_ext_clear(&e);
    }
    return true;
}

/* One message's fields onto `r`, its extensions last. The position is after both. False when
 * zenoh-pico does not read it. `codes` gets a bit for each reason this library has to refuse what
 * zenoh-pico takes. */
static bool message(Record *r, _z_zbuf_t *z, unsigned *codes) {
    size_t from = _z_zbuf_get_rpos(z);
    _z_transport_message_t whole = {0};
    bool good = _z_transport_message_decode(&whole, z) == _Z_RES_OK;
    size_t to = _z_zbuf_get_rpos(z);
    uint8_t header = _z_zbuf_get(z, from);
    if (!good) {
        return false;
    }
    _z_t_msg_clear(&whole);

    /* The same bytes with the flag for extensions off, then the extensions. */
    _z_zbuf_set_rpos(z, from + 1);
    uint8_t bare = header & (uint8_t)~_Z_FLAG_T_Z;
    uint8_t kind = _Z_MID(header);
    put_number(r, kind);
    if (kind == _Z_MID_T_INIT) {
        _z_t_msg_init_t m;
        good = _z_init_decode(&m, z, bare) == _Z_RES_OK;
        put_number(r, header & _Z_FLAG_T_INIT_A);
        put_number(r, m._version);
        put_number(r, m._whatami);
        put(r, m._zid.id, sizeof m._zid.id);
        put_number(r, m._seq_num_res);
        put_number(r, m._req_id_res);
        put_number(r, m._batch_size);
        put_slice(r, &m._cookie);
        *codes |= m._whatami == 8 ? 1u << BAD_ROLE : 0;
        *codes |= _z_id_check(m._zid) ? 0 : 1u << ZERO_ID;
        *codes |= m._cookie.len > LONGEST ? 1u << TOO_LONG : 0;
        _z_t_msg_init_clear(&m);
    } else if (kind == _Z_MID_T_OPEN) {
        _z_t_msg_open_t m;
        good = _z_open_decode(&m, z, bare) == _Z_RES_OK;
        put_number(r, header & (_Z_FLAG_T_OPEN_A | _Z_FLAG_T_OPEN_T));
        put_number(r, m._lease);
        put_number(r, m._initial_sn);
        put_slice(r, &m._cookie);
        _z_t_msg_open_clear(&m);
    } else if (kind == _Z_MID_T_CLOSE) {
        _z_t_msg_close_t m;
        good = _z_close_decode(&m, z, bare) == _Z_RES_OK;
        put_number(r, header & _Z_FLAG_T_CLOSE_S);
        put_number(r, m._reason);
    }
    if (good && (header & _Z_FLAG_T_Z) != 0) {
        good = extensions(r, z, codes);
    }
    if (!good || _z_zbuf_get_rpos(z) != to) {
        fprintf(stderr, "pico-judge: zenoh-pico's two readings of one message differ\n");
        exit(3);
    }
    return true;
}

/* A batch's messages onto `r`, as far as zenoh-pico and this library mean the same. */
static Stop batch(Record *r, const uint8_t *bytes, size_t n, unsigned *codes) {
    _z_zbuf_t z = _z_slice_as_zbuf(_z_slice_alias_buf(bytes, n));
    while (_z_zbuf_can_read(&z)) {
        uint8_t header = _z_zbuf_get(&z, _z_zbuf_get_rpos(&z));
        uint8_t kind = _Z_MID(header);
        if (kind == 0 || (5 <= kind && kind <= 7) || 25 <= kind) {
            return ELSEWHERE;
        }
        if (kind == _Z_MID_T_CLOSE && (header & _Z_FLAG_T_Z) != 0) {
            return CLOSE_EXTENSIONS;
        }
        if (!message(r, &z, codes)) {
            return REFUSED;
        }
        if (*codes != 0) {
            return TAKEN_THERE_ONLY;
        }
    }
    return END;
}

enum { ACCEPTED, LONG, REFUSED_BY_BOTH, UNREAD, CLOSES, TAKEN, SECTIONS };
static const char *const names[SECTIONS] = {"accepted",
                                            "accepted, too long to write",
                                            "refused",
                                            "not read here",
                                            "extensions after a Close, which zenoh-pico does not read",
                                            "taken by zenoh-pico and refused here"};

/* The section the answer counts in; `why` is set when it is wrong. */
static int judge(const uint8_t *in, size_t n, const uint8_t *answer, size_t m, const char **why) {
    static Record read, again;
    read.len = again.len = 0;
    uint8_t accepts = answer[0], writes = answer[1];
    unsigned codes = 0;
    *why = NULL;
    switch (batch(&read, in, n, &codes)) {
        case ELSEWHERE:
            *why = accepts == NOT_READ_HERE ? NULL : "not refused here as a kind it does not read";
            return UNREAD;
        case CLOSE_EXTENSIONS:
            return CLOSES;
        case TAKEN_THERE_ONLY:
            *why = accepts < 32 && (codes >> accepts & 1) != 0 ? NULL : "not refused here for its own reason";
            return TAKEN;
        case REFUSED:
            *why = accepts != 0 ? NULL : "accepted here";
            return REFUSED_BY_BOTH;
        case END:
            break;
    }
    if (n == 0) {
        *why = accepts != 0 ? NULL : "an empty batch accepted here";
        return REFUSED_BY_BOTH;
    }
    if (accepts != 0) {
        *why = "refused here";
        return ACCEPTED;
    }
    if (writes == TOO_LONG && n > LONGEST) {
        return LONG;
    }
    if (writes != 0) {
        *why = "not written here";
        return ACCEPTED;
    }
    if (batch(&again, answer + 2, m - 2, &codes) != END) {
        *why = "what was written is refused";
    } else if (read.len != again.len || memcmp(read.at, again.at, read.len) != 0) {
        *why = "written as another message";
    }
    return ACCEPTED;
}

typedef struct {
    uint8_t *at;
    size_t len;
} File;

static File load(const char *path) {
    FILE *f = fopen(path, "rb");
    File out = {NULL, 0};
    if (f == NULL || fseek(f, 0, SEEK_END) != 0) {
        exit(3);
    }
    out.len = (size_t)ftell(f);
    rewind(f);
    out.at = malloc(out.len + 1);
    if (out.at == NULL || fread(out.at, 1, out.len, f) != out.len) {
        exit(3);
    }
    fclose(f);
    return out;
}

/* The next record of `f` from `*at`: its bytes and their number, or NULL at the end. */
static const uint8_t *record(const File *f, size_t *at, size_t *n) {
    if (f->len - *at < 4) {
        return NULL;
    }
    const uint8_t *p = f->at + *at;
    *n = p[0] | (size_t)p[1] << 8 | (size_t)p[2] << 16 | (size_t)p[3] << 24;
    if (f->len - *at - 4 < *n) {
        return NULL;
    }
    *at += 4 + *n;
    return p + 4;
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "pico-judge BATCHES ANSWERS SECTIONS\n");
        return 2;
    }
    File batches = load(argv[1]), answers = load(argv[2]);
    size_t b = 0, a = 0, n, m, passed[SECTIONS] = {0}, total[SECTIONS] = {0}, faults = 0;
    const uint8_t *in, *out;
    while ((in = record(&batches, &b, &n)) != NULL) {
        const char *why;
        if ((out = record(&answers, &a, &m)) == NULL || m < 2) {
            printf("an answer is missing\n");
            return 1;
        }
        int s = judge(in, n, out, m, &why);
        total[s]++;
        passed[s] += why == NULL;
        if (why != NULL && ++faults <= 40) {
            printf("FAULT zenoh-pico: %s; %s (codes %u, %u)\n  ", names[s], why, out[0], out[1]);
            for (size_t i = 0; i < n && i < 120; i++) {
                printf("%02x", in[i]);
            }
            printf("\n  ");
            for (size_t i = 2; i < m && i < 122; i++) {
                printf("%02x", out[i]);
            }
            printf("\n");
        }
    }
    FILE *f = fopen(argv[3], "w");
    if (f == NULL) {
        return 3;
    }
    fprintf(f, "{");
    for (int s = 0, some = 0; s < SECTIONS; s++) {
        if (total[s] == 0) {
            continue;
        }
        /* What is only recognised, and not compared, is skipped; an answer wrong even so is a fault. */
        bool skipped = s >= UNREAD;
        if (!skipped || passed[s] != 0) {
            fprintf(f, skipped ? "%s\"%s\": {\"skipped\": %zu}" : "%s\"%s\": {\"passed\": %zu, \"total\": %zu}",
                    some++ ? ", " : "", names[s], passed[s], total[s]);
        }
        if (skipped && passed[s] != total[s]) {
            fprintf(f, "%s\"%s, answered wrongly\": {\"passed\": 0, \"total\": %zu}", some++ ? ", " : "", names[s],
                    total[s] - passed[s]);
        }
    }
    fprintf(f, "}\n");
    fclose(f);
    printf("zenoh-pico: %zu faults\n", faults);
    return faults != 0 || a != answers.len || b != batches.len;
}
