// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq txtbin
// Every table game.exe 1.14d compiles, read back from its shipped .bin by game.exe's own column list
// (txtbin::read; table-loaders.md "Reading a .bin back"), written out as a .txt (txtbin::to_txt) and read as
// one, then compared with its .txt, cell by cell: the
// same text, or the same number where the .txt leaves a number's cell empty (the .bin holds 0); a calc,
// its bytes from the code buffer, compiles (rules::compile_calc) to the .txt's calc, and a CubeMain input or
// output compiles (rules::compile_cube_input / _output) to the same. SKIPs without the game data.
#include <bin_table.hpp>
#include <cube.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <mpq.hpp>
#include <skills.hpp>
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
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

std::string excel(std::string_view name, std::string_view kind) { return std::string(R"(data\global\excel\)") + std::string(name) + "." + std::string(kind); }

bool number(std::string_view text, std::int64_t& out) {
    if (text.empty()) { out = 0; return true; }
    const auto* end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, out);
    return parsed.ec == std::errc{} && parsed.ptr == end;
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
    const auto unquoted = [](std::string_view text) {                    // quoted lists (MonStats2, TreasureClassEx)
        if (text.size() >= 2 && text.front() == '"' && text.back() == '"') text = text.substr(1, text.size() - 2);
        return text;
    };
    from_bin = unquoted(from_bin);
    from_txt = unquoted(from_txt);
    if (from_txt.ends_with(',') && !from_bin.ends_with(',')) from_txt.remove_suffix(1);   // a list's empty last item ends it (d2d_monstats2_components)
    if (from_bin.size() == from_txt.size()
        && std::equal(from_bin.begin(), from_bin.end(), from_txt.begin(), [](char one, char other) { return std::tolower((unsigned char)one) == std::tolower((unsigned char)other); }))
        return true;
    std::int64_t left = 0, right = 0;
    if (!number(from_bin, left) || !number(from_txt, right)) return false;
    if (bit) return (left != 0) == (right != 0);
    return std::uint32_t(left) == std::uint32_t(right);
}

// The same calc: the same ops, or both made of constants alone with the same value (game.exe folds
// those as it compiles, FUN_006c1ae0; d2d doesn't).
bool same_calc(const d2d::rules::Calc& left, const d2d::rules::Calc& right) {
    const auto same_ins = [](const auto& one, const auto& other) { return one.opcode == other.opcode && one.operand1 == other.operand1; };
    if (std::ranges::equal(left.code, right.code, same_ins)) return true;
    // The VM's 32-bit arithmetic, wrapped at each op (skills.cpp eval_calc).
    const auto constant = [](const d2d::rules::Calc& calc) -> std::optional<std::int32_t> {
        std::vector<std::int32_t> stack;
        for (const auto& ins : calc.code) {
            using Op = d2d::rules::Calc::Op;
            if (ins.opcode == Op::Const) { stack.push_back(ins.operand1); continue; }
            if (ins.opcode == Op::Neg && !stack.empty()) { stack.back() = std::int32_t(0u - std::uint32_t(stack.back())); continue; }
            if (ins.opcode < Op::Add || ins.opcode > Op::Div || stack.size() < 2) return std::nullopt;
            const std::int32_t right_value = stack.back(); stack.pop_back();
            std::int32_t& left_value = stack.back();
            const auto left_bits = std::uint32_t(left_value), right_bits = std::uint32_t(right_value);
            if (ins.opcode == Op::Add) left_value = std::int32_t(left_bits + right_bits);
            else if (ins.opcode == Op::Sub) left_value = std::int32_t(left_bits - right_bits);
            else if (ins.opcode == Op::Mul) left_value = std::int32_t(left_bits * right_bits);
            else left_value = right_value == 0 ? 0 : std::int32_t(std::int64_t(left_value) / right_value);
        }
        if (stack.size() != 1) return std::nullopt;
        return stack.back();
    };
    const auto left_value = constant(left), right_value = constant(right);
    return left_value && right_value && *left_value == *right_value;
}

// Whether `from_bin` is what game.exe's column parser (FUN_006bd780) makes of `from_txt` for this column: a
// number takes every character as a digit (a sign first) and keeps what fits its field; a code is the
// first four characters; a string its field's size in characters; a link the key it names, else none; a
// string key its id's key, 0x1506's for one the tables lack (FUN_006117b0).
bool parsed_as_game_does(const d2d::txtbin::Column& column, std::string_view from_bin, std::string_view from_txt, const d2d::txtbin::Sources& sources) {
    const auto same_text = [](std::string_view left, std::string_view right) {
        return left.size() == right.size() && std::equal(left.begin(), left.end(), right.begin(), [](char one, char other) { return std::tolower((unsigned char)one) == std::tolower((unsigned char)other); });
    };
    const std::size_t bytes = column.type == 0x2 || column.type == 0x8 ? 4 : column.type == 0x3 ? 2 : column.type == 0x4 || column.type == 0x5 || column.type == 0x6 ? 1 : 0;
    if (bytes || column.type == 0x1a) {
        std::uint32_t value = 0;
        const bool negative = from_txt.starts_with('-');
        for (const char letter : from_txt.substr(negative ? 1 : 0)) value = value * 10 + std::uint32_t(letter - '0');
        if (negative) value = 0u - value;
        std::int64_t read_back = 0;
        if (!number(from_bin, read_back)) return false;
        if (column.type == 0x1a) return (read_back != 0) == (value != 0);
        const std::uint64_t mask = bytes == 4 ? 0xffffffffu : bytes == 2 ? 0xffffu : 0xffu;
        return (std::uint64_t(read_back) & mask) == (value & mask);
    }
    if (column.type == 0x9) return same_text(from_bin, trimmed(from_txt.substr(0, 4)));
    if (column.type == 0x1) return from_bin == from_txt.substr(0, column.size);   // `size` characters, the NUL after them
    if (column.type == 0x16) {
        const auto id = from_txt.empty() || !sources.string_id ? std::nullopt : sources.string_id(from_txt);
        const auto key = sources.string_key(id && *id != 0 ? *id : 0x1506);
        return key && same_text(from_bin, *key);
    }
    const bool by_code = column.type == 0xb || column.type == 0xd || column.type == 0xf;
    if (by_code || column.type == 0x13 || column.type == 0x14 || column.type == 0x15) {
        const auto found = sources.keys.find(column.link);
        if (found == sources.keys.end()) return false;
        const auto wanted = by_code ? trimmed(from_txt.substr(0, 4)) : from_txt.substr(0, 31);
        const auto named = std::ranges::find_if(found->second, [&](const std::string& key) { return same_text(by_code ? trimmed(key) : std::string_view(key).substr(0, 31), wanted); });
        return named == found->second.end() ? from_bin.empty() : same_text(from_bin, *named);
    }
    return false;
}

bool same_input(const d2d::rules::CubeInput& left, const d2d::rules::CubeInput& right) {
    return left.flags == right.flags && left.code == right.code && left.named == right.named && left.quality == right.quality && left.qty == right.qty;
}

bool same_output(const d2d::rules::CubeOutput& left, const d2d::rules::CubeOutput& right) {
    return left.flags == right.flags && left.kind == right.kind && left.code == right.code && left.named == right.named && left.quality == right.quality
           && left.qty == right.qty && left.ilvl == right.ilvl && left.prefixes == right.prefixes && left.suffixes == right.suffixes;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::open_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, false, false, true);   // -txt: the archives' own .txt
    assert(data);
    if (!data->patched) { std::printf("SKIP: the .bin tables are 1.14d's (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    auto& mpqs = data->mpqs;

    // Every owner the column lists name, the treasure classes and the code buffers, from the archives.
    auto sources = d2d::txtbin::build_sources([&](std::string_view path) { return mpqs.try_read(path); });

    // The calcs, compiled as d2d's loader compiles them (the .bin's as their bytes).
    const auto game_data = d2d::game::load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(game_data);
    sources.string_id = [&](std::string_view key) -> std::optional<std::uint16_t> {   // FUN_00524d30's order
        if (const auto id = game_data->patch_strings.id(key)) return std::uint16_t(*id + 10000);
        if (const auto id = game_data->exp_strings.id(key)) return std::uint16_t(*id + 20000);
        return game_data->strings.id(key);
    };
    sources.string_key = [&](std::uint16_t id) -> std::optional<std::string> {
        const auto& table = id >= 20000 ? game_data->exp_strings : id >= 10000 ? game_data->patch_strings : game_data->strings;
        const auto key = table.key(std::uint16_t(id >= 20000 ? id - 20000 : id >= 10000 ? id - 10000 : id));
        return key ? std::optional<std::string>(std::string(*key)) : std::nullopt;
    };
    d2d::rules::CalcNames item_names;
    item_names.stats = game_data->skills.names.stats;
    item_names.items = true;
    std::size_t checked = 0, unread = 0, unlisted = 0, calc_cells = 0, cube_cells = 0, unexplained = 0;
    std::map<std::string, std::size_t> calc_differ;
    std::map<std::string, std::size_t> differ;
    for (const auto& table : d2d::txtbin::tables()) {
        const auto bin = mpqs.try_read(excel(table.name, "bin"));
        const auto txt_bytes = mpqs.try_read(excel(std::string_view(table.name) == "leveldefs" ? "levels" : table.name, "txt"));   // the .txt's name mapped, the .bin's not (table-loaders.md)
        if (!bin || !txt_bytes) { std::printf("%s: no .bin or .txt\n", table.name); ++differ[std::string(table.name) + " missing"]; continue; }
        const d2d::txt::Table txt(*txt_bytes, false, table.name);
        // As a loader sees it: the table read back, as .txt bytes, read as a .txt.
        const d2d::txtbin::Bin one{ *bin, &table };
        const d2d::txt::Table read(d2d::txtbin::to_txt(d2d::txtbin::read({ &one, 1 }, d2d::txtbin::as_written(*txt_bytes, table.name), sources, table.name)), false, table.name);
        if (read.size() != txt.size()) { std::printf("%s: %zu rows read back, %zu in the .txt\n", table.name, read.size(), txt.size()); ++differ[std::string(table.name) + " rows"]; continue; }
        std::set<std::string, std::less<>> skipped, listed, bits, calcs, item_calcs, cube_inputs, cube_outputs;
        std::map<std::string, const d2d::txtbin::Column*, std::less<>> column_named;
        for (const auto& column : table.columns) {
            std::string lower(column.name);
            for (auto& letter : lower) letter = char(std::tolower((unsigned char)letter));
            listed.insert(lower);
            column_named.try_emplace(lower, &column);
            if (column.type == 0x1a) bits.insert(lower);
            const std::string_view link = column.link;
            if (column.type == 0x19 && link.starts_with("calc:")) (link == "calc:itemscode" ? item_calcs : calcs).insert(lower);
            else if (link == "fn:669080") cube_inputs.insert(lower);
            else if (link == "fn:6690b0") cube_outputs.insert(lower);
        }
        for (std::size_t column = 0; column < txt.columns().size(); ++column) {
            std::string name = txt.columns()[column];
            for (auto& letter : name) letter = char(std::tolower((unsigned char)letter));
            if (!listed.contains(name)) { unlisted += txt.size(); continue; }      // a column game.exe doesn't read
            if (skipped.contains(name)) { unread += txt.size(); continue; }
            if (cube_inputs.contains(name) || cube_outputs.contains(name)) {             // compiled as d2d compiles CubeMain
                for (std::size_t row = 0; row < txt.size(); ++row) {
                    ++cube_cells;
                    const bool same_cell = cube_inputs.contains(name)
                        ? same_input(d2d::rules::compile_cube_input(game_data->rules, read.get(row, column)), d2d::rules::compile_cube_input(game_data->rules, txt.get(row, column)))
                        : same_output(d2d::rules::compile_cube_output(game_data->rules, read.get(row, column)), d2d::rules::compile_cube_output(game_data->rules, txt.get(row, column)));
                    if (same_cell) continue;
                    const auto key = std::string(table.name) + " " + name;
                    if (calc_differ[key]++ == 0)
                        std::printf("%s row %zu: txt '%s' bin '%s'\n", key.c_str(), row, std::string(txt.get(row, column)).c_str(), std::string(read.get(row, column)).c_str());
                }
                continue;
            }
            if (calcs.contains(name) || item_calcs.contains(name)) {
                const auto& names = item_calcs.contains(name) ? item_names : game_data->skills.names;
                for (std::size_t row = 0; row < txt.size(); ++row) {
                    ++calc_cells;
                    if (std::string_view(table.name) == "missiles" && name == "dmgcalc1") {
                        // d2d reads DmgCalc1 as one misscalc operand by its name (gamedata_load.cpp): its row.
                        const auto& operands = names.miss_operands;
                        const auto by_name = std::ranges::find(operands, txt.get(row, column));
                        const int from_txt = by_name == operands.end() ? -1 : int(by_name - operands.begin());
                        const auto bytes = read.get(row, column);
                        d2d::rules::CalcNames by_misscalc;                // as the loader decodes it: misscalc rows on both sides
                        by_misscalc.operands = operands;
                        by_misscalc.miss_operands = operands;
                        const auto decoded = d2d::rules::compile_calc(bytes, by_misscalc);
                        const int operand = decoded.code.size() == 1 && decoded.code[0].opcode == d2d::rules::Calc::Operand ? decoded.code[0].operand1 : -1;
                        if (operand != from_txt && calc_differ[std::string(table.name) + " " + name]++ == 0)
                            std::printf("missiles dmgcalc1 row %zu: txt '%s' bin %s\n", row, std::string(txt.get(row, column)).c_str(), std::string(bytes).c_str());
                        continue;
                    }
                    const auto from_txt = d2d::rules::compile_calc(txt.get(row, column), names);
                    const auto from_bin = d2d::rules::compile_calc(read.get(row, column), names);
                    if (same_calc(from_bin, from_txt)) continue;
                    const auto key = std::string(table.name) + " " + name;
                    if (calc_differ[key]++ == 0)
                        std::printf("%s row %zu: txt '%s' bin %s\n", key.c_str(), row, std::string(txt.get(row, column)).c_str(), std::string(read.get(row, column)).c_str());
                }
                continue;
            }
            for (std::size_t row = 0; row < txt.size(); ++row) {
                ++checked;
                if (!same(read.get(row, column), txt.get(row, column), bits.contains(name))) {
                    const auto key = std::string(table.name) + " " + name;
                    if (differ[key]++ == 0)
                        std::printf("%s row %zu: bin '%s' txt '%s'\n", key.c_str(), row, std::string(read.get(row, column)).c_str(), std::string(txt.get(row, column)).c_str());
                    // MonStats row 707's Lilith: the .bin holds 0x1506 (key dummy), though 1.14d's patchstring has the key,
                    // so it was compiled against string tables without it: no parse of today's tables gives it.
                    const bool compiled_apart = key == "monstats namestr" && txt.get(row, column) == "Lilith" && read.get(row, column) == "dummy";
                    if (!compiled_apart && !parsed_as_game_does(*column_named.at(name), read.get(row, column), txt.get(row, column), sources)) {
                        ++unexplained;
                        std::printf("UNEXPLAINED %s row %zu: bin '%s' txt '%s'\n", key.c_str(), row, std::string(read.get(row, column)).c_str(), std::string(txt.get(row, column)).c_str());
                    }
                }
            }
        }
    }
    std::printf("cells: %zu checked, %zu calcs, %zu cube inputs and outputs, %zu skipped, %zu in columns game.exe doesn't read, %zu columns differ\n", checked,
                calc_cells, cube_cells, unread, unlisted, differ.size());
    for (const auto& [where, count] : calc_differ) std::printf("  calc %s: %zu\n", where.c_str(), count);
    for (const auto& [where, count] : differ) std::printf("  %s: %zu\n", where.c_str(), count);
    // Where the .bin holds what game.exe's parser made of the .txt (table-loaders.md "Where a .bin differs").
    const std::map<std::string, std::size_t> expected{
        { "magicprefix itype1", 9 },                                                    // "staff", a code of four
        { "misc rarity", 7 },                                                           // 999 in a byte
        { "misc tmogmax", 3 }, { "misc tmogmin", 3 }, { "skills scroll", 1 },           // a blank read as a number
        { "missiles pclthitfunc", 1 }, { "missiles psrvhitfunc", 1 },                   // "*16", "*12" read as numbers
        { "monequip rows", 1 },                                                         // "*end*  do not remove": no monster, so no key, and txt::Table drops the row
        { "monstats namestr", 1 },                                                      // row 707's Lilith: the .bin holds 0x1506, FUN_006117b0's none
        { "objects token", 1 },                                                         // "NU0" in a string of 3
        { "uniqueitems prop10", 1 }, { "uniqueitems prop6", 4 }, { "uniqueitems prop7", 2 },
        { "uniqueitems prop8", 4 }, { "uniqueitems prop9", 2 },                         // "*enr" and the like: no property
    };
    assert(differ == expected);
    assert(unexplained == 0);                              // each one is what game.exe's parser makes of its .txt cell
    assert(calc_differ.empty());
    std::printf("OK: every compiled table reads back as its .txt, but where game.exe's parse changed the cell; every calc compiles the same\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_bin_tables: %s\n", error.what());
    return 1;
}
