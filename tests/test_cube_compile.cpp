// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Horadric Cube recipe input/output compilers (FUN_00668600, FUN_00668a90)
// against stock game.exe 1.14d (tools/emu/cube_compile.py).
// Default mode verifies the 720 frozen cases in cube_compile_cases.inc;
// passing a cases file path runs live mode, printing one answer per line.
#include <items/cube.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

constexpr std::array<std::string_view, 6> kSynthTypes = {
    "ring", "weap", "armo", "dual", "t4ch", "amul",
};

constexpr std::array<std::string_view, 6> kSynthItems = {
    "hax", "r01", "dual", "i4ch", "rin", "amu",
};

int lookup_code(const auto& list, std::string_view code) {
    for (std::size_t idx = 0; idx < list.size(); ++idx) {
        if (list[idx] == code) {
            return int(idx);
        }
    }
    return -1;
}

d2d::rules::Tables make_tables() {
    d2d::rules::Tables tables;
    for (std::string_view code : kSynthTypes) {
        tables.types.emplace(std::string(code), d2d::rules::ItemType{});
    }
    for (std::string_view code : kSynthItems) {
        tables.item_base.emplace(std::string(code), d2d::rules::ItemBase{});
    }
    d2d::rules::Special soj;
    soj.index = "The Stone of Jordan";
    soj.code = "rin";
    soj.level = 39;
    d2d::rules::Special gull;
    gull.index = "Gull";
    gull.code = "hax";
    gull.level = 6;
    tables.uniques.push_back(std::move(soj));
    tables.uniques.push_back(std::move(gull));

    d2d::rules::Special angelic;
    angelic.index = "Angelic Halo";
    angelic.code = "rin";
    angelic.level = 17;
    d2d::rules::Special isenhart;
    isenhart.index = "Isenhart's Case";
    isenhart.code = "dual";
    isenhart.level = 11;
    tables.sets.push_back(std::move(angelic));
    tables.sets.push_back(std::move(isenhart));
    return tables;
}

std::string strip_quotes(std::string_view text) {
    std::string out;
    for (char letter : text) {
        if (letter != '"') {
            out.push_back(letter);
        }
    }
    return out;
}

bool is_set_head(const d2d::rules::Tables& tables, std::string_view text) {
    const std::string cleaned = strip_quotes(text);
    const auto comma = cleaned.find(',');
    const std::string_view head(cleaned.data(), comma == std::string::npos ? cleaned.size() : comma);
    if (d2d::rules::cube_detail::same_letters(head, "Cow Portal")
        || d2d::rules::cube_detail::same_letters(head, "Pandemonium Portal")
        || d2d::rules::cube_detail::same_letters(head, "Pandemonium Finale Portal") || head == "usetype"
        || head == "useitem" || (head.size() < 5 && tables.item_base.contains(std::string(head)))
        || (head.size() < 5 && tables.types.contains(std::string(head)))
        || d2d::rules::cube_detail::named_row(tables.uniques, head) >= 0) {
        return false;
    }
    return d2d::rules::cube_detail::named_row(tables.sets, head) >= 0;
}

std::string run_case(const d2d::rules::Tables& tables, const std::string& line) {
    const auto sep = line.find('|');
    if (sep == std::string::npos) {
        throw std::runtime_error("missing separator in case: " + line);
    }
    const std::string_view kind(line.data(), sep);
    const std::string_view text(line.data() + sep + 1, line.size() - sep - 1);

    if (kind == "in") {
        const auto input = d2d::rules::compile_cube_input(tables, text);
        const std::string cleaned = strip_quotes(text);
        const bool is_empty = cleaned.empty();
        const int ret = (is_empty || (input.flags & 3) != 0) ? 1 : 0;
        int item_id = 0;
        if ((input.flags & d2d::rules::cube_in::kType) != 0) {
            item_id = lookup_code(kSynthTypes, input.code);
        } else if ((input.flags & d2d::rules::cube_in::kItem) != 0) {
            item_id = input.code.empty() ? 65535 : lookup_code(kSynthItems, input.code);
        }
        return std::to_string(ret) + ':' + std::to_string(input.flags) + ':' + std::to_string(item_id) + ':'
               + std::to_string(input.named) + ':' + std::to_string(input.quality) + ':'
               + std::to_string(std::uint8_t(input.qty));
    }

    if (kind == "out") {
        const auto output = d2d::rules::compile_cube_output(tables, text);
        const bool is_set = is_set_head(tables, text);
        const int ret = (output.kind != 0 && !is_set) ? 1 : 0;
        int item_id = 0;
        if (output.kind == d2d::rules::cube_out::kCode) {
            item_id = lookup_code(kSynthItems, output.code);
        } else if (output.kind == d2d::rules::cube_out::kType) {
            item_id = lookup_code(kSynthTypes, output.code);
        } else if ((output.flags & d2d::rules::cube_out::kRegular) != 0 && !output.code.empty()) {
            item_id = lookup_code(kSynthItems, output.code);
            if (item_id < 0) {
                item_id = lookup_code(kSynthTypes, output.code);
            }
        }
        const auto pre_at = [&](std::size_t idx) {
            return idx < output.prefixes.size() ? std::uint16_t(output.prefixes[idx]) : std::uint16_t(0);
        };
        const auto suf_at = [&](std::size_t idx) {
            return idx < output.suffixes.size() ? std::uint16_t(output.suffixes[idx]) : std::uint16_t(0);
        };
        return std::to_string(ret) + ':' + std::to_string(output.flags) + ':' + std::to_string(item_id) + ':'
               + std::to_string(output.named) + ':' + std::to_string(output.quality) + ':'
               + std::to_string(std::uint8_t(output.qty)) + ':' + std::to_string(output.kind) + ':'
               + std::to_string(std::uint8_t(output.ilvl)) + ':' + std::to_string(pre_at(0)) + ','
               + std::to_string(pre_at(1)) + ',' + std::to_string(pre_at(2)) + ':' + std::to_string(suf_at(0)) + ','
               + std::to_string(suf_at(1)) + ',' + std::to_string(suf_at(2));
    }

    throw std::runtime_error("unknown case kind: " + std::string(kind));
}

std::vector<std::string> read_in(const char* path) {
    std::ifstream input(path);
    if (!input) {
        throw std::runtime_error(std::string("cannot open ") + path);
    }
    std::vector<std::string> lines;
    std::string line;
    while (std::getline(input, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (!line.empty()) {
            lines.push_back(std::move(line));
        }
    }
    if (input.bad()) {
        throw std::runtime_error(std::string("read error on ") + path);
    }
    return lines;
}

}  // namespace

int main(int argc, char** argv) try {
    const auto tables = make_tables();
    if (argc >= 2) {
        const auto lines = read_in(argv[1]);
        for (const auto& line : lines) {
            std::printf("%s\n", run_case(tables, line).c_str());
        }
        return 0;
    }

    struct Case {
        const char* input;
        const char* expected;
    };
    static constexpr Case kCases[] = {
#include "cube_compile_cases.inc"
    };
    int differ = 0;
    for (const auto& row : kCases) {
        const std::string got = run_case(tables, row.input);
        if (got != row.expected) {
            std::fprintf(stderr, "DIFF %s: got=%s want=%s\n", row.input, got.c_str(), row.expected);
            ++differ;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube_compile: %s\n", error.what());
    return 1;
}
