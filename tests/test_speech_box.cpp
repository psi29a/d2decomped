// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What cuts an NPC's speech (FUN_004a1770, FUN_004a17d0, FUN_004a1870) and the NPCSpeech option (FUN_0047cef0).
#include <speech_box.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::speech_option;
    using d2d::rules::speech_skip_key;
    using d2d::rules::speech_skips;
    assert(!speech_skips(99, false) && speech_skips(100, false) && !speech_skips(5000, true));
    constexpr unsigned kEscape = 27, kTab = 9, kShift = 0x400000e1, kF1 = 0x4000003a;
    assert(speech_skip_key(kEscape, 0xffff) && speech_skip_key('a', kTab) && !speech_skip_key(kTab, kTab) && speech_skip_key(kTab, 0xffff));
    assert(!speech_skip_key(kShift, 0xffff) && !speech_skip_key(kF1, 0xffff) && !speech_skip_key(0x7f, 0xffff) && !speech_skip_key(0, 0xffff));
    assert(speech_option(0).voice && !speech_option(0).text && !speech_option(1).voice && speech_option(1).text && speech_option(2).voice && speech_option(2).text);
    std::puts("test_speech_box: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_speech_box: %s\n", error.what());
    return 1;
}
