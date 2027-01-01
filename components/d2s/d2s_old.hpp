// SPDX-License-Identifier: GPL-3.0-or-later
// Pre-1.09 .d2s save loader primitives (game.exe 1.14d FUN_00530f40,
// FUN_00532f30, FUN_005337f0, FUN_005339a0, FUN_00533a70, FUN_00533bf0,
// FUN_00533f70, FUN_00663790). Issue #1235.
#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <span>
#include <utility>

namespace d2d::d2s::old {

// Bitstream reader matching game.exe's FUN_00410e40 / FUN_00411020 / FUN_00411030 / FUN_00410e90.
// Reads LSB-first up to 32 bits per call; reads past end yield 0 bits safely.
struct BitReader {
    std::span<const std::byte> data;
    std::size_t bit_pos = 0;

    [[nodiscard]] std::uint32_t read_u(int bits) noexcept {
        if (bits <= 0) return 0;
        std::uint32_t value = 0;
        for (int idx = 0; idx < bits; ++idx) {
            const std::size_t byte_idx = (bit_pos + std::size_t(idx)) >> 3;
            const std::size_t bit_off = (bit_pos + std::size_t(idx)) & 7u;
            if (byte_idx < data.size()) {
                const auto bit = (static_cast<std::uint32_t>(data[byte_idx]) >> bit_off) & 1u;
                value |= (bit << idx);
            }
        }
        bit_pos = std::min(bit_pos + std::size_t(bits), data.size() * 8u);
        return value;
    }

    [[nodiscard]] std::int32_t read_s(int bits) noexcept {
        const std::uint32_t raw = read_u(bits);
        if (bits <= 0 || bits >= 32) return static_cast<std::int32_t>(raw);
        const std::uint32_t sign = 1u << (bits - 1);
        return static_cast<std::int32_t>((raw ^ sign) - sign);
    }

    [[nodiscard]] std::size_t bytes_used() const noexcept { return (bit_pos + 7u) >> 3; }
};

// Parsed pre-1.09 item record (0x48 bytes in game.exe, FUN_00532f30).
struct OldItemRecord {
    std::uint8_t mode = 0;              // +0x00 (5 bits)
    std::uint8_t body_loc = 0;          // +0x01 (3 bits)
    std::uint32_t grid_index = 0;       // +0x02 (12 bits, or 1 for simple)
    std::int32_t item_id = 0;           // +0x06 (resolved from code / compact id)
    std::uint8_t slot_x = 0;            // +0x0a (3 bits)
    std::uint8_t quality = 0;           // +0x0b (4 bits)
    std::int32_t seed_low = 0;          // +0x0c (20 bits signed)
    std::uint32_t level = 0;            // +0x10 (8 bits)
    std::uint32_t graphics = 0;         // +0x14 (8 bits)
    std::uint32_t pos_x = 0;            // +0x18 (5 bits)
    std::uint32_t pos_y = 0;            // +0x1c (3 bits)
    std::int32_t owner_or_mod = 0;      // +0x20 (10 bits signed, or 3 bits for simple ear)
    std::uint32_t flags = 0;            // +0x24 (32 bits)
    std::uint32_t extra0 = 0;           // +0x28 (32 bits)
    std::uint32_t extra1 = 0;           // +0x2c (32 bits)
    std::uint8_t page = 0;              // +0x30 (8 bits)
    std::uint8_t ear_level = 0;         // +0x31 (8 bits)
    std::array<char, 16> ear_name{};    // +0x32 (16 x 7-bit chars)
    std::uint16_t format_ver = 0;       // +0x42 (10 bits when compact/0x200000)
    std::uint32_t code = 0;             // +0x44 (4-byte ASCII code, "ear " = 0x20726165)
    std::size_t bytes_consumed = 0;     // FUN_00532f30 return value
};

// Item-make specification (0x84 bytes in game.exe, FUN_00530f40 -> FUN_00558d90).
struct OldItemMakeSpec {
    std::uint32_t grid_index = 0;       // +0x0c <- record +0x02
    std::int32_t item_id = 0;           // +0x14 <- record +0x06
    std::uint32_t slot_x = 0;           // +0x18 <- u8 record +0x0a
    std::uint32_t pos_x = 0;            // +0x1c <- record +0x18
    std::uint32_t pos_y = 0;            // +0x20 <- record +0x1c
    std::uint32_t flag_24 = 0;          // +0x24 = 0
    std::uint16_t ver_28 = 1;           // +0x28 = 1
    std::uint16_t format_ver = 0;       // +0x2a <- u16 record +0x42
    std::uint32_t flag_2c = 1;          // +0x2c = 1
    std::uint32_t quality = 0;          // +0x30 <- u8 record +0x0b
    std::int32_t seed_low = 0;          // +0x34 <- record +0x0c
    std::uint32_t level = 0;            // +0x38 <- record +0x10
    std::uint32_t graphics = 0;         // +0x3c <- record +0x14
    std::int32_t owner_or_mod = 0;      // +0x40 <- record +0x20
    std::uint32_t flags = 0;            // +0x44 <- record +0x24
    std::uint32_t extra0 = 0;           // +0x48 <- record +0x28
    std::uint32_t extra1 = 0;           // +0x4c <- record +0x2c
    std::uint8_t ear_level = 0;         // +0x50 <- u8 record +0x31
    std::array<char, 16> ear_name{};    // +0x58 <- NUL-terminated copy of record +0x32
    std::uint8_t page = 0;              // passed to FUN_00628280
};

inline constexpr std::uint32_t kOldFlagEar = 0x00010000u;
inline constexpr std::uint32_t kOldFlagCompact = 0x00100000u;
inline constexpr std::uint32_t kOldFlagExtended = 0x00200000u;
inline constexpr std::uint32_t kOldCodeEar = 0x20726165u;  // "ear " LE
inline constexpr std::uint16_t kOldItemMagic = 0x4D4Au;    // "JM" LE

// FUN_00532f30: parse one pre-1.09 item record from `bytes`.
// `code_to_id`: resolves a 4-byte item code (e.g. "ear ") to its txt id (FUN_00633680).
// `legacy_id_to_code`: resolves a 10-bit legacy item index to (item_id, code) (FUN_006335a0/006335f0).
inline OldItemRecord parse_old_item_record(
    std::span<const std::byte> bytes,
    const std::function<std::int32_t(std::uint32_t)>& code_to_id = {},
    const std::function<std::pair<std::int32_t, std::uint32_t>(std::int32_t)>& legacy_id_to_code = {}) {
    OldItemRecord rec;
    BitReader bits{ bytes.subspan(0, std::min<std::size_t>(bytes.size(), 0x40)) };
    rec.flags = bits.read_u(32);

    const auto lookup_id = [&](std::uint32_t code) -> std::int32_t {
        return code_to_id ? code_to_id(code) : -1;
    };

    if ((rec.flags & kOldFlagCompact) != 0) {
        if ((rec.flags & kOldFlagExtended) != 0) {
            // Compact + extended (0x532f88..0x533053)
            rec.format_ver = static_cast<std::uint16_t>(bits.read_u(10) & 0xFFu);
            rec.mode = static_cast<std::uint8_t>(bits.read_u(5));
            rec.grid_index = 1;
            rec.slot_x = static_cast<std::uint8_t>(bits.read_u(3));
            rec.pos_x = bits.read_u(5);
            rec.pos_y = bits.read_u(3);
            rec.page = static_cast<std::uint8_t>(bits.read_u(8));
            if ((rec.flags & kOldFlagEar) != 0) {
                rec.code = kOldCodeEar;
                rec.owner_or_mod = static_cast<std::int32_t>(bits.read_u(3));
                rec.ear_level = static_cast<std::uint8_t>(bits.read_u(8));
                for (std::size_t idx = 0; idx < 16; ++idx) {
                    rec.ear_name[idx] = static_cast<char>(bits.read_u(7));
                }
            } else {
                rec.code = bits.read_u(32);
            }
        } else {
            // Compact, not extended (0x533054..0x533144)
            rec.format_ver = static_cast<std::uint16_t>(bits.read_u(10) & 0xFFu);
            rec.code = bits.read_u(32);
            rec.mode = static_cast<std::uint8_t>(bits.read_u(5));
            rec.body_loc = static_cast<std::uint8_t>(bits.read_u(3));
            rec.grid_index = bits.read_u(12) & 0xFFu;  // 0x533099: movzx edx, al
            rec.slot_x = static_cast<std::uint8_t>(bits.read_u(3));
            rec.quality = static_cast<std::uint8_t>(bits.read_u(4));
            rec.seed_low = bits.read_s(20);
            rec.level = bits.read_u(8);
            rec.graphics = bits.read_u(8);
            rec.pos_x = bits.read_u(5);
            rec.pos_y = bits.read_u(3);
            rec.owner_or_mod = bits.read_s(10);
            rec.extra0 = bits.read_u(32);
            rec.extra1 = bits.read_u(32);
            rec.page = static_cast<std::uint8_t>(bits.read_u(8));
        }
        rec.item_id = lookup_id(rec.code);
        rec.bytes_consumed = bits.bytes_used();
        return rec;
    }

    // Legacy (non-compact) formats always return 0x19 (25) bytes (0x533224, 0x53332c, 0x533345).
    rec.format_ver = 0;
    if ((rec.flags & kOldFlagEar) != 0) {
        // Legacy ear (0x53317b..0x53322d)
        rec.mode = static_cast<std::uint8_t>(bits.read_u(5));
        rec.grid_index = 1;
        (void)bits.read_s(10);
        rec.item_id = lookup_id(kOldCodeEar);
        rec.slot_x = static_cast<std::uint8_t>(bits.read_u(3));
        rec.pos_x = bits.read_u(5);
        rec.pos_y = bits.read_u(3);
        rec.owner_or_mod = bits.read_s(10);
        rec.page = static_cast<std::uint8_t>(bits.read_u(8));
        rec.ear_level = static_cast<std::uint8_t>(bits.read_u(8));
        for (std::size_t idx = 0; idx < 16; ++idx) {
            const char chr = static_cast<char>(bits.read_u(7));
            rec.ear_name[idx] = chr;
            if (chr == '\0') break;
        }
        rec.code = kOldCodeEar;
        rec.bytes_consumed = 0x19;
        return rec;
    }

    // Legacy full item (0x53322e..0x53334e)
    rec.mode = static_cast<std::uint8_t>(bits.read_u(5));
    rec.body_loc = static_cast<std::uint8_t>(bits.read_u(3));
    rec.grid_index = bits.read_u(12) & 0xFFu;  // 0x533252: movzx edx, al
    const std::int32_t legacy_idx = bits.read_s(10);
    rec.slot_x = static_cast<std::uint8_t>(bits.read_u(3));
    rec.quality = static_cast<std::uint8_t>(bits.read_u(4));
    rec.seed_low = bits.read_s(20);
    rec.level = bits.read_u(8);
    rec.graphics = bits.read_u(8);
    rec.pos_x = bits.read_u(5);
    rec.pos_y = bits.read_u(3);
    rec.owner_or_mod = bits.read_s(10);
    rec.extra0 = bits.read_u(32);
    rec.extra1 = bits.read_u(32);
    rec.page = static_cast<std::uint8_t>(bits.read_u(8));
    if (legacy_idx >= 0 && legacy_id_to_code) {
        const auto [resolved_id, resolved_code] = legacy_id_to_code(legacy_idx);
        rec.item_id = resolved_id;
        rec.code = resolved_code;
    } else {
        rec.item_id = -1;
        rec.code = 0;
    }
    rec.bytes_consumed = 0x19;
    return rec;
}

// FUN_00530f40: build the 0x84-byte item-make specification from a parsed OldItemRecord.
inline OldItemMakeSpec build_old_item_make_spec(const OldItemRecord& rec) noexcept {
    OldItemMakeSpec spec;
    spec.grid_index = rec.grid_index;
    spec.item_id = rec.item_id;
    spec.slot_x = rec.slot_x;
    spec.pos_x = rec.pos_x;
    spec.pos_y = rec.pos_y;
    spec.flag_24 = 0;
    spec.ver_28 = 1;
    spec.format_ver = rec.format_ver;
    spec.flag_2c = 1;
    spec.quality = rec.quality;
    spec.seed_low = rec.seed_low;
    spec.level = rec.level;
    spec.graphics = rec.graphics;
    spec.owner_or_mod = rec.owner_or_mod;
    spec.flags = rec.flags;
    spec.extra0 = rec.extra0;
    spec.extra1 = rec.extra1;
    spec.ear_level = rec.ear_level;
    spec.page = rec.page;
    for (std::size_t idx = 0; idx < spec.ear_name.size() - 1; ++idx) {
        spec.ear_name[idx] = rec.ear_name[idx];
        if (rec.ear_name[idx] == '\0') break;
    }
    spec.ear_name.back() = '\0';
    return spec;
}

// FUN_00533f70: remap one pre-1.09 hotkey raw skill byte.
// 0x9c..0xd8 shift by +0x41; 0xff maps to 0xffffffff (unbound).
inline std::uint32_t remap_old_hotkey_skill(std::uint8_t raw) noexcept {
    if (raw >= 0x9Cu && raw <= 0xD8u) return std::uint32_t(raw) + 0x41u;
    if (raw == 0xFFu) return 0xFFFFFFFFu;
    return raw;
}

struct OldHotkeySlot {
    std::uint32_t skill = 0xFFFFFFFFu;
    std::uint8_t side = 0;
};

struct OldHotkeysResult {
    std::array<OldHotkeySlot, 8> slots{};  // client slots 8..15
    bool has_swap = false;
    std::uint32_t left_swap = 0;
    std::uint32_t right_swap = 0;
    std::size_t bytes_consumed = 0;
};

// FUN_00533f70: parse extra hotkeys (version > 0x48: 8 x 6 bytes) and weapon swap (version > 0x51: 2 x u32).
inline OldHotkeysResult parse_old_hotkeys(std::span<const std::byte> bytes, std::uint32_t version) noexcept {
    OldHotkeysResult out;
    out.bytes_consumed = 0x30;  // 0x533f9a: always 0x30 when client is non-null, even for v <= 0x48
    if (version <= 0x48u) return out;
    for (std::size_t idx = 0; idx < 8; ++idx) {
        const std::size_t off = idx * 6;
        if (off + 2 > bytes.size()) break;
        const auto raw_skill = static_cast<std::uint8_t>(bytes[off]);
        const auto side = static_cast<std::uint8_t>(bytes[off + 1]);
        out.slots[idx] = { remap_old_hotkey_skill(raw_skill), side };
    }
    if (version > 0x51u && bytes.size() >= 0x38) {
        std::memcpy(&out.left_swap, bytes.data() + 0x30, 4);
        std::memcpy(&out.right_swap, bytes.data() + 0x34, 4);
        out.has_swap = true;
        out.bytes_consumed = 0x38;
    }
    return out;
}

// FUN_00533a70: pre-1.09 mercenary exp-per-level factor table (hireling id 0..0x1b, default 0x3c0).
inline std::uint32_t old_merc_exp_factor(std::uint16_t merc_type, int level) noexcept {
    switch (merc_type) {
        case 0: case 1:
            if (level >= 0x31) return 0x190u;
            return level < 0x19 ? 0x64u : 0xC8u;
        case 2: case 3:
            return level < 0x31 ? 0xDCu : 0x1B8u;
        case 4: case 5: case 12: case 13: case 14: case 21: case 23:
            return 0x1E0u;
        case 6: case 7: case 8:
            if (level >= 0x37) return 0x1A4u;
            return level < 0x1F ? 0x69u : 0xD2u;
        case 9: case 10: case 11:
            return level < 0x37 ? 0xE6u : 0x1CCu;
        case 15: case 17:
            if (level >= 0x3D) return 0x1B8u;
            return level < 0x25 ? 0x6Eu : 0xDCu;
        case 16:
            if (level >= 0x3D) return 0x104u;
            return level < 0x25 ? 0x73u : 0xE6u;
        case 18: case 20:
            return level < 0x3D ? 0xE6u : 0x1CCu;
        case 19:
            return level < 0x3D ? 0xF0u : 0x1E0u;
        case 22:
            return 0x1F4u;
        case 24: case 25:
            if (level >= 0x4B) return 0x370u;
            return level < 0x2A ? 0xDCu : 0x1B8u;
        case 26: case 27:
            return level < 0x4B ? 0x1CCu : 0x398u;
        default:
            return 0x3C0u;
    }
}

struct OldMercExpResult {
    int level = 1;
    std::uint32_t exp = 0;
};

// FUN_00533bf0 + FUN_00663790: recompute pre-1.09 mercenary level and floor exp to hireling table.
inline OldMercExpResult recompute_old_merc_exp(
    std::uint16_t merc_type,
    std::uint32_t exp,
    std::uint32_t row_exp_per_lvl = 0,
    bool has_row = false) noexcept {
    int level = 1;
    const std::uint32_t first_need = old_merc_exp_factor(merc_type, 2) * 18u;
    if (first_need <= exp) {
        int next = 2;
        while (next < 0x63) {
            ++next;
            ++level;
            const std::uint32_t need = old_merc_exp_factor(merc_type, next) * std::uint32_t(next + 1) * std::uint32_t(next) * 3u;
            if (need > exp) break;
        }
    }
    std::uint32_t out_exp = exp;
    if (has_row) {
        const auto lvl = std::uint32_t(level);
        const std::uint32_t floor_exp = (lvl + 1u) * lvl * lvl * row_exp_per_lvl;
        if (floor_exp > exp) out_exp = floor_exp;
    }
    return { level, out_exp };
}

// FUN_005339a0: validate pre-1.09 corpse section header and count.
// Returns 0 on valid header/loop, 1 if version outside 0x47..0x60, 0xe if missing "JM" magic.
inline std::uint32_t parse_old_corpse_section(
    std::span<const std::byte> bytes,
    std::uint32_t version,
    std::size_t& out_consumed,
    const std::function<std::uint32_t(std::span<const std::byte>, std::uint32_t, std::size_t&)>& read_corpse_items) {
    out_consumed = 0;
    if (version < 0x47u || version > 0x60u) return 1u;
    if (bytes.size() < 4) return 0xEu;
    std::uint16_t magic = 0;
    std::uint16_t count = 0;
    std::memcpy(&magic, bytes.data(), 2);
    std::memcpy(&count, bytes.data() + 2, 2);
    if (magic != kOldItemMagic) return 0xEu;

    std::size_t pos = 4;
    for (std::uint16_t idx = 0; idx < count; ++idx) {
        if (pos > bytes.size()) return 1u;
        std::size_t step = 0;
        const std::uint32_t status = read_corpse_items ? read_corpse_items(bytes.subspan(pos), version, step) : 1u;
        if (status != 0u) return status;
        if (step > bytes.size() - pos) return 1u;
        pos += step;
    }
    out_consumed = pos;
    return 0u;
}

// FUN_005337f0: version dispatch between v0x47 (FUN_00533350) and v0x48..0x60 (FUN_005335e0).
enum class OldItemSectionVersion : std::uint8_t {
    kInvalid,
    kV47,
    kV48Plus,
};

inline OldItemSectionVersion classify_old_item_version(std::uint32_t version) noexcept {
    if (version == 0x47u) return OldItemSectionVersion::kV47;
    if (version >= 0x48u && version <= 0x60u) return OldItemSectionVersion::kV48Plus;
    return OldItemSectionVersion::kInvalid;
}

}  // namespace d2d::d2s::old
