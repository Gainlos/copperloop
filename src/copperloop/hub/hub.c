/* Digital policy for the isolated public simulator. No MCU startup code. */
#include "hub.h"

enum { READY=1, HOST_FAULT=2, SCAN_TRIP=4, SCAN_ACK=8, SERVICE_TRIP=16, SERVICE_ACK=32 };
enum { DEFAULT_5, PENDING, BREAK, RAMP, ACTIVE, DRAIN, FAULT };
enum { HIGH=1u<<3, FIVE=1u<<4, CC1=1u<<6, CC2=1u<<7 };
enum { AUX=1, ASSIST=2, SCAN=1u<<11, SCAN_OK=1u<<12, SERVICE=1u<<13, SERVICE_OK=1u<<14 };

struct state {
    uint32_t request, write, accepted, start, dead, shed_contract;
    uint16_t current, scan_id;
    uint8_t service_id, mode, upstream, downstream, scan_trip, service_trip;
    uint8_t scanner_on, service_on;
};
static struct state s;

static unsigned cable(unsigned ma) { return ma == 5000 ? 5000 : 3000; }
static unsigned min2(unsigned a, unsigned b) { return a < b ? a : b; }
static unsigned offer(const struct hub_input *in, unsigned aux) {
    unsigned a = min2(in->upstream_grant_mA, cable(in->charger_cable_mA));
    unsigned reserve = aux ? (in->upstream_grant_mA < 500 ? 50 : 0) : 750;
    if (a <= reserve) return 0;
    a = min2(a-reserve, cable(in->host_cable_mA));
    /* Floor to 10 mA without compiler division helpers. a <= 5000. */
    return ((a * 52429u) >> 19)*10u;
}
static void release(unsigned mode) {
    s.mode=mode;
    s.accepted=0;
    s.current=0;
}
static unsigned accessories(const struct hub_input *in, unsigned qualified, unsigned fresh) {
    unsigned b=in->idr[1], status=0;
    unsigned scan_ok=(b & SCAN_OK)!=0, service_ok=(b & SERVICE_OK)!=0;
    if (s.scanner_on && !scan_ok && !s.scan_trip) {
        s.scan_trip=1;
        if (++s.scan_id==0) s.scan_id=1;
    }
    if (s.service_on && !service_ok && !s.service_trip) {
        s.service_trip=1;
        if (++s.service_id==0) s.service_id=1;
    }
    if (qualified && fresh) {
        if (s.scan_trip && scan_ok && in->acc_service_en && s.shed_contract!=s.accepted &&
            in->service_word==0xACCE0000u+s.scan_id) {
            status|=SCAN_ACK;
            s.scan_trip=0;
        }
        /* The unpowered, unloaded second outlet has a weak bias and
           divide-by-two sense on PB2. A short clamps this bias to ground. */
        if (s.service_trip && !s.scan_trip && service_ok && in->acc2_service_en &&
            in->adc[10]>=48 && in->adc[10]<=320 &&
            in->service_word==0xACCF0000u+s.service_id) {
            status|=SERVICE_ACK;
            s.service_trip=0;
        }
    }
    s.scanner_on=qualified && in->acc_service_en && !s.scan_trip && s.shed_contract!=s.accepted;
    s.service_on=qualified && in->acc2_service_en && !s.scan_trip && !s.service_trip;
    return status | (s.scan_trip?SCAN_TRIP:0) | (s.service_trip?SERVICE_TRIP:0)
        | ((unsigned)s.service_id<<8);
}

void hub_step(const struct hub_input *in, struct hub_output *out) {
    unsigned t=in->time_us, a=0, b=0;
    unsigned changed=(s.upstream && s.upstream!=in->charger_cc)
        || (s.downstream && s.downstream!=in->host_cc);
    unsigned attached=in->charger_cc && in->charger_cc<=2 && in->host_cc && in->host_cc<=2;
    unsigned fresh=in->service_write_seq>s.write;
    unsigned next=in->request_seq>s.request;
    if (fresh) s.write=in->service_write_seq;
    if (next) s.request=in->request_seq;
    s.upstream=in->charger_cc;
    s.downstream=in->host_cc;

    /* ADC0/1 via 100k:15k, ADC2 via 10k:10k. Nominal 3.30 V reference. */
    unsigned aux=(in->idr[1]&AUX) && in->adc[2]>=2947 && in->adc[2]<=3258;
    unsigned granted=in->upstream_ready && in->adc[0]>=3075 && in->adc[0]<=3399;
    unsigned good=in->adc[1]>=3075 && in->adc[1]<=3399;
    unsigned off=!attached || changed || in->reset_req;
    unsigned live=granted && !off && !in->ext_fault ? offer(in,aux) : 0;
    if (!aux && s.scanner_on) s.shed_contract=s.accepted;
    if (off) release(DRAIN);
    else if (in->ext_fault) release(FAULT);
    else if (s.current>live) release(DRAIN);
    else if (s.mode==DRAIN && in->adc[1]<=129) release(DEFAULT_5);

    if (!off && !in->ext_fault && s.mode!=DRAIN && next &&
        in->host_permission && in->host_request_mA && in->host_request_mA<=live) {
        s.mode=PENDING;
        s.accepted=in->request_seq;
        s.current=in->host_request_mA;
        s.start=t;
    }
    if (s.mode==PENDING) {
        if (t-s.start>3000u) release(DEFAULT_5);
        else if (in->accept_tx_done==s.accepted &&
                 in->accept_tx_eop_us-s.start<=t-s.start) {
            s.dead=t;
            s.mode=BREAK;
        }
    }
    if (s.mode==BREAK && t-s.dead>=150u) s.mode=RAMP;
    if (s.mode==RAMP) {
        /* A sample from before this frame's HIGH command can be residual charge. */
        if (t-s.dead>=200u && good && (in->idr[0]&(1u<<5))) s.mode=ACTIVE;
        else if (t-s.dead>20000u || in->adc[1]>3399) release(FAULT);
    }
    if (s.mode==ACTIVE && (!good || !(in->idr[0]&(1u<<5)))) release(FAULT);

    if (s.mode!=DRAIN && s.mode!=FAULT) {
        if ((s.mode==DEFAULT_5 || s.mode==PENDING) && in->adc[1]<=890)
            a|=FIVE;
        if (s.mode==ACTIVE || s.mode==RAMP) a|=HIGH;
        a|=in->host_cc==1 ? CC2 : CC1;
        if (s.mode==ACTIVE && aux && s.current>4250) b|=ASSIST;
    }
    unsigned status=accessories(in, s.mode==ACTIVE && aux, fresh);
    if (s.scanner_on) b|=SCAN;
    if (s.service_on) b|=SERVICE;
    for (unsigned i=0;i<6;i++) out->odr[i]=out->odr_mask[i]=0;
    out->challenge=in->challenge;
    out->odr_mask[0]=HIGH|FIVE|CC1|CC2;
    out->odr_mask[1]=ASSIST|SCAN|SERVICE;
    out->odr[0]=a;
    out->odr[1]=b;
    out->offer_mA=live;
    out->accepted_mA=s.current;
    out->accepted_seq=s.accepted;
    out->confirmed_seq=s.mode==PENDING ? 0 : s.accepted;
    out->ready_seq=s.mode==ACTIVE ? s.accepted : 0;
    out->acc_trip_id=s.scan_id;
    out->status=status | (s.mode==ACTIVE ? READY : 0) | (s.mode==FAULT ? HOST_FAULT : 0);
}
