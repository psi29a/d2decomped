// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// The game's autosave (apps/d2d/session/autosave.hpp) on the frames game.exe's own server frame saved on,
// and d2d's retry of a trade's save (OwedSave).
#include "session/autosave.hpp"

#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <stdexcept>
#include <string>

namespace {

struct Case { std::uint32_t frame; bool saved; };

constexpr Case kCases[] = {
#include "autosave_frames_cases.inc"
};

}  // namespace

int main() try {
    using d2d::client::autosave_due;
    int saves = 0;
    for (const auto& [frame, saved] : kCases) {
        if (autosave_due(frame - 1, frame) != saved) throw std::runtime_error("frame " + std::to_string(frame));
        saves += saved ? 1 : 0;
    }
    if (saves == 0) throw std::runtime_error("no case saves");
    // A tick of several frames saves once if one of them does; a new game's first frame doesn't.
    if (!autosave_due(0x1ffe, 0x2001) || autosave_due(0x2000, 0x2004) || autosave_due(5, 5) || autosave_due(0, 1))
        throw std::runtime_error("a tick of several frames");
    // A trade's save: due at once, every kSaveRetryMs while it fails, and no more once one is written.
    d2d::client::OwedSave save;
    if (save.due(1000)) throw std::runtime_error("a save owed with no trade");
    save.owe();
    const bool at_once = save.due(1000);
    save.attempted(false, 1000);
    if (!at_once || save.due(1000 + d2d::client::kSaveRetryMs - 1) || !save.due(1000 + d2d::client::kSaveRetryMs)) throw std::runtime_error("a failed save's next try");
    save.owe();                                                  // another trade before it: due now
    const bool again = save.due(1001);
    save.attempted(true, 1001);
    if (!again || save.due(1001 + d2d::client::kSaveRetryMs)) throw std::runtime_error("a written save");
    std::printf("test_autosave: %zu frames, %d of them saving\n", std::size(kCases), saves);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
