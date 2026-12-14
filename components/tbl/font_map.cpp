// SPDX-License-Identifier: GPL-3.0-or-later
#include "font_map.hpp"

#include <algorithm>
#include <cstddef>
#include <cstring>
#include <optional>
#include <span>

namespace d2d::tbl {

// FUN_00527790: KAMAP header, bounded marker search, then the range and
// conversion tables. Only the ranges feed live TBL sizing. The conversion
// tables have no live consumers in 1.14d, but must fit in the file.
std::optional<FontMap> FontMap::read(std::span<const std::byte> bytes) {
    constexpr std::size_t version_start = 6;
    constexpr std::size_t count_bytes = 3;
    if (bytes.size() < version_start || std::memcmp(bytes.data(), "KAMAP", 5) != 0) return std::nullopt;
    const auto version = bytes.subspan(version_start, std::min<std::size_t>(40, bytes.size() - version_start));
    const auto marker = std::ranges::find(version, std::byte{ 0x1a });
    if (marker == version.end()) return std::nullopt;
    const auto body_start = version_start + std::size_t(marker - version.begin()) + 5;
    if (body_start > bytes.size() || bytes.size() - body_start < count_bytes) return std::nullopt;
    const auto body = bytes.subspan(body_start);
    const std::size_t entries = unsigned(body[0]) | (unsigned(body[1]) << 8);
    const std::size_t ranges = unsigned(body[2]);
    if (body.size() < count_bytes + 2 * ranges + 6 * entries) return std::nullopt;

    FontMap map;
    map.lead_bytes_.set();
    for (unsigned byte = 0; byte < 0x20; ++byte) map.lead_bytes_.reset(byte);
    for (std::size_t offset = count_bytes; offset < count_bytes + 2 * ranges; offset += 2)
        for (unsigned byte = unsigned(body[offset]); byte <= unsigned(body[offset + 1]); ++byte)
            map.lead_bytes_.reset(byte);
    return map;
}

// FUN_005276e0 / FUN_00527d50: a lead byte consumes the following byte
// for the count, even when it is a NUL or beyond the caller's byte limit.
std::size_t FontMap::count(std::span<const std::byte> text) const {
    std::size_t units = 0;
    for (std::size_t at = 0; at < text.size() && text[at] != std::byte{}; ++units)
        at += lead_bytes_[unsigned(text[at])] ? 2 : 1;
    return units;
}

}  // namespace d2d::tbl
