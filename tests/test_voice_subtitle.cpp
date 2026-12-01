// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The voice subtitles of languages 6, 7 and 9 (FUN_004a0200, rules::voice_subtitle): a class line's
// string id by the player's class, a monster line's by the six-row table, nothing otherwise.
// tools/emu/voice_subtitle.py runs game.exe's FUN_004a0200 against the same tables.
#include <voice_subtitle.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using d2d::rules::voice_subtitle;

int main() try {
    // amazon_chat_a_1 (2937) and the Sorceress's (3093) are each class's third row: 1072.
    assert(voice_subtitle(6, 0, 0, 2937) == 1072);
    assert(voice_subtitle(7, 0, 2, 3093) == 1072 && voice_subtitle(9, 0, 2, 3093) == 1072);
    // A class's row isn't another class's: the Amazon's sound on a Sorceress has no row.
    assert(!voice_subtitle(6, 0, 2, 2937));
    // Each class's last rows: the Amazon's 3011 is 22035, the Druid's (class 5) 3479 is 22037.
    assert(voice_subtitle(6, 0, 0, 3011) == 22035 && voice_subtitle(6, 0, 5, 3479) == 22037);
    // The monster lines (0x723750).
    assert(voice_subtitle(6, 1, 0, 4615) == 22697 && voice_subtitle(6, 1, 0, 4625) == 22698 && voice_subtitle(6, 1, 0, 4619) == 1087);
    assert(!voice_subtitle(6, 1, 0, 4614) && !voice_subtitle(6, 1, 0, 2937));
    // Only languages 6, 7 and 9; only players and monsters; only sounds 0xb76..0x1230; only classes 0..6.
    for (const int language : { 0, 1, 5, 8, 10, 11, 12, 13 }) assert(!voice_subtitle(language, 0, 0, 2937));
    assert(!voice_subtitle(6, 2, 0, 4615) && !voice_subtitle(6, 3, 0, 2937));
    assert(!voice_subtitle(6, 0, 0, 0xb75) && !voice_subtitle(6, 1, 0, 0x1231));
    assert(!voice_subtitle(6, 0, -1, 2937) && !voice_subtitle(6, 0, 7, 2937));
    std::printf("test_voice_subtitle: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_voice_subtitle: %s\n", error.what());
    return 1;
}
