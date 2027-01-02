// SPDX-License-Identifier: GPL-3.0-or-later
#include "d2s.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>

namespace d2d::d2s {

std::array<std::uint8_t, 32> Header::look() const {
    std::array<std::uint8_t, 32> gear_look{};
    std::copy(appearance.begin(), appearance.end(), gear_look.begin());
    std::copy(tints.begin(), tints.end(), gear_look.begin() + 16);
    return gear_look;
}

void Header::set_look(const std::array<std::uint8_t, 32>& look) {
    std::copy(look.begin(), look.begin() + 16, appearance.begin());
    std::copy(look.begin() + 16, look.end(), tints.begin());
}

bool Header::quest_flag(int diff, int quest, int bit) const noexcept {
    const int bit_index = quest * 16 + bit;
    if (diff < 0 || diff > 2 || bit_index < 0 || bit_index >= 96 * 8) return false;
    return quests[std::size_t(diff)][std::size_t(bit_index >> 3)] >> (bit_index & 7) & 1;
}

bool Header::waypoint(int diff, int waypoint_index) const noexcept {
    if (diff < 0 || diff > 2 || waypoint_index < 0 || waypoint_index >= 40) return false;
    return waypoints[std::size_t(diff)][std::size_t(waypoint_index >> 3)] >> (waypoint_index & 7) & 1;
}

int Header::active_difficulty() const noexcept {
    for (int i = 0; i < 3; ++i) if (difficulty[std::size_t(i)] & 0x80) return i;
    return 0;
}

int Header::active_act() const noexcept {
    const int act = difficulty[std::size_t(active_difficulty())] & 0x7f;
    return act >= 5 ? 0 : act;
}

bool sections_good(std::span<const std::byte> bytes) {
    constexpr std::size_t kQuests = 0x14f, kWaypoints = 0x279, kSpeeches = 0x2c9, kEnd = kSpeeches + 0x34;
    if (bytes.size() < kEnd) return false;
    const auto word = [&](std::size_t off) { std::uint16_t value; std::memcpy(&value, bytes.data() + off, 2); return value; };
    if (std::memcmp(bytes.data() + kQuests, "Woo!", 4) != 0 || word(kQuests + 4) != 6 || word(kQuests + 6) != 0) return false;
    if (std::memcmp(bytes.data() + kWaypoints, "WS", 2) != 0) return false;
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty)
        if (const auto slot = word(kWaypoints + 8 + difficulty * 24); slot != 0 && slot != 0x101 && slot != 0x102) return false;
    return word(kSpeeches) == 0x7701;
}

std::optional<Header> unsupported_save_header(std::span<const std::byte> bytes) {
    if (bytes.size() < 0x82) return std::nullopt;
    const auto rd32 = [&](std::size_t off) { std::uint32_t value; std::memcpy(&value, bytes.data() + off, 4); return value; };
    Header header;
    header.version = rd32(0x04);
    if (rd32(0x00) != kMagic || header.version < kOldestVersion || header.version > kMaxVersion) return std::nullopt;
    if (header.version >= kMinVersion && (bytes.size() < 0xbf || (std::uint8_t(bytes[0x24]) & kStatusNew) != 0 || sections_good(bytes))) return std::nullopt;
    header.refused = header.version < kMinVersion ? kTooOldReason : kDamagedReason;
    const bool old_layout = header.version < kOldLayoutEnd;
    if (!old_layout && header.version < kMinVersion && bytes.size() < 0x14f) return std::nullopt;
    const auto* name = reinterpret_cast<const char*>(bytes.data() + (old_layout ? 0x08 : 0x14));
    header.name.assign(name, strnlen(name, 16));
    header.status      = std::uint8_t(bytes[old_layout ? 0x18 : 0x24]);
    header.progression = std::uint8_t(bytes[old_layout ? 0x19 : 0x25]);
    header.cls         = std::uint8_t(bytes[old_layout ? 0x22 : 0x28]);
    header.level       = std::uint8_t(bytes[old_layout ? 0x24 : 0x2B]);
    std::memcpy(header.appearance.data(), bytes.data() + (old_layout ? 0x26 : 0x88), 16);
    std::memcpy(header.tints.data(),      bytes.data() + (old_layout ? 0x36 : 0x98), 16);
    if (header.name.empty() || header.cls > kAssassin) return std::nullopt;
    return header;
}

Header parse_header(std::span<const std::byte> bytes) {
    constexpr std::size_t kHeaderEnd = 0xBF;   // through the merc fields
    if (bytes.size() < kHeaderEnd) throw std::runtime_error("d2s: truncated header");
    auto rd32 = [&](std::size_t off) {
        std::uint32_t value; std::memcpy(&value, bytes.data() + off, 4); return value;
    };
    if (rd32(0x00) != kMagic) throw std::runtime_error("d2s: bad magic");

    Header header;
    header.version = rd32(0x04);
    if (header.version >= kOldestVersion && header.version < kMinVersion)
        throw std::runtime_error(std::string("d2s: version ") + std::to_string(header.version) + ": " + kTooOldReason);
    if (header.version < kMinVersion || header.version > kMaxVersion)
        throw std::runtime_error("d2s: unsupported version "
                                 + std::to_string(header.version));

    const auto* name = reinterpret_cast<const char*>(bytes.data() + 0x14);   // 0x568d80
    header.name.assign(name, strnlen(name, 16));
    if (header.name.empty()) throw std::runtime_error("d2s: empty name");

    header.status      = std::uint8_t(bytes[0x24]);
    header.progression = std::uint8_t(bytes[0x25]);
    header.cls         = std::uint8_t(bytes[0x28]);
    header.level       = std::uint8_t(bytes[0x2B]);
    header.last_played = rd32(0x30);
    header.weapon_set  = rd32(0x10);
    for (std::size_t i = 0; i < 16; ++i) header.hotkeys[i] = rd32(0x38 + i * 4);
    header.left_skill = rd32(0x78); header.right_skill = rd32(0x7C); header.left_swap = rd32(0x80); header.right_swap = rd32(0x84);
    std::memcpy(header.appearance.data(), bytes.data() + 0x88, 16);
    std::memcpy(header.tints.data(),      bytes.data() + 0x98, 16);
    std::memcpy(header.difficulty.data(), bytes.data() + 0xA8, 3);
    auto rd16 = [&](std::size_t off) { std::uint16_t value; std::memcpy(&value, bytes.data() + off, 2); return value; };
    header.map_id    = rd32(0xAB);
    header.merc_dead = rd16(0xB1) != 0;
    header.merc_seed = rd32(0xB3);
    header.merc_name = rd16(0xB7);
    header.merc_type = rd16(0xB9);
    header.merc_exp  = rd32(0xBB);
    if (header.cls > 6) throw std::runtime_error("d2s: bad class " + std::to_string(header.cls));
    const bool sections = sections_good(bytes), made_new = (header.status & kStatusNew) != 0;
    header.status &= std::uint8_t(~kStatusNew);              // FUN_0056a090 clears it as it loads one
    if (made_new && !sections) return header;
    if (!sections) throw std::runtime_error("d2s: a bad quest, waypoint or speech section");
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) std::memcpy(header.quests[difficulty].data(), bytes.data() + 0x159 + difficulty * 96, 96);
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) std::memcpy(header.waypoints[difficulty].data(), bytes.data() + 0x283 + difficulty * 24, 5);
    for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) {
        std::memcpy(&header.intros[difficulty], bytes.data() + 0x2CD + difficulty * 8, 8);   // 0x572540, 0x572550
        std::memcpy(&header.congrats[difficulty], bytes.data() + 0x2E5 + difficulty * 8, 8);
    }
    return header;
}

}  // namespace d2d::d2s
