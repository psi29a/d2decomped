// SPDX-License-Identifier: GPL-3.0-or-later
// Player skill sequences (Skills.txt anim SQ, seqnum 1..23): game.exe's
// table at 0x7483b8 (FUN_00663310), a 12-byte entry {frames, count,
// count} per weapon class in the table's order (FUN_006632c0 maps
// WeaponClass.txt rows through the pairs at 0x748418: hth, 1ht, 2ht, 1hs,
// 2hs, bow, xbw, stf, 1js, 1jt, 1ss, 1st, ht1, ht2), each frame 6 bytes
// {u16 0, mode, frame, direction 0, event}. Event 1 is the hit; 3 comes
// before some of Jab's and Charge's hits (Jab's dosound, FUN_004f4590). Higher
// seqnums are monsters' (MonStats, FUN_00659e30).
// The rows themselves are sequence_rows.hpp's: only sequences.cpp reads them.
// 0x6633b0, 0x6633d0, 0x6633f0: an entry's frames, count and start.
#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <string_view>

namespace d2d::rules {

struct SeqFrame { std::uint8_t mode, frame, event; };   // mode: the player mode id (A1 7, S3 15, RN 3, SC 10, ...)

// Sequence `seq`'s frames for weapon class `wclass` (a WeaponClass.txt
// code); empty when the table has none for it.
std::span<const SeqFrame> sequence(int seq, std::string_view wclass);

// A sequence of `rows` that plays over: 0 not; Charge's from its start (FUN_005cf900); Whirlwind's from row 3 at each
// strike's event (FUN_005d9580's FUN_00553dc0(3), the client's FUN_004c9320), its last row the event that sends it back.
inline constexpr int kWholeLoop = 1, kWhirlLoop = 4;   // the row gone back to, plus one
constexpr std::size_t seq_row(std::size_t frame, std::size_t rows, int loop) {
    if (loop <= 0 || rows == 0) return rows == 0 ? 0 : frame < rows ? frame : rows - 1;
    const auto back = std::size_t(loop - 1);
    const auto passes = back == 0 ? rows : rows > back + 1 ? rows - 1 - back : 1;
    return frame < back ? frame : back + (frame - back) % passes;
}

}  // namespace d2d::rules
