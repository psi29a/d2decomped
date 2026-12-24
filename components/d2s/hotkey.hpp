// SPDX-License-Identifier: GPL-3.0-or-later
// The words a save keeps a skill in: the 16 hotkeys and the four hands (FUN_00568dc0 writes them, FUN_00569ec0 reads them):
// the skill, bit 15 for the left button, and over it the place in the save's item list, from 1, of the item whose charges
// it casts (0: the character's own skill). tools/emu/golem_hotkey_save.py runs both.
#pragma once

#include "d2s.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::d2s {

struct SkillPlaces {
    std::array<int, 16> hotkeys{};
    int left = 0, right = 0;
};

// Takes the places out of a loaded header's words, which then hold the skill alone. The switched hands' go unkept.
inline SkillPlaces take_places(Header& header) {
    const auto take = [](std::uint32_t& word) {
        const int place = (word & 0xffff) == 0xffff || word == 0xffffffff ? 0 : int(word >> 16);
        word &= 0xffff;
        return place;
    };
    SkillPlaces places;
    for (std::size_t slot = 0; slot < places.hotkeys.size(); ++slot) places.hotkeys[slot] = take(header.hotkeys[slot]);
    places.left = take(header.left_skill);
    places.right = take(header.right_skill);
    static_cast<void>(take(header.left_swap));     // d2d keeps no charged item for the other weapons' hands
    static_cast<void>(take(header.right_swap));
    return places;
}

inline void put_places(Header& header, const SkillPlaces& places) {
    const auto put = [](std::uint32_t& word, int place) {
        if ((word & 0xffff) != 0xffff && place > 0 && place < 0xffff) word = (word & 0xffff) | std::uint32_t(place) << 16;
    };
    for (std::size_t slot = 0; slot < places.hotkeys.size(); ++slot) put(header.hotkeys[slot], places.hotkeys[slot]);
    put(header.left_skill, places.left);
    put(header.right_skill, places.right);
}

}  // namespace d2d::d2s
