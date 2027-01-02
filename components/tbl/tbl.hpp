// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp TBL string-table parser.
//
// Format (Phrozen Keep spec, confirmed by our RE of D2 1.14d's
// .\StrTable\strtable.cpp): a 21-byte packed header, an indices array
// (u16 * NodesNumber, unused for lookup — hash-mapping metadata), a hash
// node array (17 packed bytes each), then the string data blob. Keys are
// NUL-terminated ASCII, values NUL-terminated UTF-8 (FUN_00526100).
//
// We ignore the on-disk hash structure and rebuild a std::unordered_map
// at load time — TBLs are small (largest is ~400 KB), map lookup is O(1),
// and the on-disk hash is designed for zero-alloc in-place scans we don't
// need. Load once at startup, keep forever.
#pragma once

#include "font_map.hpp"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>

namespace d2d::tbl {

// game.exe's UTF-8 decoder (FUN_00526100, its table at 0x7309b8): a
// sequence of 1..6 bytes by the first byte's lead bits, continuation bytes
// 10xxxxxx, each sequence one 16-bit unit (truncated), under its minimum an
// error. FUN_00526320 ends the string at the first error.
std::u16string utf8_units(std::span<const std::byte> text, std::size_t limit = std::numeric_limits<std::size_t>::max());

class Table {
public:
    Table() = default;

    explicit Table(std::span<const std::byte> bytes, const FontMap* font_map = nullptr);

    [[nodiscard]] std::optional<std::u16string_view>
    get(std::string_view key) const;

    // Lookup by the 16-bit `Index` field of the hash node. D2's game.exe
    // stores that ID directly in menu/UI record fields (e.g. the front-end
    // menu table at 0x00708ec0+ carries button labels as IDs 0x13f2..).
    // See docs/research/re/frontend-menu-table.md for the anchor use.
    // An id at or past the table's count reads id 500 (FUN_00524930).
    [[nodiscard]] std::optional<std::u16string_view>
    get(std::uint16_t id) const;

    // The `Index` of the first entry with that key.
    [[nodiscard]] std::optional<std::uint16_t> id(std::string_view key) const;
    // The key of the entry with that `Index` (a .bin's string id read back).
    [[nodiscard]] std::optional<std::string_view> key(std::uint16_t id) const;

    [[nodiscard]] std::size_t size() const noexcept { return entries_.size(); }
    [[nodiscard]] bool empty() const noexcept { return entries_.empty(); }

    // Direct map access for diagnostics / bulk scans. Not intended for hot
    // paths — use get(key) or get(id).
    [[nodiscard]] const auto& entries() const noexcept { return entries_; }

private:
    static std::uint32_t rd32(const std::byte* source);
    static std::uint16_t rd16(const std::byte* source);

    // Reads the header, the hash nodes and each key and value (FUN_005259c0's
    // layout), keeping the first entry per key.
    void parse(std::span<const std::byte> bytes, const FontMap* font_map);

    std::uint16_t count_ = 0;                          // the header's +2: the index slots
    std::unordered_map<std::string, std::u16string>   entries_;
    std::unordered_map<std::uint16_t, std::u16string> by_id_;
    std::unordered_map<std::uint16_t, std::string>    key_by_id_;
    std::unordered_map<std::string, std::uint16_t>    id_by_key_;
};

}  // namespace d2d::tbl
