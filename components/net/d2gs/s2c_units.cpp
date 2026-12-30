// SPDX-License-Identifier: GPL-3.0-or-later
// The unit packets of s2c_units.hpp. tools/emu/s2c_decoders.py runs each
// handler; tests/test_s2c_decoders.cpp checks these against what it handed on.
#include <d2gs/s2c_units.hpp>

#include <d2gs/bit_buffer.hpp>
#include <d2gs/s2c.hpp>
#include <d2gs/wire.hpp>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <utility>
#include <vector>

namespace d2d::net::d2gs::s2c {

// FUN_0045db20 (0x95) and FUN_0045dc50 (0x96) end in the correction FUN_004804e0(the player, x, y, 0, x + dx, y + dy);
// dx and dy are the packet's last two bytes, negative above 0x80 (0x80 itself is +128), the sums 16 bits. Before it
// they set stats 6, 8 and 10 (0x96: 10) to own_vitals' values << 8. After it 0x95 raises a player in mode 0x11 when the
// life isn't 0 (FUN_00480e70 mode 5, FUN_004647d0); d2d's NetGame takes the 0x15 for that.
auto own_goal(std::span<const std::uint8_t> packet) -> std::optional<std::pair<std::uint16_t, std::uint16_t>> {
    const auto own = own_vitals(packet);
    if (!own) return std::nullopt;
    BitReader bits(packet);
    bits.read(8);
    for (int stat = own->life ? 3 : 1; stat > 0; --stat) bits.read(15);
    bits.read(32);
    const auto offset = [&] {
        const auto byte = int(bits.read(8));
        return byte > 0x80 ? byte - 0x100 : byte;
    };
    const int across = offset(), down = offset();
    if (bits.cursor().overflow) return std::nullopt;
    return std::pair{ std::uint16_t(own->x + across), std::uint16_t(own->y + down) };
}

// FUN_0045d2e0: u8 count at +3 (0 is fatal, line 0x855), then nine bytes each: u8 type, u32 id, u16 x, u16 y. A unit
// FUN_00463990 finds gets the correction FUN_004804e0(unit, x, y, 0, 0, 0), another nothing.
auto near_units(std::span<const std::uint8_t> packet) -> std::vector<UnitSpot> {
    constexpr std::size_t kHead = 4, kRecord = 9;
    std::vector<UnitSpot> out;
    if (packet.size() < kHead || packet[0] != 0x16) return out;
    for (std::size_t left = packet[3], at = kHead; left > 0 && at + kRecord <= packet.size(); --left, at += kRecord)
        out.push_back({ packet[at], read_u32(packet, at + 1), read_u16(packet, at + 5), read_u16(packet, at + 7) });
    return out;
}

// FUN_0045d540: u8 stat at +1, u32 id at +2, the value at +6: 0x9e u8, 0x9f u16, 0xa0 u32 (FUN_00627260), 0xa1 u8, 0xa2
// u16 added (FUN_006272b0), all unsigned. Stat 12 on a unit it has shows the level up first (FUN_0045d3b0).
auto monster_stat(std::span<const std::uint8_t> packet) -> std::optional<MonsterStat> {
    if (packet.size() < 7 || packet[0] < 0x9e || packet[0] > 0xa2) return std::nullopt;
    MonsterStat out{ read_u32(packet, 2), packet[1], packet[6], packet[0] >= 0xa1 };
    if (packet[0] == 0x9f || packet[0] == 0xa2) {
        if (packet.size() < 8) return std::nullopt;
        out.value = read_u16(packet, 6);
    } else if (packet[0] == 0xa0) {
        if (packet.size() < 10) return std::nullopt;
        out.value = read_u32(packet, 6);
    }
    return out;
}

// FUN_0045f120: u8 type at +1, u32 id at +2, u8 life at +6. For a unit the client has, other than its player and those
// with flag +0xc4 bit 9: a monster's stat 6 is the life << 8, any other's roster entry (FUN_0047a690) life * 100 / 128.
auto unit_life(std::span<const std::uint8_t> packet) -> std::optional<UnitLife> {
    if (packet.size() < 7 || packet[0] != 0xab) return std::nullopt;
    return UnitLife{ packet[1], read_u32(packet, 2), packet[6], std::uint8_t(packet[6] * 100 / 128) };
}

// FUN_0045e400, for unit type +5 of 1 alone: u32 id at +1; the name seed +6 (FUN_004ac780), the mods' first three bytes
// +8, +9 and +0xa, flag 4 (champion) when the word at +0xc isn't 0, flag 8 (unique) always (FUN_004ac810), then the mods'
// looks (FUN_004ad020).
auto monster_mods(std::span<const std::uint8_t> packet) -> std::optional<MonsterMods> {
    if (packet.size() < 14 || packet[0] != 0x57 || packet[5] != 1) return std::nullopt;
    return MonsterMods{ read_u32(packet, 1), read_u16(packet, 6), { packet[8], packet[9], packet[10] }, read_u16(packet, 12) != 0 };
}

// FUN_0045e130: u8 length at +1, the bits from +2: the id, 1 bit set, 9 stat, the value (id and value: a 0 bit and 8
// bits, 1 0 and 16, or 1 1 and 32), the param (a 0 bit and 8 bits, or 1 and 16); then FUN_004c1f30(id, set, stat, value,
// param).
auto item_stat(std::span<const std::uint8_t> packet) -> std::optional<ItemStat> {
    if (packet.size() < 2 || packet[0] != 0x3e || packet[1] < 2 || packet[1] > packet.size()) return std::nullopt;
    BitReader bits(packet.subspan(2, std::size_t(packet[1]) - 2));
    const auto sized = [&] { return bits.read(bits.read(1) == 0 ? 8 : bits.read(1) == 0 ? 16 : 32); };
    ItemStat out;
    out.id = sized();
    out.set = bits.read(1) != 0;
    out.stat = std::uint16_t(bits.read(9));
    out.value = sized();
    out.param = std::uint16_t(bits.read(bits.read(1) == 0 ? 8 : 16));
    if (bits.cursor().overflow) return std::nullopt;
    return out;
}

}  // namespace d2d::net::d2gs::s2c
