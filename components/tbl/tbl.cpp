// SPDX-License-Identifier: GPL-3.0-or-later
#include "font_map.hpp"
#include "tbl.hpp"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iterator>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::tbl {

std::u16string utf8_units(std::span<const std::byte> text, std::size_t limit) {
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

Table::Table(std::span<const std::byte> bytes, const FontMap* font_map) {
    parse(bytes, font_map);
}

std::optional<std::u16string_view> Table::get(std::string_view key) const {
    // heterogeneous lookup would remove the string(), but not worth the
    // template ceremony until profiling asks for it.
    if (auto found = entries_.find(std::string(key)); found != entries_.end()) {
        return std::u16string_view(found->second);
    }
    return std::nullopt;
}

std::optional<std::u16string_view> Table::get(std::uint16_t id) const {
    if (auto found = by_id_.find(id < count_ ? id : std::uint16_t{ 500 }); found != by_id_.end()) {
        return std::u16string_view(found->second);
    }
    return std::nullopt;
}

std::optional<std::uint16_t> Table::id(std::string_view key) const {
    if (auto found = id_by_key_.find(std::string(key)); found != id_by_key_.end()) return found->second;
    return std::nullopt;
}

std::optional<std::string_view> Table::key(std::uint16_t id) const {
    if (auto found = key_by_id_.find(id); found != key_by_id_.end()) return std::string_view(found->second);
    return std::nullopt;
}

std::uint32_t Table::rd32(const std::byte* source) {
    std::uint32_t value; std::memcpy(&value, source, 4); return value;
}

std::uint16_t Table::rd16(const std::byte* source) {
    std::uint16_t value; std::memcpy(&value, source, 2); return value;
}

void Table::parse(std::span<const std::byte> bytes, const FontMap* font_map) {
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

}  // namespace d2d::tbl
