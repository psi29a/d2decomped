// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A save's quest words as a game takes them: FUN_0065c4d0(dst, src, 0x60,
// 1), the save loader's (FUN_00532be0) copy of each difficulty's 96 bytes,
// frozen from tools/emu/quest_load.py. With a file of the oracle's `game`
// lines (two hex blocks each), checks those instead.

#include <case_input.hpp>
#include <quests.hpp>

#include <cassert>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>

namespace {

struct Case { std::string_view saved, taken; };

constexpr Case kCases[] = {
#include "quest_load_cases.inc"
};

d2d::rules::QuestBits from_hex(std::string_view hex) {
    if (hex.size() != 2 * d2d::rules::QuestBits{}.size()) throw std::runtime_error("a block is not 96 bytes");
    d2d::rules::QuestBits bits{};
    for (std::size_t index = 0; index < bits.size(); ++index) {
        const auto pair = hex.substr(2 * index, 2);
        unsigned value = 0;
        const auto [end, error] = std::from_chars(pair.data(), pair.data() + pair.size(), value, 16);
        if (error != std::errc{} || end != pair.data() + pair.size()) throw std::runtime_error("a byte is not two hex digits: " + std::string(pair));
        bits[index] = std::uint8_t(value);
    }
    return bits;
}

bool matches(std::string_view saved, std::string_view taken) {
    auto bits = from_hex(saved);
    d2d::rules::quest_bits_loaded(bits);
    return bits == from_hex(taken);
}

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        std::string saved, taken;
        while (d2d::test::read_case(file, saved, taken)) {
            if (!matches(saved, taken)) throw std::runtime_error("a block differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test.saved, test.taken));
        count = std::size(kCases);
    }
    std::printf("OK: %zu quest blocks load as game.exe takes them\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_load: %s\n", error.what());
    return 1;
}
