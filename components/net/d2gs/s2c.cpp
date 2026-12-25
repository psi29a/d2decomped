// SPDX-License-Identifier: GPL-3.0-or-later
// The client's S->C decoders that s2c.hpp declares (net-packets.md "Units:
// movement and modes").
#include <d2gs/s2c.hpp>

#include <d2gs/wire.hpp>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace d2d::net::d2gs::s2c {

// The client's handlers, ECX the unit (the dispatcher's, by the type and id),
// EDX the packet, each calling FUN_00480c10(ECX the command, EDX the unit,
// &record, 1) (tools/emu/unit_commands.py):
// - FUN_0045cc70, 0x0c hit (9): {+7 u8 hit class, +8 u8 life, 0 x 5}.
// - FUN_0045ccc0, 0x0d stop (13): {+7 u16 x, +9 u16 y, +0xb u8}; for a player
//   (+1 is 0) then FUN_0047a690(ECX the u32 at +2, DL +0xc), its roster
//   entry's life (+0x14).
// - FUN_0045cd10, 0x0e object state (12): {+7 u8, +8 u32 mode}.
// - FUN_0045cd40 / FUN_0045cd90, 0x0f / 0x10 move (16): first the correction
//   FUN_004804e0(ECX unit, DX +0xc, +0xe, 0, 0, 0), then 0x0d's three words
//   for 0x0f, 0x0e's two for 0x10.
// - FUN_0045cde0 / FUN_0045ce30, the monster's 0x67 (16) / 0x68 (21): the id
//   at +1, the command at +5; {+6 u16 x, +8 u16 y, +0xa, +0xc, i16 +0xd
//   sign-extended, +0xf, +0xb} and, after the correction to +6, +8,
//   {+0xa, u32 +0xb, +0xf, +0x11, i16 +0x12, +0x14, +0x10}.
auto unit_command(std::span<const std::uint8_t> packet) -> std::optional<UnitCommand> {
    if (packet.empty()) return std::nullopt;
    const auto byte = [&](std::size_t offset) { return std::uint32_t(packet[offset]); };
    const auto word = [&](std::size_t offset) { return std::uint32_t(read_u16(packet, offset)); };
    const auto signed_word = [&](std::size_t offset) { return std::uint32_t(std::int32_t(std::int16_t(read_u16(packet, offset)))); };
    UnitCommand out;
    const auto sized = [&](std::size_t size) { return packet.size() == size; };
    switch (packet[0]) {
    case 0x0c: case 0x0d: case 0x0e: case 0x0f: case 0x10: {
        constexpr std::size_t kSizes[] = { 9, 13, 12, 16, 16 };
        if (!sized(kSizes[packet[0] - 0x0c])) return std::nullopt;
        out.type = packet[1];
        out.id = read_u32(packet, 2);
        out.command = packet[6];
        if (packet[0] == 0x0c) {
            out.record = { byte(7), byte(8), 0, 0, 0, 0, 0 };
            out.words = 7;
        } else if (packet[0] == 0x0e || packet[0] == 0x10) {
            out.record = { byte(7), read_u32(packet, 8) };
            out.words = 2;
        } else {
            out.record = { word(7), word(9), byte(0xb) };
            out.words = 3;
        }
        if (packet[0] >= 0x0f) out.correction = { read_u16(packet, 0xc), read_u16(packet, 0xe) };
        if (packet[0] == 0x0d && packet[1] == 0) out.party_life = { read_u32(packet, 2), packet[0xc] };
        return out;
    }
    case 0x67:
        if (!sized(16)) return std::nullopt;
        out.record = { word(6), word(8), byte(0xa), byte(0xc), signed_word(0xd), byte(0xf), byte(0xb) };
        break;
    case 0x68:
        if (!sized(21)) return std::nullopt;
        out.correction = { read_u16(packet, 6), read_u16(packet, 8) };
        out.record = { byte(0xa), read_u32(packet, 0xb), byte(0xf), byte(0x11), signed_word(0x12), byte(0x14), byte(0x10) };
        break;
    default:
        return std::nullopt;
    }
    out.type = 1;
    out.id = read_u32(packet, 1);
    out.command = packet[5];
    out.words = 7;
    return out;
}

}  // namespace d2d::net::d2gs::s2c
