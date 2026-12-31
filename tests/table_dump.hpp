// SPDX-License-Identifier: GPL-3.0-or-later
// A table loader's d2d side for tools/emu/load_*.py (game.exe 1.14d's own loader on the same rows): d2d's
// rows as text lines, compared with game.exe's lines for a made-up table (tests/load_*_cases.inc) and with
// the digest of its lines for the 1.14d one, which is read from the user's own MPQs. No table text is in
// the repo but the made-up rows.
//   test_load_x                    both checks (the second needs D2_MPQ_DIR and 1.14d)
//   test_load_x real               print d2d's lines for the user's own tables (load_*.py --d2d)
#pragma once

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <mpq.hpp>
#include <rules.hpp>
#include <txt.hpp>

#include <algorithm>
#include <cassert>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <format>
#include <functional>
#include <optional>
#include <ranges>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::test {

// A made-up table: its file name's stem and its rows, `|` between cells.
struct MadeTable { const char* name; const char* rows; };

using Files = std::unordered_map<std::string, std::vector<std::byte>>;
using Dump = std::function<std::vector<std::string>(const d2d::game::GameData&, const d2d::mpq::Stack&)>;

inline std::string excel_path(std::string_view name) { return std::format(R"(data\global\excel\{}.txt)", name); }

inline Files made_files(std::span<const MadeTable> tables) {
    Files files;
    for (const auto& table : tables) {
        auto& bytes = files[excel_path(table.name)];
        for (const char* letter = table.rows; *letter; ++letter) {
            if (*letter == '\n') bytes.push_back(std::byte('\r'));
            bytes.push_back(std::byte(*letter == '|' ? '\t' : *letter));
        }
    }
    return files;
}

// A table of the stack, read as the loader reads it.
inline d2d::txt::Table read_table(const d2d::mpq::Stack& mpqs, const std::string& name) {
    const auto bytes = mpqs.try_read(excel_path(name));
    return bytes ? d2d::txt::Table(*bytes, false, name + ".txt") : d2d::txt::Table{};
}

inline std::vector<std::string> cells(std::string_view row, char between) {
    std::vector<std::string> out;
    for (const auto cell : std::views::split(row, between)) out.emplace_back(cell.begin(), cell.end());
    return out;
}

// The rows of a .txt; its last line's CRLF ends it.
inline std::vector<std::vector<std::string>> txt_rows(std::span<const std::byte> bytes) {
    std::string text(reinterpret_cast<const char*>(bytes.data()), bytes.size());
    std::erase(text, '\r');
    std::vector<std::vector<std::string>> rows;
    for (const auto& line : cells(text, '\n'))
        if (!line.empty()) rows.push_back(cells(line, '\t'));
    return rows;
}

// `real` with the made-up cells in the rows of the made-up Ids, a column it lacks added (load_levels.py's merged).
inline std::vector<std::byte> merged(std::span<const std::byte> real, std::span<const std::byte> made_bytes) {
    auto rows = txt_rows(real);
    const auto made = txt_rows(made_bytes);
    if (rows.empty() || made.empty()) throw std::runtime_error("an empty table");
    auto& header = rows.front();
    const std::size_t had = header.size();
    std::vector<std::size_t> where;
    for (const auto& title : made.front()) {
        const auto found = std::ranges::find(header, title);
        where.push_back(std::size_t(found - header.begin()));
        if (found == header.end()) header.push_back(title);
    }
    const std::size_t width = header.size();
    const auto key = std::size_t(std::ranges::find(header, "Id") - header.begin());
    if (key >= had) throw std::runtime_error("the table has no Id");
    std::string text;
    for (auto& row : rows) {
        row.resize(width);
        for (const auto& cells_of : made | std::views::drop(1))
            if (cells_of.front() == row[key])
                for (std::size_t at = 0; at < where.size() && at < cells_of.size(); ++at) row[where[at]] = cells_of[at];
        for (std::size_t at = 0; at < width; ++at) text += (at ? "\t" : "") + row[at];
        text += "\r\n";
    }
    const auto* bytes = reinterpret_cast<const std::byte*>(text.data());
    return { bytes, bytes + text.size() };
}

// The lines of a stack holding `files` and nothing else.
inline std::vector<std::string> made_lines(const Dump& dump, const Files& files) {
    d2d::mpq::Stack mpqs;
    mpqs.overlay(files);
    d2d::game::GameData data;
    d2d::game::load_game_tables(data, mpqs);
    return dump(data, mpqs);
}

inline std::string lower_case(std::string_view text) {
    std::string lower(text);
    for (auto& letter : lower) letter = char(std::tolower(static_cast<unsigned char>(letter)));
    return lower;
}

// A mod's param as rules::apply_mod takes it: its number, else a skill's id, else a monster type's or a state's row, else 0.
inline int param_number(const d2d::rules::Tables& tables, const std::string& param) {
    if (param.empty()) return 0;
    if ((param[0] >= '0' && param[0] <= '9') || param[0] == '-') return std::atoi(param.c_str());
    for (const auto& [name, id] : tables.skill_id)
        if (lower_case(name) == lower_case(param)) return id;
    const auto row = tables.param_row.find(lower_case(param));
    return row != tables.param_row.end() ? row->second : 0;
}

// `count` mods as "code/param/min/max", "-" for each place with none.
inline std::string mod_text(const d2d::rules::Tables& tables, const std::vector<d2d::rules::Mod>& mods, std::size_t count) {
    std::string text;
    for (std::size_t at = 0; at < count; ++at) {
        if (at) text += ' ';
        if (at >= mods.size() || mods[at].code.empty()) text += '-';
        else {
            const std::string code = lower_case(mods[at].code);
            text += std::format("{}/{}/{}/{}", code, param_number(tables, mods[at].param), mods[at].min, mods[at].max);
        }
    }
    return text;
}

// FNV-1a (64 bits) of the lines, as tools/emu/_excel_loader.py's digest.
inline std::string digest(const std::vector<std::string>& lines) {
    std::uint64_t value = 0xcbf29ce484222325;
    const auto take = [&](char letter) { value = (value ^ static_cast<unsigned char>(letter)) * 0x100000001b3; };
    for (const auto& line : lines) {
        for (const char letter : line) take(letter);
        take('\n');
    }
    return std::format("{:016x}", value);
}

// The lines for tools/emu/load_*.py, marked apart from the log on the same stream.
inline void print_lines(const std::vector<std::string>& lines) {
    for (const auto& line : lines) std::printf("= %s\n", line.c_str());
}

// The user's own tables: from their .bin, as d2d reads them, or (txt) their .txt. nullopt: no game data.
inline std::optional<d2d::game::GameData> open_real(bool txt) {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !d2d::install::find_file(mpq_dir, "d2data.mpq")) return std::nullopt;
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    return d2d::game::open_game_data(mpq_dir, patch ? patch : "", false, false, txt);
}

inline int run_table_test(int argc, char** argv, const Dump& dump, std::span<const MadeTable> tables, std::span<const char* const> want,
                          std::string_view real_digest, std::size_t real_rows) {
    if (argc == 2 && std::strcmp(argv[1], "real") == 0) {
        auto data = open_real(true);
        if (!data) throw std::runtime_error("no game data (D2_MPQ_DIR)");
        d2d::game::load_game_tables(*data, data->mpqs);
        print_lines(dump(*data, data->mpqs));
        return 0;
    }
    const auto made = made_lines(dump, made_files(tables));
    for (std::size_t row = 0; row < made.size() && row < want.size(); ++row)
        if (made[row] != want[row]) std::printf("d2d      %s\ngame.exe %s\n", made[row].c_str(), want[row]);
    assert(made.size() == want.size());
    for (std::size_t row = 0; row < made.size(); ++row) assert(made[row] == want[row]);
    for (const bool txt : { false, true }) {
        auto data = open_real(txt);
        if (!data || !data->patched) {
            std::printf("SKIP: the 1.14d tables need D2_MPQ_DIR and the patch (the made-up rows passed)\n");
            return 0;                       // part of the checks only: a pass (tests/README.md)
        }
        d2d::game::load_game_tables(*data, data->mpqs);
        const auto lines = dump(*data, data->mpqs);
        std::printf("%zu rows from the .%s: %s\n", lines.size(), txt ? "txt" : "bin", digest(lines).c_str());
        assert(lines.size() == real_rows);
        assert(digest(lines) == real_digest);
    }
    std::printf("OK: %zu made-up rows and %zu real ones as game.exe loads them\n", made.size(), real_rows);
    return 0;
}

}  // namespace d2d::test
