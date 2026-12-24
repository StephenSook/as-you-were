// SPDX-License-Identifier: Apache-2.0
// Run with cc tests/drop.c -libverbs. Fail deregistration without a device.
#include <assert.h>
#include <infiniband/verbs.h>
#include <errno.h>
#include <stdlib.h>
#include <sys/mman.h>
static int fail, freed, unmapped;
static int deregister(struct ibv_mr *mr) {
    assert(mr != NULL);
    return fail ? EBUSY : 0;
}
static void release(void *p) {
    freed++;
    free(p);
}
static int unmap(void *p, size_t n) {
    unmapped++;
    return munmap(p, n);
}
#define ibv_dereg_mr deregister
#define free release
#define munmap unmap
#include "../c/verbs.c"

int main(void) {
    for (int local = 0; local <= 1; local++) {
        struct card *c = calloc(1, sizeof(*c));
        struct ibv_mr mr = {0};
        assert(c);
        if (local) {
            c->local = &mr;
        } else {
            c->mr[0] = &mr;
            c->here.size[0] = 4096;
            c->map[0] = mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
            assert(c->map[0] != MAP_FAILED);
        }
        freed = unmapped = 0;
        fail = 1;
        assert(card_drop(c) == EBUSY);
        assert(!unmapped && !freed && "released a registered region");
        assert((local ? c->local : c->mr[0]) == &mr);
        fail = 0;
        assert(card_drop(c) == 0);
        assert(freed == 1 && unmapped == !local);
    }
}
