// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Taking one's corpse gives its experience back as an award (FUN_0057fb70 -> FUN_0057eab0 -> FUN_0057e510).
// `--corpse-exp` is the d2d side of tools/emu/corpse_exp.py: each case (`exp corpse`: the taker's experience, the
// corpse's) on a Sorceress at the level that experience reaches in the oracle's made-up Experience table, and
// `| exp' lastexp' levelup` after World::take_corpse_items on a corpse with no items (lastexp 12345 when not set).
// Without arguments it checks that --corpse-exp refuses what the oracle refuses.

#include "../case_input.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <world.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

constexpr std::int64_t kCap = 3520485254, kExpMax = kCap, kCorpseMax = 0xffffffffLL - kCap, kLastExp = 12345;
constexpr int kMaxLevel = 99;

// tools/emu/corpse_exp.py's TABLE: exp_next[L] (FUN_00611800's level L, row L + 1) L^3 x 3700 up to 97, then the cap.
std::vector<std::int64_t> table() {
    std::vector<std::int64_t> rows;
    for (std::int64_t level = 0; level <= 100; ++level) rows.push_back(level < kMaxLevel - 1 ? level * level * level * 3700 : kCap);
    return rows;
}

int level_of(const std::vector<std::int64_t>& rows, std::int64_t exp) {
    int level = 0;
    while (level < kMaxLevel && exp >= rows[std::size_t(level)]) ++level;
    return level;
}

struct After { std::int64_t exp = 0, last = 0; int level_up = 0; };

After corpse_case(d2d::game::GameData& data, std::int64_t exp, std::int64_t corpse_exp) {
    d2d::game::Level level;
    level.id = 1;
    d2d::game::World world(&data, -1, -1);
    world.level = &level;
    auto& character = world.actor->character;
    character.character_class = d2d::d2s::kSorceress;
    character.header.cls = d2d::d2s::kSorceress;
    auto& values = character.stats.values;
    const int before = level_of(data.exp_next, exp);
    values[d2d::d2s::kLevel] = before;
    values[d2d::d2s::kExp] = exp;
    values[d2d::d2s::kLastExperience] = kLastExp;
    d2d::game::World::Corpse corpse;
    corpse.level = world.level;
    corpse.exp = corpse_exp;
    world.actor->corpses.push_back(std::move(corpse));
    world.take_corpse_items(0, 1000);
    return { values[d2d::d2s::kExp], values[d2d::d2s::kLastExperience], values[d2d::d2s::kLevel] != before ? 1 : 0 };
}

d2d::game::GameData make_data() {
    d2d::game::GameData data;
    data.exp_next = table();
    data.max_level = kMaxLevel;
    for (auto& layout : data.inv_layout) { layout.cols = 10; layout.rows = 4; }
    return data;
}

// tools/emu/corpse_exp.py's cases, its bounds (exp 0 .. the cap, corpse 0 .. 2^32 - 1 - the cap) refused alike.
// `rows`: what the cases gave, else printed.
int corpse_cases(std::istream& input, std::vector<After>* rows = nullptr) {
    auto data = make_data();
    std::int64_t exp = 0, corpse_exp = 0;
    int count = 0;
    while (d2d::test::read_case(input, exp, corpse_exp)) {
        const std::string line = std::to_string(exp) + ' ' + std::to_string(corpse_exp);
        if (exp < 0 || exp > kExpMax || corpse_exp < 0 || corpse_exp > kCorpseMax) throw std::invalid_argument("a case out of range: " + line);
        const After after = corpse_case(data, exp, corpse_exp);
        if (rows) rows->push_back(after);
        else std::printf("%s | %lld %lld %d\n", line.c_str(), static_cast<long long>(after.exp), static_cast<long long>(after.last), after.level_up);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// Made-up rows --corpse-exp refuses, as corpse_exp.py does: a field missing or one too many, a word, an exp under 0
// or past the cap, a corpse under 0 or past 2^32 - 1 - the cap, no case at all.
int refused() {
    for (const char* text : { "100\n", "100 5 1\n", "x 5\n", "-1 5\n", "3520485255 5\n", "100 -1\n", "100 774482042\n", "\n" }) {
        std::istringstream input(text);
        std::vector<After> rows;
        bool refused = false;
        try { corpse_cases(input, &rows); } catch (const std::exception&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--corpse-exp took a bad case: ") + text);
    }
    std::printf("OK: --corpse-exp refuses a missing or extra field, a word, an exp or corpse out of bounds and no case\n");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "--refused" : argv[1];
    if (argc > 2 || (mode != "--refused" && mode != "--corpse-exp")) {
        std::fprintf(stderr, "usage: test_corpse_exp [--corpse-exp < cases]\n");
        return 2;
    }
    if (mode == "--corpse-exp") return corpse_cases(std::cin);
    return refused();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_corpse_exp: %s\n", error.what());
    return 1;
}
