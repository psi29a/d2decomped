// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A rare item's two name IDs index one list, every RareSuffix row then
// every RarePrefix row (FUN_00633f40), as row id - 1 (FUN_00634260): the
// first name's offset is the RareSuffix count, whatever it is, not 1.14d's
// 156. Made-up tables, three suffixes and two prefixes; no game data.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <items/item_text.hpp>
#include <tbl.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

// A one-entry TBL (FUN_005259c0's layout): string 0x6b6, RareFormat "%0 %1", its index list long
// enough to hold that id (FUN_00524930 reads id 500 for one past the count).
std::vector<std::byte> rare_format_tbl() {
    const std::string key = "RareFormat", text = "%0 %1";
    constexpr std::uint16_t kSlots = 0x6b7;
    constexpr std::size_t kHeader = 21, kNode = 17, kNodesAt = kHeader + std::size_t(kSlots) * 2, kTextAt = kNodesAt + kNode;
    std::vector<std::byte> bytes(kTextAt);
    const auto put16 = [&](std::size_t offset, std::uint16_t value) { std::memcpy(bytes.data() + offset, &value, 2); };
    const auto put32 = [&](std::size_t offset, std::uint32_t value) { std::memcpy(bytes.data() + offset, &value, 4); };
    put16(2, kSlots);
    put32(4, 1);
    bytes[kNodesAt] = std::byte{ 1 };
    put16(kNodesAt + 1, 0x6b6);
    put32(kNodesAt + 7, std::uint32_t(kTextAt));
    put32(kNodesAt + 0x0b, std::uint32_t(kTextAt + key.size() + 1));
    put16(kNodesAt + 0x0f, std::uint16_t(text.size() + 1));
    for (const std::string* part : { &key, &text }) {
        for (const char letter : *part) bytes.push_back(std::byte(letter));
        bytes.push_back(std::byte{ 0 });
    }
    return bytes;
}

}  // namespace

int main() try {
    GameData game_data;                                    // names with no text show their key
    game_data.strings = d2d::tbl::Table(rare_format_tbl());
    game_data.item_names.rare_suf = { "bite", "barb", "fang" };
    game_data.item_names.rare_pre = { "Beast", "Bramble" };
    d2d::d2s::Item item;
    item.code = "jav";
    item.quality = 6;
    item.identified = true;
    const auto name = [&](int first, int second) {
        item.rare1 = first;
        item.rare2 = second;
        return item_label(game_data, item, 0).text;     // the name's line
    };
    assert(name(5, 2) == "Bramble barb");                  // 5: row 4, prefix row 1
    assert(name(4, 3) == "Beast fang");
    assert(name(2, 1) == "barb bite");                     // either ID may name any row
    assert(name(6, 0) == " ");                             // past the list, and 0: none
    std::puts("rare names: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rare_names: %s\n", error.what());
    return 1;
}
