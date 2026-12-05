// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Charge's do (FUN_005cf900, rules/combat/charge.hpp) against stock 1.14d's, run by tools/emu/charge_do.py: the run
// going on (a do every frame, row 0 again after 7), in reach (row 8, the attack's do a frame on), its path ended (a
// pick within 3 in reach is the target, but no do is left to strike it), and the attack (row 7, bit 0x40, the strike
// gated by FUN_00622c40). No game data needed at runtime.
#include <charge.hpp>

#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <utility>

namespace {

constexpr std::pair<const char*, const char*> kCases[] = {
#include "charge_do_cases.inc"
};

constexpr int kSequenceRows = 15;   // the oracle's sequence 4: 8 RN rows, 7 A1

// One case line in the oracle's order; the answer in its order. The sequence's rows at rate 256 are its frames.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int monster = 0, flags = 0, found = 0, reach = 0, since = 0, pick = 0, pick_reach = 0;
    fields >> monster >> flags >> found >> reach >> since >> pick >> pick_reach;
    d2d::rules::ChargeSeen seen;
    seen.monster = monster == 1;
    seen.running = (flags & 1) != 0;
    seen.path_ended = (flags & 2) != 0;
    seen.target_found = found != 0;
    seen.target_in_reach = reach != 0;
    seen.since = since;
    seen.pick_found = pick != 0;
    seen.pick_in_reach = pick_reach != 0;
    const auto done = d2d::rules::charge_do(seen);
    const int row = done.row >= 0 ? done.row : since;
    const char strike = done.strike == d2d::rules::ChargeStrike::kTarget ? 't' : done.strike == d2d::rules::ChargeStrike::kPick ? 'p' : '-';
    std::ostringstream out;
    out << (done.running ? 1 : 0) << ' ' << row << ' ' << (done.do_next_frame ? 1 : 0) << ' '
        << (done.end_next_frame ? 1 : kSequenceRows - row) << ' ' << (done.stop ? 1 : 0) << ' ' << strike << ' '
        << (done.take_pick ? 1 : done.clear_target ? 0 : 2) << ' ' << (done.no_more_do ? 1 : 0) << ' ' << (done.done ? 1 : 0) << ' '
        << done.reach_extra;
    return out.str();
}

}  // namespace

int main() try {
    int bad = 0;
    for (const auto& [line, want] : kCases) {
        const auto got = answer(line);
        if (got == want) continue;
        if (++bad <= 10) std::printf("FUN_005cf900 differs: %s\n  game.exe %s\n  d2d      %s\n", line, want, got.c_str());
    }
    if (bad != 0) {
        std::printf("FAIL: %d of %zu cases\n", bad, std::size(kCases));
        return 1;
    }
    std::printf("OK: Charge's do matches game.exe in %zu cases\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_do: %s\n", error.what());
    return 1;
}
