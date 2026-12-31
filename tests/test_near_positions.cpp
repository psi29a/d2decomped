// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// S->C 0x16 (components/net/d2gs/near_positions.hpp): packets game.exe's host wrote, whom each lists and whom
// game.exe's client moves for it.
#include <d2gs/near_positions.hpp>
#include <d2gs/wire.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {

using namespace d2d::net::d2gs;

struct Case { const char *packet, *listed, *known, *moved; };

constexpr Case kCases[] = {
#include "near_player_packet_cases.inc"
};

constexpr std::uint32_t kOwn = 1;

Bytes bytes_of(const std::string& hex) {
    Bytes out;
    for (std::size_t at = 0; at + 2 <= hex.size(); at += 2) out.push_back(std::uint8_t(std::stoul(hex.substr(at, 2), nullptr, 16)));
    return out;
}

void add(std::string& line, const NearPosition& spot) {
    if (!line.empty()) line += ' ';
    line += std::to_string(spot.id) + ' ' + std::to_string(spot.x) + ' ' + std::to_string(spot.y);
}

}  // namespace

int main() try {
    int moves = 0;
    for (const auto& one : kCases) {
        const auto packet = bytes_of(one.packet);
        const auto spots = near_positions(packet);
        std::string listed, moved;
        for (const auto& spot : spots) {
            if (spot.type != 0) throw std::runtime_error("not a player: " + std::string(one.packet));
            add(listed, spot);
            if (spot.id == kOwn) continue;
            std::istringstream known(one.known);
            std::uint32_t id = 0;
            for (int x = 0, y = 0, dying = 0; known >> id >> x >> y >> dying;)
                if (id == spot.id && dying == 0 && drifted(x, y, spot)) { add(moved, spot); ++moves; }
        }
        if (listed != one.listed) throw std::runtime_error("listed " + listed + ", not " + one.listed);
        if (moved != one.moved) throw std::runtime_error("moved " + moved + ", not " + one.moved);
    }
    if (moves == 0) throw std::runtime_error("no case moves anyone");
    // A packet cut short gives the entries it has; another's none. No place, no move (0x4804f3, 0x4804fd).
    if (near_positions(Bytes{ 0x16, 0x1f, 0, 2, 0, 1, 0, 0, 0, 5, 0, 6, 0, 0, 2 }).size() != 1 || !near_positions(Bytes{ 0x15, 0, 0, 1 }).empty()
        || !near_positions(Bytes{ 0x16 }).empty())
        throw std::runtime_error("a cut packet");
    if (drifted(500, 500, { .x = 0, .y = 9 }) || drifted(500, 500, { .x = 9, .y = 0 })) throw std::runtime_error("no place");
    std::printf("test_near_positions: %d moves\n", moves);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
