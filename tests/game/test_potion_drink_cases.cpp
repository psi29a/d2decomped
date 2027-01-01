// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The potion handlers against game.exe 1.14d's own answers (tools/emu/potion_drink.py): a healing
// or mana potion's state (FUN_005be3f0), a rejuvenation (FUN_005beac0) and a pSpell 6 drink
// (FUN_005bef90, FUN_005beda0), on the player and, for a healing potion or a rejuvenation, the hireling. Made-up
// rows (test_data.hpp); no game data.

#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <map>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kCases[] = {
#include "../potion_drink_cases.inc"
};

constexpr std::uint32_t kNow = 100000;

// The case's line up to its answer, and the answer.
std::pair<std::string, std::string> split(const std::string& line) {
    const auto bar = line.find(" | ");
    assert(bar != std::string::npos);
    return { line.substr(0, bar), line.substr(bar + 3) };
}

// An H case: the state's stat per frame, its frames and the drinker's seed after. The hireling's state then runs
// out a frame at a time and must have given every 256th of it.
std::string heal(World& world, d2d::test::TestData& test, std::istringstream& words) {
    using namespace d2d::d2s;
    std::string unit, kind;
    int cls = 0, vit = 0, ene = 0, calc = 0, len = 0, old = 0, left = 0;
    std::uint32_t low = 0, high = 0;
    words >> unit >> cls >> vit >> ene >> kind >> calc >> len >> old >> left >> low >> high;
    const bool life = kind == "l";
    test.data.rules.potions.insert_or_assign("hxx", d2d::rules::Tables::Potion{ life ? calc : 0, life ? 0 : calc, len });
    auto& hero = *world.actor;
    std::ostringstream out;
    if (unit == "p") {
        hero.character.character_class = static_cast<std::uint8_t>(cls);
        hero.character.stats.values[kVit] = vit;
        hero.character.stats.values[kEne] = ene;
        hero.regen.clear();
        if (left) hero.regen.push_back({ life ? old / 40.0 : 0, life ? 0 : old / 40.0, kNow + static_cast<std::uint32_t>(left) * 40, false });
        hero.seed.low = low;
        hero.seed.high = high;
        world.fight.potion("hxx", kNow);
        assert(hero.regen.size() == 1);
        const auto& state = hero.regen.front();
        out << std::lround((life ? state.life : state.mana) * 40.0) << ' ' << (state.until - kNow) / 40 << ' ' << hero.seed.low << ' ' << hero.seed.high;
    } else {
        auto& merc = hero.merc.emplace();
        merc.hit_points = 100;
        hero.merc_st.life = 1 << 22;                                             // room for the whole heal
        merc.seed.low = low;
        merc.seed.high = high;
        hero.merc_heal_rate = old / 256.0 / 40.0;                                // life per ms from 256ths per frame
        hero.merc_heal_until = left ? kNow + static_cast<std::uint32_t>(left) * 40 : 0;
        world.fight.merc_drinks("hxx", kNow);
        const auto frames = (hero.merc_heal_until - kNow) / 40;
        const double rate = hero.merc_heal_rate * 40.0 * 256.0;
        out << rate << ' ' << frames << ' ' << hero.merc->seed.low << ' ' << hero.merc->seed.high;
        merc.stats.regen = 0;                                                    // the potion's life alone
        for (std::uint32_t frame = 0; frame < frames + 2; ++frame) world.fight.apply_regen(kNow + (frame + 1) * 40, kNow + frame * 40);
        const auto healed = std::int64_t(merc.life_fine()) - 100 * 256, due = std::int64_t(std::lround(rate)) * frames;
        if (healed != due) out << " healed " << healed << " of " << due;
        hero.merc.reset();
    }
    return out.str();
}

// An R case: life and mana after, in 256ths.
std::string rejuv(World& world, d2d::test::TestData& test, std::istringstream& words) {
    using namespace d2d::d2s;
    std::string unit;
    int cls = 0, life = 0, max_life = 0, mana = 0, max_mana = 0, pct_life = 0, pct_mana = 0;
    words >> unit >> cls >> life >> max_life >> mana >> max_mana >> pct_life >> pct_mana;
    test.data.rules.potions.insert_or_assign("rxx", d2d::rules::Tables::Potion{ pct_life, pct_mana, 0, true });
    auto& hero = *world.actor;
    if (unit == "m") {
        auto& merc = hero.merc.emplace();
        hero.merc_st.life = max_life >> 8;
        merc.set_life_fine(life);
        world.fight.merc_drinks("rxx", kNow);
        const int after = merc.life_fine();
        hero.merc.reset();
        return std::to_string(after) + " 0";
    }
    auto& values = hero.character.stats.values;
    values[kLife] = life;
    values[kMaxLife] = max_life;
    values[kMana] = mana;
    values[kMaxMana] = max_mana;
    world.fight.potion("rxx", kNow);
    return std::to_string(values[kLife]) + ' ' + std::to_string(values[kMana]);
}

// An S case: each state on (its frames and stats) and the stamina after.
std::string state_drink(World& world, d2d::test::TestData& test, std::istringstream& words) {
    using namespace d2d::d2s;
    int mine = 0, other = 0, ends = 0, len = 0, stamina = 0, max_stamina = 0;
    int calcs[3] = {};
    words >> mine >> other >> ends >> len >> calcs[0] >> calcs[1] >> calcs[2] >> stamina >> max_stamina;
    const auto compile = [](int value) { return d2d::rules::compile_calc(std::to_string(value), d2d::rules::CalcNames{}); };
    test.data.rules.potions.insert_or_assign("sxx", d2d::rules::Tables::Potion{ 0, 0, 0 });
    auto& spell = test.data.state_spells["sxx"];
    spell.ends = { (ends & 1) != 0 ? "st100" : "", (ends & 2) != 0 ? "st101" : "" };
    spell.state = "st100";
    spell.length = compile(len);
    spell.stats = { { kVelocityPercent, compile(calcs[0]) }, { kHitPointRegeneration, compile(calcs[1]) },
                    { kStaminaRecoveryBonus, compile(calcs[2]) } };
    auto& hero = *world.actor;
    hero.potion_states.clear();
    if (mine) hero.potion_states.push_back({ { { kVelocityPercent, 9 }, { kHitPointRegeneration, 9 } }, kNow + static_cast<std::uint32_t>(mine) * 40, "st100" });
    if (other) hero.potion_states.push_back({ { { kHitPointRegeneration, 3 } }, kNow + static_cast<std::uint32_t>(other) * 40, "st101" });
    hero.character.stats.values[kStamina] = stamina;
    hero.character.stats.values[kMaxStamina] = max_stamina;
    world.fight.potion("sxx", kNow);
    std::map<std::string, const Fight::Hero::PotionState*> states_on;
    for (const auto& state : hero.potion_states) states_on.emplace(state.state.substr(2), &state);
    std::string out;
    for (const auto& [name, state] : states_on) {
        auto stats = state->stats;
        std::ranges::sort(stats);
        std::string values;
        for (const auto& [id, value] : stats) values += (values.empty() ? "" : ",") + std::to_string(id) + '=' + std::to_string(value);
        out += (out.empty() ? "" : " ") + name + ':' + std::to_string((state->until - kNow) / 40) + ':' + (values.empty() ? "-" : values);
    }
    return (out.empty() ? "-" : out) + " | " + std::to_string(hero.character.stats.values[kStamina]);
}

}  // namespace

// Replays every case and counts the answers that differ from game.exe's.
int main() try {
    d2d::test::TestData test;
    for (const auto& name : { "st100", "st101" }) test.state(name);
    for (int row = 0; auto& [name, info] : test.data.states) info.row = row++;

    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    World world(&test.data, -1, -1);
    world.level = &open;
    world.fight.enter(&open);

    int differ = 0;
    for (const std::string line : kCases) {
        const auto [input, want] = split(line);
        std::istringstream words(input);
        std::string kind;
        words >> kind;
        const std::string got = kind == "H" ? heal(world, test, words) : kind == "R" ? rejuv(world, test, words) : state_drink(world, test, words);
        if (got != want && ++differ <= 12) std::printf("%s\n  d2d %s\n", line.c_str(), got.c_str());
    }
    std::printf("%zu cases of the potion handlers, %d differ\n", std::size(kCases), differ);
    return differ ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_potion_drink_cases: %s\n", error.what());
    return 1;
}
