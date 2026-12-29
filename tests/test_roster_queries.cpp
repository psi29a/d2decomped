// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game net
// test-includes: apps/d2d
// The client's party roster against game.exe's (roster_queries_cases.inc, tools/emu/roster_queries.py):
// LEAVE's and the party button's C->S 0x5e bytes (FUN_00479fc0, FUN_00479eb0), and the party portraits
// (FUN_00493b50, their bars FUN_00493a00) from a roster's records, which a player out of sight keeps. A player's
// 0x0d stop sets that life too (0x45ccc0, FUN_0047a690).
#include "panels/party.hpp"

#include <d2gs/c2s.hpp>
#include <d2gs/s2c.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

namespace {

struct ClickCase { bool leave; int state; std::uint32_t id; int after; std::string_view bytes; };
struct Member { std::uint32_t id; int cls, party, life; };
struct Drawn { std::uint32_t id; int cls, bar; };
struct PortraitCase { std::uint32_t own; std::vector<Member> records; std::vector<Drawn> drawn; };

#include "roster_queries_cases.inc"

// The packet's bytes as the oracle prints them.
std::string hex(const std::vector<std::uint8_t>& bytes) {
    constexpr std::string_view kDigits = "0123456789abcdef";
    std::string out;
    for (const auto byte : bytes) {
        out += kDigits[byte >> 4];
        out += kDigits[byte & 15];
    }
    return out;
}

// The action FUN_00479eb0 sends in a state (0, 2, 3, 4), and LEAVE's.
std::uint8_t action_of(const ClickCase& row) {
    if (row.leave) return 9;
    return row.state == 0 ? 6 : row.state == 4 ? 7 : row.state == 2 ? 8 : 9;
}

// A roster filled with the case's records shows game.exe's portraits, with its bars.
bool same_portraits(const PortraitCase& row) {
    d2d::client::PartyRoster roster;
    // join puts each new record at the head, so the list is filled from its tail.
    for (auto it = row.records.rbegin(); it != row.records.rend(); ++it) {
        auto& record = roster.join(it->id);
        record.cls = it->cls;
        record.party = it->party;
        if (!roster.member_heard(it->id, it->life, 1)) return false;
    }
    const auto shown = roster.portraits(row.own);
    if (shown.size() != row.drawn.size()) return false;
    for (std::size_t i = 0; i < shown.size(); ++i) {
        const int life = d2d::client::party_portrait_life(shown[i]->life);
        const int bar = life < 0 ? -1 : life * 0x2e / 100;           // the bar's width, as draw.cpp's fill_bar
        if (shown[i]->id != row.drawn[i].id || shown[i]->cls != row.drawn[i].cls || bar != row.drawn[i].bar) return false;
    }
    return true;
}

// A 0x0d for player 9 with the life byte 0x28 puts 0x28 on its record; one for a monster doesn't.
bool stop_sets_life() {
    d2d::client::PartyRoster roster;
    roster.join(9).life = 90;
    for (const std::uint8_t type : { std::uint8_t{ 1 }, std::uint8_t{ 0 } }) {
        const std::vector<std::uint8_t> packet{ 0x0d, type, 9, 0, 0, 0, 0x13, 1, 0, 2, 0, 3, 0x28 };
        const auto stop = d2d::net::d2gs::s2c::unit_command(packet);
        if (!stop) return false;
        if (stop->party_life) roster.life_heard(stop->party_life->first, stop->party_life->second);
        if (roster.find(9)->life != (type == 0 ? 0x28 : 90)) return false;
    }
    return true;
}

}  // namespace

// Every frozen click and portrait case, then the no-record and 0x0d paths.
int main() try {
    int checked = 0;
    for (const auto& row : kClicks) {
        if (hex(d2d::net::d2gs::c2s::party(action_of(row), row.id)) != row.bytes) {
            std::fprintf(stderr, "click state %d: bytes differ from game.exe\n", row.state);
            return 1;
        }
        ++checked;
    }
    for (const auto& row : kPortraits) {
        if (!same_portraits(row)) {
            std::fprintf(stderr, "portrait case %d differs from game.exe\n", checked);
            return 1;
        }
        ++checked;
    }
    d2d::client::PartyRoster roster;
    if (roster.member_heard(7, 50, 1)) return 1;                     // FUN_0047a0d0 with no record: nothing
    if (!stop_sets_life()) return 1;
    std::printf("test_roster_queries: %d cases\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_roster_queries: %s\n", error.what());
    return 1;
}
