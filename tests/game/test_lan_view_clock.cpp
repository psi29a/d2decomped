// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game net
// test-includes: apps/d2d
// A LAN joiner reads the times in the host's View onto its own clock (issue #1456): left on the host's, a mode that
// "starts" in the joiner's future wraps its age round to some 2^32 ms, which the drawing's float holds to 256 ms
// steps, and a mode that started long before plays as already over.

#include "session/lan_recovery.hpp"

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
    sent.others.emplace_back().unit.mode_ms = host_now - 40;
    sent.npc_states.resize(1);
    sent.npc_states[0].mode_ms = 0;                       // never set: stays so

    ViewEncoder encoder;
    d2d::rules::HostClock host_clock;
    View received;
    for (std::uint32_t tick = 0; tick < 3; ++tick) {      // the same times again: only the clock's section changes
        sent.clock_ms = host_now + tick * 40;
        const bool applied = apply_view(game_data, encode_view(game_data, sent, encoder), received, &host_clock, our_now + tick * 40);
        assert(applied);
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
    const bool early = apply_view(game_data, encode_view(game_data, sent, encoder), received, &host_clock, our_now + 90);
    assert(early);
    assert(received.player.mode_ms == our_now + 90);
}

// The two clocks drift past kResyncMs: what a delta View leaves out keeps the old map, so a whole one is asked for, and
// it puts every time on the new.
static void joiner_resyncs() {
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.clock_ms = 900'000;
    sent.pmode_until = 900'300;
    ViewEncoder encoder;
    d2d::rules::HostClock host_clock;
    View received;
    const auto show = [&](std::uint32_t our_now) {   // whether the joiner asks for a whole View
        const auto before = host_clock;
        const auto bytes = encode_view(game_data, sent, encoder);
        const bool applied = apply_view(game_data, bytes, received, &host_clock, our_now);
        assert(applied);
        return d2d::client::lan_times_stale(before, host_clock, bytes);
    };
    const bool first = show(5'000);                       // whole, and the first: nothing older
    assert(!first && received.pmode_until == 5'300);
    sent.clock_ms += 40;
    const bool steady = show(5'140);                      // late, within kResyncMs
    assert(!steady);
    sent.clock_ms += 40;
    const bool moved = show(5'580);
    assert(moved && received.pmode_until == 5'300);       // the section it's in didn't change
    encoder.reset();                                      // the host's answer
    sent.clock_ms += 40;
    const bool whole = show(5'620);
    assert(!whole && received.pmode_until == 5'800);
}

// Both clock orders, the floor at our clock's start, and a local game's times left alone.
int main() try {
    joiner_reads(900'000, 5'000);     // a host up longer than the joiner: its times were in the joiner's future
    joiner_reads(5'000, 900'000);     // and the other way round
    joiner_reads(0x80000100U, 0x80000100U);   // up 24.9 days: times past 2^31 ms are good ones
    joiner_reads(900'000, 0x80000100U);
    joiner_resyncs();
    // A time from before the joiner's clock began is long ago, not wrapped into its future.
    d2d::rules::HostClock host_clock;
    static_cast<void>(host_clock.follow(900'000, 1'000));
    assert(host_clock.at(100'000, 900'000, 1'000) == 1);
    assert(host_clock.at(899'000, 900'000, 1'000) == 1);   // the very start: 0 would say "none"
    assert(host_clock.at(~0U, 900'000, 1'000) == ~0U);   // a mode held till its sequence ends isn't over

    // Without a clock (a local game) the times come as sent.
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.player.mode_ms = 1234;
    ViewEncoder encoder;
    View received;
    const bool applied = apply_view(game_data, encode_view(game_data, sent, encoder), received);
    assert(applied);
    assert(received.player.mode_ms == 1234);
    std::printf("OK: a LAN joiner reads the View's times onto its own clock\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
