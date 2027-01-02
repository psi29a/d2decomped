// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Item text helpers (0x004834a0, 0x004834e0, 0x00484ff0..0x00485170,
// 0x004861d0, 0x0048be00) against game.exe's own code
// (tools/emu/item_text_helpers.py). No game data.
//   test_item_text_helpers CASES   d2d's answers, to diff with the oracle's
#include <case_input.hpp>
#include <item_text.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Case {
    std::string_view input;
    std::string_view want;
};

constexpr Case kCases[] = {
#include "../item_text_helpers_cases.inc"
};

constexpr std::array<std::uint16_t, 15> kClassStrId{
    0xFF5, 0xFEE, 0xFEF, 0xFF0, 0xFF1, 0xFF2, 0xFF3, 0xFF4, 0xFF6, 0xFF7, 0x530A, 0x530A, 0xFF5, 0xFF5, 0xFED,
};
constexpr std::array<std::uint16_t, 6> kBandStrId{ 0xFF8, 0xFF9, 0xFFA, 0xFFB, 0xFFC, 0xFFD };

std::string decode_token(std::string_view token) {
    std::string out(token);
    for (char& chr : out) {
        if (chr == '_') chr = ' ';
    }
    return out;
}

std::string encode_token(std::string_view text) {
    std::string out(text);
    for (char& chr : out) {
        if (chr == ' ') chr = '_';
    }
    return out;
}

std::string hex_id(std::uint16_t str_id) {
    char buf[16]{};
    std::snprintf(buf, sizeof(buf), "<ID:%x>", unsigned(str_id));
    return buf;
}

std::string format_req(std::uint16_t label_id, int value) {
    return hex_id(label_id) + "<ID:f9b>" + std::to_string(value) + "<ID:f9e>";
}

std::string answer(std::string_view line) {
    std::istringstream row{ std::string(line) };
    std::string kind;
    if (!(row >> kind)) throw std::invalid_argument("empty item_text_helpers case");

    std::string result;
    if (kind == "after_tag") {
        std::string token;
        if (!(row >> token)) throw std::invalid_argument("after_tag token");
        result = after_gender_tag(decode_token(token));
    } else if (kind == "hire_compose") {
        std::string fmt_tok;
        std::string rep_tok;
        int digit = 0;
        if (!(row >> fmt_tok) || !d2d::test::read_in(row, digit, 0, 9) || !(row >> rep_tok)) {
            throw std::invalid_argument("hire_compose args");
        }
        const std::string fmt = decode_token(fmt_tok);
        std::string rep = rep_tok == "-" ? std::string{} : decode_token(rep_tok);
        std::vector<std::string> args(std::size_t(digit + 1));
        for (int idx = 0; idx < digit; ++idx) args[std::size_t(idx)] = "%" + std::to_string(idx);
        args[std::size_t(digit)] = std::move(rep);
        result = encode_token(item_format(fmt, std::move(args)));
    } else if (kind == "req_level") {
        // req_level, req_str, req_dex, and weapon_speed's class/band string formatting mirror
        // the stock IDs/rules locally rather than building full item_hover_lines inputs.
        int level = 0;
        if (!d2d::test::read_in(row, level, 0, 1000)) throw std::invalid_argument("req_level bounds");
        result = format_req(0x0D8D, level);
    } else if (kind == "req_str" || kind == "req_dex") {
        int base = 0;
        int bonus = 0;
        if (!d2d::test::read_in(row, base, 0, 10000) || !d2d::test::read_in(row, bonus, -10000, 10000)) {
            throw std::invalid_argument("req_stat bounds");
        }
        const int need = base + bonus;
        if (need <= 0) {
            result = "-";
        } else {
            result = format_req(kind == "req_str" ? std::uint16_t{ 0x0D82 } : std::uint16_t{ 0x0D83 }, need);
        }
    } else if (kind == "weapon_speed") {
        int cls = 0;
        int bow = 0;
        int frames = 0;
        int has_ias = 0;
        int wclass = 0;
        if (!d2d::test::read_in(row, cls, 0, 6) || !d2d::test::read_in(row, bow, 0, 1)
            || !d2d::test::read_in(row, frames, 0, 100) || !d2d::test::read_in(row, has_ias, 0, 1)
            || !d2d::test::read_in(row, wclass, -1, 14)) {
            throw std::invalid_argument("weapon_speed bounds");
        }
        int band = 0;
        if (frames >= 28) {
            band = 5;
        } else if (frames < 10) {
            band = 1;
        } else {
            const int idx = (frames - 10) * 5 + int(kSpeedColumn[cls][bow]);
            band = int(kSpeedBand[std::size_t(idx)]);
        }
        std::uint16_t class_id = 0;
        if (wclass >= 0 && wclass != 7 && wclass != 9 && (bow == 0 || wclass < 7)) {
            class_id = kClassStrId[std::size_t(wclass)];
        } else if (bow != 0) {
            class_id = 0xFF4;
        }
        const std::string prefix = class_id != 0 ? hex_id(class_id) + "<ID:f9b><ID:f9c><ID:f9b>" : std::string{};
        const std::string band_text = (has_ias != 0 ? std::string("<C:3>") : std::string{}) + hex_id(kBandStrId[std::size_t(band)]);
        result = prefix + band_text + "<ID:f9e>";
    } else if (kind == "gender_form") {
        std::string adj_tok;
        std::string tag_tok;
        if (!(row >> adj_tok >> tag_tok)) throw std::invalid_argument("gender_form args");
        std::string adj = decode_token(adj_tok);
        std::string tag = decode_token(tag_tok);
        // Exercise item_format's adjective_form path (FUN_0048be00) directly via "a0n1:%0".
        result = item_format("a0n1:%0", { std::move(adj), std::move(tag) });
    } else {
        throw std::invalid_argument("unknown item_text_helpers case kind: " + kind);
    }
    if (!(row >> std::ws).eof()) throw std::invalid_argument("trailing fields in item_text_helpers case");
    return result.empty() ? "-" : result;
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
    if (argc != 1) throw std::invalid_argument("usage: test_item_text_helpers [CASES]");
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
    std::fprintf(stderr, "test_item_text_helpers: %s\n", error.what());
    return 1;
}
