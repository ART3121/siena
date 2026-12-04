#pragma once

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <type_traits>

#include "Valkaid_jet_tagger_wrapper.h"
#include "fsm_wrapper.hh"

namespace {
struct fsm_config {
    using dut_t = Valkaid_jet_tagger_wrapper;

    static constexpr size_t n_inputs = 1;
    static constexpr size_t n_outputs = 1;
    static constexpr size_t signal_sizes[] = {16, 5};

    static constexpr size_t n_reset_signals = 0;
    static constexpr size_t reset_assert_cycles = 0;

    static constexpr uint8_t sched_mask_0[] = {1};
    static constexpr uint8_t sched_mask_1[] = {1};
    static constexpr fsm_schedule_config_t signal_schedules[] = {
        {1, 1, 0, sched_mask_0},
        {1, 1, 15, sched_mask_1}
    };

    template <typename Fn> static void visit_signal(dut_t *dut, size_t signal_id, Fn &&fn) {
        switch (signal_id) {
        case 0:
            fn(dut->model_inp, std::integral_constant<size_t, 16>{}, std::integral_constant<size_t, 8>{}, std::integral_constant<bool, true>{}, std::integral_constant<int, 4>{});
            return;
        case 1:
            fn(dut->model_out, std::integral_constant<size_t, 5>{}, std::integral_constant<size_t, 11>{}, std::integral_constant<bool, true>{}, std::integral_constant<int, 4>{});
            return;
        default:
            assert(false && "Unknown FSM signal id");
        }
    }
};

using fsm_config_t = fsm_config;
}  // namespace
