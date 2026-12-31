// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// S->C 0x0c..0x10, 0x67, 0x68 and 0x6d, a unit's command, against game.exe's decoders (unit_commands_cases.inc,
// tools/emu/unit_commands.py: FUN_0045cc70 / FUN_0045ccc0 / FUN_0045cd10 / FUN_0045cd40 / FUN_0045cd90 /
// FUN_0045cde0 / FUN_0045ce30 / FUN_0045d010 and the calls they hand on): s2c::unit_command gives the same command, the same
// record words where game.exe sets them and leaves the rest, the same correction and the same party life.
#include <d2gs/s2c.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

namespace {

struct CommandCase {
    std::string_view packet;
    int command;
    std::int64_t record[7];
    int correction_x, correction_y;
    std::int64_t party_id;
    int party_life;
};

constexpr CommandCase kCases[] = {
#include "unit_commands_cases.inc"
};

std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t at = 0; at + 1 < hex.size(); at += 2) out.push_back(std::uint8_t(nibble(hex[at]) * 16 + nibble(hex[at + 1])));
    return out;
}

bool same_as(const d2d::net::d2gs::s2c::UnitCommand& command, const CommandCase& row) {
    if (command.command != row.command) return false;
    for (int word = 0; word < 7; ++word) {
        const bool set = word < command.words;
        if (set != (row.record[word] != -1)) return false;
        if (set && std::int64_t(command.record[std::size_t(word)]) != row.record[word]) return false;
    }
    if (command.correction ? int(command.correction->first) != row.correction_x || int(command.correction->second) != row.correction_y
                           : row.correction_x != -1)
        return false;
    return command.party_life ? std::int64_t(command.party_life->first) == row.party_id && int(command.party_life->second) == row.party_life
                              : row.party_id == -1;
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        const auto packet = bytes_of(row.packet);
        const auto command = d2d::net::d2gs::s2c::unit_command(packet);
        if (!command || !same_as(*command, row)) {
            std::fprintf(stderr, "packet %.*s: differs from game.exe\n", int(row.packet.size()), row.packet.data());
            return 1;
        }
        const bool monster = packet[0] >= 0x67;
        if (command->type != (monster ? 1 : packet[1])) { std::fprintf(stderr, "packet %.*s: type\n", int(row.packet.size()), row.packet.data()); return 1; }
        ++checked;
    }
    // A packet of another size isn't one: the client's table sizes them (0x7114d0).
    const std::vector<std::uint8_t> short_stop(12, 0x0d);
    if (d2d::net::d2gs::s2c::unit_command(short_stop)) { std::fprintf(stderr, "a 12-byte 0x0d decoded\n"); return 1; }
    std::printf("OK: %d unit commands decoded as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unit_commands: %s\n", error.what());
    return 1;
}
