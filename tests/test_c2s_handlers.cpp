// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// The C->S packets d2d builds for a game.exe host against the bytes game.exe's own handlers read those
// values from (c2s_handlers_cases.inc, tools/emu/c2s_handlers.py --cases): the skills at a spot 0x05 /
// 0x0c (FUN_00549d00, FUN_00549fc0) and on a unit 0x06 / 0x07 / 0x0d / 0x0e (FUN_00549d80,
// FUN_00549e00, FUN_0054a040, FUN_0054a0c0), chat 0x15 (FUN_0054a5d0), 0x18 (FUN_0054abb0), 0x20
// (FUN_0054b1e0), 0x26 (FUN_0054b560), 0x38 (FUN_0054bca0), 0x44 (FUN_0054c380) and 0x59 (FUN_0054ca10).
#include <d2gs/c2s.hpp>
#include <d2gs/wire.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>

namespace {

struct HandlerCase { int opcode; std::uint32_t values[4]; std::string_view packet, message, target; };

constexpr HandlerCase kCases[] = {
#include "c2s_handlers_cases.inc"
};

std::string hex(const d2d::net::d2gs::Bytes& bytes) {
    static constexpr char kDigits[] = "0123456789abcdef";
    std::string out;
    for (const auto byte : bytes) { out += kDigits[byte >> 4]; out += kDigits[byte & 15]; }
    return out;
}

d2d::net::d2gs::Bytes built(const HandlerCase& row) {
    namespace c2s = d2d::net::d2gs::c2s;
    const auto& [first, second, third, fourth] = row.values;
    switch (row.opcode) {
    case 0x05: case 0x0c: return c2s::skill_at(first != 0, std::uint16_t(second), std::uint16_t(third));
    case 0x06: case 0x07: case 0x0d: case 0x0e: return c2s::skill_on(first != 0, second, third, fourth != 0);
    case 0x15: return c2s::chat(row.message, row.target, std::uint8_t(first));
    case 0x18: return c2s::cursor_to_grid(first, second, third, fourth);
    case 0x20: return c2s::use_item(first, std::uint16_t(second), std::uint16_t(third));
    case 0x26: return c2s::use_belt(first, second != 0);
    case 0x38: return c2s::npc_action(first, second, third);
    case 0x44: return c2s::object_item(first, second, third, fourth);
    case 0x59: return c2s::unit_position(first, second, third, fourth);
    default: return {};
    }
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        if (const auto packet = hex(built(row)); packet != row.packet) {
            std::fprintf(stderr, "0x%02x (%u, %u, %u, %u): d2d %s, game.exe reads %.*s\n", unsigned(row.opcode), row.values[0], row.values[1], row.values[2],
                         row.values[3], packet.c_str(), int(row.packet.size()), row.packet.data());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d C->S packets as game.exe's handlers read them\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_c2s_handlers: %s\n", error.what());
    return 1;
}
