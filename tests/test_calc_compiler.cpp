// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Differential test against stock game.exe 1.14d's calc compiler (FUN_006c1ae0),
// lexer (FUN_006c11c0), push_op (FUN_006c18a0), and VM (FUN_006c0bc0).
// Frozen cases live in tests/calc_compiler_cases.inc; runs without game files.
#include "case_input.hpp"

#include <skills.hpp>

#include <array>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using d2d::rules::Calc;
using d2d::rules::CalcEnv;
using d2d::rules::CalcNames;
using d2d::rules::Skill;
using d2d::rules::SkillTables;

constexpr int kActiveSkill = 0;
constexpr int kActiveLvl = 5;
constexpr int kClvl = 30;

const char* const kFrozenLines[] = {
#include "calc_compiler_cases.inc"
};

SkillTables make_tables() {
    SkillTables tables;
    tables.names.operands.resize(42);
    tables.names.operands[0] = "ln12";
    tables.names.operands[1] = "dm12";
    tables.names.operands[8] = "par1";
    tables.names.operands[9] = "par2";
    tables.names.operands[10] = "par3";
    tables.names.operands[11] = "par4";
    tables.names.operands[12] = "par5";
    tables.names.operands[13] = "par6";
    tables.names.operands[14] = "par7";
    tables.names.operands[15] = "par8";
    tables.names.operands[16] = "lvl";
    tables.names.operands[40] = "ulvl";
    tables.names.operands[41] = "blvl";
    tables.names.miss_operands = { "par1", "lvl", "dl12", "dm12" };
    tables.names.skills = { { "bash", 0 }, { "stun", 1 }, { "fire", 2 }, { "bolt", 3 } };
    tables.names.missiles = { { "arrow", 0 }, { "firebolt", 1 }, { "nova", 2 } };
    tables.names.stats = { { "str", 0 }, { "dex", 2 }, { "vit", 3 }, { "hp", 6 }, { "fire_mast", 329 } };

    auto add_skill = [&](int id, const char* name, std::array<int, 8> par) {
        auto& skill = tables.rows.emplace_back();
        skill.id = id;
        skill.name = name;
        skill.par = par;
    };
    add_skill(0, "bash", { 50, 5, 1, 2, 3, 4, 5, 6 });
    add_skill(1, "stun", { 12, 3, 7, 8, 9, 10, 11, 12 });
    add_skill(2, "fire", { 20, 4, 2, 5, 8, 11, 14, 17 });
    add_skill(3, "bolt", { 5, 2, 3, 6, 9, 12, 15, 18 });
    return tables;
}

CalcEnv make_env() {
    CalcEnv env;
    env.clvl = kClvl;
    env.level = [](int skill_id) {
        switch (skill_id) {
            case 0: return 5;
            case 1: return 4;
            case 2: return 7;
            case 3: return 2;
            default: return 0;
        }
    };
    env.base_level = [](int skill_id) {
        switch (skill_id) {
            case 0: return 3;
            case 1: return 3;
            case 2: return 5;
            case 3: return 1;
            default: return 0;
        }
    };
    env.stat = [](int stat_id) { return (stat_id * 13 + 17) & 0xfff; };
    env.base_stat = [](int stat_id) { return (stat_id * 11 + 5) & 0xfff; };
    env.attack_rating = [] { return 777; };
    env.missile = [](int skill, int left, int right, int lvl) { return (skill * 7 + left * 13 + right * 3 + lvl) & 0xfff; };
    return env;
}

std::vector<std::string_view> split_tabs(std::string_view line) {
    std::vector<std::string_view> parts;
    std::size_t pos = 0;
    while (true) {
        const auto next = line.find('\t', pos);
        if (next == std::string_view::npos) {
            parts.push_back(line.substr(pos));
            break;
        }
        parts.push_back(line.substr(pos, next - pos));
        pos = next + 1;
    }
    return parts;
}

int hex_nibble(char digit) {
    if (digit >= '0' && digit <= '9') return digit - '0';
    if (digit >= 'a' && digit <= 'f') return 10 + (digit - 'a');
    if (digit >= 'A' && digit <= 'F') return 10 + (digit - 'A');
    throw std::runtime_error("invalid hex digit in case");
}

std::vector<std::uint8_t> from_hex(std::string_view hex) {
    if ((hex.size() & 1u) != 0) throw std::runtime_error("odd hex length in case");
    std::vector<std::uint8_t> out;
    out.reserve(hex.size() / 2);
    for (std::size_t i = 0; i < hex.size(); i += 2) {
        out.push_back(static_cast<std::uint8_t>((hex_nibble(hex[i]) << 4) | hex_nibble(hex[i + 1])));
    }
    return out;
}

bool same_calc(const Calc& left, const Calc& right) {
    if (left.code.size() != right.code.size()) return false;
    for (std::size_t i = 0; i < left.code.size(); ++i) {
        if (left.code[i].opcode != right.code[i].opcode || left.code[i].operand1 != right.code[i].operand1) return false;
    }
    return true;
}

std::int32_t parse_i32(std::string_view text) {
    std::string copy(text);
    char* end = nullptr;
    errno = 0;
    const auto val = std::strtoll(copy.c_str(), &end, 10);
    if (errno == ERANGE || end == copy.c_str() || *end != '\0' || val < INT32_MIN || val > INT32_MAX) {
        throw std::runtime_error("invalid int32 in case: " + copy);
    }
    return static_cast<std::int32_t>(val);
}

int run_lines(const std::vector<std::string>& lines) {
    const auto tables = make_tables();
    CalcNames item_names = tables.names;
    item_names.items = true;
    const auto env = make_env();

    int diffs = 0;
    for (std::size_t idx = 0; idx < lines.size(); ++idx) {
        const auto parts = split_tabs(lines[idx]);
        if (parts.empty()) continue;
        if (parts[0] == "C") {
            if (parts.size() != 7) throw std::runtime_error("bad C case field count");
            const bool item_mode = parts[1] == "I";
            const auto expr = parts[2];
            const bool want_ok = parts[3] == "1";
            const auto raw = from_hex(parts[4]);
            const bool check_code = parts[5] == "1";
            const auto want_val = parse_i32(parts[6]);

            std::string error;
            const auto calc = d2d::rules::compile_calc(expr, item_mode ? item_names : tables.names, &error);
            const bool got_ok = !calc.empty();
            const int got_val = item_mode ? d2d::rules::eval_item_calc(tables, calc, env)
                                          : d2d::rules::eval_calc(tables, calc, env, kActiveSkill, kActiveLvl);
            if (got_ok != want_ok || got_val != want_val) {
                ++diffs;
                if (diffs <= 20) {
                    std::fprintf(stderr, "DIFF C[%zu] mode=%s expr=%.*s ok=%d/%d val=%d/%d err=%s\n", idx,
                                 item_mode ? "I" : "S", static_cast<int>(expr.size()), expr.data(), int(got_ok),
                                 int(want_ok), got_val, want_val, error.c_str());
                }
            } else if (check_code) {
                const auto decoded = d2d::rules::decode_calc(raw, item_mode);
                if (!same_calc(calc, decoded)) {
                    ++diffs;
                    if (diffs <= 20) {
                        std::fprintf(stderr, "DIFF CODE C[%zu] expr=%.*s size=%zu/%zu\n", idx,
                                     static_cast<int>(expr.size()), expr.data(), calc.code.size(), decoded.code.size());
                    }
                }
            }
        } else if (parts[0] == "V") {
            if (parts.size() != 4) throw std::runtime_error("bad V case field count");
            const bool item_mode = parts[1] == "I";
            const auto raw = from_hex(parts[2]);
            const auto want_val = parse_i32(parts[3]);
            const auto decoded = d2d::rules::decode_calc(raw, item_mode);
            const int got_val = item_mode ? d2d::rules::eval_item_calc(tables, decoded, env)
                                          : d2d::rules::eval_calc(tables, decoded, env, kActiveSkill, kActiveLvl);
            if (got_val != want_val) {
                ++diffs;
                if (diffs <= 20) {
                    std::fprintf(stderr, "DIFF V[%zu] mode=%s hex=%.*s val=%d/%d\n", idx, item_mode ? "I" : "S",
                                 static_cast<int>(parts[2].size()), parts[2].data(), got_val, want_val);
                }
            }
        } else {
            throw std::runtime_error("unknown case kind");
        }
    }
    return diffs;
}

}  // namespace

int main(int argc, char** argv) try {
    std::vector<std::string> lines;
    if (argc == 3 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error("cannot open cases file");
        std::string line;
        while (std::getline(input, line)) {
            if (!line.empty()) {
                if (lines.size() >= d2d::test::kMaxCases) throw std::runtime_error("too many cases");
                lines.push_back(std::move(line));
            }
        }
        if (input.bad()) throw std::runtime_error("I/O error reading cases file");
    } else if (argc == 1) {
        for (const char* line : kFrozenLines) lines.emplace_back(line);
    } else {
        throw std::runtime_error("usage: test_calc_compiler [--cases <file>]");
    }
    const int diffs = run_lines(lines);
    if (diffs != 0) {
        std::fprintf(stderr, "FAIL: %zu cases, %d differ\n", lines.size(), diffs);
        return 1;
    }
    std::printf("OK: %zu cases, 0 differ\n", lines.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_calc_compiler: %s\n", error.what());
    return 1;
}
