// SPDX-License-Identifier: GPL-3.0-or-later
// GAME/SCmd.cpp's S->C builders and their queue (net-packets.md "Verified in
// the emulator: server packet builders"). Each game.exe builder takes the
// client in ECX, the id (or a pointer) in EDX and the rest on the stack, and
// hands one stack buffer to the queue FUN_0053b280. tools/emu/scmd_senders.py
// runs every one of them; tests/test_scmd_builders.cpp checks these against
// its recorded game.exe output.
#include <d2gs/scmd.hpp>

#include <d2gs/bit_buffer.hpp>
#include <d2gs/wire.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::net::d2gs::scmd {

// FUN_0053b280(buffer, size), client in EDI: the client keeps a list of
// 0x208-byte blocks (u32 length, 0x200 data bytes, u32 next) at +0x1b8 head,
// +0x1bc tail, +0x1c0 free list. A packet goes on the tail block when length
// + size is at most 0x200; otherwise on a fresh block (from the free list, or
// the pool, ".\GAME\SCmd.cpp" line 0xa0) linked after the tail. A null client
// queues nothing.
// Deviation: game.exe has no size check, so a packet over 0x200 bytes runs
// past the block's data, over its next link (bugs.md 93); here it gets a
// block of its own, whole.
void PacketQueue::push(std::span<const std::uint8_t> packet) {
    if (queued.empty() || queued.back().size() + packet.size() > kQueueBlock) queued.emplace_back();
    put_bytes(queued.back(), packet);
}

// FUN_0053b320: the id (DL) alone.
auto id_only(std::uint8_t id) -> Bytes { return { id }; }

// FUN_0053b340 (`a0` the game): +1 game +0x6d, +2 the game's flags dword
// (its getter isn't ported here), +6 game +0x70 != 0, +7 game +0x74 != 0
// (net-join.md "[01]").
auto game_flags(std::uint8_t id, std::uint8_t difficulty, std::uint32_t flags, bool expansion, bool ladder) -> Bytes {
    Bytes out{ id, difficulty };
    put_u32(out, flags);
    put_u8(out, expansion ? 1 : 0);
    put_u8(out, ladder ? 1 : 0);
    return out;
}

// FUN_0053b390: u8 a0, u32 a1 (+2), u32 a2 (+8), u16 a3 (+6).
auto load_act(std::uint8_t id, std::uint8_t act, std::uint32_t map_seed, std::uint32_t game_80, std::uint16_t area) -> Bytes {
    Bytes out{ id, act };
    put_u32(out, map_seed);
    put_u16(out, area);
    put_u32(out, game_80);
    return out;
}

// FUN_0053b430: u8 a0, u32 a1, u8 a2, a3, a4.
auto unit_hit(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint8_t hit_class,
              std::uint8_t life) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    out.insert(out.end(), { command, hit_class, life });
    return out;
}

// FUN_0053b4b0: a unit type of 6 or more is fatal (the report from 0x53b4f5,
// then exit). u8 a0, u32 a1, u8 a2, u16 a3 (+7), u16 a4 (+9), u8 a5, u8 a6.
auto unit_stop(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint16_t x,
               std::uint16_t y, std::uint8_t flag, std::uint8_t life) -> std::optional<Bytes> {
    if (unit_type >= kUnitTypes) return std::nullopt;
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u8(out, command);
    put_u16(out, x);
    put_u16(out, y);
    put_u8(out, flag);
    put_u8(out, life);
    return out;
}

// FUN_0053b520: u8 a0, u32 a1, u8 a2, u8 a3, u32 a4 (+8), u16 a5, u16 a6.
auto move_to_unit(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command,
                  std::uint8_t target_type, std::uint32_t target_id, std::uint16_t x, std::uint16_t y) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u8(out, command);
    put_u8(out, target_type);
    put_u32(out, target_id);
    put_u16(out, x);
    put_u16(out, y);
    return out;
}

// FUN_0053b570: as FUN_0053b4b0 (fatal from 0x53b5bf) with u16 a6, a7 at
// +0xc, +0xe.
auto move_to_xy(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint16_t target_x,
                std::uint16_t target_y, std::uint8_t flag, std::uint16_t x, std::uint16_t y) -> std::optional<Bytes> {
    if (unit_type >= kUnitTypes) return std::nullopt;
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u8(out, command);
    put_u16(out, target_x);
    put_u16(out, target_y);
    put_u8(out, flag);
    put_u16(out, x);
    put_u16(out, y);
    return out;
}

// FUN_0053b9f0: u32 a0, u8 a1, u8 a2, u32 a3 (+7), u8 a4: the layout the
// client reads for 0x6a (0x45cef0).
auto act_on_unit(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint8_t target_type, std::uint32_t target_id,
                 std::uint8_t flag) -> Bytes {
    Bytes out{ id };
    put_u32(out, unit_id);
    put_u8(out, mode);
    put_u8(out, target_type);
    put_u32(out, target_id);
    put_u8(out, flag);
    return out;
}

// FUN_0053ba40: u32 a0, u8 a1, u16 a2, u16 a3, u8 a4, u8 a5: 0x69's layout
// (0x45cea0).
auto act_at_xy(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint16_t x, std::uint16_t y, std::uint8_t flag,
               std::uint8_t extra) -> Bytes {
    Bytes out{ id };
    put_u32(out, unit_id);
    put_u8(out, mode);
    put_u16(out, x);
    put_u16(out, y);
    put_u8(out, flag);
    put_u8(out, extra);
    return out;
}

// FUN_0053baa0: FUN_0053b9f0's fields, then u16 a5, a6: 0x6c's (0x45cfb0).
auto act_on_unit_from(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint8_t target_type,
                      std::uint32_t target_id, std::uint8_t flag, std::uint16_t x, std::uint16_t y) -> Bytes {
    Bytes out = act_on_unit(id, unit_id, mode, target_type, target_id, flag);
    put_u16(out, x);
    put_u16(out, y);
    return out;
}

// FUN_0053bb00: FUN_0053ba40's fields, then u16 a6, a7: 0x6b's (0x45cf40).
auto act_at_xy_from(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint16_t target_x, std::uint16_t target_y,
                    std::uint8_t flag, std::uint8_t extra, std::uint16_t x, std::uint16_t y) -> Bytes {
    Bytes out = act_at_xy(id, unit_id, mode, target_x, target_y, flag, extra);
    put_u16(out, x);
    put_u16(out, y);
    return out;
}

// FUN_0053bb70: 0x6d, u32 EDX, u16 a0, u16 a1, u8 a2.
auto monster_stop(std::uint32_t unit_id, std::uint16_t x, std::uint16_t y, std::uint8_t life) -> Bytes {
    Bytes out{ 0x6d };
    put_u32(out, unit_id);
    put_u16(out, x);
    put_u16(out, y);
    put_u8(out, life);
    return out;
}

// FUN_0053bc10: u8 a0, u32 a1, u16 a2, u16 a3, u8 a4.
auto reassign(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t x, std::uint16_t y,
              std::uint8_t flag) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u16(out, x);
    put_u16(out, y);
    put_u8(out, flag);
    return out;
}

// FUN_0053bdd0 (EDX now, a0 before): d = now - before, compared unsigned
// first, so a loss is a set: above 0xfffe 0x1c with now, below 0xff 0x1a d
// byte, else 0x1b d word.
auto experience(std::uint32_t now, std::uint32_t before) -> Bytes {
    const std::uint32_t delta = now - before;
    Bytes out;
    if (delta > 0xfffe) {
        put_u8(out, 0x1c);
        put_u32(out, now);
    } else if (delta < 0xff) {
        out = { 0x1a, static_cast<std::uint8_t>(delta) };
    } else {
        put_u8(out, 0x1b);
        put_u16(out, static_cast<std::uint16_t>(delta));
    }
    return out;
}

// FUN_0053e9b0 (EDX now, a0 before): a gain of 1..0xfe is 0x19 d; anything
// else sets stat 0x0e (gold) by now's size, as FUN_0053be40's tiers.
auto gold(std::uint32_t now, std::uint32_t before) -> Bytes {
    const std::uint32_t delta = now - before;
    if (delta - 1 < 0xfe) return { 0x19, static_cast<std::uint8_t>(delta) };
    return *stat(0x0e, now);
}

// FUN_0053be40: u16 DX the stat (fatal at 0xff or more, from 0x53be5a), a0
// the value: below 0xff 0x1d with a byte, below 0xffff 0x1e a word, else
// 0x1f a dword.
auto stat(std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes> {
    if (stat >= kStatLimit) return std::nullopt;
    Bytes out;
    if (value < 0xff) {
        out = { 0x1d, static_cast<std::uint8_t>(stat), static_cast<std::uint8_t>(value) };
    } else if (value < 0xffff) {
        out = { 0x1e, static_cast<std::uint8_t>(stat) };
        put_u16(out, static_cast<std::uint16_t>(value));
    } else {
        out = { 0x1f, static_cast<std::uint8_t>(stat) };
        put_u32(out, value);
    }
    return out;
}

namespace {

auto unit_stat_head(std::uint8_t id, std::uint16_t stat, std::uint32_t unit_id) -> Bytes {
    Bytes out{ id, static_cast<std::uint8_t>(stat) };
    put_u32(out, unit_id);
    return out;
}

} // namespace

// FUN_0053bee0: EDX the unit (its id at +0xc, 0xffffffff for none), a0 the
// stat (fatal at 0xff or more, from 0x53befe), a1 the value: 0x9e byte, 0x9f
// word, 0xa0 dword by the same tiers as FUN_0053be40.
auto unit_stat(std::uint32_t unit_id, std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes> {
    if (stat >= kStatLimit) return std::nullopt;
    if (value < 0xff) {
        Bytes out = unit_stat_head(0x9e, stat, unit_id);
        put_u8(out, static_cast<std::uint8_t>(value));
        return out;
    }
    if (value < 0xffff) {
        Bytes out = unit_stat_head(0x9f, stat, unit_id);
        put_u16(out, static_cast<std::uint16_t>(value));
        return out;
    }
    Bytes out = unit_stat_head(0xa0, stat, unit_id);
    put_u32(out, value);
    return out;
}

// FUN_0053bfd0: as FUN_0053bee0 (fatal from 0x53bff0) with a1 before and a2
// now, d = now - before unsigned: below 0xff 0xa1 d byte, above 0xfffe 0xa0
// with **before** (bugs.md 94: a loss or a big gain sends the old value; the
// client is game.exe, so d2d sends what it does), else 0xa2 d word.
auto unit_stat_change(std::uint32_t unit_id, std::uint16_t stat, std::uint32_t before, std::uint32_t now)
    -> std::optional<Bytes> {
    if (stat >= kStatLimit) return std::nullopt;
    const std::uint32_t delta = now - before;
    if (delta < 0xff) {
        Bytes out = unit_stat_head(0xa1, stat, unit_id);
        put_u8(out, static_cast<std::uint8_t>(delta));
        return out;
    }
    if (delta > 0xfffe) {
        Bytes out = unit_stat_head(0xa0, stat, unit_id);
        put_u32(out, before);
        return out;
    }
    Bytes out = unit_stat_head(0xa2, stat, unit_id);
    put_u16(out, static_cast<std::uint16_t>(delta));
    return out;
}

// FUN_0053c0e0: 0xa3, DL, u16 a0, u16 a1, u8 a2, u32 a3, u8 a4, u32 a5, a6,
// a7. Its caller FUN_00571cd0 passes the 0xa3 record's byte +8, the
// Skills.txt row, the level, source type / id, target type / id (-1 for
// none) and two more words (net-packets.md, the 0xa3 row of "The server's
// per-unit outbound queue").
auto skill_effect(std::uint8_t flag, std::uint16_t skill, std::uint16_t level, std::uint8_t source_type, std::uint32_t source_id,
                  std::uint8_t target_type, std::uint32_t target_id, std::uint32_t word_10, std::uint32_t word_14) -> Bytes {
    Bytes out{ 0xa3, flag };
    put_u16(out, skill);
    put_u16(out, level);
    put_u8(out, source_type);
    put_u32(out, source_id);
    put_u8(out, target_type);
    put_u32(out, target_id);
    put_u32(out, word_10);
    put_u32(out, word_14);
    return out;
}

// FUN_0053c150: 0xab, DL, u32 a0, u8 a1.
auto heal(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t life) -> Bytes {
    Bytes out{ 0xab, unit_type };
    put_u32(out, unit_id);
    put_u8(out, life);
    return out;
}

// FUN_0053c190: 0xa5, DL, u32 a0, u16 a1.
auto skill_move_stop(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t skill) -> Bytes {
    Bytes out{ 0xa5, unit_type };
    put_u32(out, unit_id);
    put_u16(out, skill);
    return out;
}

// FUN_0053e1a0: 0xa4, u16 DX.
auto packet_a4(std::uint16_t value) -> Bytes {
    Bytes out{ 0xa4 };
    put_u16(out, value);
    return out;
}

namespace {

// The bit-packed builders: game.exe's bit buffer (FUN_00410e40 on a stack
// buffer, FUN_00410eb0 per field LSB-first, FUN_00410e90 the bytes used).
template <std::size_t Size>
auto pack_bits(std::initializer_list<std::pair<std::uint32_t, int>> fields) -> Bytes {
    std::array<std::uint8_t, Size> buffer{};
    BitWriter writer(buffer);
    for (const auto& [value, bits] : fields) writer.write(static_cast<std::int32_t>(value), bits);
    const auto used = static_cast<std::size_t>(writer.cursor().bytes_used());
    return { buffer.begin(), buffer.begin() + static_cast<std::ptrdiff_t>(used) };
}

} // namespace

// FUN_0053c320: 0x95 in 13 bytes: 8 id, 15 DX, 15 a0, 15 a1, 16 a2, 16 a3,
// 8 a4, 8 a5; a value past its width is cut to it.
auto life_mana(std::uint16_t life, std::uint16_t mana, std::uint16_t stamina, std::uint16_t x, std::uint16_t y,
               std::uint8_t delta_x, std::uint8_t delta_y) -> Bytes {
    return pack_bits<0xd>({ { 0x95, 8 }, { life, 15 }, { mana, 15 }, { stamina, 15 }, { x, 16 }, { y, 16 }, { delta_x, 8 },
                            { delta_y, 8 } });
}

// FUN_0053c3f0: 0x96 in 9 bytes: 8 id, 15 DX, 16 a0, 16 a1, 8 a2, 8 a3.
auto walk_verify(std::uint16_t stamina, std::uint16_t x, std::uint16_t y, std::uint8_t delta_x, std::uint8_t delta_y) -> Bytes {
    return pack_bits<9>({ { 0x96, 8 }, { stamina, 15 }, { x, 16 }, { y, 16 }, { delta_x, 8 }, { delta_y, 8 } });
}

// FUN_0053c590: 0x23, DL, u32 a0, u8 a1, u16 a2, u32 a3.
auto set_skill(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t slot, std::uint16_t skill, std::uint32_t owner)
    -> Bytes {
    Bytes out{ 0x23, unit_type };
    put_u32(out, unit_id);
    put_u8(out, slot);
    put_u16(out, skill);
    put_u32(out, owner);
    return out;
}

// FUN_0053cb30: 0x7a, DL, u8 a0 (PetType row), u16 a3 (+3, MonStats class),
// u32 a2 (+5, the owner), u32 a1 (+9, the pet) (pet-ai.md).
auto pet_list(std::uint8_t added, std::uint8_t row, std::uint32_t pet_id, std::uint32_t owner_id, std::uint16_t monster_class)
    -> Bytes {
    Bytes out{ 0x7a, added, row };
    put_u16(out, monster_class);
    put_u32(out, owner_id);
    put_u32(out, pet_id);
    return out;
}

// FUN_0053cb80: 0x81, u8 a0, u16 a3 (+2), u32 a2 (+4, the owner), u32 a1
// (+8, the merc), u32 a4, u32 a5 (pet-ai.md).
auto assign_merc(std::uint8_t row, std::uint32_t merc_id, std::uint32_t owner_id, std::uint16_t monster_class,
                 std::uint32_t word_c, std::uint32_t word_10) -> Bytes {
    Bytes out{ 0x81, row };
    put_u16(out, monster_class);
    put_u32(out, owner_id);
    put_u32(out, merc_id);
    put_u32(out, word_c);
    put_u32(out, word_10);
    return out;
}

// FUN_0053d2e0: 0x42, the byte at EDX+0 and the u32 at EDX+0xc (6 and
// 0xffffffff when EDX is null).
auto clear_cursor(std::uint8_t unit_type, std::uint32_t unit_id) -> Bytes {
    Bytes out{ 0x42, unit_type };
    put_u32(out, unit_id);
    return out;
}

// FUN_0053d4d0: 0x4d, or 0x9a when a6 != 0; DL, u32 a0, u32 a3 (+6), u8 a5
// (+0xa), u16 a1 (+0xb), u16 a2 (+0xd), u16 a4 (+0xf): the client's 0x4d
// caster type, caster id, skill, level, x, y (net-packets.md "0x4d").
auto skill_at_xy(std::uint8_t caster_type, std::uint32_t caster_id, std::uint16_t x, std::uint16_t y, std::uint32_t skill,
                 std::uint16_t word_f, std::uint8_t level, bool alternate) -> Bytes {
    Bytes out{ static_cast<std::uint8_t>(alternate ? 0x9a : 0x4d), caster_type };
    put_u32(out, caster_id);
    put_u32(out, skill);
    put_u8(out, level);
    put_u16(out, x);
    put_u16(out, y);
    put_u16(out, word_f);
    return out;
}

// FUN_0053e020: 0x8f and 32 zero bytes.
auto pong() -> Bytes {
    Bytes out(0x21, 0);
    out[0] = 0x8f;
    return out;
}

// FUN_0053b3d0: DL, u8 a0, u32 a1.
auto id_byte_dword(std::uint8_t id, std::uint8_t byte, std::uint32_t word) -> Bytes {
    Bytes out{ id, byte };
    put_u32(out, word);
    return out;
}

// FUN_0053bc50: 0x07, u16 a0, u16 a1, u8 DL (the level id; net-packets.md).
auto map_reveal(std::uint8_t level, std::uint16_t x, std::uint16_t y) -> Bytes {
    Bytes out{ 0x07 };
    put_u16(out, x);
    put_u16(out, y);
    put_u8(out, level);
    return out;
}

// FUN_0053ca90: 0x5c, u32 EDX.
auto player_left(std::uint32_t player_id) -> Bytes {
    Bytes out{ 0x5c };
    put_u32(out, player_id);
    return out;
}

// FUN_0053cab0: 0x77, DL.
auto trade_action(std::uint8_t action) -> Bytes { return { 0x77, action }; }

// FUN_0053cbe0: 0x79, u8 a0, u32 EDX.
auto trade_gold(std::uint8_t ours, std::uint32_t gold) -> Bytes {
    Bytes out{ 0x79, ours };
    put_u32(out, gold);
    return out;
}

// FUN_0053db70: 0x7e in the first byte of a 5-byte stack buffer it queues.
// Deviation: game.exe never writes the other four, so the client gets four
// bytes of the server's stack (bugs.md 113); here they are zero. The client
// (0x45e970) doesn't read them.
auto load_act_cofs() -> Bytes { return { 0x7e, 0, 0, 0, 0 }; }

// FUN_0053dfb0: 0x8e, u8 a1, u32 EDX, u32 a0 (net-packets.md 0x8e corpse).
auto corpse(std::uint8_t added, std::uint32_t player_id, std::uint32_t corpse_id) -> Bytes {
    Bytes out{ 0x8e, added };
    put_u32(out, player_id);
    put_u32(out, corpse_id);
    return out;
}

// FUN_0053e8f0: 26 zeroed bytes, 0x59, u32 EDX, u8 a0, the name a1 from +6
// (FUN_004135d0 with the bound 0x7fffffff, so only its NUL stops it), then
// u16 a2 at +0x16 and u16 a3 at +0x18 over whatever ran past +0x15. The
// packet holds the name's first 16 bytes. Deviation: game.exe's copy of a
// name of 20 bytes or more runs on past the packet, over its stack (bugs.md
// 104); here it stops at 16.
// After its queue game.exe sends the same client the player's party_roster
// (FUN_0053da90) from that client's unit (FUN_00537860) to the player unit of
// the id in its game (FUN_005387c0, FUN_00552f60), when there is one.
auto assign_player(std::uint32_t player_id, std::uint8_t class_id, std::span<const std::uint8_t> name, std::uint16_t x,
                   std::uint16_t y) -> Bytes {
    constexpr std::size_t kNameField = 16;
    Bytes out{ 0x59 };
    put_u32(out, player_id);
    put_u8(out, class_id);
    const auto kept = name.first(std::min(name.size(), kNameField));
    out.insert(out.end(), kept.begin(), kept.end());
    out.resize(out.size() + kNameField - kept.size(), 0);
    put_u16(out, x);
    put_u16(out, y);
    return out;
}

// FUN_0053da90: 13 bytes, 0x75, u32 the other player's unit id (+0xc), u16 its
// party id (FUN_00554630), u16 its level (stat 0xc), u16 the viewer's relation
// flags toward it (FUN_0055b350) and u16 the viewer's party button state
// (FUN_0055b3f0): party.md "The mask bits".
auto party_roster(std::uint32_t player_id, std::uint16_t party, std::uint16_t level, std::uint16_t relation,
                  std::uint16_t button) -> Bytes {
    Bytes out{ 0x75 };
    put_u32(out, player_id);
    for (const std::uint16_t word : { party, level, relation, button }) put_u16(out, word);
    return out;
}

// FUN_0053c900 (10), 0053d710 (6), 0053d780 (8), 0053d7e0 (15), 0053d8d0
// (7), 0053d960 (0x15), 0053e060 (0x1a), 0053c8d0 (0x28), 0053d700 (0x61),
// 0053dfe0 (2), 0053cad0 (0x15, 0x78 trade with), 0053d830 (0x26, 0x5e the
// quests open in this game), 0053d840 (0x2a, 0x52 the quest log), 0053d7b0 (7,
// 0x4e a hireling), 0053da10 (0x20, 0x73 a missile), 0053dff0 (6, 0x8a an NPC's
// alert): the first n bytes of the structure at EDX, whose first byte the caller
// set to the id. FUN_0053e8d0 takes n from the stack (a0).
auto record(std::span<const std::uint8_t> filled, std::size_t size) -> Bytes {
    const auto kept = filled.first(std::min(size, filled.size()));
    return { kept.begin(), kept.end() };
}

// FUN_0053bc90: FUN_0053bc50's fields under 0x08.
auto map_hide(std::uint8_t level, std::uint16_t x, std::uint16_t y) -> Bytes {
    Bytes out = map_reveal(level, x, y);
    out[0] = 0x08;
    return out;
}

// FUN_0053bcd0: DL, u8 a0, u32 a1, u8 a2, u16 a3 (+7), u16 a4 (+9).
auto assign_warp(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t warp_class, Place place) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u8(out, warp_class);
    put_u16(out, place.x);
    put_u16(out, place.y);
    return out;
}

// FUN_0053bd10: DL, u8 a0, u32 a1, u16 a2 (+6), a3, a4 (+8, +0xa), u8 a5, a6. It first looks the unit up in the
// client's game and stops on a fatal error (from 0x53bd41) without one; the caller here has the unit in hand.
auto assign_object(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t object_class, Place place,
                   std::uint8_t mode, std::uint8_t interact) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u16(out, object_class);
    put_u16(out, place.x);
    put_u16(out, place.y);
    put_u8(out, mode);
    put_u8(out, interact);
    return out;
}

// FUN_0053e260: 0xa7, DL, u32 a0, u8 a1.
auto set_state(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t state) -> Bytes {
    Bytes out{ 0xa7, unit_type };
    put_u32(out, unit_id);
    put_u8(out, state);
    return out;
}

// FUN_0053e290: the same under 0xa9.
auto end_state(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t state) -> Bytes {
    Bytes out = set_state(unit_type, unit_id, state);
    out[0] = 0xa9;
    return out;
}

namespace {

// Path types 5 and 6 are the ones after a target, 8 goes out as 0xb.
auto follows_target(std::uint8_t path_type) -> bool { return path_type == 5 || path_type == 6; }
auto wire_path_type(std::uint8_t path_type, std::uint8_t following) -> std::uint8_t {
    if (follows_target(path_type)) return following;
    return path_type == 8 ? std::uint8_t{ 0xb } : path_type;
}

// Stat 0x43 held to an i16.
auto wire_velocity(std::int32_t velocity) -> std::uint16_t {
    return static_cast<std::uint16_t>(std::clamp<std::int32_t>(velocity, -0x8000, 0x7fff));
}

} // namespace

// FUN_0053b710: DL, u32 a0, u8 a1, u16 a2, a3, u8 a4 (+0xa), +0xb 0, the path's type (+0xc), stat 0x43 (+0xd), the
// path's byte +0x91 (+0xf). It looks the monster up in the client's game for those and queues nothing without one;
// the caller here has it in hand.
auto monster_to_xy(std::uint8_t id, const MonsterMove& move, Place aim, Place path_end) -> Bytes {
    const Place goal = follows_target(move.path_type) ? path_end : aim;
    Bytes out{ id };
    put_u32(out, move.monster_id);
    put_u8(out, move.command);
    put_u16(out, goal.x);
    put_u16(out, goal.y);
    put_u8(out, move.flag);
    put_u8(out, 0);
    put_u8(out, wire_path_type(move.path_type, 1));
    put_u16(out, wire_velocity(move.velocity));
    put_u8(out, move.path_byte);
    return out;
}

// FUN_0053b5f0: DL, u32 a0, u8 a1, the monster's x, y (+6, +8), u8 a2, u32 a3 (+0xb), u8 a4 (+0xf), +0x10 0, the
// path's type (+0x11), stat 0x43 (+0x12), the path's byte +0x91 (+0x14). Without the monster game.exe reads a null
// unit; the caller here has it in hand.
auto monster_to_unit(std::uint8_t id, const MonsterMove& move, Place from, std::uint8_t target_type, std::uint32_t target_id)
    -> Bytes {
    Bytes out{ id };
    put_u32(out, move.monster_id);
    put_u8(out, move.command);
    put_u16(out, from.x);
    put_u16(out, from.y);
    put_u8(out, target_type);
    put_u32(out, target_id);
    put_u8(out, move.flag);
    put_u8(out, 0);
    put_u8(out, wire_path_type(move.path_type, 2));
    put_u16(out, wire_velocity(move.velocity));
    put_u8(out, move.path_byte);
    return out;
}

// FUN_0053d530: 0x4c, or 0x99 when a6 != 0; DL, u32 a0, u16 a3 (+6), u8 a5 (+8), u8 a1, u32 a2 (+0xa), u16 a4
// (+0xe). It looks the target up in the client's game: one that's there, in none of the rooms near the client's
// player (or the player in no room), makes it FUN_0053d4d0's packet at the target's place.
auto skill_on_unit(std::uint8_t caster_type, std::uint32_t caster_id, std::uint8_t target_type, std::uint32_t target_id,
                   std::uint16_t skill, std::uint16_t word_e, std::uint8_t level, bool alternate,
                   std::optional<Place> unseen_at) -> Bytes {
    if (unseen_at) return skill_at_xy(caster_type, caster_id, unseen_at->x, unseen_at->y, skill, word_e, level, alternate);
    Bytes out{ static_cast<std::uint8_t>(alternate ? 0x99 : 0x4c), caster_type };
    put_u32(out, caster_id);
    put_u16(out, skill);
    put_u8(out, level);
    put_u8(out, target_type);
    put_u32(out, target_id);
    put_u16(out, word_e);
    return out;
}

// FUN_0053c4a0: 0x21, the unit's type, u8 a2, its id (+3), u16 a0 (+7), u8 a1 (+9), the skill's bonus levels (+0xa,
// FUN_00644300). With no client given it sends a monster's to its leader's; who gets it is the caller's here.
// Deviation: game.exe never writes +0xb, so a byte of its stack goes out; zero here. The client doesn't read it.
auto skill_level(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t skill, std::uint8_t base, std::uint8_t bonus,
                 std::uint8_t byte_2) -> Bytes {
    Bytes out{ 0x21, unit_type, byte_2 };
    put_u32(out, unit_id);
    put_u16(out, skill);
    put_u8(out, base);
    put_u8(out, bonus);
    put_u8(out, 0);
    return out;
}

// FUN_0053c5d0: 0x94, u8 the count (fatal at 0x100 or more, from 0x53c5ee), the unit's id (+2), then u16 skill and
// u8 base level (FUN_006442a0 without the bonus) for each of the unit's list, in its order.
auto skill_list(std::uint32_t unit_id, std::span<const SkillEntry> skills) -> std::optional<Bytes> {
    if (skills.size() >= 0x100) return std::nullopt;
    Bytes out{ 0x94, static_cast<std::uint8_t>(skills.size()) };
    put_u32(out, unit_id);
    for (const auto& entry : skills) {
        put_u16(out, entry.skill);
        put_u8(out, entry.level);
    }
    return out;
}

namespace {

// The part of a text before its NUL, which is all a C string holds.
auto c_text(std::string_view text) -> std::string_view { return text.substr(0, text.find('\0')); }
auto put_c_text(Bytes& out, std::string_view text) -> void {
    for (const char letter : c_text(text)) put_u8(out, static_cast<std::uint8_t>(letter));
    put_u8(out, 0);
}

} // namespace

// FUN_0053c940 (EDX the player, a0 its client): 0x5b, u16 the length, the player's id (+3), class (+7), name (+8),
// level (+0x18, stat 0xc), party (+0x1a, FUN_00554630), two zero words, the client's word +0x45e (+0x20), then its
// strings at +0x460 (four bytes) and +0x464 (28 bytes, up to the byte at +0x480). It copies the second with no bound:
// both are held to their fields when the player joins, FUN_00532690 (0x532960..0x532985), which ends the first after 3
// characters at most and the second after 27. Here each is cut at its field, so the length always fits its u16.
// Deviation: game.exe's name copy has no bound, so one of 16 bytes or more runs over the fields after it; cut here.
// After its queue game.exe also sends the player's pets (0x7a / 0x81) to the client told: the caller's here.
auto player_joined(const PlayerJoin& join) -> Bytes {
    constexpr std::size_t kFirstField = 4, kSecondKept = 27;
    Bytes out{ 0x5b };
    put_u16(out, 0);
    put_u32(out, join.player_id);
    put_u8(out, join.class_id);
    put_name(out, c_text(join.name), 16);
    put_u16(out, join.level);
    put_u16(out, join.party);
    put_u32(out, 0);
    put_u16(out, join.word_20);
    put_c_text(out, join.first.substr(0, kFirstField));
    put_c_text(out, join.second.substr(0, kSecondKept));
    out[1] = static_cast<std::uint8_t>(out.size());
    out[2] = static_cast<std::uint8_t>(out.size() >> 8);
    return out;
}

// FUN_0053d9c0: 0x65, u32 EDX, u16 a0.
auto roster_key(std::uint32_t player_id, std::uint16_t key) -> Bytes {
    Bytes out{ 0x65 };
    put_u32(out, player_id);
    put_u16(out, key);
    return out;
}

// FUN_0053db90: 0x82, the owner's id, its name (+5, bound 16), u32 a0 (+0x15), u32 a1 (+0x19). It finds the portal a0
// and its owner in the client's game and sends nothing without both; the caller here has them.
// Deviation: game.exe never writes the bytes after the name's NUL, so its stack's go out; zero here.
auto portal_owner(std::uint32_t owner_id, std::string_view name, std::uint32_t here_id, std::uint32_t there_id) -> Bytes {
    Bytes out{ 0x82 };
    put_u32(out, owner_id);
    put_name(out, c_text(name), 16);
    put_u32(out, here_id);
    put_u32(out, there_id);
    return out;
}

// FUN_0053ddc0: 0x8b, u32 EDX, u8 a0.
auto relationship(std::uint32_t player_id, std::uint8_t state) -> Bytes {
    Bytes out{ 0x8b };
    put_u32(out, player_id);
    put_u8(out, state);
    return out;
}

// FUN_0053de50 (ECX the player told): 0x8c, u32 EDX, u32 a0, u16 a1.
auto player_relation(std::uint32_t player_id, std::uint32_t toward_id, std::uint16_t flags) -> Bytes {
    Bytes out{ 0x8c };
    put_u32(out, player_id);
    put_u32(out, toward_id);
    put_u16(out, flags);
    return out;
}

// FUN_0053df00 (ECX the player told, EDX the player): 0x8d, its id (-1 for none), its party (FUN_00554630).
auto assign_party(std::uint32_t player_id, std::uint16_t party) -> Bytes {
    Bytes out{ 0x8d };
    put_u32(out, player_id);
    put_u16(out, party);
    return out;
}

// FUN_0053c750: EDX a record, its bytes 0..9 as they are (id, type, language, unit type, u32 unit id, colour, +9),
// the name at +0xa (bound 16) and the message at +0x1a (fatal at 0x100 bytes or more, from 0x53c78f), each with its
// NUL and nothing between.
auto chat(const ChatLine& line) -> std::optional<Bytes> {
    constexpr std::size_t kNameKept = 15, kMessageLimit = 0x100;
    if (c_text(line.message).size() >= kMessageLimit) return std::nullopt;
    Bytes out{ line.id, line.type, line.language, line.unit_type };
    put_u32(out, line.unit_id);
    put_u8(out, line.colour);
    put_u8(out, line.byte_9);
    put_c_text(out, line.name.substr(0, kNameKept));
    put_c_text(out, line.message);
    return out;
}

// FUN_0053c850: the 0x28 bytes at EDX, fatal (from 0x53c88a) when the name at +8 is 0x10 bytes or longer.
auto event_message(std::span<const std::uint8_t> filled) -> std::optional<Bytes> {
    constexpr std::size_t kRecord = 0x28, kName = 8, kNameField = 16;
    if (filled.size() < kRecord) return std::nullopt;
    const auto name = filled.subspan(kName, kNameField);
    if (std::ranges::find(name, std::uint8_t{ 0 }) == name.end()) return std::nullopt;
    return record(filled, kRecord);
}

// FUN_0053b400: DL, u32 a0.
auto id_dword(std::uint8_t id, std::uint32_t word) -> Bytes {
    Bytes out{ id };
    put_u32(out, word);
    return out;
}

// FUN_0053b470: DL, u8 a0, u32 a1, u8 a2, u8 a3, u32 a4 (+8). Its caller FUN_00581a20 passes 0x0e, 2, the object's id,
// 3, bit 1 of its +0xc4 and its mode.
auto object_state(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint8_t byte_7,
                  std::uint32_t mode) -> Bytes {
    Bytes out{ id, unit_type };
    put_u32(out, unit_id);
    put_u8(out, command);
    put_u8(out, byte_7);
    put_u32(out, mode);
    return out;
}

// FUN_0053c1d0: DL, u32 a0, u8 a1 (the word is fatal at 0xff or more, from 0x53c1ea), u32 a2. Its caller FUN_00548520
// sends 0x20 to a client whose own player isn't the unit (-1 for none), else FUN_0053be40's.
auto player_stat(std::uint8_t id, std::uint32_t player_id, std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes> {
    if (stat >= kStatLimit) return std::nullopt;
    Bytes out{ id };
    put_u32(out, player_id);
    put_u8(out, static_cast<std::uint8_t>(stat));
    put_u32(out, value);
    return out;
}

// FUN_0053d850: 0x11, DL, u32 a0, u16 a1.
auto unit_overlay(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t overlay) -> Bytes {
    Bytes out{ 0x11, unit_type };
    put_u32(out, unit_id);
    put_u16(out, overlay);
    return out;
}

// FUN_0053d220: 0x3f, u8 a0, or 0xff when a1 != 0, EDX's id (+2, 0 for none), u16 a3 (+6). a2 isn't read.
auto stackable_used(std::uint8_t cursor, bool cleared, std::uint32_t item_id, std::uint16_t skill) -> Bytes {
    Bytes out{ 0x3f, cleared ? std::uint8_t{ 0xff } : cursor };
    put_u32(out, item_id);
    put_u16(out, skill);
    return out;
}

// FUN_0053d3c0: 0x48, EDX's type (6 for none), u8 a0, its id (+3, -1 for none), four zeros.
auto check_equipment_48(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t byte_2) -> Bytes {
    Bytes out{ 0x48, unit_type, byte_2 };
    put_u32(out, unit_id);
    put_u32(out, 0);
    return out;
}

// FUN_0053d370: the same under 0x47, +2 zero.
auto check_equipment(std::uint8_t unit_type, std::uint32_t unit_id) -> Bytes {
    Bytes out = check_equipment_48(unit_type, unit_id, 0);
    out[0] = 0x47;
    return out;
}

// FUN_0053d880: 0x57, u32 EDX, u8 a0, u16 a1 (+6), a2, a3, a4. Its caller FUN_00597c70 passes 1, the name seed
// (FUN_005a0140), the mod list's bytes 0 and 1, its byte 2 and FUN_005a0180(monster, 4).
auto monster_enchants(std::uint32_t unit_id, std::uint8_t unit_type, const MonsterEnchant& enchant) -> Bytes {
    Bytes out{ 0x57 };
    put_u32(out, unit_id);
    put_u8(out, unit_type);
    for (const std::uint16_t word : { enchant.name_seed, enchant.mods_0_1, enchant.mod_2, enchant.champion }) put_u16(out, word);
    return out;
}

// FUN_0053d900 (EDX the object): 0x60, the low byte of FUN_006222c0, its data's byte +4 (read with no null test), its id.
auto portal_state(std::uint8_t state, std::uint8_t area, std::uint32_t object_id) -> Bytes {
    Bytes out{ 0x60, state, area };
    put_u32(out, object_id);
    return out;
}

// FUN_0053da40: 0x74, u8 a1, EDX's id, a0's id (each -1 for none).
auto assign_corpse(std::uint8_t flag, std::uint32_t player_id, std::uint32_t corpse_id) -> Bytes {
    Bytes out{ 0x74, flag };
    put_u32(out, player_id);
    put_u32(out, corpse_id);
    return out;
}

// FUN_0053db20: 0x7b, DL, u16 a0 & 0xfff (0x8000 set when a1 != 0), u32 a2.
auto skill_hotkey(std::uint8_t slot, std::uint32_t skill, bool left, std::uint32_t item_id) -> Bytes {
    Bytes out{ 0x7b, slot };
    put_u16(out, static_cast<std::uint16_t>((skill & 0xfff) | (left ? 0x8000u : 0u)));
    put_u32(out, item_id);
    return out;
}

// FUN_0053e110: 0x97.
auto weapon_switch() -> Bytes { return { 0x97 }; }

// FUN_0053e0a0: 0x98, u32 EDX, u16 a0. Its caller FUN_00571f90 sends it for monster 0x210 (the Evil Hut) with its AI
// control's spawn class (FUN_0058f710).
auto hut_spawn(std::uint32_t unit_id, std::uint16_t monster_class) -> Bytes {
    Bytes out{ 0x98 };
    put_u32(out, unit_id);
    put_u16(out, monster_class);
    return out;
}

// FUN_0053e0e0: 0x9b, u16 DX, u32 a0 (its callers in PlayerPets.cpp: the merc's node's word and FUN_006637b0's cost).
auto merc_revive_cost(std::uint16_t name, std::uint32_t cost) -> Bytes {
    Bytes out{ 0x9b };
    put_u16(out, name);
    put_u32(out, cost);
    return out;
}

// FUN_0053de20 (0x8c), FUN_0053dec0 (0x8d) and FUN_0053df80 (0x8e): ECX the game. Each makes player_relation's,
// assign_party's or corpse's bytes once and walks the game's players (FUN_005538d0, all but those with state 7) with a
// callback, FUN_0053ddf0, FUN_0053de90 or FUN_0053df50: EDX the player, whose client (FUN_005531c0) queues the packet.
auto send_to_all(std::span<PacketQueue* const> clients, std::span<const std::uint8_t> packet) -> void {
    for (PacketQueue* const client : clients)
        if (client != nullptr) client->push(packet);
}

// FUN_0053e130 (ECX the client): 0x16, u16 9 x count + 13, u8 the client's count (+0x3bc), then its 9-byte records at
// +0x1cc. It writes them straight into the queue's head block and nothing for a count of 0; its caller FUN_0052da00
// asks for as many as still fit there.
// Deviation: the length is 9 more than what it writes, so 9 bytes of the block's old contents go out; zero here. The
// client (0x45d2e0) reads the records alone.
auto unit_places(std::span<const UnitPlace> units) -> Bytes {
    constexpr std::size_t kUnwritten = 9;
    if (units.empty()) return {};
    Bytes out{ 0x16 };
    put_u16(out, static_cast<std::uint16_t>(9 * units.size() + 4 + kUnwritten));
    put_u8(out, static_cast<std::uint8_t>(units.size()));
    for (const auto& unit : units) {
        put_u8(out, unit.unit_type);
        put_u32(out, unit.unit_id);
        put_u16(out, unit.place.x);
        put_u16(out, unit.place.y);
    }
    out.resize(out.size() + kUnwritten, 0);
    return out;
}

namespace {

// The packet's length byte once the item is in; past this game.exe stops.
constexpr std::size_t kItemPacketMost = 0xfc;

// Both packets' first eight bytes: id, event, length (set last), category, u32 item id.
auto item_head(std::uint8_t id, ItemEvent event, const ItemPiece& item) -> Bytes {
    Bytes out{ id, static_cast<std::uint8_t>(event), 0, item.category };
    put_u32(out, item.item_id);
    return out;
}

auto item_tail(Bytes out, std::span<const std::uint8_t> bits) -> std::optional<Bytes> {
    if (out.size() + bits.size() > kItemPacketMost) return std::nullopt;
    out.insert(out.end(), bits.begin(), bits.end());
    out[2] = static_cast<std::uint8_t>(out.size());
    return out;
}

} // namespace

// FUN_0053eae0 (ECX the client, EDX the item, a0 the event, a1 flags, a2 header only): 0x9c, the event, u8 length,
// the category (FUN_00623d60), u32 item id (-1 none), the bits FUN_006313e0 writes. a1 goes into the item's flags
// (+0x18) for the writing and the old ones come back; then its contents (item_contents). Each event has its sender:
// FUN_0053ec00 New, FUN_0053ec20 PickedUp (which first zeroes the item's place), FUN_0053ec90 Dropped, FUN_0053ecf0
// InView, FUN_0053ed50 IntoGrid, FUN_0053edb0 Updated, FUN_0053ee10 GridSwapped, FUN_0053ee70 IntoBelt, FUN_0053eed0
// OutOfBelt, FUN_0053eef0 BeltSwapped, FUN_0053ef10 OntoCursor, and FUN_0053ef30 by its code: 0x38 IntoStore (header
// only for quality 4 to 9 not identified), 0x39 OutOfStore (written with the page byte +0x47 in +0x45's stead).
// ponytail: nothing in d2d writes an item's network bits (d2s_write.hpp writes a save's), so no caller has them yet.
auto item_in_world(ItemEvent event, const ItemPiece& item) -> std::optional<Bytes> {
    return item_tail(item_head(0x9c, event, item), item.bits);
}

// FUN_0053cef0 (EDX the owner, a0 the item, a1 the event, a2 flags, a3 header only): 0x9d, as 0x9c, then the owner's
// type and id and the bits from +0xd. Its senders: FUN_0053d090 Equipped, FUN_0053d0b0 HandsSwapped, FUN_0053d0d0
// Unequipped, FUN_0053d0f0 BodySwapped, FUN_0053d110 WeaponsSwitched, FUN_0053d2c0 UnequippedIntoGrid, FUN_0053d350
// Placed14, FUN_0053d420 Placed15, FUN_0053d4b0 OneOntoCursor.
auto item_owned(ItemEvent event, const ItemPiece& item, std::uint8_t owner_type, std::uint32_t owner_id) -> std::optional<Bytes> {
    Bytes out = item_head(0x9d, event, item);
    put_u8(out, owner_type);
    put_u32(out, owner_id);
    return item_tail(std::move(out), item.bits);
}

// FUN_0053ea50 (EDX the item, a0 its flags as sent): with an ItemsTxt hasinv (+0x137), an inventory and no flag 0x20,
// each item in it goes out as 0x9d event 0x13 owned by this one, its own flags with a0 and 8 added.
auto item_contents(std::uint32_t item_id, bool sealed, std::span<const ItemPiece> inside) -> std::optional<std::vector<Bytes>> {
    constexpr std::uint8_t kItemType = 4;
    std::vector<Bytes> out;
    if (sealed) return out;
    for (const auto& item : inside) {
        auto packet = item_owned(ItemEvent::Contained, item, kItemType, item_id);
        if (!packet) return std::nullopt;
        out.push_back(std::move(*packet));
    }
    return out;
}

// FUN_0053e2e0 (ECX the client, EDX the monster; nothing for another unit): 0xac, u32 id, u16 class, u16 x, u16 y
// (its path's, 0 without one), u8 life (FUN_005a5650), u8 total length, then the bits.
// The boss block is for a monster with a mod (FUN_005a0380) or unit flag +0xc4 bit 9; its flags are FUN_005a0180's 4,
// 8, 2, 0x10 and 0x40, its row FUN_005a01e0, its seed FUN_005a0140. The hirer is the player FUN_0058f0d0 finds when
// the monster is his PetType row 7 (FUN_00574a20). The owner is +0x98 when flag +0xc8 bit 10 is set and +0x94 is 0; 28
// of its 31 bits are kept. The stats are the list FUN_006257d0(unit, 0, 0x40), those whose ItemStatCost flags (+4) have
// the byte at 0x6ce268 and whose send bits (+8) aren't 0: a list with none of them takes a second 0 bit.
auto assign_monster(const MonsterAssign& monster) -> Bytes {
    constexpr std::size_t kHead = 0xd, kMostMods = 9;
    std::array<std::uint8_t, 0xf4> buffer{};
    BitWriter writer(buffer);
    const auto bits = [&](std::uint32_t value, int count) { writer.write(static_cast<std::int32_t>(value), count); };
    const auto flag = [&](bool set) { bits(set ? 1 : 0, 1); };

    const bool mode_kept = monster.mode == 0 || monster.mode == 8 || monster.mode == 9 || monster.mode == 0xc;
    bits(mode_kept ? monster.mode : 1, 4);
    flag(!monster.components.empty());
    for (const auto& component : monster.components)
        bits(component.value, component.choices < 3 ? 1 : std::bit_width(static_cast<unsigned>(component.choices - 1)));

    flag(monster.boss.has_value());
    if (monster.boss) {
        const auto& boss = *monster.boss;
        for (const bool set : { boss.champion, boss.unique, boss.superunique, boss.minion, boss.ghostly }) flag(set);
        if (boss.superunique) bits(boss.super_row, 16);
        for (const std::uint8_t mod : boss.mods.first(std::min(boss.mods.size(), kMostMods))) {
            if (mod == 0) break;
            bits(mod, 8);
        }
        bits(0, 8);
        bits(boss.name_seed, 16);
        flag(boss.hirer.has_value());
        if (boss.hirer) bits(*boss.hirer, 32);
    }

    flag(monster.owner.has_value());
    if (monster.owner) bits(*monster.owner & 0x0fffffff, 31);

    bool any = false;
    if (monster.stats) {
        for (const auto& stat : *monster.stats) {
            if (stat.value_bits <= 0) continue;
            if (!any) flag(true);
            any = true;
            bits(stat.stat, 9);
            bits(stat.param, stat.param_bits);
            bits(static_cast<std::uint32_t>(stat.value), stat.value_bits);
        }
        if (any) bits(0x1ff, 9);
        else flag(false);
    }
    if (!any) flag(false);

    Bytes out{ 0xac };
    put_u32(out, monster.unit_id);
    put_u16(out, monster.monster_class);
    put_u16(out, monster.place.x);
    put_u16(out, monster.place.y);
    put_u8(out, monster.life);
    const auto used = static_cast<std::size_t>(writer.cursor().bytes_used());
    put_u8(out, static_cast<std::uint8_t>(kHead + used));
    out.insert(out.end(), buffer.begin(), buffer.begin() + static_cast<std::ptrdiff_t>(used));
    return out;
}

} // namespace d2d::net::d2gs::scmd
