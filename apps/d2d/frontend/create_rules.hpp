// SPDX-License-Identifier: GPL-3.0-or-later
// What OK on the character creation screen comes to (FUN_004369f0), in its order: no room on the save folder's drive, a save by
// that name there already, hardcore's warning, else the character.
#pragma once

#include <cstdint>

namespace d2d::client {

enum class CreateAnswer : std::uint8_t { made, disk_full, name_taken, warn_hardcore };

inline constexpr std::uint64_t kLeastFree = 5000;      // bytes. game.exe's count is 32 bits wide (bugs.md 168): not here

constexpr CreateAnswer create_answer(std::uint64_t free_bytes, bool taken, bool hardcore) {
    if (free_bytes < kLeastFree) return CreateAnswer::disk_full;
    if (taken) return CreateAnswer::name_taken;
    return hardcore ? CreateAnswer::warn_hardcore : CreateAnswer::made;
}

// How far up language 9 draws the creation screen's labels: FUN_00432ef0 moves the bottoms of records 0xc9 (the name
// prompt), 0xbd and 0xca (Hardcore) and 0xd3 (Expansion Character) six pixels, and leaves their boxes.
constexpr int create_label_lift(int language) { return language == 9 ? 6 : 0; }

}  // namespace d2d::client
