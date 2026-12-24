// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

namespace d2d::client {

struct TitleVersionBox {
    int x, bottom, width, height;
    int font;
    int alignment;
    std::string_view text;
};

// FUN_004336c0 adds record 0x115 after the title buttons.
inline constexpr TitleVersionBox title_version_box() {
    return { 0, 599, 200, 40, 16, 2, "v 1.14d" };
}

// The trademark screen goes to the title by itself (record 3's timer): both times in whole seconds, over 9 apart.
inline constexpr bool trademark_done(std::uint32_t start_ms, std::uint32_t now_ms) {
    return now_ms / 1000 - start_ms / 1000 > 9;
}

// Its first line (FUN_0042fb20): the first `year` made "2000 - 2016".
inline std::string trademark_years(std::string line, std::string_view year) {
    if (const auto found = line.find(year); found != std::string::npos) line.replace(found, year.size(), "2000 - 2016");
    return line;
}

// FUN_004336c0 selects records 9..0xc for classic and 0x10..0x13 for LoD.
inline constexpr std::array<int, 4> title_primary_bottoms(bool expansion) {
    return expansion ? std::array{ 324, 366, 391, 433 }
                     : std::array{ 224, 266, 291, 333 };
}

// FUN_00514990's next frontend track, 0..7, marked played. All played:
// the flags clear (FUN_00514860). `restart` (FUN_005148f0 turning the
// playlist on: launch, back from a game) clears them too and picks track
// 0 (0x514a21), introedit / common\options; else `roll` % 8, stepping
// past played tracks.
inline constexpr int frontend_track(std::array<bool, 8>& played, bool& restart, int roll) {
    bool all = true;
    for (const bool done : played) all = all && done;
    if (all || restart) played.fill(false);
    int pick = restart ? 0 : roll % 8;
    restart = false;
    while (played[std::size_t(pick)]) pick = (pick + 1) % 8;
    played[std::size_t(pick)] = true;
    return pick;
}

// LAB_00435cd0 opens character creation when FUN_00430bc0 finds no save.
inline constexpr bool title_single_player_creates(bool has_saves) {
    return !has_saves;
}

// The endgame screen (FUN_0044e770): its background's cel count, endgame's
// 8 or endgame2's 12 (LoD).
inline constexpr int endgame_cels(bool expansion) { return expansion ? 12 : 8; }

// Cel `cel`'s left and the row under it (FUN_004f6480's y) on a width x
// height screen.
struct EndgameCel { int left, bottom; };
inline constexpr EndgameCel endgame_cel(bool expansion, int cel, int width, int height) {
    if (expansion) {
        constexpr std::array<int, 3> kBottoms{ 256, 512, 600 };
        return { (cel % 4) * 256, kBottoms[std::size_t(cel / 4) % kBottoms.size()] };
    }
    const std::array<EndgameCel, 8> classic{ { { 0, 256 }, { 256, 256 }, { 0, height - 1 }, { 256, height - 1 },
        { width / 2, 256 }, { width / 2 + 256, 256 }, { width / 2, height }, { width / 2 + 256, height } } };
    return classic[std::size_t(cel) % classic.size()];
}

// Its font42 baselines (FUN_0044d3e0, FUN_0044e5a0): string 0x13ea, 0x13eb
// (0: not drawn), the name, 0x13ec, the title and name.
struct EndgameBaselines { int heading, second, name, known_as, title; };
inline constexpr EndgameBaselines endgame_baselines(bool expansion) {
    return expansion ? EndgameBaselines{ 100, 0, 0xbb, 0x110, 0x165 } : EndgameBaselines{ 0x3e, 0x6b, 0xbb, 0xe8, 0x115 };
}

}  // namespace d2d::client
