// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// SkillDesc text-formatting helpers (0x004e6f60..0x004e83e0, 0x004edb30)
// against game.exe's own code (tools/emu/skill_text_formats.py). No game data.
//   test_skill_text_formats CASES   d2d's answers, to diff with the oracle's
#include <case_input.hpp>
#include <gamedata.hpp>
#include <skill_text.hpp>
#include <skills.hpp>
#include <tbl.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <fstream>
#include <istream>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

struct Case {
    std::string_view input;
    std::string_view want;
};

constexpr Case kCases[] = {
#include "../skill_text_formats_cases.inc"
};

void push_u16(std::vector<std::byte>& out, std::uint16_t value) {
    out.push_back(std::byte(value & 0xFFu));
    out.push_back(std::byte((value >> 8) & 0xFFu));
}

void push_u32(std::vector<std::byte>& out, std::uint32_t value) {
    for (int shift = 0; shift < 32; shift += 8) {
        out.push_back(std::byte((value >> shift) & 0xFFu));
    }
}

GameData make_data() {
    struct Entry {
        std::uint16_t id;
        std::string_view key;
        std::string value;
    };
    const std::vector<Entry> entries{
        { 0x0101, "before", "<ID:101>" },
        { 0x0102, "after", "<ID:102>" },
        { 0x0F9B, "space", "<ID:f9b>" },
        { 0x0F9E, "newline", "<ID:f9e>" },
        { 0x10AB, "second", "<ID:10ab>" },
        { 0x10AC, "seconds", "<ID:10ac>" },
        { 0x10B0, "duration", "<ID:10b0>" },
        { 0x10B3, "pct", "<ID:10b3>" },
        { 0x10B6, "yards", "<ID:10b6>" },
        { 0x10C0, "yard", "<ID:10c0>" },
    };
    constexpr std::uint16_t kSlots = 0x1100;
    constexpr std::size_t kHeader = 21;
    constexpr std::size_t kNode = 17;
    const std::uint32_t node_count = std::uint32_t(entries.size());
    const std::size_t strings_off = kHeader + std::size_t(kSlots) * 2 + std::size_t(node_count) * kNode;

    std::vector<std::byte> blob;
    blob.resize(strings_off, std::byte{ 0 });
    std::uint16_t slots_le = kSlots;
    std::memcpy(blob.data() + 0x02, &slots_le, 2);
    std::memcpy(blob.data() + 0x04, &node_count, 4);

    for (std::size_t idx = 0; idx < entries.size(); ++idx) {
        const auto& entry = entries[idx];
        const std::uint32_t key_off = std::uint32_t(blob.size());
        for (const char chr : entry.key) blob.push_back(std::byte(chr));
        blob.push_back(std::byte{ 0 });
        const std::uint32_t val_off = std::uint32_t(blob.size());
        for (const char chr : entry.value) blob.push_back(std::byte(chr));
        blob.push_back(std::byte{ 0 });
        const std::uint16_t val_len = std::uint16_t(entry.value.size() + 1);

        std::vector<std::byte> node;
        node.push_back(std::byte{ 1 });  // active
        push_u16(node, entry.id);
        push_u32(node, 0);               // hash
        push_u32(node, key_off);
        push_u32(node, val_off);
        push_u16(node, val_len);
        std::memcpy(blob.data() + kHeader + std::size_t(kSlots) * 2 + idx * kNode, node.data(), kNode);
    }

    GameData data;
    data.strings = d2d::tbl::Table(std::span<const std::byte>(blob));
    return data;
}

const GameData& shared_data() {
    static const GameData kData = make_data();
    return kData;
}

std::string run_line(int func, int calc_a, int calc_b, std::string_view text_a = "before", std::string_view text_b = "after") {
    const auto& data = shared_data();
    d2d::rules::SkillTables tables;
    d2d::rules::Skill skill;
    skill.id = 0;
    tables.rows.push_back(skill);
    d2d::rules::CalcEnv env;
    d2d::rules::Skill::DescLine line;
    line.func = func;
    line.text_a = std::string(text_a);
    line.text_b = std::string(text_b);
    line.calc_a.code = { { d2d::rules::Calc::Const, calc_a } };
    line.calc_b.code = { { d2d::rules::Calc::Const, calc_b } };
    skill_text::Builder builder{ .game_data = data };
    skill_text::desc_line(builder, tables, skill, env, 1, line, 0);
    return builder.text.empty() ? "-" : builder.text;
}

std::string answer(std::string_view line) {
    std::istringstream row{ std::string(line) };
    std::string kind;
    if (!(row >> kind)) throw std::invalid_argument("empty skill_text_formats case");

    std::string result;
    if (kind == "etype") {
        int value = 0;
        if (!d2d::test::read_in(row, value, -10, 20)) throw std::invalid_argument("etype bounds");
        result = std::to_string(skill_text::etype_label(value));
    } else if (kind == "signed") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("signed bounds");
        }
        result = skill_text::signed_number(value, plus != 0);
    } else if (kind == "tenths") {
        int whole = 0;
        int part = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, whole, -10000, 10000) || !d2d::test::read_in(row, part, 0, 99)
            || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("tenths bounds");
        }
        result = skill_text::tenths(whole, part, plus != 0);
        if (part == 0) result += ".0";
    } else if (kind == "dur_range") {
        int low = 0;
        int high = 0;
        if (!d2d::test::read_in(row, low, 0, 10000) || !d2d::test::read_in(row, high, 0, 10000)) {
            throw std::invalid_argument("dur_range bounds");
        }
        result = run_line(16, low, high);
    } else if (kind == "frac_range") {
        int low = 0;
        int high = 0;
        int scale = 0;
        if (!d2d::test::read_in(row, low, -100000, 100000) || !d2d::test::read_in(row, high, -100000, 100000)
            || !d2d::test::read_in(row, scale, 10, 10)) {
            throw std::invalid_argument("frac_range bounds");
        }
        result = run_line(43, low, high);
    } else if (kind == "num_after") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("num_after bounds");
        }
        result = run_line(plus != 0 ? 4 : 5, value, 0);
    } else if (kind == "frac_single") {
        int value = 0;
        int scale = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, scale, 1, 1000)
            || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("frac_single bounds");
        }
        result = run_line(plus != 0 ? 60 : 61, value, scale);
    } else if (kind == "tenths_line") {
        int whole = 0;
        int part = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, whole, -10000, 10000) || !d2d::test::read_in(row, part, 0, 99)
            || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("tenths_line bounds");
        }
        if (whole == 0 && part == 0) {
            result = "-";
        } else {
            skill_text::Builder builder{ .game_data = shared_data() };
            builder.key("before");
            builder.add(skill_text::tenths(whole, part, plus != 0));
            builder.newline();
            result = builder.text;
        }
    } else if (kind == "num_before") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("num_before bounds");
        }
        result = run_line(plus != 0 ? 6 : 7, value, 0, "after", "");
    } else if (kind == "count_word") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("count_word bounds");
        }
        if (plus == 0) {
            result = run_line(36, value, 0);
        } else if (value == 0) {
            result = "-";
        } else {
            skill_text::Builder builder{ .game_data = shared_data() };
            builder.add(skill_text::signed_number(value, true));
            builder.key(value == 1 ? "before" : "after");
            builder.newline();
            result = builder.text;
        }
    } else if (kind == "num_between") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("num_between bounds");
        }
        result = run_line(plus != 0 ? 2 : 3, value, 0);
    } else if (kind == "range_a") {
        int low = 0;
        int high = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, low, -100000, 100000) || !d2d::test::read_in(row, high, -100000, 100000)
            || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("range_a bounds");
        }
        result = run_line(plus != 0 ? 52 : 38, low, high);
    } else if (kind == "range_c") {
        int low = 0;
        int high = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, low, -100000, 100000) || !d2d::test::read_in(row, high, -100000, 100000)
            || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("range_c bounds");
        }
        result = run_line(plus != 0 ? 58 : 62, low, high);
    } else if (kind == "dmg_range") {
        int low = 0;
        int high = 0;
        int plus = 0;
        int space = 0;
        if (!d2d::test::read_in(row, low, -100000, 100000) || !d2d::test::read_in(row, high, -100000, 100000)
            || !d2d::test::read_in(row, plus, 0, 1) || !d2d::test::read_in(row, space, 0, 1)) {
            throw std::invalid_argument("dmg_range bounds");
        }
        if (plus == 0 && space == 0) {
            result = run_line(47, low, high);
        } else if (low == high) {
            result = run_line(plus != 0 ? 4 : 5, low, 0);
        } else {
            skill_text::Builder builder{ .game_data = shared_data() };
            builder.key("before");
            if (space != 0) builder.id(skill_text::kSpace);
            builder.add((plus != 0 ? "+" : "") + std::to_string(low) + "-" + std::to_string(high));
            builder.newline();
            result = builder.text;
        }
    } else if (kind == "pct_word") {
        int value = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, value, -100000, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("pct_word bounds");
        }
        result = run_line(plus != 0 ? 20 : 21, value, 0);
    } else if (kind == "yards_a") {
        int value = 0;
        if (!d2d::test::read_in(row, value, 0, 10000)) throw std::invalid_argument("yards_a bounds");
        result = run_line(19, value, 0, "before", "");
    } else if (kind == "yards_b") {
        int value = 0;
        if (!d2d::test::read_in(row, value, 0, 10000)) throw std::invalid_argument("yards_b bounds");
        result = run_line(37, value, 0, "before", "");
    } else if (kind == "seconds") {
        int frames = 0;
        int plus = 0;
        if (!d2d::test::read_in(row, frames, 0, 100000) || !d2d::test::read_in(row, plus, 0, 1)) {
            throw std::invalid_argument("seconds bounds");
        }
        skill_text::Builder builder{ .game_data = shared_data() };
        builder.seconds(frames, string_id(shared_data(), 0x0101), plus != 0);
        result = builder.text.empty() ? "-" : builder.text;
    } else {
        throw std::invalid_argument("unknown skill_text_formats case kind: " + kind);
    }
    if (!(row >> std::ws).eof()) throw std::invalid_argument("trailing fields in skill_text_formats case");
    return result;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot open ") + argv[1]);
        std::string line;
        while (std::getline(input, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::puts(answer(line).c_str());
        }
        if (input.bad()) throw std::runtime_error(std::string("failed reading ") + argv[1]);
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("usage: test_skill_text_formats [CASES]");
    int differ = 0;
    for (const auto& entry : kCases) {
        const auto got = answer(entry.input);
        if (got != entry.want) {
            std::fprintf(stderr, "FAIL: %.*s\n  got : %s\n  want: %.*s\n",
                         int(entry.input.size()), entry.input.data(), got.c_str(),
                         int(entry.want.size()), entry.want.data());
            ++differ;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_text_formats: %s\n", error.what());
    return 1;
}
