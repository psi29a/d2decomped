// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A key's lookup takes the first table holding the key, patchstring, then
// expansionstring, then string.tbl, even when its text is empty
// (FUN_00524d30 -> FUN_00524c60). So a magic affix whose name key has an
// empty text adds nothing to the item's name, not the key itself.
// No game data: the tables are built here.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <items/item_text.hpp>
#include <tbl.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

// A TBL with one node per entry (FUN_005259c0's layout: the 21-byte
// header, the index list, 17-byte nodes, then the keys and texts), its
// index list holding every id (FUN_00524930 reads id 500 past its count).
struct Row { std::uint16_t id; std::string key, text; };
std::vector<std::byte> make_tbl(const std::vector<Row>& rows) {
    constexpr std::size_t kHeader = 21, kNode = 17;
    std::uint16_t slots = 0;
    for (const auto& row : rows) slots = std::max(slots, std::uint16_t(row.id + 1));
    const std::size_t nodes_at = kHeader + std::size_t(slots) * 2;
    std::size_t text_at = nodes_at + rows.size() * kNode;
    std::vector<std::byte> bytes(text_at);
    const auto put16 = [&](std::size_t offset, std::uint16_t value) { std::memcpy(bytes.data() + offset, &value, 2); };
    const auto put32 = [&](std::size_t offset, std::uint32_t value) { std::memcpy(bytes.data() + offset, &value, 4); };
    put16(2, slots);
    put32(4, std::uint32_t(rows.size()));
    for (std::size_t row = 0; row < rows.size(); ++row) {
        const auto& [id, key, text] = rows[row];
        const std::size_t node = nodes_at + row * kNode;
        put16(kHeader + std::size_t(id) * 2, std::uint16_t(row));
        bytes[node] = std::byte{ 1 };
        put16(node + 1, id);
        put32(node + 7, std::uint32_t(text_at));
        put32(node + 0x0b, std::uint32_t(text_at + key.size() + 1));
        put16(node + 0x0f, std::uint16_t(text.size() + 1));
        for (const std::string* part : { &key, &text }) {
            for (const char letter : *part) bytes.push_back(std::byte(letter));
            bytes.push_back(std::byte{ 0 });
            text_at += part->size() + 1;
        }
    }
    return bytes;
}

}  // namespace

int main() try {
    GameData game_data;
    game_data.patch_strings = d2d::tbl::Table(make_tbl({ { 0, "Blank", "" } }));
    game_data.exp_strings = d2d::tbl::Table(make_tbl({ { 0, "Shown", "Shown" } }));
    game_data.strings = d2d::tbl::Table(make_tbl({ { 0x6b2, "MagicFormat", "%0 %1 %2" }, { 1, "Blank", "Hidden" }, { 2, "Unnamed", "" }, { 3, "Sturdy", "Sturdy" } }));

    const auto blank = lookup_string(game_data, "Blank");          // patchstring's empty text, not string.tbl's
    assert(blank && blank->empty());
    const auto unnamed = lookup_string(game_data, "Unnamed");       // string.tbl's empty text
    assert(unnamed && unnamed->empty());
    assert(lookup_string(game_data, "Shown") == std::u16string_view(u"Shown"));
    assert(!lookup_string(game_data, "Missing"));

    // A magic item (MagicFormat, string 0x6b2: prefix, base, suffix) named
    // by affixes whose key has an empty text: the base's name alone, between
    // the format's spaces (no item row, so its code).
    game_data.item_names.prefix = { "Unnamed" };
    game_data.item_names.suffix = { "Unnamed", "Sturdy" };
    d2d::d2s::Item item;
    item.code = "xyz";
    item.quality = 4;
    item.prefix = 0;
    item.suffix = 0;
    item.identified = true;
    assert(item_label(game_data, item, 0).text == " xyz ");
    item.suffix = 1;
    assert(item_label(game_data, item, 0).text == " xyz Sturdy");
    std::puts("tbl empty text: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_tbl_empty_text: %s\n", error.what());
    return 1;
}
