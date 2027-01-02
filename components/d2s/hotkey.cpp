// SPDX-License-Identifier: GPL-3.0-or-later
#include "d2s.hpp"
#include "hotkey.hpp"

#include <cstddef>
#include <cstdint>

namespace d2d::d2s {

SkillPlaces take_places(Header& header) {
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

void put_places(Header& header, const SkillPlaces& places) {
    const auto put = [](std::uint32_t& word, int place) {
        if ((word & 0xffff) != 0xffff && place > 0 && place < 0xffff) word = (word & 0xffff) | std::uint32_t(place) << 16;
    };
    for (std::size_t slot = 0; slot < places.hotkeys.size(); ++slot) put(header.hotkeys[slot], places.hotkeys[slot]);
    put(header.left_skill, places.left);
    put(header.right_skill, places.right);
}

}  // namespace d2d::d2s
