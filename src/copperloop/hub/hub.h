/* Binary layout for the public PCBA-Bench DW-HUB-200 stepping interface.
 * Adapted from hhhhhhejia/PCBA-Bench (CC BY 4.0), interfaces/firmware.md.
 * https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench
 * https://creativecommons.org/licenses/by/4.0/ . Declarations regrouped. */
#ifndef COPPERLOOP_HUB_H
#define COPPERLOOP_HUB_H
#include <stdint.h>
#include <stddef.h>
struct hub_input {
    uint32_t time_us, challenge;
    uint16_t adc[20], idr[6];
    uint16_t upstream_grant_mA, host_request_mA, charger_cable_mA, host_cable_mA;
    uint32_t request_seq, accept_tx_done, accept_tx_eop_us, service_write_seq, service_word;
    uint8_t charger_cc, host_cc, upstream_ready, host_permission;
    uint8_t reset_req, ext_fault, acc_service_en, acc2_service_en;
};
struct hub_output {
    uint32_t challenge;
    uint16_t odr[6], odr_mask[6], offer_mA, accepted_mA;
    uint32_t accepted_seq, confirmed_seq, ready_seq;
    uint16_t acc_trip_id, status;
};
_Static_assert(sizeof(struct hub_input) == 96 && sizeof(struct hub_output) == 48, "ABI");
_Static_assert(offsetof(struct hub_input, request_seq) == 68, "sequence");
_Static_assert(offsetof(struct hub_output, status) == 46, "output");
void hub_step(const struct hub_input *, struct hub_output *);
#endif
