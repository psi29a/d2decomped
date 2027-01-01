// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A LAN joiner reads the times in the host's View onto its own clock (issue #1456): left on the host's, a mode that
// "starts" in the joiner's future wraps its age round to some 2^32 ms, which the drawing's float holds to 256 ms
// steps, and a mode that started long before plays as already over.

#include <game_clock.hpp>
#include <gamedata.hpp>
#include <replication.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

// One host View read onto a joiner's clock: each timestamp keeps its age, and an unchanged section isn't moved twice.
static void joiner_reads(std::uint32_t host_now, std::uint32_t our_now) {
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.clock_ms = host_now;
    sent.player.mode_ms = host_now - 120;
    sent.pmode_until = host_now + 300;
    sent.one_shots.push_back({ 1, host_now - 80 });
    sent.fires.push_back({ 1, 1, &game_data.afterglow, host_now - 200 });
    View::OtherPlayer other;
    other.unit.mode_ms = host_now - 40;
    sent.others.push_back(other);
    sent.npc_states.resize(1);
    sent.npc_states[0].mode_ms = 0;                       // never set: stays so

    ViewEncoder encoder;
    d2d::rules::HostClock host_clock;
    View received;
    for (std::uint32_t tick = 0; tick < 3; ++tick) {      // the same times again: only the clock's section changes
        sent.clock_ms = host_now + tick * 40;
        assert(apply_view(game_data, encode_view(game_data, sent, encoder), received, &host_clock, our_now + tick * 40));
        assert(received.player.mode_ms == our_now - 120);
        assert(received.pmode_until == our_now + 300);
        assert(received.one_shots.size() == 1 && received.one_shots[0].start == our_now - 80);
        assert(received.fires.size() == 1 && received.fires[0].born == our_now - 200);
        assert(received.others.size() == 1 && received.others[0].unit.mode_ms == our_now - 40);
        assert(received.npc_states.size() == 1 && received.npc_states[0].mode_ms == 0);
    }
    // A View 30 ms early (less delay than the offset's): a mode that just started doesn't start in our future.
    sent.clock_ms = host_now + 120;
    sent.player.mode_ms = host_now + 120;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received, &host_clock, our_now + 90));
    assert(received.player.mode_ms == our_now + 90);
}

// Both clock orders, the floor at our clock's start, and a local game's times left alone.
int main() try {
    joiner_reads(900'000, 5'000);     // a host up longer than the joiner: its times were in the joiner's future
    joiner_reads(5'000, 900'000);     // and the other way round
    // A time from before the joiner's clock began is long ago, not wrapped into its future.
    d2d::rules::HostClock host_clock;
    static_cast<void>(host_clock.follow(900'000, 1'000));
    assert(host_clock.at(100'000, 900'000, 1'000) == 1);
    assert(host_clock.at(~0U, 900'000, 1'000) == ~0U);   // a mode held till its sequence ends isn't over

    // Without a clock (a local game) the times come as sent.
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.player.mode_ms = 1234;
    ViewEncoder encoder;
    View received;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.player.mode_ms == 1234);
    std::printf("OK: a LAN joiner reads the View's times onto its own clock\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
