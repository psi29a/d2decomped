// SPDX-License-Identifier: GPL-3.0-or-later
// The intro records (word 0x2a, no log): act 1's FUN_0058fa20, act 2's
// FUN_005985d0, act 3's FUN_005b6e60, and Warriv's own FUN_0058fb80 (word 0).
#include "town_intros.hpp"

#include "quests.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <vector>

namespace d2d::rules {
namespace {

constexpr int kNoClass = 7, kPaladin = 3, kWelcomeWord = 0;

// Who greets (FUN_0058f8f0, FUN_005984c0, FUN_005b6d30; blocks 0x7361f8, 0x738d60, 0x73e850): the save's bit (0x732738)
// and the line, another for the class each has a word for. Atma (176) is in act 2's blocks but not in its switch.
// tools/emu/town_intros.py runs them.
struct Intro { int npc, bit, own_class, string, own_string; };
constexpr std::array<Intro, 18> kIntros{ {
    { 147, 1, 2, 45, 46 }, { 148, 2, 1, 11, 12 }, { 150, 3, 0, 24, 25 }, { 154, 5, 4, 36, 37 },
    { 175, 7, kNoClass, 215, 215 }, { 177, 9, 1, 285, 286 }, { 178, 10, 3, 263, 264 }, { 198, 15, kNoClass, 190, 190 },
    { 199, 16, 2, 203, 204 }, { 200, 12, 4, 230, 231 }, { 202, 11, kNoClass, 274, 274 }, { 210, 13, 0, 241, 242 },
    { 245, 18, kNoClass, 458, 458 }, { 252, 21, 0, 490, 491 }, { 254, 23, 2, 501, 502 }, { 255, 24, 3, 514, 515 },
    { 264, 27, 4, 478, 479 }, { 297, 28, kNoClass, 453, 453 },
} };

const Intro* intro_of(int npc) {
    const auto found = std::ranges::find(kIntros, npc, &Intro::npc);
    return found == kIntros.end() ? nullptr : &*found;
}

bool heard(std::uint64_t intros, const Intro& intro) { return (intros >> intro.bit & 1) != 0; }

}  // namespace

std::vector<QuestMsg> TownIntros::talk(const QuestBits& quest_bits, std::uint64_t intros, int npc, int player_class) {
    if (npc == kWarriv) {                                    // LAB_0058fad0
        if (quest::bit(quest_bits, kWelcomeWord, 0)) return {};
        return { { player_class == kPaladin ? 1 : 0, true } };
    }
    const auto* intro = intro_of(npc);
    if (!intro || heard(intros, *intro)) return {};
    return { { player_class == intro->own_class ? intro->own_string : intro->string, true } };
}

// LAB_0058fa90, LAB_0058f870, LAB_005983e0, LAB_005b6c60 -> FUN_00572360.
void TownIntros::said(QuestBits& quest_bits, std::uint64_t& intros, int npc, int string) {
    if (npc == kWarriv && (string == 0 || string == 1)) quest::set(quest_bits, kWelcomeWord, 0);
    const auto* intro = intro_of(npc);
    if (intro && (string == intro->string || string == intro->own_string)) intros |= std::uint64_t{ 1 } << intro->bit;
}

// FUN_0058fb50, FUN_0058f9c0, FUN_005b6e30; act 2 has none (0x5985c0).
bool TownIntros::alert(const QuestBits& quest_bits, std::uint64_t intros, int npc) {
    if (npc == kWarriv) return !quest::bit(quest_bits, kWelcomeWord, 0);
    if (npc == kAkara) return !quest::bit(quest_bits, 1, 0) && !heard(intros, *intro_of(npc));
    return npc == kCain && !heard(intros, *intro_of(npc));
}

}  // namespace d2d::rules
