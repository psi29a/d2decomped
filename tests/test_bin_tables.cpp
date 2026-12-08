// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game mpq txtbin
// Every table game.exe 1.14d compiles, read back from its shipped .bin by game.exe's own column list
// (txtbin::read; table-loaders.md "Reading a .bin back") and compared with its .txt, cell by cell: the
// same text, or the same number where the .txt leaves a number's cell empty (the .bin holds 0). Columns
// not read back yet (calcs, function columns) are counted apart. SKIPs without the game data.
#include <bin_table.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <mpq.hpp>
#include <txt.hpp>

#include <algorithm>
#include <cassert>
#include <cctype>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

std::string excel(std::string_view name, std::string_view kind) { return std::string(R"(data\global\excel\)") + std::string(name) + "." + std::string(kind); }

bool number(std::string_view text, long& out) {
    if (text.empty()) { out = 0; return true; }
    const auto* end = text.data() + text.size();
    return std::from_chars(text.data(), end, out).ptr == end;
}

std::string_view trimmed(std::string_view text) {
    while (!text.empty() && text.back() == ' ') text.remove_suffix(1);
    return text;
}

// The same cell: equal text (case-blind for codes and names, trailing blanks aside), or equal numbers
// ("" as 0, a dword's two spellings, a bit's any nonzero as 1).
bool same(std::string_view from_bin, std::string_view from_txt, bool bit) {
    from_bin = trimmed(from_bin);
    from_txt = trimmed(from_txt);
    if (from_bin.size() == from_txt.size()
        && std::equal(from_bin.begin(), from_bin.end(), from_txt.begin(), [](char one, char other) { return std::tolower((unsigned char)one) == std::tolower((unsigned char)other); }))
        return true;
    long left = 0, right = 0;
    if (!number(from_bin, left) || !number(from_txt, right)) return false;
    if (bit) return (left != 0) == (right != 0);
    return std::uint32_t(left) == std::uint32_t(right);
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::open_game_data(data_dir, patch ? fs::path(patch) : fs::path{});
    assert(data);
    if (!data->patched) { std::printf("SKIP: the .bin tables are 1.14d's (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    auto& mpqs = data->mpqs;

    // Every owner the column lists name, its keys in game.exe's row order.
    d2d::txtbin::Keys keys;
    for (const auto& table : d2d::txtbin::tables())
        for (const auto& column : table.columns) {
            const std::string_view link = column.link;
            const auto colon = link.find(':');
            if (colon == link.npos || link.starts_with("fn") || link.starts_with("calc") || link.starts_with("list") || keys.contains(std::string(link))) continue;
            const auto owner = link.substr(0, colon), key = link.substr(colon + 1);
            if (owner == "treasureclassex") continue;                              // below, from its .bin
            std::vector<std::string> rows;
            for (const std::string_view name : owner == "items" ? std::vector<std::string_view>{ "weapons", "armor", "misc" } : std::vector<std::string_view>{ owner }) {
                const auto txt = mpqs.try_read(excel(name, "txt"));
                assert(txt);
                for (auto& row : d2d::txtbin::keys_from(d2d::txtbin::game_order(*txt, std::string(name)), key)) rows.push_back(std::move(row));
            }
            keys.emplace(std::string(link), d2d::txtbin::link_rows(std::move(rows), d2d::txtbin::named_link(link)));
        }
    keys.emplace("list:range", std::vector<std::string>{ "none", "h2h", "rng", "both", "loc" });
    {   // The treasure classes: the auto classes of the ItemTypes rows with TreasureClass, then treasureclassex's own names.
        const auto types = d2d::txtbin::game_order(*mpqs.try_read(excel("itemtypes", "txt")), "itemtypes");
        std::vector<std::string> auto_types;
        for (std::size_t row = 0; row < types.size(); ++row)
            if (types.get(row, "TreasureClass") == "1") auto_types.emplace_back(types.get(row, "Code"));
        const auto* spec = d2d::txtbin::find("treasureclassex");
        const auto classes = d2d::txtbin::read(*mpqs.try_read(excel("treasureclassex", "bin")), *spec,
                                               d2d::txtbin::game_order(*mpqs.try_read(excel("treasureclassex", "txt")), "treasureclassex"), keys, "treasureclassex");
        std::vector<std::string> names;
        for (std::size_t row = 0; row < classes.size(); ++row) names.emplace_back(classes.get(row, "Treasure Class"));
        keys.emplace("treasureclassex:Treasure Class", d2d::txtbin::treasure_class_rows(auto_types, std::move(names)));
    }

    std::size_t checked = 0, unread = 0, unlisted = 0;
    std::map<std::string, std::size_t> differ;
    for (const auto& table : d2d::txtbin::tables()) {
        const auto bin = mpqs.try_read(excel(table.name, "bin"));
        const auto txt_bytes = mpqs.try_read(excel(std::string_view(table.name) == "leveldefs" ? "levels" : table.name, "txt"));   // the .txt's name mapped, the .bin's not (table-loaders.md)
        if (!bin || !txt_bytes) { std::printf("%s: no .bin or .txt\n", table.name); continue; }
        const d2d::txt::Table txt(*txt_bytes, false, table.name);
        const auto read = d2d::txtbin::read(*bin, table, d2d::txtbin::game_order(*txt_bytes, table.name), keys, table.name);
        if (read.size() != txt.size()) { std::printf("%s: %zu rows read back, %zu in the .txt\n", table.name, read.size(), txt.size()); ++differ[std::string(table.name) + " rows"]; continue; }
        std::set<std::string, std::less<>> skipped, listed, bits;
        for (const auto& column : table.columns) {
            std::string lower(column.name);
            for (auto& letter : lower) letter = char(std::tolower((unsigned char)letter));
            listed.insert(lower);
            if (column.type == 0x1a) bits.insert(lower);
            if (column.type == 0x16 || column.type == 0x17 || column.type == 0x19) skipped.insert(lower);
        }
        for (std::size_t column = 0; column < txt.columns().size(); ++column) {
            std::string name = txt.columns()[column];
            for (auto& letter : name) letter = char(std::tolower((unsigned char)letter));
            if (!listed.contains(name)) { unlisted += txt.size(); continue; }      // a column game.exe doesn't read
            if (skipped.contains(name)) { unread += txt.size(); continue; }
            for (std::size_t row = 0; row < txt.size(); ++row) {
                ++checked;
                if (!same(read.get(row, column), txt.get(row, column), bits.contains(name))) {
                    const auto key = std::string(table.name) + " " + name;
                    if (differ[key]++ == 0)
                        std::printf("%s row %zu: bin '%s' txt '%s'\n", key.c_str(), row, std::string(read.get(row, column)).c_str(), std::string(txt.get(row, column)).c_str());
                }
            }
        }
    }
    std::printf("cells: %zu checked, %zu in calc or function columns, %zu in columns game.exe doesn't read, %zu columns differ\n", checked, unread, unlisted, differ.size());
    for (const auto& [where, count] : differ) std::printf("  %s: %zu\n", where.c_str(), count);
    // Where the .bin holds what game.exe's parser made of the .txt (table-loaders.md "Where a .bin differs").
    const std::map<std::string, std::size_t> expected{
        { "magicprefix itype1", 9 },                                                    // "staff", a code of four
        { "misc rarity", 7 },                                                           // 999 in a byte
        { "misc tmogmax", 3 }, { "misc tmogmin", 3 }, { "skills scroll", 1 },           // a blank read as a number
        { "missiles pclthitfunc", 1 }, { "missiles psrvhitfunc", 1 },                   // "*16", "*12" read as numbers
        { "monequip monster", 1 },                                                      // "*end*  do not remove": no monster
        { "objects token", 1 },                                                         // "NU0" in a string of 3
        { "uniqueitems prop10", 1 }, { "uniqueitems prop6", 4 }, { "uniqueitems prop7", 2 },
        { "uniqueitems prop8", 4 }, { "uniqueitems prop9", 2 },                         // "*enr" and the like: no property
    };
    assert(differ == expected);
    std::printf("OK: every compiled table reads back as its .txt, but where game.exe's parse changed the cell\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_bin_tables: %s\n", error.what());
    return 1;
}
