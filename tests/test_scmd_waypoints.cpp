// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// S->C 0x63 against game.exe's FUN_0045e670 (scmd_waypoints_cases.inc, tools/emu/scmd_waypoints.py): the
// object, and the known waypoints the menu is built from (FUN_00661030: version, bit 0 forced).
#include <d2gs/s2c.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <format>
#include <string>
#include <string_view>
#include <vector>

namespace {

struct WaypointCase { std::string_view packet, expected; };

constexpr WaypointCase kCases[] = {
#include "scmd_waypoints_cases.inc"
};

// The bytes of a hex string.
std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t at = 0; at + 1 < hex.size(); at += 2) out.push_back(std::uint8_t(nibble(hex[at]) * 16 + nibble(hex[at + 1])));
    return out;
}

} // namespace

// Every frozen packet decodes to what game.exe made of it.
int main() try {
    for (const auto& row : kCases) {
        const auto got = d2d::net::d2gs::s2c::waypoint_list(bytes_of(row.packet));
        std::string said = "fatal";
        if (got) {
            said = std::format("{} ", got->object);
            for (const auto byte : got->known) said += std::format("{:02x}", byte);
        }
        if (said != row.expected) {
            std::fprintf(stderr, "packet %.*s:\n  game.exe %.*s\n  d2d      %s\n", int(row.packet.size()), row.packet.data(),
                         int(row.expected.size()), row.expected.data(), said.c_str());
            return 1;
        }
    }
    std::puts("OK: 0x63's waypoints as game.exe's menu takes them");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_scmd_waypoints: %s\n", error.what());
    return 1;
}
