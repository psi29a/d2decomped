// SPDX-License-Identifier: GPL-3.0-or-later
// A compiled excel table (data\global\excel\<name>.bin) read back into a txt::Table, by game.exe's own
// column list for it (bin_columns.inc, from its table load: table-loaders.md "Reading a .bin back").
#pragma once

#include <txt.hpp>

#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace d2d::txtbin {

// One column: its name, game.exe's field type, size (a string's length, a bit's number), record offset,
// and what its link stands for ("table:column" whose rows it counts, "fn:<address>", "calc:<buffer>",
// "list:range"; "" none).
struct Column {
    const char* name;
    std::uint8_t type;
    std::uint16_t size;
    std::uint16_t offset;
    const char* link;
};
struct Table {
    const char* name;
    std::uint32_t record;
    std::span<const Column> columns;
};

[[nodiscard]] std::span<const Table> tables();
[[nodiscard]] const Table* find(std::string_view name);

// The keys a stored row stands for, by owner ("skills:skill" -> each row's name, in the .bin's row
// order: game_order's).
using Keys = std::unordered_map<std::string, std::vector<std::string>>;
// Whether `owner`'s keys go in by name (types 0x11 / 0x12, FUN_006bd5a0): a name seen before takes no
// row of its own (excel.md "The name link").
[[nodiscard]] bool named_link(std::string_view owner);
// `keys` (an owner's key column, in game.exe's row order) as its link counts them: a named link's repeat
// (cut to 31 characters, case-blind) left out.
[[nodiscard]] std::vector<std::string> link_rows(std::vector<std::string> keys, bool by_name);
// The treasure class link's rows (MonsterTbls.cpp line 0x60e): FUN_006541c0's first, unnamed class and its
// auto classes, <code>N for N = 3, 6 .. 96 for each ItemTypes row with TreasureClass (`auto_types`, in
// its order), then each treasureclassex row's `Treasure Class` (FUN_00653f90 counts them all).
[[nodiscard]] std::vector<std::string> treasure_class_rows(std::span<const std::string> auto_types, std::vector<std::string> classes);
// A .txt as game.exe's splitter counts its rows (excel.md "The splitter"): one a line, an empty line and
// "Expansion" too (txt::Table drops an empty line, keep_all or not).
[[nodiscard]] txt::Table as_written(std::span<const std::byte> txt, std::string file);
// A .txt in game.exe's row order: every data row but "Expansion", blank and empty ones kept, as the .bin's
// rows run.
[[nodiscard]] txt::Table game_order(std::span<const std::byte> txt, std::string file);
// `column`'s cells of a game_order table, the keys of its rows.
[[nodiscard]] std::vector<std::string> keys_from(const txt::Table& in_game_order, std::string_view column);

// What a .bin's columns point into: the keys of each link, and the calc code buffers by name
// ("skillscode" -> data\global\excel\skillscode.bin).
struct Sources {
    Keys keys;
    std::unordered_map<std::string, std::vector<std::byte>> code;
    // The string tables: a key's id as FUN_00524d30 finds it (patchstring + 10000, expansionstring +
    // 20000, string; none: not found), and an id's key.
    std::function<std::optional<std::uint16_t>(std::string_view)> string_id;
    std::function<std::optional<std::string>(std::uint16_t)> string_key;
};

using ReadFile = std::function<std::optional<std::vector<std::byte>>(std::string_view path)>;
// The keys of every owner the column lists name (and the function columns', and the treasure classes'),
// and the four code buffers, read through `file` (the archives, before a table is read back from its
// .bin). string_id / string_key are the caller's.
[[nodiscard]] Sources build_sources(const ReadFile& file);

// One .bin and its column list.
struct Bin {
    std::span<const std::byte> bytes;
    const Table* spec;
};
// The .txt a .bin is read over: its own name, but Levels.txt for leveldefs (LoadTxt maps the .txt's name,
// not the .bin's).
[[nodiscard]] std::string_view txt_name(std::string_view bin);

// `in_file` (a .txt as_written) with the columns game.exe's lists read
// taken from `bins` (the first list naming a column has it: Levels.txt's levels.bin, then leveldefs.bin):
// a key column its own row's key, a link column the key of the row it holds, a calc "#" and its bytes
// (rules::compile_calc takes them), a function column the text its function reads back to (the .txt's
// own spelling where that reads the same). The .txt's other columns, a repeated column and its
// "Expansion" rows keep its text. The rows are the .bin's: one only the .txt has is left out, one only
// the .bin has is added (a first column no list reads as "#" and its row, so txt::Table keeps it).
[[nodiscard]] txt::Table read(std::span<const Bin> bins, const txt::Table& in_file, const Sources& sources, std::string file);
// `table` as .txt bytes: its header and rows, tab-separated, CRLF.
[[nodiscard]] std::vector<std::byte> to_txt(const txt::Table& table);

}  // namespace d2d::txtbin
