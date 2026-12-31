// SPDX-License-Identifier: GPL-3.0-or-later
// The client's S->C decoders that s2c.hpp declares (net-packets.md "Units:
// movement and modes", "Skills", "The table's thin handlers").
#include <d2gs/s2c.hpp>

#include <d2gs/bit_buffer.hpp>
#include <d2gs/wire.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <utility>
#include <vector>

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
// - FUN_0045d010, the monster's 0x6d stop (10): the id at +1; the correction to
//   +5, +7, then command 7 with {u16 +5, u16 +7, u8 +9 life, 2, 0, 4, 0}. Between
//   them the client adds one to the unit's stat 0x148, which d2d doesn't keep.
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
    case 0x6d:
        if (!sized(10)) return std::nullopt;
        out.correction = { read_u16(packet, 5), read_u16(packet, 7) };
        out.record = { word(5), word(7), byte(9), 2, 0, 4, 0 };
        break;
    default:
        return std::nullopt;
    }
    out.type = 1;
    out.id = read_u32(packet, 1);
    out.command = packet[0] == 0x6d ? std::uint8_t{ 7 } : packet[5];
    out.words = 7;
    return out;
}

// FUN_0045d900 (EAX the packet, ESI the record; tools/emu/s2c_decoders.py)
// reads the 15 bytes as bits (FUN_00410e40 / FUN_00411020): 8 id, 15 life,
// 15 mana, 15 stamina, 7 life regen (stat 74), 7 mana recovery (stat 26),
// 16 x, 16 y, 8 dx, 8 dy. Its handler FUN_0045d9b0 reads it again.
auto life_mana(std::span<const std::uint8_t> packet) -> std::optional<LifeMana> {
    if (packet.size() != 15 || packet[0] != 0x18) return std::nullopt;
    BitReader bits(packet);
    LifeMana out;
    out.id = std::uint8_t(bits.read(8));
    out.life = std::uint16_t(bits.read(15));
    out.mana = std::uint16_t(bits.read(15));
    out.stamina = std::uint16_t(bits.read(15));
    out.life_regen = std::uint8_t(bits.read(7));
    out.mana_recovery = std::uint8_t(bits.read(7));
    out.x = std::uint16_t(bits.read(16));
    out.y = std::uint16_t(bits.read(16));
    out.dx = std::uint8_t(bits.read(8));
    out.dy = std::uint8_t(bits.read(8));
    return out;
}

// FUN_0045d880: the player (type 0) with the u32 at +1 (FUN_00463990, EDX 0),
// then FUN_00627260(unit, +5 stat, the u32 at +6, 0) and FUN_0045d4b0
// (EAX the stat, the value). So the id starts at +1, not +2.
auto unit_stat_set(std::span<const std::uint8_t> packet) -> std::optional<UnitStatSet> {
    if (packet.size() != 10 || packet[0] != 0x20) return std::nullopt;
    return UnitStatSet{ read_u32(packet, 1), packet[5], read_u32(packet, 6) };
}

// FUN_0045dcd0: the unit of type +1 and the u32 at +3, then
// FUN_00647280(unit, u16 +7, +9, +2, SCmd.cpp, line 0xa8c) and FUN_004aa8f0.
auto skill_level(std::span<const std::uint8_t> packet) -> std::optional<SkillLevel> {
    if (packet.size() != 12 || packet[0] != 0x21) return std::nullopt;
    return SkillLevel{ packet[1], read_u32(packet, 3), read_u16(packet, 7), packet[9], packet[2] };
}

// FUN_0045de10: the player with the u32 at +2 (EDX 0, so +1 isn't read), then
// with +6 set FUN_00643bc0 (the path's +8, the left skill), else FUN_00643c50,
// each (unit, u16 +7, the u32 at +9).
auto set_skill(std::span<const std::uint8_t> packet) -> std::optional<SetSkill> {
    if (packet.size() != 13 || packet[0] != 0x23) return std::nullopt;
    return SetSkill{ read_u32(packet, 2), packet[6] != 0, read_u16(packet, 7), read_u32(packet, 9) };
}

// FUN_0045efa0: from +7, (+6 - 7) bytes of bits: a state (8, 0xff ends), a bit for a stat list, then stats
// (9, 0x1ff ends) as FUN_0045ee20 reads them; it sets each state (FUN_004d9b20) and removes none
// (tools/emu/scmd_client.py).
auto state_snapshot(std::span<const std::uint8_t> packet, std::span<const std::pair<int, int>> send_bits)
    -> std::vector<SnapshotState> {
    std::vector<SnapshotState> out;
    if (packet.size() < 8 || packet[0] != 0xaa || packet[6] < 8) return out;
    BitReader bits{packet.first(std::min<std::size_t>(packet.size(), packet[6])).subspan(7)};
    for (;;) {
        const int state = int(bits.read(8));
        if (bits.cursor().overflow || state == 0xff) return out;
        auto& entry = out.emplace_back();
        entry.state = state;
        entry.stats = bits.read(1) ? read_state_stats(bits, send_bits) : std::optional{StateStats{}};
        if (!entry.stats || bits.cursor().overflow) {
            entry.stats.reset();
            return out;
        }
    }
}

// FUN_0045da90 (0x95: 8 id, 15 life, 15 mana, 15 stamina, 16 x, 16 y, two bytes) and FUN_0045dbe0 (0x96:
// 8 id, 15 stamina, 16 x, 16 y, two bytes); nullopt where the packet ends before y (tools/emu/scmd_client.py).
auto own_vitals(std::span<const std::uint8_t> packet) -> std::optional<OwnVitals> {
    if (packet.empty() || (packet[0] != 0x95 && packet[0] != 0x96)) return std::nullopt;
    BitReader bits(packet);
    bits.read(8);
    OwnVitals out;
    if (packet[0] == 0x95) {
        out.life = std::uint16_t(bits.read(15));
        out.mana = std::uint16_t(bits.read(15));
    }
    out.stamina = std::uint16_t(bits.read(15));
    out.x = std::uint16_t(bits.read(16));
    out.y = std::uint16_t(bits.read(16));
    if (bits.cursor().overflow) return std::nullopt;
    return out;
}

// FUN_0045e670 copies the 21 bytes to FUN_0049cf90, which keeps +1 (the object) and hands +5 (16 bytes: u16
// version, 14 of bits) to FUN_00661030 over the menu's record: version 0x102 as sent, 0 or 0x101 all clear,
// any other fatal; bit 0 (the Rogue Encampment) always set. The menu's rows come from that record alone
// (FUN_0049c7f0) (tools/emu/scmd_client.py).
auto waypoint_list(std::span<const std::uint8_t> packet) -> std::optional<WaypointList> {
    if (packet.size() != 21 || packet[0] != 0x63) return std::nullopt;
    const std::uint16_t version = read_u16(packet, 5);
    if (version != 0 && version != 0x101 && version != 0x102) return std::nullopt;
    WaypointList out{ .object = read_u32(packet, 1) };
    if (version == 0x102) std::ranges::copy(packet.subspan(7), out.known.begin());
    out.known[0] |= 1;
    return out;
}

// FUN_0045e890: FUN_00478bb0(ECX the u32 at +8, EDX the u32 at +4, +1, u16 +2,
// &{the u32s at +0xc and +0x10, 0}).
auto merc_assign(std::span<const std::uint8_t> packet) -> std::optional<MercAssign> {
    if (packet.size() != 20 || packet[0] != 0x81) return std::nullopt;
    return MercAssign{ packet[1], read_u16(packet, 2), read_u32(packet, 4), read_u32(packet, 8), { read_u32(packet, 0xc), read_u32(packet, 0x10) } };
}

// FUN_0045dd10: the player with the u32 at +1, then FUN_004c7990(ECX unit,
// EDX +5 less 0x100 only above 0x80, +6, +7).
auto player_event(std::span<const std::uint8_t> packet) -> std::optional<PlayerEvent> {
    if (packet.size() != 8 || packet[0] != 0x93) return std::nullopt;
    constexpr int kSignedAbove = 0x80;
    const int delta = packet[5] > kSignedAbove ? packet[5] - 0x100 : packet[5];
    return PlayerEvent{ read_u32(packet, 1), delta, packet[6], packet[7] };
}

// FUN_0045de80: the caster (type +1, the u32 at +2) and the target (+9, the
// u32 at +0xa), both found, then FUN_004ca200(ECX caster, EDX u16 +6, +8,
// target, u16 +0xe).
auto skill_effect(std::span<const std::uint8_t> packet) -> std::optional<SkillEffect> {
    if (packet.size() != 16 || packet[0] != 0x99) return std::nullopt;
    return SkillEffect{ packet[1], read_u32(packet, 2), read_u16(packet, 6), packet[8], packet[9], read_u32(packet, 0xa), read_u16(packet, 0xe) };
}

// FUN_0045dec0: the unit (type +1, the u32 at +2), then FUN_004ca230(ECX unit,
// EDX u16 +6, +0xa, u16 +0xb, +0xd, +0xf).
auto skill_sound(std::span<const std::uint8_t> packet) -> std::optional<SkillSound> {
    if (packet.size() != 17 || packet[0] != 0x9a) return std::nullopt;
    return SkillSound{ packet[1], read_u32(packet, 2), read_u16(packet, 6), packet[0xa], { read_u16(packet, 0xb), read_u16(packet, 0xd), read_u16(packet, 0xf) } };
}

}  // namespace d2d::net::d2gs::s2c
