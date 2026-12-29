// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// The host's cues a LAN joiner's View takes (apps/d2d/session/lan_cues.hpp): a quest line given from another level's
// turn reaches the joiner once, whether their own level's turn comes later in the tick or has gone by.
#include "session/lan_cues.hpp"

#include <cues.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <stdexcept>
#include <vector>

namespace {

using Cue = d2d::game::Cues::Cue;
constexpr std::uint64_t kJoiner = 7, kOther = 8;

void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }

Cue cue(int sound, std::uint64_t unit) { Cue made; made.sound = sound; made.unit = unit; return made; }

// The sounds in `cues`, as digits.
int sounds(const std::vector<Cue>& cues) {
    int digits = 0;
    for (const auto& one : cues) digits = digits * 10 + one.sound;
    return digits;
}

}  // namespace

int main() try {
    using d2d::client::joiner_cues;
    std::vector<Cue> kept;

    // Their level's turn, then the lead's gives them a line (3); the host's publish empties the list.
    std::vector<Cue> due{ cue(1, 0), cue(2, kOther) };
    check(sounds(joiner_cues(due, 0, kJoiner, true, kept)) == 12, "their own turn's sounds");
    due.push_back(cue(3, kJoiner));
    due.push_back(cue(4, kOther));
    check(joiner_cues(due, 2, kJoiner, false, kept).empty(), "nothing sent on another level's turn");
    due.assign({ cue(5, 0) });
    check(sounds(joiner_cues(due, 0, kJoiner, true, kept)) == 35, "the line comes with their next View");

    // A second tick in the same frame: what went out isn't sent again.
    due.push_back(cue(6, kJoiner));
    check(sounds(joiner_cues(due, 1, kJoiner, true, kept)) == 6 && kept.empty(), "each once");

    // Another level's turn before theirs in the tick.
    due.assign({ cue(7, kJoiner), cue(8, 0) });
    check(joiner_cues(due, 0, kJoiner, false, kept).empty(), "an earlier turn");
    due.push_back(cue(9, 0));
    check(sounds(joiner_cues(due, 2, kJoiner, true, kept)) == 79, "the line, then their own turn's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lan_cues: %s\n", error.what());
    return 1;
}
