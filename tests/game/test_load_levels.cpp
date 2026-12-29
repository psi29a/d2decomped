// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// Levels.txt as game.exe 1.14d loads it (FUN_0061c540): each level's name keys, act and waypoint, then its
// monster columns, objects, critters, palette, weather and sounds as the level d2d builds has them.
// tools/emu/load_levels.py runs game.exe's. The made-up cells go into the user's own Levels.txt when the
// test runs; without the game data the name lines are still checked, on a table of the made-up rows alone.
#include "table_dump.hpp"

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <mpq.hpp>
#include <txt.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <format>
#include <iterator>
#include <optional>
#include <ranges>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using d2d::game::GameData;
using d2d::test::Files;

#include "load_levels_cases.inc"

constexpr std::size_t kMadeLevels = std::size(kLines) / 2;   // the name lines come first

int number(std::string_view text) { return std::atoi(std::string(text).c_str()); }

// The Ids of a Levels.txt past row 0, which is no level.
std::vector<int> level_ids(const d2d::txt::Table& levels) {
    std::vector<int> ids;
    for (std::size_t row = 0; row < levels.size(); ++row)
        if (const int id = number(levels.get(row, "Id")); id > 0) ids.push_back(id);
    return ids;
}

std::string name_line(const GameData& data, int id) {
    int act = 0, waypoint = 255;
    for (std::size_t at = 0; at < data.waypoint_levels.size(); ++at)
        for (const auto& stop : data.waypoint_levels[at])
            if (stop.level == id) { act = int(at); waypoint = stop.waypoint; }
    if (waypoint == 255) act = -1;                       // d2d keeps the act of a waypoint's level only
    return std::format("names {} act {} '{}' '{}' waypoint {}", id, act < 0 ? "-" : std::to_string(act), data.level_names.at(id), data.level_warp_names.at(id), waypoint);
}

template <class Values> std::string joined(const Values& values) {
    std::string text;
    for (const auto& value : values) text += std::format(" {}", int(value));
    return text;
}

std::string world_line(const GameData& data, int id) {
    const auto& mon = data.level_mon.at(std::size_t(id));
    const auto& area = data.area_level.at(std::size_t(id));
    const d2d::game::Level* level = data.level(id);
    if (!level) return std::format("world {} not built", id);
    std::string line = std::format("world {} den{} umin{} umax{} wander {} walk {} ranged {} num {}", id, joined(mon.density), joined(mon.umin), joined(mon.umax),
                                   int(mon.wander), mon.spc_walk, int(mon.ranged_first), mon.num_mon);
    for (const auto& [name, rows] : { std::pair{ "mon", &mon.mon }, std::pair{ "nmon", &mon.nmon }, std::pair{ "umon", &mon.umon } })
        line += std::format(" {}:{}", name, rows->empty() ? " " : joined(*rows));
    line += std::format(" mlvl{} obj{}{} critters", joined(area), joined(mon.obj_group), joined(mon.obj_prob));
    for (const auto& critter : level->critters) line += critter.row < 0 ? " -" : std::format(" {}/{}", critter.row, critter.percent);
    // The camp has no Pal of its own (-1): it draws with its act's.
    return line + std::format(" pal {} rain {} mud {} filter {} teleport {} sounds {} {} {} {} {} {} {}", level->pal < 0 ? d2d::game::level_act(level) : level->pal, int(level->rain), int(level->mud), int(level->floor_filter),
                              level->teleport, level->song, level->material, level->ambience, level->night_ambience, level->day_event, level->night_event, level->event_delay);
}

std::vector<std::string> cells(std::string_view row, char between) {
    std::vector<std::string> out;
    for (const auto cell : std::views::split(row, between)) out.emplace_back(cell.begin(), cell.end());
    return out;
}

// The rows of a .txt; its last line's CRLF ends it.
std::vector<std::vector<std::string>> txt_rows(std::span<const std::byte> bytes) {
    std::string text(reinterpret_cast<const char*>(bytes.data()), bytes.size());
    std::erase(text, '\r');
    std::vector<std::vector<std::string>> rows;
    for (const auto& line : cells(text, '\n'))
        if (!line.empty()) rows.push_back(cells(line, '\t'));
    return rows;
}

// `real` with the made-up cells in the rows of the made-up Ids, a column it lacks added (load_levels.py's merged).
std::vector<std::byte> merged(std::span<const std::byte> real, std::span<const std::byte> made_bytes) {
    auto rows = txt_rows(real);
    const auto made = txt_rows(made_bytes);
    if (rows.empty() || made.empty()) throw std::runtime_error("an empty Levels.txt");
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
    if (key >= had) throw std::runtime_error("Levels.txt has no Id");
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

// d2d's lines for the user's own tables (from their .bin or .txt), or with `made` for the levels it changes.
struct Loaded { std::vector<std::string> names, world, texts; };

std::optional<Loaded> loaded(bool txt, const Files& made) {
    auto data = d2d::test::open_real(txt);
    if (!data || !data->patched) return std::nullopt;
    std::vector<int> wanted;
    if (!made.empty()) {
        Files files;                                     // not the item tables: those are for a run on nothing else
        for (const char* name : { "Levels", "SoundEnviron" }) files[d2d::test::excel_path(name)] = made.at(d2d::test::excel_path(name));
        auto& levels = files.at(d2d::test::excel_path("Levels"));
        wanted = level_ids(d2d::txt::Table(levels, false, "Levels.txt"));
        levels = merged(data->mpqs.read(d2d::test::excel_path("Levels")), levels);
        data->mpqs.overlay(files);
    } else {
        wanted = level_ids(d2d::test::read_table(data->mpqs, "Levels"));
    }
    d2d::game::load_game_tables(*data, data->mpqs);
    d2d::game::load_game_world(*data, data->mpqs, 1);
    Loaded out;
    for (const int id : wanted) {
        out.names.push_back(name_line(*data, id));
        out.world.push_back(world_line(*data, id));
        out.texts.push_back(std::format("text {} {}", id, data->level_titles.at(id)));
    }
    return out;
}

std::vector<std::string> both(const Loaded& from) {
    auto lines = from.names;
    lines.insert(lines.end(), from.world.begin(), from.world.end());
    return lines;
}

void check(const std::vector<std::string>& lines, std::span<const char* const> want) {
    for (std::size_t row = 0; row < lines.size() && row < want.size(); ++row)
        if (lines[row] != want[row]) std::printf("d2d      %s\ngame.exe %s\n", lines[row].c_str(), want[row]);
    assert(std::ranges::equal(lines, want));
}

int run(int argc, char** argv) {
    if (argc == 2 && std::strcmp(argv[1], "real") == 0) {
        const auto from = loaded(true, {});
        if (!from) throw std::runtime_error("no 1.14d game data (D2_MPQ_DIR)");
        d2d::test::print_lines(both(*from));
        d2d::test::print_lines(from->texts);
        return 0;
    }
    const auto made = d2d::test::made_files(kTables);
    check(d2d::test::made_lines([](const GameData& data, const d2d::mpq::Stack& mpqs) {
              std::vector<std::string> lines;
              for (const int id : level_ids(d2d::test::read_table(mpqs, "Levels"))) lines.push_back(name_line(data, id));
              return lines;
          }, made), std::span(kLines).first(kMadeLevels));
    const auto changed = loaded(true, made);
    if (!changed) {
        std::printf("SKIP: the 1.14d levels need D2_MPQ_DIR and the patch (the made-up names passed)\n");
        return 0;                           // part of the checks only: a pass (tests/README.md)
    }
    check(both(*changed), kLines);
    const auto real = loaded(false, {});
    assert(real);
    const auto lines = both(*real);
    std::printf("%zu lines: %s\n", lines.size(), d2d::test::digest(lines).c_str());
    assert(lines.size() == kRealRows);
    assert(d2d::test::digest(lines) == kRealDigest);
    std::printf("OK: %zu made-up lines and %zu real ones as game.exe loads them\n", std::size(kLines), lines.size());
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    return run(argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_levels: %s\n", error.what());
    return 1;
}
