// SPDX-License-Identifier: GPL-3.0-or-later
// The words a save keeps a skill in: the 16 hotkeys and the four hands (FUN_00568dc0 writes them, FUN_00569ec0 reads them):
// the skill, bit 15 for the left button, and over it the place in the save's item list, from 1, of the item whose charges
// it casts (0: the character's own skill). tools/emu/golem_hotkey_save.py runs both.
#pragma once

#include "d2s.hpp"

#include <array>

namespace d2d::d2s {

struct SkillPlaces {
    std::array<int, 16> hotkeys{};
    int left = 0, right = 0;
};

// Takes the places out of a loaded header's words, which then hold the skill alone. The switched hands' go unkept.
SkillPlaces take_places(Header& header);

void put_places(Header& header, const SkillPlaces& places);

}  // namespace d2d::d2s
