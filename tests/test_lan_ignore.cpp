// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// A d2d LAN screen's ignore list (session/lan_ignore.hpp): the Party screen's squelch box files the row's name
// (FUN_00479e20), so its chat stays dropped after a rejoin and a restart (FUN_0049f490), and the box off drops it.
// The list's file is in a temporary directory.
#include "session/lan_ignore.hpp"

#include <ignore_list.hpp>
#include <party_hover.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <cassert>
#include <chrono>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <string>

using d2d::rules::IgnoreList;
using d2d::rules::party_box_click;
namespace ev = d2d::game::ev;

int main() try {
    const auto dir = std::filesystem::temp_directory_path()
                   / ("d2d_lan_ignore_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    std::filesystem::create_directory(dir);
    const ev::Message line{ ev::Message::chat, "Loud", "hello" }, other{ ev::Message::chat, "Quiet", "hello" };
    {
        IgnoreList list;
        list.open(dir / "ignorelist");
        assert(!d2d::client::lan_line_ignored(list, line));
        // The other boxes (loot 1, hear 2, hostile 8) leave the list alone.
        for (const int flag : { 1, 2, 8 })
            assert(d2d::client::lan_squelch_click(list, party_box_click(flag, 0, 20), flag, "Loud") && !d2d::client::lan_line_ignored(list, line));
        assert(d2d::client::lan_squelch_click(list, party_box_click(4, 0, 20), 4, "Loud"));
        assert(d2d::client::lan_line_ignored(list, line) && !d2d::client::lan_line_ignored(list, other));
        // Its 0x5a notices are not chat.
        assert(!d2d::client::lan_line_ignored(list, { ev::Message::left, "Loud", {} }));
    }
    IgnoreList again;                                       // the next game: the rejoined player's row has no flags
    again.open(dir / "ignorelist");
    assert(d2d::client::lan_line_ignored(again, line));
    // Its box starts off, so one click on lists it again and one off drops it.
    assert(d2d::client::lan_squelch_click(again, party_box_click(4, 0, 20), 4, "Loud") && d2d::client::lan_line_ignored(again, line));
    assert(d2d::client::lan_squelch_click(again, party_box_click(4, 4, 20), 4, "Loud") && !d2d::client::lan_line_ignored(again, line));
    IgnoreList last;
    last.open(dir / "ignorelist");
    assert(!d2d::client::lan_line_ignored(last, line));
    std::filesystem::remove_all(dir);
    std::printf("OK: a squelched name stays dropped across games until the box goes off\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
