// SPDX-License-Identifier: Apache-2.0
// One RC queue and protection domain per grant. No connection data goes to a log.
#include <infiniband/verbs.h>
#include <errno.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/random.h>

enum { AREAS = 5, CHUNK = 65536 };
struct endpoint {
    uint8_t gid[16];
    uint32_t qpn, psn;
    uint64_t base[AREAS], size[AREAS];
    uint32_t key[AREAS], version;
};
_Static_assert(sizeof(struct endpoint) == 128, "endpoint layout");
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "encode the endpoint fields before using a big endian host"
#endif

struct card {
    struct ibv_context *ctx;
    struct ibv_pd *pd;
    struct ibv_cq *cq;
    struct ibv_comp_channel *events;
    struct ibv_qp *qp;
    struct ibv_mr *mr[AREAS], *local;
    void *map[AREAS];
    uint8_t port, index;
    uint64_t next;
    struct endpoint here, peer;
    unsigned char buf[CHUNK];
};

const char *card_device(const struct card *c) {
    return ibv_get_device_name(c->ctx->device);
}

int card_revoke(struct card *c) {
    int rc = 0;
    for (int i = 0; i < AREAS; i++) {
        if (!c->mr[i]) continue;
        int err = ibv_dereg_mr(c->mr[i]);
        if (err) rc = err;
        else c->mr[i] = NULL;
    }
    return rc;
}

// Keep the mappings and the in-struct staging buffer while either is registered.
int card_drop(struct card *c) {
    if (!c) return 0;
    if (c->qp) {
        int rc = ibv_destroy_qp(c->qp);
        if (rc) return rc;
        c->qp = NULL;
    }
    int rc = card_revoke(c);
    if (rc) return rc;
    if (c->local && (rc = ibv_dereg_mr(c->local))) return rc;
    if (c->cq) ibv_destroy_cq(c->cq);
    if (c->events) ibv_destroy_comp_channel(c->events);
    if (c->pd) ibv_dealloc_pd(c->pd);
    if (c->ctx) ibv_close_device(c->ctx);
    for (int i = 0; i < AREAS; i++)
        if (c->map[i] && c->map[i] != MAP_FAILED) munmap(c->map[i], c->here.size[i]);
    free(c);
    return 0;
}

static int select_port(struct card *c, const uint8_t ip[4]) {
    int n = 0;
    struct ibv_device **list = ibv_get_device_list(&n);
    if (!list) return ENODEV;
    uint8_t wanted[16] = {[10]=255,[11]=255};
    memcpy(wanted + 12, ip, 4);
    for (int i = 0; i < n; i++) {
        struct ibv_context *ctx = ibv_open_device(list[i]);
        if (!ctx) continue;
        struct ibv_device_attr dev;
        if (!ibv_query_device(ctx, &dev)) {
            for (int p = 1; p <= dev.phys_port_cnt; p++) {
                struct ibv_port_attr a;
                if (ibv_query_port(ctx, p, &a) || a.state != IBV_PORT_ACTIVE) continue;
                for (int g = 0; g < a.gid_tbl_len && g <= UINT8_MAX; g++) {
                    struct ibv_gid_entry entry = {0};
                    if (ibv_query_gid_ex(ctx, p, g, &entry, 0) ||
                        entry.gid_type != IBV_GID_TYPE_ROCE_V2 ||
                        memcmp(entry.gid.raw, wanted, 16)) continue;
                    c->ctx = ctx;
                    c->index = g;
                    c->port = p;
                    memcpy(c->here.gid, wanted, 16);
                    ibv_free_device_list(list);
                    return 0;
                }
            }
        }
        ibv_close_device(ctx);
    }
    ibv_free_device_list(list);
    return ENODEV;
}

// The keeper maps fixed memory, the kept disk, votes, log and saves separately.
// A reader needs only a local transfer buffer.
int card_make(struct card **out, const uint8_t ip[4], const int *files,
              const size_t *sizes, uint8_t *wire, int *failed) {
    struct card *c = calloc(1, sizeof(*c));
    if (!c) return ENOMEM;
    int rc = select_port(c, ip);
    if (rc) goto fail;
    if (!(c->pd = ibv_alloc_pd(c->ctx))) goto system_error;
    if (files) {
        for (int i = 0; i < AREAS; i++) {
            *failed = i;
            int access = IBV_ACCESS_REMOTE_READ;
            int prot = PROT_READ;
            if (i >= 2) {
                access |= IBV_ACCESS_REMOTE_WRITE | IBV_ACCESS_LOCAL_WRITE;
                prot |= PROT_WRITE;
            }
            c->here.size[i] = sizes[i];
            c->map[i] = mmap(NULL, sizes[i], prot, MAP_SHARED, files[i], 0);
            if (c->map[i] == MAP_FAILED) goto system_error;
            c->mr[i] = ibv_reg_mr(c->pd, c->map[i], sizes[i], access);
            if (!c->mr[i]) goto system_error;
            c->here.base[i] = (uintptr_t)c->map[i];
            c->here.key[i] = c->mr[i]->rkey;
        }
        *failed = -1;
    } else {
        c->local = ibv_reg_mr(c->pd, c->buf, CHUNK, IBV_ACCESS_LOCAL_WRITE);
        if (!c->local) goto system_error;
    }
    c->events = ibv_create_comp_channel(c->ctx);
    if (!c->events) goto system_error;
    c->cq = ibv_create_cq(c->ctx, 8, NULL, c->events, 0);
    if (!c->cq || ibv_req_notify_cq(c->cq, 0)) goto system_error;
    struct ibv_qp_init_attr init = {
        .send_cq = c->cq, .recv_cq = c->cq, .qp_type = IBV_QPT_RC,
        .cap = {.max_send_wr=4, .max_recv_wr=1, .max_send_sge=1, .max_recv_sge=1}
    };
    c->qp = ibv_create_qp(c->pd, &init);
    if (!c->qp) goto system_error;
    struct ibv_qp_attr attr = {
        .qp_state=IBV_QPS_INIT, .port_num=c->port,
        .qp_access_flags=files ? (IBV_ACCESS_REMOTE_READ | IBV_ACCESS_REMOTE_WRITE) : 0
    };
    rc = ibv_modify_qp(c->qp, &attr, IBV_QP_STATE | IBV_QP_PKEY_INDEX |
                       IBV_QP_PORT | IBV_QP_ACCESS_FLAGS);
    if (rc) goto fail;
    c->here.version = 1;
    c->here.qpn = c->qp->qp_num;
    if (getrandom(&c->here.psn, 4, 0) != 4) goto system_error;
    c->here.psn &= 0xffffff;
    memcpy(wire, &c->here, sizeof(c->here));
    *out = c;
    return 0;
system_error:
    rc = errno ? errno : EIO;
fail:
    {
        int cleanup = card_drop(c);
        if (cleanup) {
            *out = c;
            return cleanup;
        }
        return rc;
    }
}

int card_pair(struct card *c, const uint8_t *wire, const size_t *sizes) {
    memcpy(&c->peer, wire, sizeof(c->peer));
    const struct endpoint *peer = &c->peer;
    if (peer->version != 1 || !peer->qpn || peer->psn > 0xffffff) return EINVAL;
    for (int i=0; i<AREAS; i++)
        if (peer->size[i] != (c->local ? sizes[i] : 0)) return EINVAL;
    struct ibv_qp_attr rtr = {
        .qp_state=IBV_QPS_RTR, .path_mtu=IBV_MTU_1024,
        .dest_qp_num=peer->qpn, .rq_psn=peer->psn,
        .max_dest_rd_atomic=1, .min_rnr_timer=12,
        .ah_attr={.is_global=1, .port_num=c->port, .grh={.sgid_index=c->index, .hop_limit=1}}
    };
    memcpy(rtr.ah_attr.grh.dgid.raw, peer->gid, 16);
    int rc=ibv_modify_qp(c->qp, &rtr, IBV_QP_STATE | IBV_QP_AV | IBV_QP_PATH_MTU |
        IBV_QP_DEST_QPN | IBV_QP_RQ_PSN | IBV_QP_MAX_DEST_RD_ATOMIC | IBV_QP_MIN_RNR_TIMER);
    if (rc) return rc;
    struct ibv_qp_attr rts = {
        .qp_state=IBV_QPS_RTS, .timeout=16, .retry_cnt=3, .rnr_retry=3,
        .sq_psn=c->here.psn, .max_rd_atomic=1
    };
    return ibv_modify_qp(c->qp,&rts,IBV_QP_STATE | IBV_QP_TIMEOUT | IBV_QP_RETRY_CNT |
        IBV_QP_RNR_RETRY | IBV_QP_SQ_PSN | IBV_QP_MAX_QP_RD_ATOMIC);
}

// One outstanding operation per queue. A failed completion retires the queue.
int card_io(struct card *c, int slot, size_t off, uint8_t *data, size_t n, int write) {
    if (!c->local || slot<0 || slot>=AREAS || !n || n>CHUNK ||
        n>c->peer.size[slot] || off>c->peer.size[slot]-n ||
        c->peer.base[slot]>UINT64_MAX-off) return EINVAL;
    if (write) memcpy(c->buf,data,n);
    struct ibv_sge sge = {.addr=(uintptr_t)c->buf, .length=n, .lkey=c->local->lkey};
    struct ibv_send_wr wr = {
        .wr_id=++c->next, .sg_list=&sge, .num_sge=1,
        .opcode=write ? IBV_WR_RDMA_WRITE : IBV_WR_RDMA_READ,
        .send_flags=IBV_SEND_SIGNALED,
        .wr.rdma={.remote_addr=c->peer.base[slot]+off,.rkey=c->peer.key[slot]}
    }, *bad;
    if (ibv_post_send(c->qp,&wr,&bad)) return EIO;
    struct pollfd p={.fd=c->events->fd, .events=POLLIN};
    if (poll(&p,1,5000)!=1 || !(p.revents & POLLIN)) return ETIMEDOUT;
    struct ibv_cq *ready;
    void *ctx;
    if (ibv_get_cq_event(c->events, &ready, &ctx)) return EIO;
    ibv_ack_cq_events(ready,1);
    if (ready != c->cq || ibv_req_notify_cq(ready,0)) return EIO;
    struct ibv_wc wc;
    if (ibv_poll_cq(ready,1,&wc)!=1 || wc.wr_id!=wr.wr_id) return EIO;
    if (wc.status==IBV_WC_REM_ACCESS_ERR) return -1;
    if (wc.status!=IBV_WC_SUCCESS || wc.opcode!=(write ? IBV_WC_RDMA_WRITE : IBV_WC_RDMA_READ)
        || (!write && wc.byte_len!=n)) return EIO;
    if (!write) memcpy(data,c->buf,n);
    return 0;
}
