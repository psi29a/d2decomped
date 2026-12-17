// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// Five of the client's C->S packet builders against game.exe's bytes (c2s_builders_cases.inc,
// tools/emu/c2s_builders.py): 0x5d relation (FUN_00478740), 0x5e party (FUN_00478780), 0x4f a button
// (FUN_00478600), 0x3f a phrase (FUN_004785b0) and 0x6b the load's answer (FUN_00477da0).
#include <d2gs/c2s.hpp>
#include <d2gs/wire.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>

namespace {

struct BuilderCase { int opcode; std::uint32_t first, second, third; std::string_view packet; };

constexpr BuilderCase kCases[] = {
#include "c2s_builders_cases.inc"
};

std::string hex(const d2d::net::d2gs::Bytes& bytes) {
    static constexpr char kDigits[] = "0123456789abcdef";
    std::string out;
    for (const auto byte : bytes) { out += kDigits[byte >> 4]; out += kDigits[byte & 15]; }
    return out;
}

d2d::net::d2gs::Bytes built(const BuilderCase& row) {
    namespace c2s = d2d::net::d2gs::c2s;
    switch (row.opcode) {
    case 0x5d: return c2s::relation(std::uint8_t(row.first), row.third != 0, row.second);
    case 0x5e: return c2s::party(std::uint8_t(row.first), row.second);
    case 0x4f: return c2s::click_button(std::uint16_t(row.first), std::uint16_t(row.second), std::uint16_t(row.third));
    case 0x3f: return c2s::phrase(std::uint16_t(row.first));
    default: return c2s::load_ack();
    }
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        if (const auto packet = hex(built(row)); packet != row.packet) {
            std::fprintf(stderr, "0x%02x (%u, %u, %u): d2d %s, game.exe %.*s\n", row.opcode, row.first, row.second, row.third, packet.c_str(),
                         int(row.packet.size()), row.packet.data());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d C->S packets as game.exe builds them\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_c2s_builders: %s\n", error.what());
    return 1;
}
