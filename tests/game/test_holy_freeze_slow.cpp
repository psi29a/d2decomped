// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Bosses' Holy Freeze on the player. `--holy-freeze-slow` is the d2d side of
// tools/emu/holy_freeze_slow.py (game.exe's do FUN_005d0920 and its target
// callback FUN_005d07c0 on a player): it reads its cases
// (`seq frame n level1 level2 level3 level4`, a pulse a line) and prints each
// with `| velocity attackrate other velocity' attackrate' other'`, the
// player's velocity_pct, sias and other_rate less their values with no boss,
// at the pulse's frame and the next. `--conviction-list` is the d2d side of
// tools/emu/conviction_list.py, the same cases with Conviction (do 66) and the
// player's armor and armor % (`... armor pct`): the foe's fire, lightning and
// cold resist cut and its defense, `| f l c d f' l' c' d'`.
// Without arguments it runs made-up rows
// (test_data.hpp): a pulse puts the list, a lower level is refused while it
// lasts, it ends the frame after the next pulse, the -50 floor.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// Each case: the case's bosses (zombies with Holy Freeze at their levels, a cell from the player, in the case's
// order) pulse at `frame`; Fight::monster_auras then update_fighters at that frame and the next. A sequence's first
// frame is far enough past the last sequence's that nothing of it is left.
int slow_cases(const GameData& data, World& world) {
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const int holy_freeze = data.skills.by_name.at("Holy Freeze");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    fight.update_fighters(40);
    const int pace = hero.player_combat.velocity_pct, rate = hero.player_combat.sias, other = hero.other_rate;
    int seq = 0, frame = 0, count = 0, last = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    const auto look = [&](std::uint32_t now_ms) {
        std::vector<Foe> foes{ fight.player_foe(now_ms) };
        fight.monster_auras(foes, now_ms);
        fight.update_fighters(now_ms);
        return std::array{ hero.player_combat.velocity_pct - pace, hero.player_combat.sias - rate, hero.other_rate - other };
    };
    int bosses = 0;
    while (d2d::test::read_case(std::cin, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3])) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || std::uint64_t(frame) * 40 + 40 >= (std::uint64_t{ 1 } << 32))   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        last = frame;
        fight.monsters.clear();
        for (int k = 0; k < bosses; ++k) {
            if (levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99) throw std::invalid_argument("a level out of range: " + line);
            auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, hero.player.x + 1, hero.player.y, make_rng, 0));
            boss.hit_points = boss.stats.hit_points = 1000000;
            boss.aura = holy_freeze;
            boss.aura_lvl = levels[std::size_t(k)];
            boss.aura_next = 0;
        }
        const auto now = look(std::uint32_t(frame) * 40);
        const auto after = look(std::uint32_t(frame + 1) * 40);
        std::printf("%s | %d %d %d %d %d %d\n", line.c_str(), now[0], now[1], now[2], after[0], after[1], after[2]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// The bosses of a case with Conviction instead: the player's foe after Fight::monster_auras at the pulse's frame and
// the next, its fire, lightning and cold res_total less the foe's own, and its defense. The foe comes in with the
// defense update_fighters gives `armor` and `pct`% from the states (strike.cpp: armor + armor x pct / 100).
std::array<int, 8> conviction_case(const GameData& data, World& world, int frame, const std::array<int, 4>& levels, int bosses,
                                   int armor, int pct, d2d::rules::Rng& make_rng) {
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const int conviction = data.skills.by_name.at("Conviction");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    for (int k = 0; k < bosses; ++k) {
        auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, hero.player.x + 1, hero.player.y, make_rng, 0));
        boss.hit_points = boss.stats.hit_points = 1000000;
        boss.aura = conviction;
        boss.aura_lvl = levels[std::size_t(k)];
        boss.aura_next = 0;
    }
    std::array<int, 8> got{};
    for (std::size_t k = 0; k < 2; ++k) {
        const auto now_ms = std::uint32_t(frame + int(k)) * 40;
        std::vector<Foe> foes{ fight.player_foe(now_ms) };
        const auto own = foes[0].fighter.res_total;
        foes[0].fighter.defense = armor + armor * pct / 100;
        fight.monster_auras(foes, now_ms);
        for (std::size_t element = 0; element < 3; ++element) got[k * 4 + element] = foes[0].fighter.res_total[element] - own[element];
        got[k * 4 + 3] = foes[0].fighter.defense;
    }
    return got;
}

int conviction_cases(const GameData& data, World& world) {
    int seq = 0, frame = 0, bosses = 0, armor = 0, pct = 0, count = 0, last = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    while (d2d::test::read_case(std::cin, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3], armor, pct)) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]) + ' '
                                 + std::to_string(armor) + ' ' + std::to_string(pct);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || std::uint64_t(frame) * 40 + 40 >= (std::uint64_t{ 1 } << 32)
            || armor < 100 || armor > 20000 || pct < 0 || pct > 400)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        for (int k = 0; k < bosses; ++k)
            if (levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99) throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        const auto got = conviction_case(data, world, frame, levels, bosses, armor, pct, make_rng);
        std::printf("%s | %d %d %d %d %d %d %d %d\n", line.c_str(), got[0], got[1], got[2], got[3], got[4], got[5], got[6], got[7]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}


// Made-up rows: a Holy Freeze (do 81) of velocitypercent, attackrate and other_animrate -5 x level, perdelay 50;
// bosses two subtiles from the player on an open level out of town.
void made_up_checks() {
    using d2d::rules::Calc;
    d2d::test::TestData test;
    test.monster(1, "boss");
    constexpr int kHolyFreeze = 114;
    auto& skill = test.skill(kHolyFreeze, "Holy Freeze");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kHolyFreeze;
    skill.aura = true;
    skill.aura_filter = 0x4a283;
    skill.aurastate = "holywind";
    skill.auratarget = "holywindcold";
    skill.aurarange.code = { { Calc::Const, 10 } };
    skill.perdelay_calc.code = { { Calc::Const, 50 } };
    skill.aurastat.fill(-1);
    for (std::size_t k = 0; k < 3; ++k) {
        skill.aurastat[k] = int(d2d::d2s::kVelocityPercent) + int(k);
        skill.aura_calc[k].code = { { Calc::Const, 0 }, { Calc::Operand, 16 }, { Calc::Const, 5 }, { Calc::Mul, 0 }, { Calc::Sub, 0 } };
    }
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);
    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& hero = *world.actor;
    world.level = &level;
    fight.enter(&level);
    hero.player.x = hero.player.y = 20.1f;
    hero.character.stats.values[d2d::d2s::kMaxLife] = hero.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    hero.character.stats.values[d2d::d2s::kLevel] = 10;
    fight.update_fighters(40);
    const int pace = hero.player_combat.velocity_pct, rate = hero.player_combat.sias, other = hero.other_rate;
    const auto boss = [&](int lvl) {
        Monster monster;
        monster.type = 1;
        monster.hit_points = monster.stats.hit_points = 1000;
        monster.stats.level = 10;
        monster.unit.x = hero.player.x + 0.4f; monster.unit.y = hero.player.y;
        monster.aura = kHolyFreeze;
        monster.aura_lvl = lvl;
        return monster;
    };
    const auto look_at = [&](int frame, bool pulse) {
        const auto now_ms = std::uint32_t(frame) * 40;
        if (pulse) {
            std::vector<Foe> foes{ fight.player_foe(now_ms) };
            fight.monster_auras(foes, now_ms);
        }
        fight.update_fighters(now_ms);
        return std::array{ hero.player_combat.velocity_pct - pace, hero.player_combat.sias - rate, hero.other_rate - other };
    };
    using Got = std::array<int, 3>;
    fight.monsters = { boss(4) };
    const Got got1 = look_at(100, false);   // in reach, no pulse yet: nothing
    assert(got1 == (Got{ 0, 0, 0 }));
    const Got got2 = look_at(101, true);   // its pulse puts the list
    assert(got2 == (Got{ -20, -20, -20 }));
    fight.monsters.clear();
    const Got got3 = look_at(102, true);   // gone, its list lasts
    assert(got3 == (Got{ -20, -20, -20 }));
    fight.monsters = { boss(2) };
    const Got got4 = look_at(151, true);   // a lower level refused while it lasts
    assert(got4 == (Got{ -20, -20, -20 }));
    const Got got5 = look_at(152, true);   // the frame after the pulse: ended
    assert(got5 == (Got{ 0, 0, 0 }));
    const Got got6 = look_at(201, true);   // the lower one's next pulse
    assert(got6 == (Got{ -10, -10, -10 }));
    fight.monsters.push_back(boss(12));
    fight.monsters.back().aura_next = 251 * 40;                      // in step with the other's pulses
    const Got got7 = look_at(202, true);   // in reach between pulses: nothing yet
    assert(got7 == (Got{ -10, -10, -10 }));
    const Got got8 = look_at(251, true);   // a higher level replaces it, held to -50 but other_animrate
    assert(got8 == (Got{ -50, -50, -60 }));
    std::printf("OK: a boss's Holy Freeze list goes on with its pulse, a lower one refused, ended the frame after the next pulse\n");
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2) {
        made_up_checks();
        return 0;
    }
    const std::string_view mode = argv[1];
    if (mode != "--holy-freeze-slow" && mode != "--conviction-list") {
        std::fputs("usage: test_holy_freeze_slow [--holy-freeze-slow | --conviction-list < CASES]\n", stderr);
        return 1;
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::fprintf(stderr, "%s needs D2_MPQ_DIR\n", argv[1]); return 1; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::fprintf(stderr, "%s: the oracle is 1.14d's game.exe: set D2_PATCH_INSTALLER\n", argv[1]); return 1; }
    d2d::rules::Rng rng(7);
    constexpr int kPaladin = 3;
    auto made = new_character(*data, kPaladin, "Headless", false, true, rng);
    Character character;
    character.character_class = kPaladin;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const Level* blood_moor = data->level(d2d::rules::level_ids::kBloodMoor);
    if (!blood_moor) throw std::runtime_error("--holy-freeze-slow: the Blood Moor did not build");
    world.level = blood_moor;
    world.actor->aura = -1;
    world.actor->player.x = world.actor->player.y = 10.5f;
    return mode == "--conviction-list" ? conviction_cases(*data, world) : slow_cases(*data, world);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_holy_freeze_slow: %s\n", error.what());
    return 1;
}
