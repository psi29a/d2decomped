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
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>

namespace d2d::tbl {

// game.exe's UTF-8 decoder (FUN_00526100, its table at 0x7309b8): a
// sequence of 1..6 bytes by the first byte's lead bits, continuation bytes
// 10xxxxxx, each sequence one 16-bit unit (truncated), under its minimum an
// error. FUN_00526320 ends the string at the first error.
inline std::u16string utf8_units(std::span<const std::byte> text, std::size_t limit = std::numeric_limits<std::size_t>::max()) {
    struct Lead { unsigned mask, value, value_mask, minimum; };
    static constexpr Lead kLeads[] = { { 0x80, 0x00, 0x7f, 0 }, { 0xe0, 0xc0, 0x7ff, 0x80 }, { 0xf0, 0xe0, 0xffff, 0x800 },
                                       { 0xf8, 0xf0, 0x1fffff, 0x10000 }, { 0xfc, 0xf8, 0x3ffffff, 0x200000 }, { 0xfe, 0xfc, 0x7fffffff, 0x4000000 } };
    std::u16string units;
    for (std::size_t at = 0; at < text.size() && units.size() < limit;) {
        const unsigned first = unsigned(text[at]);
        if (!first) break;                                  // a NUL ends it (0x526385)
        std::uint32_t code = first;
        std::size_t length = 0;
        for (std::size_t step = 0; step < std::size(kLeads); ++step) {
            if ((first & kLeads[step].mask) == kLeads[step].value) {
                if ((code & kLeads[step].value_mask) >= kLeads[step].minimum) length = step + 1;
                break;
            }
            if (at + step + 1 >= text.size() || ((unsigned(text[at + step + 1]) ^ 0x80u) & 0xc0u) != 0) break;
            code = code << 6 | (unsigned(text[at + step + 1]) ^ 0x80u);
        }
        if (!length) break;
        units.push_back(char16_t(code & kLeads[length - 1].value_mask));
        at += length;
    }
    return units;
}

class Table {
public:
    Table() = default;

    explicit Table(std::span<const std::byte> bytes, const FontMap* font_map = nullptr) {
        parse(bytes, font_map);
    }

    [[nodiscard]] std::optional<std::u16string_view>
    get(std::string_view key) const {
        // heterogeneous lookup would remove the string(), but not worth the
        // template ceremony until profiling asks for it.
        if (auto found = entries_.find(std::string(key)); found != entries_.end()) {
            return std::u16string_view(found->second);
        }
        return std::nullopt;
    }

    // Lookup by the 16-bit `Index` field of the hash node. D2's game.exe
    // stores that ID directly in menu/UI record fields (e.g. the front-end
    // menu table at 0x00708ec0+ carries button labels as IDs 0x13f2..).
    // See docs/research/re/frontend-menu-table.md for the anchor use.
    // An id at or past the table's count reads id 500 (FUN_00524930).
    [[nodiscard]] std::optional<std::u16string_view>
    get(std::uint16_t id) const {
        if (auto found = by_id_.find(id < count_ ? id : std::uint16_t{ 500 }); found != by_id_.end()) {
            return std::u16string_view(found->second);
        }
        return std::nullopt;
    }

    // The `Index` of the first entry with that key.
    [[nodiscard]] std::optional<std::uint16_t> id(std::string_view key) const {
        if (auto found = id_by_key_.find(std::string(key)); found != id_by_key_.end()) return found->second;
        return std::nullopt;
    }
    // The key of the entry with that `Index` (a .bin's string id read back).
    [[nodiscard]] std::optional<std::string_view> key(std::uint16_t id) const {
        if (auto found = key_by_id_.find(id); found != key_by_id_.end()) return std::string_view(found->second);
        return std::nullopt;
    }

    [[nodiscard]] std::size_t size() const noexcept { return entries_.size(); }
    [[nodiscard]] bool empty() const noexcept { return entries_.empty(); }

    // Direct map access for diagnostics / bulk scans. Not intended for hot
    // paths — use get(key) or get(id).
    [[nodiscard]] const auto& entries() const noexcept { return entries_; }

private:
    static std::uint32_t rd32(const std::byte* source) {
        std::uint32_t value; std::memcpy(&value, source, 4); return value;
    }
    static std::uint16_t rd16(const std::byte* source) {
        std::uint16_t value; std::memcpy(&value, source, 2); return value;
    }

    // Reads the header, the hash nodes and each key and value (FUN_005259c0's
    // layout), keeping the first entry per key.
    void parse(std::span<const std::byte> bytes, const FontMap* font_map) {
        constexpr std::size_t kHeader = 21;
        constexpr std::size_t kNode   = 17;
        if (bytes.size() < kHeader) throw std::runtime_error("TBL: truncated header");

        const auto nodesNumber   = rd16(bytes.data() + 0x02);
        count_ = nodesNumber;
        const auto hashTableSize = rd32(bytes.data() + 0x04);
        // +0x08 Version — 0 or 1, don't care.
        // +0x09 DataStartOffset, +0x0D HashMaxTries, +0x11 FileSize — unused.

        const std::size_t nodesOff = kHeader + std::size_t(nodesNumber) * 2;
        const std::size_t stringsOff = nodesOff
                                     + std::size_t(hashTableSize) * kNode;
        if (bytes.size() < stringsOff) throw std::runtime_error("TBL: truncated body");

        entries_.reserve(hashTableSize);
        for (std::uint32_t i = 0; i < hashTableSize; ++i) {
            const std::byte* node = bytes.data() + nodesOff + i * kNode;
            if (std::uint8_t(node[0]) == 0) continue;   // deleted entry
            const auto keyOff = rd32(node + 0x07);
            const auto valOff = rd32(node + 0x0b);
            const auto valLen = rd16(node + 0x0f);        // includes NUL, in bytes

            if (keyOff >= bytes.size() || valOff >= bytes.size()) continue;

            const auto* keyp = reinterpret_cast<const char*>(bytes.data() + keyOff);
            const std::size_t keyMax = bytes.size() - keyOff;
            std::size_t keyLen = 0;
            while (keyLen < keyMax && keyp[keyLen] != '\0') ++keyLen;

            // FUN_005259c0 passes the font-map count plus one to FUN_00526320.
            // The decoder reserves that last unit for the terminator.
            if (valLen == 0 || valOff + std::size_t(valLen) > bytes.size()) continue;
            const auto text = bytes.subspan(valOff, valLen);
            const std::size_t limit = font_map ? font_map->count(text) : text.size();
            std::u16string value = utf8_units(text.first(text.size() - 1), limit);

            // Nodes carry a 16-bit `Index` at offset +0x01 — that's D2's ID.
            // Stash the value under it too so callers can look up by either.
            const auto id = rd16(node + 0x01);
            entries_.emplace(std::string(keyp, keyLen), value);
            key_by_id_.emplace(id, std::string(keyp, keyLen));
            id_by_key_.emplace(std::string(keyp, keyLen), id);
            by_id_.emplace(id, std::move(value));
        }
    }

    std::uint16_t count_ = 0;                          // the header's +2: the index slots
    std::unordered_map<std::string, std::u16string>   entries_;
    std::unordered_map<std::uint16_t, std::u16string> by_id_;
    std::unordered_map<std::uint16_t, std::string>    key_by_id_;
    std::unordered_map<std::string, std::uint16_t>    id_by_key_;
};

}  // namespace d2d::tbl
