// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An NPC's talker list: FUN_00572c10 (add), 00572e60 (mark), 00572f20
// (end), 00572e00 (remove), 00572da0 / 00572dc0 / 00572de0 (count, any,
// has) and 00573180 (clear) run in game.exe on one stream of operations,
// frozen from tools/emu/npc_talkers.py. Each row checks the answer, the
// list's length and its talkers and states in order (FNV-1a).

#include <npc_talkers.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int action; int talker; int inputs[6]; std::uint32_t answer; int count; std::uint32_t hash; };

constexpr Case kCases[] = {
#include "npc_talkers_cases.inc"
};
// The oracle writes 3000 rows (CASES): a cut-short regeneration fails here.
static_assert(std::size(kCases) == 3000);

std::uint32_t fnv(const d2d::rules::NpcTalkers& list) {
    std::uint32_t value = 0x811c9dc5u;
    const auto mix = [&](int field) {
        const auto word = static_cast<std::uint32_t>(field);
        for (int shift = 0; shift < 32; shift += 8) value = (value ^ ((word >> shift) & 0xffu)) * 0x01000193u;
    };
    for (const auto& talker : list.talkers) {
        mix(talker.id);
        mix(talker.state);
    }
    return value;
}

// add's inputs: the NPC's mode, FUN_00535060, FUN_00457490, class 0x92,
// FUN_00594610, FUN_00554d00 (tools/emu/npc_talkers.py).
d2d::rules::TalkGate gate_of(const Case& test) {
    const int mode = test.inputs[0];
    return { .interacting = test.inputs[5] != 0,
             .dying = mode == 0 || mode == 0xc,
             .busy = test.inputs[1] == 1,
             .talks = test.inputs[2] != 0,
             .cain_done = test.inputs[3] != 0 && test.inputs[4] != 0 };
}

}  // namespace

int main() try {
    d2d::rules::NpcTalkers list;
    for (const auto& test : kCases) {
        std::uint32_t answer = 0;
        switch (test.action) {
        case 0: answer = list.add(test.talker, gate_of(test)) == d2d::rules::Join::kept ? 1u : 0u; break;
        case 1: answer = list.mark(test.talker) ? 1u : 0u; break;
        case 2: {
            // Bit 0: the talker reset (when FUN_00554100 calls its interaction
            // one, input 0); bit 1: the gamble list freed.
            const auto ended = list.end(test.talker);
            answer = (ended.reset && test.inputs[0] == 1 ? 1u : 0u) | (ended.gambles_go ? 2u : 0u);
            break;
        }
        case 3: list.remove(test.talker); break;
        case 4: answer = static_cast<std::uint32_t>(list.count()); break;
        case 5: answer = list.any() ? 1u : 0u; break;
        case 6: answer = list.has(test.talker) ? 1u : 0u; break;
        default: answer = static_cast<std::uint32_t>(list.clear().size()); break;
        }
        const auto length = static_cast<int>(list.talkers.size());
        if (answer != test.answer || length != test.count || fnv(list) != test.hash) {
            std::fprintf(stderr, "action %d talker %d: answer %u length %d, game.exe %u %d\n", test.action, test.talker, answer, length,
                         test.answer, test.count);
            return 1;
        }
    }
    std::printf("OK: %zu talker list operations match game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_talkers: %s\n", error.what());
    return 1;
}
