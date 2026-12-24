// SPDX-License-Identifier: Apache-2.0
// Device-free control. Only the deregistration call is replaced.
#include <assert.h>
#include <infiniband/verbs.h>
#include <stdlib.h>
static unsigned live[4];
static int deregister(struct ibv_mr *mr) {
    assert(mr->rkey < 4 && live[mr->rkey]);
    live[mr->rkey] = 0;
    return 0;
}
#define ibv_dereg_mr deregister
#include "../c/verbs.c"

static struct card *start(struct ibv_mr *mr, unsigned key) {
    struct card *c = calloc(1, sizeof(*c));
    assert(c);
    live[key] = 1;
    mr->rkey = key;
    c->mr[2] = mr;
    return c;
}
static int write_vote(unsigned key, int *vote, int value) {
    if (!live[key]) return -1;
    *vote = value;
    return 0;
}
int main(void) {
    struct ibv_mr mr[3] = {0};
    int vote = 0;
    struct card *a = start(&mr[0], 1);
    struct card *b = start(&mr[1], 2);
    assert(!write_vote(1, &vote, 1));
    assert(!card_revoke(a));
    assert(write_vote(1, &vote, 9) && vote == 1 && "old key after Close");
    assert(!write_vote(2, &vote, 2));
    assert(!card_drop(a) && !card_drop(b));
    struct card *next = start(&mr[2], 3);
    assert(write_vote(2, &vote, 9) && vote == 2 && "old key after restart");
    assert(!write_vote(3, &vote, 3) && vote == 3);
    assert(!card_drop(next));
}
