// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc font game net
// test-includes: apps/d2d
// S->C 0x69..0x6c, a monster's unit command, against game.exe's decoders (monster_commands_cases.inc,
// tools/emu/monster_commands.py: FUN_0045cea0 / FUN_0045cef0 / FUN_0045cf40 / FUN_0045cfb0, the unit command and
// the correction they hand on): s2c::monster_command gives the same command, point or target, life byte, a point's
// hit class and correction; NetGame::command_life applies them as FUN_004aff60 does (GH: life & 0x7f, one more past
// 1, and the hit class; NU: life as it is; 0 leaves the life).
#include "netgame.hpp"

#include <d2gs/s2c.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <string_view>
#include <utility>
#include <vector>

namespace {

struct CommandCase { std::string_view packet; int command; std::uint32_t first, second; int life, hit_class, correction_x, correction_y; };

constexpr CommandCase kCases[] = {
#include "monster_commands_cases.inc"
};

std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t i = 0; i + 1 < hex.size(); i += 2) out.push_back(std::uint8_t(nibble(hex[i]) * 16 + nibble(hex[i + 1])));
    return out;
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        const auto packet = bytes_of(row.packet);
        const auto command = d2d::net::d2gs::s2c::monster_command(packet);
        bool same = command.has_value() && command->command == row.command && command->life == row.life;
        if (same && command->point) same = command->point->first == row.first && command->point->second == row.second;
        else if (same && command->target) same = command->target->first == row.first && command->target->second == row.second;
        else same = false;
        same = same && (command->hit_class ? int(*command->hit_class) == row.hit_class : row.hit_class == -1);
        same = same && (command->correction ? int(command->correction->first) == row.correction_x && int(command->correction->second) == row.correction_y
                                            : row.correction_x == -1);
        if (!same) {
            std::fprintf(stderr, "packet %.*s: differs from game.exe\n", int(row.packet.size()), row.packet.data());
            return 1;
        }
        ++checked;
    }
    const auto applied = [](int command, std::uint8_t life, std::optional<std::uint8_t> hit_class) {
        NetGame::Unit unit;
        unit.life = 77;
        unit.hit_class = 9;
        NetGame::command_life(unit, { .id = 1, .command = std::uint8_t(command), .point = {}, .correction = {}, .target = {}, .life = life, .hit_class = hit_class });
        return std::pair{ unit.life, unit.hit_class };
    };
    const bool got_hit = applied(6, 0x85, 3) == std::pair{ 6, 3 } && applied(6, 1, 4) == std::pair{ 1, 4 } && applied(6, 0x80, std::nullopt) == std::pair{ 77, 9 };
    const bool stopped = applied(7, 0x85, 3) == std::pair{ 0x85, 9 } && applied(7, 0, 3) == std::pair{ 77, 9 } && applied(0x0b, 40, 3) == std::pair{ 77, 9 };
    if (!got_hit || !stopped) { std::fprintf(stderr, "command_life: GH %d, NU %d\n", int(got_hit), int(stopped)); return 1; }
    std::printf("OK: %d monster commands decoded as game.exe's; their life and hit class applied\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_commands: %s\n", error.what());
    return 1;
}
