// S->C 0x16, where the players near ours are (docs/research/re/net-join.md "The nearby-player list").
#pragma once

#include "wire.hpp"

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::net::d2gs {

struct NearPosition {
    std::uint8_t type = 0;   // 0, a player; 6 for an empty slot
    std::uint32_t id = 0;
    std::uint16_t x = 0, y = 0;
};

// Its entries: a count at +3, then 9 bytes each from +4 (FUN_00537ee0 writes them). The host's length word is 9 more
// than they take. FUN_0052da00 sends it with a flush, once the client is 10 frames in: the level's nearest players,
// ours among them, as many as fit, less the last of several (bugs.md #111). Only a host whose
// registry has "PlayerPos" set sends it (0x883d4c); by default none does.
inline auto near_positions(std::span<const std::uint8_t> packet) -> std::vector<NearPosition> {
    std::vector<NearPosition> spots;
    if (packet.size() < 4 || packet[0] != 0x16) return spots;
    for (std::size_t at = 4, left = packet[3]; left > 0 && at + 9 <= packet.size(); at += 9, --left)
        spots.push_back({ .type = packet[at], .id = read_u32(packet, at + 1), .x = read_u16(packet, at + 5), .y = read_u16(packet, at + 7) });
    return spots;
}

// Another player more than this off on either axis is moved to the host's spot (client_position_correction, 0x4804e0).
inline constexpr int kPlayerDrift = 15;
constexpr auto drifted(int from_x, int from_y, const NearPosition& spot) -> bool {
    if (spot.x == 0 || spot.y == 0) return false;
    const int off_x = from_x - int(spot.x), off_y = from_y - int(spot.y);
    return off_x > kPlayerDrift || off_x < -kPlayerDrift || off_y > kPlayerDrift || off_y < -kPlayerDrift;
}

} // namespace d2d::net::d2gs
