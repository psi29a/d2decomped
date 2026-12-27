// SPDX-License-Identifier: GPL-3.0-or-later
// Which of the host's cues go in a LAN joiner's View (split levels: each level has its own turn in a tick).
#pragma once

#include <cues.hpp>

#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::client {

// The cues for a joiner's View at the end of a turn: with the turn's level theirs (`here`), those `kept` for them and
// the turn's own, `due` from `from` on. Away, none: the turn's cues on the joiner itself (`own`: a quest line given from
// another level's turn, World::each_in_game) are kept for their next View, since the host's publish empties `due`.
inline std::vector<game::Cues::Cue> joiner_cues(const std::vector<game::Cues::Cue>& due, std::size_t from, std::uint64_t own, bool here,
                                                std::vector<game::Cues::Cue>& kept) {
    std::vector<game::Cues::Cue> heard;
    if (here) heard = std::exchange(kept, {});
    for (std::size_t index = from; index < due.size(); ++index) {
        if (here) heard.push_back(due[index]);
        else if (due[index].unit == own) kept.push_back(due[index]);
    }
    return heard;
}

}  // namespace d2d::client
