// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A text by id as FUN_00524a30 reads it (lookup_string): 20000 up
// expansionstring, 0x2b46 when there's none; 10000 up patchstring when it's
// there, else string.tbl with the id itself; an id past a table's count
// reads its 500th (FUN_00524930, Table::get). Made-up tables: each entry
// `<prefix><id>`.

#include <gamedata.hpp>
#include <tbl.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <string>
#include <vector>

namespace {

// A .tbl of `count` used entries, each node holding its own index.
d2d::tbl::Table make_table(const std::string& prefix, std::uint16_t count) {
    constexpr std::size_t kHeader = 21, kNode = 17;
    const std::size_t nodes_at = kHeader + std::size_t(count) * 2;
    std::vector<std::byte> bytes(nodes_at + std::size_t(count) * kNode);
    const auto put = [&](std::size_t offset, auto value) { std::memcpy(bytes.data() + offset, &value, sizeof value); };
    put(2, count);
    put(4, std::uint32_t(count));
    for (std::uint16_t index = 0; index < count; ++index) {
        put(kHeader + std::size_t(index) * 2, index);
        const std::string key = "key" + std::to_string(index), text = prefix + std::to_string(index);
        const std::size_t node = nodes_at + std::size_t(index) * kNode;
        bytes[node] = std::byte{ 1 };
        put(node + 1, index);
        put(node + 7, std::uint32_t(bytes.size()));
        for (const char letter : key) bytes.push_back(std::byte(letter));
        bytes.push_back(std::byte{ 0 });
        put(node + 0xb, std::uint32_t(bytes.size()));
        put(node + 0xf, std::uint16_t(text.size() + 1));
        for (const char letter : text) bytes.push_back(std::byte(letter));
        bytes.push_back(std::byte{ 0 });
    }
    return d2d::tbl::Table(bytes);
}

bool reads(const d2d::game::GameData& game_data, std::uint16_t id, const std::u16string& expected) {
    const auto found = d2d::game::lookup_string(game_data, id);
    return found && *found == expected;
}

}  // namespace

int main() try {
    d2d::game::GameData game_data;
    game_data.strings = make_table("s", 600);
    game_data.patch_strings = make_table("p", 1100);
    game_data.patched = true;

    assert(reads(game_data, 12, u"s12"));
    assert(reads(game_data, 700, u"s500"));                 // past string.tbl's 600
    assert(reads(game_data, 10012, u"p12"));
    assert(reads(game_data, 11200, u"p500"));               // past patchstring's 1100
    assert(reads(game_data, 22731, u"p1078"));              // no expansionstring: 0x2b46
    game_data.exp_strings = make_table("e", 3000);
    assert(reads(game_data, 22731, u"e2731"));
    game_data.patched = false;
    assert(reads(game_data, 10012, u"s500"));               // string.tbl's 10012: past its count

    std::puts("ok: string banks");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
