// SPDX-License-Identifier: GPL-3.0-or-later
// A string table built in the test (FUN_005259c0's layout, as tbl::Table reads
// it), for tooltips checked without the game's strings. Every text is invented.
#pragma once

#include <tbl.hpp>

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace d2d::test {

struct Text {
    int id;
    std::string key, value;
};

// `texts` as a .tbl whose index slots run to 30000, so every id asked for is in range.
inline d2d::tbl::Table made_up_table(const std::vector<Text>& texts) {
    constexpr std::size_t kHeader = 21, kNode = 17, kSlots = 30000;
    const std::size_t nodes = kHeader + kSlots * 2;
    std::vector<std::byte> bytes(nodes + texts.size() * kNode);
    const auto put = [&](std::size_t offset, std::uint32_t value, int width) {
        for (int i = 0; i < width; ++i) bytes[offset + std::size_t(i)] = std::byte((value >> (8 * i)) & 0xff);
    };
    const auto append = [&](const std::string& text) {
        const std::size_t start = bytes.size();
        for (const char letter : text) bytes.push_back(std::byte(letter));
        bytes.push_back(std::byte{ 0 });
        return start;
    };
    put(2, kSlots, 2);
    put(4, std::uint32_t(texts.size()), 4);
    for (std::size_t i = 0; i < texts.size(); ++i) {
        const std::size_t node = nodes + i * kNode;
        const std::size_t key = append(texts[i].key);
        const std::size_t value = append(texts[i].value);
        put(node, 1, 1);
        put(node + 1, std::uint32_t(texts[i].id), 2);
        put(node + 7, std::uint32_t(key), 4);
        put(node + 11, std::uint32_t(value), 4);
        put(node + 15, std::uint32_t(texts[i].value.size() + 1), 2);
    }
    return d2d::tbl::Table(bytes);
}

}  // namespace d2d::test
