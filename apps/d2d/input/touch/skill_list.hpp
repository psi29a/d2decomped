// SPDX-License-Identifier: GPL-3.0-or-later
// The skills to put on buttons, over the game: where the row, the buttons it leads to and the card are. docs/design/controller-touch.md "Skills on buttons".
#pragma once

#include "input/touch/layout.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::client::touch {

enum class ListPlace : std::uint8_t { Top, Bottom };
/** The one switch between the two. The stick comes up just above the one at the bottom. */
inline constexpr ListPlace kListPlace = ListPlace::Bottom;

struct SkillList {
    float side = 0.f, step = 0.f, lead = 0.f;                // a square, from one to the next, before the first
    Box row{}, done{}, words{}, undo{};                      // `words` tells of the last change, beside its Undo
    Box reach{};                                             // where a finger is the row's: to the screen's edges, so a slip off it walks nowhere
    Box walk{};                                              // where a thumb brings up the stick

    /** The square of the skill `index` once the row has slid by `scroll`; past its ends too. */
    [[nodiscard]] Box square(int index, float scroll) const;
    /** How far a row of `count` slides. */
    [[nodiscard]] float end(int count) const;
};
[[nodiscard]] SkillList skill_list(ListPlace place = kListPlace);

/** A place for a skill: a button, kAttackBind for the large one, and whether it's the second there; slot -1 is none. */
struct SkillPlace {
    int slot = -1;
    bool second = false;
    [[nodiscard]] bool shown() const { return slot >= 0; }
    bool operator==(const SkillPlace&) const = default;
};

/** The buttons while the list is up: each pair further apart than in the fight, the same way from the attack button. */
struct SkillPlaces {
    std::array<Box, kSkillButtons> first{}, second{};
    Box attack{};
    [[nodiscard]] const Box& box(SkillPlace place) const { return place.slot == kAttackBind ? attack : (place.second ? second : first)[std::size_t(place.slot)]; }
};
[[nodiscard]] SkillPlaces skill_places(const Layout& fight);
/** From the buttons as they are; one the player has moved under the row, or onto another, stands in the nearest free place while the list is open. */
[[nodiscard]] SkillPlaces skill_places();
/** Where a skill let go at a point lands: the place nearest for its size, within a quarter more than it. */
[[nodiscard]] SkillPlace landing(const SkillPlaces& places, float x, float y);
/** The card about the skill in hand: in one place, but beside the hand where that would cover it. */
[[nodiscard]] Box skill_card(float x, float y);

} // namespace d2d::client::touch
