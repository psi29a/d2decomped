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
// cold resist cut and its defense, `| f l c d f' l' c' d'`. `--merc-conviction` is the d2d side of
// tools/emu/merc_conviction.py: Conviction on the player's merc (`... hire res`), its foe's fire, lightning and cold
// resist cut, `| f l c f' l' c'`. `--merc-holy-freeze` is the d2d side of tools/emu/merc_holy_freeze.py: Holy Freeze on
// the player's merc (`... hire`), its velocitypercent, attackrate and other_animrate, `| v a o v' a' o'`.
// `--merc-defense-cut` is the d2d side of tools/emu/merc_defense_cut.py: Conviction on a merc with its own base defense
// and armor % (`... hire armor pct`), its foe's defense, `| d d'`.
// `--pet-holy-freeze` is the d2d side of tools/emu/pet_holy_freeze.py: Holy Freeze on a pet of a MonStats row at a
// difficulty (`... row diff`), its velocitypercent, attackrate and other_animrate, `| v a o v' a' o'`.
// Without arguments it runs made-up rows
// (test_data.hpp): a pulse puts the list, a lower level is refused while it
// lasts, it ends the frame after the next pulse, the -50 floor, Conviction's
// defense cut joining the player's own armor %; with the game data, the frozen
// Conviction cases and a new sequence's player holding no list, and the frozen merc Conviction, defense and Holy Freeze cases
// and pet Holy Freeze cases, and a revived pet's walk under the list.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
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

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <iterator>
#include <sstream>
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
// the next, its fire, lightning and cold res_total less the foe's own, and its defense. The hero holds what
// update_fighters gives a bare defense `armor` and `pct`% from the states, its foe that defense.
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
        hero.defense_bare = armor;
        hero.armor_pct = pct;
        hero.armor_override = 0;
        foes[0].fighter.defense = hero.defense();
        fight.monster_auras(foes, now_ms);
        for (std::size_t element = 0; element < 3; ++element) got[k * 4 + element] = foes[0].fighter.res_total[element] - own[element];
        got[k * 4 + 3] = foes[0].fighter.defense;
    }
    return got;
}

// Each sequence is a new player in the oracle (holy_freeze_slow.py's new_player): no Conviction list held.
// `rows`: what the cases gave, else printed.
int conviction_cases(const GameData& data, World& world, std::istream& input, std::vector<std::array<int, 8>>* rows = nullptr) {
    int seq = 0, frame = 0, bosses = 0, armor = 0, pct = 0, count = 0, last = 0, seq_now = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    while (d2d::test::read_case(input, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3], armor, pct)) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]) + ' '
                                 + std::to_string(armor) + ' ' + std::to_string(pct);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || std::uint64_t(frame) * 40 + 40 >= (std::uint64_t{ 1 } << 32)
            || armor < 100 || armor > 20000 || pct < 0 || pct > 400)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        for (int k = 0; k < bosses; ++k)
            if (levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99) throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        if (count == 0 || seq != seq_now) world.actor->conviction = {};
        seq_now = seq;
        const auto got = conviction_case(data, world, frame, levels, bosses, armor, pct, make_rng);
        if (rows) rows->push_back(got);
        else std::printf("%s | %d %d %d %d %d %d %d %d\n", line.c_str(), got[0], got[1], got[2], got[3], got[4], got[5], got[6], got[7]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// A new merc beside the player for a sequence (the oracle's new unit), its own fire, lightning and cold resist `res`.
void new_merc(World& world, int res) {
    auto& hero = *world.actor;
    hero.merc = Monster{};
    hero.merc_conviction = {};   // a new unit holds no list
    hero.merc->mode = "NU";
    hero.merc->hit_points = hero.merc->stats.hit_points = 1000;
    hero.merc->unit.x = hero.player.x + 1; hero.merc->unit.y = hero.player.y;
    hero.merc_st = {};
    hero.merc_st.level = 20;
    hero.merc_st.resist = res;
    hero.character.merc_items.clear();
}

// The bosses of a case with Conviction, standing on the merc.
void merc_conviction_bosses(const GameData& data, World& world, const std::array<int, 4>& levels, int bosses, d2d::rules::Rng& make_rng) {
    auto& fight = world.fight;
    const auto& merc = *world.actor->merc;
    const int conviction = data.skills.by_name.at("Conviction");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    for (int k = 0; k < bosses; ++k) {
        auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, merc.unit.x, merc.unit.y, make_rng, 0));
        boss.hit_points = boss.stats.hit_points = 1000000;
        boss.aura = conviction;
        boss.aura_lvl = levels[std::size_t(k)];
        boss.aura_next = 0;
    }
}

// The bosses of a case with Conviction on the merc: the merc's foe after Fight::monster_auras at the pulse's frame and
// the next, its fire, lightning and cold res_total less the foe's own.
std::array<int, 6> merc_conviction_case(const GameData& data, World& world, int frame, const std::array<int, 4>& levels, int bosses,
                                        d2d::rules::Rng& make_rng) {
    auto& fight = world.fight;
    merc_conviction_bosses(data, world, levels, bosses, make_rng);
    std::array<int, 6> got{};
    for (std::size_t k = 0; k < 2; ++k) {
        const auto now_ms = std::uint32_t(frame + int(k)) * 40;
        std::vector<Foe> foes{ fight.player_foe(now_ms), fight.merc_foe(now_ms) };
        const auto own = foes[1].fighter.res_total;
        fight.monster_auras(foes, now_ms);
        for (std::size_t element = 0; element < 3; ++element) got[k * 3 + element] = foes[1].fighter.res_total[element] - own[element];
    }
    return got;
}

// tools/emu/merc_conviction.py's cases (`... hire res`; the hireling row is the oracle's alone): a new merc each sequence.
// `rows`: what the cases gave, else printed.
int merc_conviction_cases(const GameData& data, World& world, std::istream& input, std::vector<std::array<int, 6>>* rows = nullptr) {
    int seq = 0, frame = 0, bosses = 0, hire = 0, res = 0, count = 0, last = 0, seq_now = 0, seq_hire = 0, seq_res = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    while (d2d::test::read_case(input, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3], hire, res)) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]) + ' '
                                 + std::to_string(hire) + ' ' + std::to_string(res);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || (std::uint64_t(frame) + 51) * 40 >= (std::uint64_t{ 1 } << 32)   // the list's end too
            || hire < 0 || hire > 4 || res < 0 || res > 150)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        for (int k = 0; k < 4; ++k)   // an unused slot 0, as the producer writes it
            if (k < bosses ? levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99 : levels[std::size_t(k)] != 0)
                throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        if (count == 0 || seq != seq_now) {
            new_merc(world, res);
            seq_hire = hire;
            seq_res = res;
        } else if (hire != seq_hire || res != seq_res) {   // one merc a sequence, as the producer
            throw std::invalid_argument("the merc changed within a sequence: " + line);
        }
        seq_now = seq;
        const auto got = merc_conviction_case(data, world, frame, levels, bosses, make_rng);
        if (rows) rows->push_back(got);
        else std::printf("%s | %d %d %d %d %d %d\n", line.c_str(), got[0], got[1], got[2], got[3], got[4], got[5]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// A new merc for a merc_defense_cut.py sequence: its base defense `armor` and a state on it with skill_armor_percent
// `pct` (the oracle's own stat 0xab), no list held.
void new_armored_merc(World& world, int armor, int pct) {
    new_merc(world, 0);
    world.actor->merc_st.def = armor;
    world.actor->merc_st.dex = 0;   // the oracle's unit has none: dex / 4 adds nothing
    world.actor->merc_potion_states.clear();
    if (pct != 0) world.actor->merc_potion_states.push_back({ { { d2d::d2s::kSkillArmorPercent, pct } }, ~0u, "own" });
}

// The bosses of a case with Conviction on the merc: its foe's defense after Fight::monster_auras at the pulse's frame
// and the next.
std::array<int, 2> merc_defense_case(const GameData& data, World& world, int frame, const std::array<int, 4>& levels, int bosses,
                                     d2d::rules::Rng& make_rng) {
    auto& fight = world.fight;
    merc_conviction_bosses(data, world, levels, bosses, make_rng);
    std::array<int, 2> got{};
    for (std::size_t k = 0; k < 2; ++k) {
        const auto now_ms = std::uint32_t(frame + int(k)) * 40;
        std::vector<Foe> foes{ fight.player_foe(now_ms), fight.merc_foe(now_ms) };
        fight.monster_auras(foes, now_ms);
        got[k] = foes[1].fighter.defense;
    }
    return got;
}

// tools/emu/merc_defense_cut.py's cases (`... hire armor pct`; the hireling row is the oracle's alone): a new merc each
// sequence. `rows`: what the cases gave, else printed.
int merc_defense_cases(const GameData& data, World& world, std::istream& input, std::vector<std::array<int, 2>>* rows = nullptr) {
    int seq = 0, frame = 0, bosses = 0, hire = 0, armor = 0, pct = 0, count = 0, last = 0, seq_now = 0;
    std::array<int, 3> merc{};
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    while (d2d::test::read_case(input, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3], hire, armor, pct)) {
        std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses);
        for (const int value : { levels[0], levels[1], levels[2], levels[3], hire, armor, pct }) line += ' ' + std::to_string(value);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || (std::uint64_t(frame) + 51) * 40 >= (std::uint64_t{ 1 } << 32)   // the list's end too
            || hire < 0 || hire > 4 || armor < 100 || armor > 20000 || pct < 0 || pct > 400)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        for (int k = 0; k < 4; ++k)   // an unused slot 0, as the producer writes it
            if (k < bosses ? levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99 : levels[std::size_t(k)] != 0)
                throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        if (count == 0 || seq != seq_now) {
            new_armored_merc(world, armor, pct);
            merc = { hire, armor, pct };
        } else if (merc != std::array<int, 3>{ hire, armor, pct }) {   // one merc a sequence, as the producer
            throw std::invalid_argument("the merc changed within a sequence: " + line);
        }
        seq_now = seq;
        const auto got = merc_defense_case(data, world, frame, levels, bosses, make_rng);
        if (rows) rows->push_back(got);
        else std::printf("%s | %d %d\n", line.c_str(), got[0], got[1]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}


// A new merc of hireling row `hire` (merc_holy_freeze.py's HIRES) beside the player for a sequence: no list held.
void new_hf_merc(const GameData& data, World& world, int hire) {
    static constexpr std::array<const char*, 5> kHires{ "roguehire", "act2hire", "act3hire", "act5hire1", "act5hire2" };
    new_merc(world, 0);
    world.actor->merc_holy_freeze = {};   // a new unit holds no list
    world.actor->merc->type = int(data.monsters.by_id.at(kHires[std::size_t(hire)]));
}

// The bosses of a case with Holy Freeze on the merc (standing on it): the merc's velocitypercent, attackrate and
// other_animrate (Fight::merc_state_stats) after Fight::monster_auras at the pulse's frame and the next.
std::array<int, 6> merc_holy_freeze_case(const GameData& data, World& world, int frame, const std::array<int, 4>& levels, int bosses,
                                         d2d::rules::Rng& make_rng) {
    using namespace d2d::d2s;
    auto& fight = world.fight;
    auto& merc = *world.actor->merc;
    const int holy_freeze = data.skills.by_name.at("Holy Freeze");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    for (int k = 0; k < bosses; ++k) {
        auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, merc.unit.x, merc.unit.y, make_rng, 0));
        boss.hit_points = boss.stats.hit_points = 1000000;
        boss.aura = holy_freeze;
        boss.aura_lvl = levels[std::size_t(k)];
        boss.aura_next = 0;
    }
    std::array<int, 6> got{};
    for (std::size_t k = 0; k < 2; ++k) {
        const auto now_ms = std::uint32_t(frame + int(k)) * 40;
        std::vector<Foe> foes{ fight.player_foe(now_ms), fight.merc_foe(now_ms) };
        fight.monster_auras(foes, now_ms);
        d2d::rules::StatSum stats{};
        fight.merc_state_stats(stats);
        got[k * 3] = int(stats[kVelocityPercent]);
        got[k * 3 + 1] = int(stats[kAttackRate]);
        got[k * 3 + 2] = int(stats[kOtherAnimRate]);
    }
    return got;
}

// tools/emu/merc_holy_freeze.py's cases (`... hire`): a new merc each sequence. `rows`: what the cases gave, else printed.
int merc_holy_freeze_cases(const GameData& data, World& world, std::istream& input, std::vector<std::array<int, 6>>* rows = nullptr) {
    int seq = 0, frame = 0, bosses = 0, hire = 0, count = 0, last = 0, seq_now = 0, seq_hire = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    while (d2d::test::read_case(input, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3], hire)) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]) + ' '
                                 + std::to_string(hire);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || (std::uint64_t(frame) + 51) * 40 >= (std::uint64_t{ 1 } << 32)   // the list's end too
            || hire < 0 || hire > 4)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        for (int k = 0; k < 4; ++k)   // an unused slot 0, as the producer writes it
            if (k < bosses ? levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99 : levels[std::size_t(k)] != 0)
                throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        if (count == 0 || seq != seq_now) {
            new_hf_merc(data, world, hire);
            seq_hire = hire;
        } else if (hire != seq_hire) {   // one merc a sequence, as the producer
            throw std::invalid_argument("the merc changed within a sequence: " + line);
        }
        seq_now = seq;
        const auto got = merc_holy_freeze_case(data, world, frame, levels, bosses, make_rng);
        if (rows) rows->push_back(got);
        else std::printf("%s | %d %d %d %d %d %d\n", line.c_str(), got[0], got[1], got[2], got[3], got[4], got[5]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// A new pet of MonStats row `row` at difficulty `diff` beside the player for a sequence (pet_holy_freeze.py's new
// unit): no buff, curse or list of its own.
void new_hf_pet(World& world, int row, int diff) {
    auto& hero = *world.actor;
    hero.pets.clear();
    auto& pet = hero.pets.emplace_back();
    pet.monster.type = row;
    pet.monster.difficulty = diff;
    pet.monster.id = 4242;
    pet.monster.mode = "NU";
    pet.monster.hit_points = pet.monster.stats.hit_points = 1000;
    pet.monster.unit.x = hero.player.x + 1; pet.monster.unit.y = hero.player.y;
    pet.where = world.level;
}

// The bosses of a case with Holy Freeze on the pet (standing on it): the pet's velocitypercent, attackrate and
// other_animrate (Fight::pet_buff_stat) after Fight::monster_auras at the pulse's frame and the next.
std::array<int, 6> pet_holy_freeze_case(const GameData& data, World& world, int frame, const std::array<int, 4>& levels, int bosses,
                                        d2d::rules::Rng& make_rng) {
    using namespace d2d::d2s;
    auto& fight = world.fight;
    auto& pet = world.actor->pets.front();
    const int holy_freeze = data.skills.by_name.at("Holy Freeze");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    for (int k = 0; k < bosses; ++k) {
        auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, pet.monster.unit.x, pet.monster.unit.y, make_rng, 0));
        boss.hit_points = boss.stats.hit_points = 1000000;
        boss.aura = holy_freeze;
        boss.aura_lvl = levels[std::size_t(k)];
        boss.aura_next = 0;
    }
    std::array<int, 6> got{};
    for (std::size_t k = 0; k < 2; ++k) {
        const auto now_ms = std::uint32_t(frame + int(k)) * 40;
        fight.pet_holy_freeze_end(pet, now_ms);   // the pets' turn's: a list at its end goes
        std::vector<Foe> foes{ fight.player_foe(now_ms), fight.pet_foe(pet) };
        fight.monster_auras(foes, now_ms);
        got[k * 3] = Fight::pet_buff_stat(pet, kVelocityPercent);
        got[k * 3 + 1] = Fight::pet_buff_stat(pet, kAttackRate);
        got[k * 3 + 2] = Fight::pet_buff_stat(pet, kOtherAnimRate);
    }
    return got;
}

// tools/emu/pet_holy_freeze.py's cases (`... row diff`): a new pet each sequence. `rows`: what the cases gave, else
// printed.
int pet_holy_freeze_cases(const GameData& data, World& world, std::istream& input, std::vector<std::array<int, 6>>* rows = nullptr) {
    using d2d::test::read_in;
    constexpr int kLastFrame = int((std::uint64_t{ 1 } << 32) / 40 - 52);   // the next pulse's list ends inside the 32-bit clock
    const int last_row = int(data.monsters.types.size()) - 1;
    int count = 0, last = 0, seq_now = 0;
    std::array<int, 2> pet_now{};
    d2d::rules::Rng make_rng{ 3 };
    std::string line;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream fields(line);
        int seq = 0, frame = 0, bosses = 0, row = 0, diff = 0;
        std::array<int, 4> levels{};
        bool read = read_in(fields, seq, 1, d2d::test::kMaxCases) && read_in(fields, frame, 1, kLastFrame) && read_in(fields, bosses, 0, 4);
        for (auto& level : levels) read = read && read_in(fields, level, 0, 99);
        read = read && read_in(fields, row, 0, last_row) && read_in(fields, diff, 0, 2);
        if (!read || !(fields >> std::ws).eof()) throw std::invalid_argument("a malformed or out-of-range case: " + line);
        if (frame <= last || (frame - 1) % 50 != 0) throw std::invalid_argument("frames out of order or off a pulse: " + line);   // across sequences too
        for (int k = 0; k < 4; ++k)   // an unused slot 0, as the producer writes it
            if ((k < bosses) == (levels[std::size_t(k)] == 0)) throw std::invalid_argument("a level out of range: " + line);
        last = frame;
        if (count == 0 || seq != seq_now) {
            new_hf_pet(world, row, diff);
            pet_now = { row, diff };
        } else if (pet_now != std::array<int, 2>{ row, diff }) {   // one pet a sequence, as the producer
            throw std::invalid_argument("the pet changed within a sequence: " + line);
        }
        seq_now = seq;
        const auto got = pet_holy_freeze_case(data, world, frame, levels, bosses, make_rng);
        if (rows) rows->push_back(got);
        else std::printf("%s | %d %d %d %d %d %d\n", line.c_str(), got[0], got[1], got[2], got[3], got[4], got[5]);
        ++count;
    }
    if (input.bad()) throw std::runtime_error("the case file can't be read");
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

// Made-up rows: a Conviction (do 66, auratargetstate conviction) of fireresist -5 x level and skill_armor_percent
// -2 x level, perdelay 50; the player's foe after Fight::monster_auras, its defense 1000.
void made_up_conviction() {
    using d2d::rules::Calc;
    d2d::test::TestData test;
    test.monster(1, "boss");
    constexpr int kConviction = 123;
    auto& skill = test.skill(kConviction, "Conviction");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    skill.aura = true;
    skill.aura_filter = 0xa583;
    skill.aurastate = skill.auratarget = "conviction";
    skill.aurarange.code = { { Calc::Const, 10 } };
    skill.perdelay_calc.code = { { Calc::Const, 50 } };
    skill.aurastat.fill(-1);
    skill.aurastat[0] = 39;
    skill.aura_calc[0].code = { { Calc::Const, 0 }, { Calc::Operand, 16 }, { Calc::Const, 5 }, { Calc::Mul, 0 }, { Calc::Sub, 0 } };
    skill.aurastat[1] = 171;
    skill.aura_calc[1].code = { { Calc::Const, 0 }, { Calc::Operand, 16 }, { Calc::Const, 2 }, { Calc::Mul, 0 }, { Calc::Sub, 0 } };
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
    const auto boss = [&](int lvl) {
        Monster monster;
        monster.type = 1;
        monster.hit_points = monster.stats.hit_points = 1000;
        monster.stats.level = 10;
        monster.unit.x = hero.player.x + 0.4f; monster.unit.y = hero.player.y;
        monster.aura = kConviction;
        monster.aura_lvl = lvl;
        return monster;
    };
    using Got = std::array<int, 2>;
    hero.defense_bare = 1000;
    const auto look_at = [&](int frame) {   // the fire resist and defense cut on the player's foe
        const auto now_ms = std::uint32_t(frame) * 40;
        std::vector<Foe> foes{ fight.player_foe(now_ms) };
        const int own = foes[0].fighter.res_total[0];
        foes[0].fighter.defense = hero.defense();
        fight.monster_auras(foes, now_ms);
        return Got{ foes[0].fighter.res_total[0] - own, foes[0].fighter.defense - hero.defense() };
    };
    fight.monsters = { boss(4) };
    fight.monsters[0].aura_next = 101 * 40;
    const Got got1 = look_at(100);   // in reach, no pulse yet: nothing
    assert(got1 == (Got{ 0, 0 }));
    const Got got2 = look_at(101);   // its pulse puts the list
    assert(got2 == (Got{ -20, -80 }));
    fight.monsters.clear();
    const Got got3 = look_at(102);   // gone, its list lasts
    assert(got3 == (Got{ -20, -80 }));
    fight.monsters = { boss(2) };
    fight.monsters[0].aura_next = 151 * 40;
    const Got got4 = look_at(151);   // a lower level refused while it lasts
    assert(got4 == (Got{ -20, -80 }));
    const Got got5 = look_at(152);   // the frame after the pulse: ended
    assert(got5 == (Got{ 0, 0 }));
    const Got got6 = look_at(201);   // the lower one's next pulse
    assert(got6 == (Got{ -10, -40 }));
    fight.monsters.push_back(boss(12));
    fight.monsters.back().aura_next = 251 * 40;
    const Got got7 = look_at(202);   // in reach between pulses: the lower one's list still
    assert(got7 == (Got{ -10, -40 }));
    const Got got8 = look_at(251);   // a higher level replaces it
    assert(got8 == (Got{ -60, -240 }));
    hero.armor_pct = 100;   // the player's own +100%: -24% joins it, 1000 x 176 / 100, not 2000 x 76 / 100 (FUN_006223f0)
    const Got got9 = look_at(252);
    assert(got9 == (Got{ -60, 1760 - 2000 }));
    std::printf("OK: a boss's Conviction list goes on with its pulse, a lower one refused, ended the frame after the next pulse\n");
    std::printf("OK: its defense cut joins the player's own armor %%\n");
}

#include "../conviction_list_cases.inc"

// tests/conviction_list_cases.inc (game.exe's own code, tools/emu/conviction_list.py inc 2000 1) through
// --conviction-list's d2d side.
int frozen_conviction(const GameData& data, World& world) {
    // Made-up rows: seq 2's player is a new one, so seq 1's list (to frame 52) isn't on it at frame 51.
    std::istringstream two_players("1 1 1 4 0 0 0 1000 0\n2 51 0 0 0 0 0 1000 0\n");
    std::vector<std::array<int, 8>> rows;
    conviction_cases(data, world, two_players, &rows);
    if (rows.size() != 2 || rows[0][0] >= 0 || rows[1] != std::array<int, 8>{ 0, 0, 0, 1000, 0, 0, 0, 1000 })
        throw std::runtime_error("a new sequence's player took the last one's Conviction list");
    std::printf("OK: a new sequence's player holds no Conviction list\n");
    d2d::rules::Rng make_rng{ 3 };
    int differ = 0, seq_now = 0;
    for (const auto& row : kConvictionCases) {
        if (&row == std::begin(kConvictionCases) || row.seq != seq_now) world.actor->conviction = {};
        seq_now = row.seq;
        const std::array<int, 4> levels{ row.levels[0], row.levels[1], row.levels[2], row.levels[3] };
        const auto got = conviction_case(data, world, row.frame, levels, row.n, row.armor, row.pct, make_rng);
        if (!std::equal(got.begin(), got.end(), std::begin(row.got))) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d frame %d\n", row.seq, row.frame);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen Conviction cases differ from game.exe");
    std::printf("OK: %zu frozen Conviction cases match game.exe\n", std::size(kConvictionCases));
    return 0;
}

#include "../merc_conviction_cases.inc"

// tests/merc_conviction_cases.inc (game.exe's own code, tools/emu/merc_conviction.py inc 2000 1) through
// --merc-conviction's d2d side.
int frozen_merc_conviction(const GameData& data, World& world) {
    // Made-up rows the reader refuses, as merc_conviction.py does: a frame before the last one's (in a new sequence too),
    // an unused level slot not 0, the merc changing within a sequence, a list that ends past the 32-bit clock.
    for (const char* text : { "1 101 0 0 0 0 0 0 100\n2 51 0 0 0 0 0 0 100\n", "1 101 1 1 42 0 0 0 100\n", "1 101 1 1 0 0 0 0 100\n1 151 1 1 0 0 0 0 0\n", "1 107374151 1 1 0 0 0 0 0\n", "1 2147483601 1 1 0 0 0 0 0\n" }) {
        std::istringstream input(text);
        std::vector<std::array<int, 6>> rows;
        bool refused = false;
        try { merc_conviction_cases(data, world, input, &rows); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--merc-conviction took a bad case: ") + text);
    }
    std::printf("OK: --merc-conviction refuses frames out of order, an unused level slot not 0, a merc changing within a sequence and a list ending past the clock\n");
    d2d::rules::Rng make_rng{ 3 };
    int differ = 0, seq_now = 0;
    for (const auto& row : kMercConvictionCases) {
        if (&row == std::begin(kMercConvictionCases) || row.seq != seq_now) new_merc(world, row.res);
        seq_now = row.seq;
        const std::array<int, 4> levels{ row.levels[0], row.levels[1], row.levels[2], row.levels[3] };
        const auto got = merc_conviction_case(data, world, row.frame, levels, row.n, make_rng);
        if (!std::equal(got.begin(), got.end(), std::begin(row.got))) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d frame %d\n", row.seq, row.frame);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen merc Conviction cases differ from game.exe");
    std::printf("OK: %zu frozen merc Conviction cases match game.exe\n", std::size(kMercConvictionCases));
    return 0;
}

// Made-up rows --merc-defense-cut refuses, as merc_defense_cut.py does: a frame before the last one's (in a new
// sequence too), an unused level slot not 0, the merc changing within a sequence, a list that ends past the 32-bit
// clock, an armor or % past the producer's bounds.
int refused_merc_defense(const GameData& data, World& world) {
    for (const char* text : { "1 101 0 0 0 0 0 0 100 0\n2 51 0 0 0 0 0 0 100 0\n", "1 101 1 1 42 0 0 0 100 0\n",
                              "1 101 1 1 0 0 0 0 100 0\n1 151 1 1 0 0 0 0 100 5\n", "1 107374151 1 1 0 0 0 0 100 0\n",
                              "1 101 0 0 0 0 0 0 99 0\n", "1 101 0 0 0 0 0 0 100 401\n", "1 101 0 0 0 0 0 5 100 0\n" }) {
        std::istringstream input(text);
        std::vector<std::array<int, 2>> rows;
        bool refused = false;
        try { merc_defense_cases(data, world, input, &rows); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--merc-defense-cut took a bad case: ") + text);
    }
    std::printf("OK: --merc-defense-cut refuses frames out of order, an unused level slot not 0, a merc changing within a sequence, a list ending past the clock and cases out of bounds\n");
    return 0;
}

#include "../merc_defense_cut_cases.inc"

// tests/merc_defense_cut_cases.inc (game.exe's own code, tools/emu/merc_defense_cut.py inc 2000 1) through
// --merc-defense-cut's d2d side; then a merc's own Frozen Armor and a state's % summed once, as FUN_006223f0 sums stat 0xab.
int frozen_merc_defense(const GameData& data, World& world) {
    d2d::rules::Rng make_rng{ 3 };
    int differ = 0, seq_now = 0;
    for (const auto& row : kMercDefenseCases) {
        if (&row == std::begin(kMercDefenseCases) || row.seq != seq_now) new_armored_merc(world, row.armor, row.pct);
        seq_now = row.seq;
        const std::array<int, 4> levels{ row.levels[0], row.levels[1], row.levels[2], row.levels[3] };
        const auto got = merc_defense_case(data, world, row.frame, levels, row.n, make_rng);
        if (!std::equal(got.begin(), got.end(), std::begin(row.got))) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d frame %d\n", row.seq, row.frame);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen merc defense cases differ from game.exe");
    std::printf("OK: %zu frozen merc defense cases match game.exe\n", std::size(kMercDefenseCases));
    const auto* frozen_armor = data.skills.get(data.skills.by_name.at("Frozen Armor"));
    const auto found = std::ranges::find(frozen_armor->aurastat, d2d::d2s::kSkillArmorPercent);
    if (found == frozen_armor->aurastat.end()) throw std::runtime_error("Frozen Armor has no skill_armor_percent");
    const d2d::rules::CalcEnv env{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, 20, nullptr };
    const int own = d2d::rules::eval_calc(data.skills, frozen_armor->aura_calc[std::size_t(found - frozen_armor->aurastat.begin())], env, frozen_armor->id, 1);
    new_armored_merc(world, 1000, 50);
    world.actor->merc_buff = { frozen_armor->id, 1, ~0u };
    const int defense = world.fight.merc_fighter().defense;
    world.actor->merc_buff = {};
    if (defense != 1000 + 1000 * (own + 50) / 100)
        throw std::runtime_error("a merc's Frozen Armor and its state's % scale its defense twice: " + std::to_string(defense));
    std::printf("OK: a merc's own armor %% scales its defense once\n");
    return 0;
}

#include "../merc_holy_freeze_cases.inc"

// tests/merc_holy_freeze_cases.inc (game.exe's own code, tools/emu/merc_holy_freeze.py inc 2000 1) through
// --merc-holy-freeze's d2d side.
int frozen_merc_holy_freeze(const GameData& data, World& world) {
    // Made-up rows the reader refuses, as merc_holy_freeze.py does: a frame before the last one's (in a new sequence
    // too), an unused level slot not 0, the merc changing within a sequence, a list that ends past the 32-bit clock.
    for (const char* text : { "1 101 0 0 0 0 0 0\n2 51 0 0 0 0 0 0\n", "1 101 1 1 42 0 0 0\n", "1 101 1 1 0 0 0 0\n1 151 1 1 0 0 0 1\n", "1 107374151 1 1 0 0 0 0\n" }) {
        std::istringstream input(text);
        std::vector<std::array<int, 6>> rows;
        bool refused = false;
        try { merc_holy_freeze_cases(data, world, input, &rows); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--merc-holy-freeze took a bad case: ") + text);
    }
    // Made-up rows: seq 2's merc is a new one, so seq 1's list (to frame 52) isn't on it at frame 51.
    std::istringstream two_mercs("1 1 1 5 0 0 0 0\n2 51 0 0 0 0 0 0\n");
    std::vector<std::array<int, 6>> fresh;
    merc_holy_freeze_cases(data, world, two_mercs, &fresh);
    if (fresh.size() != 2 || fresh[0][0] >= 0 || fresh[1] != std::array<int, 6>{})
        throw std::runtime_error("a new sequence's merc took the last one's Holy Freeze list");
    std::printf("OK: --merc-holy-freeze refuses bad cases; a new sequence's merc holds no list\n");
    d2d::rules::Rng make_rng{ 3 };
    int differ = 0, seq_now = 0;
    for (const auto& row : kMercHolyFreezeCases) {
        if (&row == std::begin(kMercHolyFreezeCases) || row.seq != seq_now) new_hf_merc(data, world, row.hire);
        seq_now = row.seq;
        const std::array<int, 4> levels{ row.levels[0], row.levels[1], row.levels[2], row.levels[3] };
        const auto got = merc_holy_freeze_case(data, world, row.frame, levels, row.n, make_rng);
        if (!std::equal(got.begin(), got.end(), std::begin(row.got))) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d frame %d\n", row.seq, row.frame);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen merc Holy Freeze cases differ from game.exe");
    std::printf("OK: %zu frozen merc Holy Freeze cases match game.exe\n", std::size(kMercHolyFreezeCases));
    return 0;
}

#include "../pet_holy_freeze_cases.inc"

// tests/pet_holy_freeze_cases.inc (game.exe's own code, tools/emu/pet_holy_freeze.py inc 2000 1) through
// --pet-holy-freeze's d2d side; then the list's stats reach the pet's attack and other rates (Fight::pet_speeds).
int frozen_pet_holy_freeze(const GameData& data, World& world) {
    // Made-up rows the reader refuses, as pet_holy_freeze.py does: a frame before the last one's (in a new sequence
    // too), an unused level slot not 0, a row past MonStats, the pet changing within a sequence.
    for (const char* text : { "1 101 0 0 0 0 0 289 0\n2 51 0 0 0 0 0 289 0\n", "1 101 1 1 42 0 0 289 0\n", "1 101 0 0 0 0 0 100000 0\n",
                              "1 101 1 1 0 0 0 289 0\n1 151 1 1 0 0 0 289 1\n" }) {
        std::istringstream input(text);
        std::vector<std::array<int, 6>> rows;
        bool refused = false;
        try { pet_holy_freeze_cases(data, world, input, &rows); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--pet-holy-freeze took a bad case: ") + text);
    }
    d2d::rules::Rng make_rng{ 3 };
    int differ = 0, seq_now = 0;
    for (const auto& row : kPetHolyFreezeCases) {
        if (&row == std::begin(kPetHolyFreezeCases) || row.seq != seq_now) new_hf_pet(world, row.row, row.diff);
        seq_now = row.seq;
        const std::array<int, 4> levels{ row.levels[0], row.levels[1], row.levels[2], row.levels[3] };
        const auto got = pet_holy_freeze_case(data, world, row.frame, levels, row.n, make_rng);
        if (!std::equal(got.begin(), got.end(), std::begin(row.got))) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d frame %d\n", row.seq, row.frame);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen pet Holy Freeze cases differ from game.exe");
    std::printf("OK: %zu frozen pet Holy Freeze cases match game.exe\n", std::size(kPetHolyFreezeCases));
    // A clay golem (row 289) under a level-5 boss: -42 on each stat; its attack and other rates take it.
    new_hf_pet(world, int(data.monsters.by_id.at("claygolem")), 0);
    const auto got = pet_holy_freeze_case(data, world, 1, { 5, 0, 0, 0 }, 1, make_rng);
    auto& pet = world.actor->pets.front();
    Fight::pet_speeds(pet);
    if (got[0] != -42 || pet.monster.attack_pct != pet.made_attack_rate + got[1] || pet.monster.anim_pct != got[2])
        throw std::runtime_error("a pet's Holy Freeze list doesn't reach its rates: " + std::to_string(pet.monster.attack_pct) + " " + std::to_string(pet.monster.anim_pct));
    std::printf("OK: a pet's Holy Freeze list reaches its attack and other rates\n");
    return 0;
}

// A revived zombie (Revive, do 58) `off` cells west of its owner: 8 cells off, it walks to it (its owner step,
// FUN_005b0ff0); within 0x14 subtiles it runs its MonStats think (monster_update). Its walk % is 75 + stat 0x43 on
// all its lists (FUN_00623f50, 0x624140, FUN_00625480), so a boss's Holy Freeze list on it slows the walk, as it
// does a summon's (pet_walk_pct). `level` 0: no list. Its walk % while walking and the cells it went in `frames`.
std::pair<int, float> revived_walk(const GameData& data, World& world, int level, int frames, float off = 8) {
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const int revive = data.skills.by_name.at("Revive"), zombie = data.monsters.row("zombie1");
    fight.skill_level = [revive](int skill) { return skill == revive ? 1 : 0; };
    fight.skill_base = fight.skill_level;
    fight.monsters.clear();
    hero.pets.clear();
    fight.monsters.emplace_back().type = zombie;   // the corpse
    fight.summon_one(*data.skills.get(revive), zombie, 1, fight.calc_env(), hero.player.x - off, hero.player.y, 100000, 0);
    fight.monsters.clear();
    auto& pet = hero.pets.back();
    pet.holy_freeze = { .skill = level ? data.skills.by_name.at("Holy Freeze") : -1, .level = level, .monster_level = 60, .until = 0xffffffffu };
    fight.pet_buffs(pet);
    const float from = pet.monster.unit.x;
    int walk_pct = 0;
    std::uint32_t now = 200000;
    for (int frame = 0; frame < frames; ++frame, now += 40) {
        fight.pets_turn(now, 0.04f, Crowd{}, false);
        if (pet.monster.mode == "WL") walk_pct = pet.monster.walk_pct;
    }
    return { walk_pct, pet.monster.unit.x - from };
}

// A revived pet's walk under a boss's Holy Freeze: its owner step's walk and its own think's both take the list's
// velocitypercent (floored at its coldeffect, FUN_0057af30), once.
void revived_pet_holy_freeze(const GameData& data, World& world) {
    Level open = *world.level;
    std::ranges::fill(open.walk, std::uint16_t(0));
    const Level* const was = world.level;
    world.level = &open;
    world.fight.enter(&open);
    const auto [plain_pct, plain_went] = revived_walk(data, world, 0, 25);
    const auto [slow_pct, slow_went] = revived_walk(data, world, 20, 25);
    const auto& pet = world.actor->pets.back();
    const int speed = Fight::pet_buff_stat(pet, d2d::d2s::kVelocityPercent);
    std::printf("a revived zombie's walk: %d %% (%.2f cells), under Holy Freeze 20 (%d): %d %% (%.2f cells)\n", plain_pct, double(plain_went),
                speed, slow_pct, double(slow_went));
    if (speed >= 0 || speed < chill_pct(data, pet.monster) || plain_pct != std::max(75 + pet.speed_pct, 25) || slow_pct != std::max(plain_pct + speed, 25)
        || !(plain_went > 0 && slow_went > 0 && slow_went < plain_went))
        throw std::runtime_error("a revived pet's walk doesn't take its Holy Freeze list");
    // Within 0x14 subtiles of its owner it thinks as its monster: monster_update's walk % takes the list once
    // (Monster::speed_pct).
    (void)revived_walk(data, world, 20, 25, 2);
    if (const auto& settled = world.actor->pets.back(); settled.homing || settled.monster.speed_pct != settled.speed_pct + speed)
        throw std::runtime_error("a revived pet's own think doesn't take its Holy Freeze list");
    world.level = was;
    world.fight.enter(was);
    std::printf("OK: a revived pet's walk takes its Holy Freeze list\n");
}

}  // namespace

int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const bool have_data = mpq_dir && fs::exists(fs::path(mpq_dir) / "d2data.mpq");
    if (argc < 2) {
        made_up_checks();
        made_up_conviction();
        if (!have_data) {
            std::printf("SKIP: tests/conviction_list_cases.inc needs D2_MPQ_DIR (Skills.txt's Conviction)\n");
            return 0;
        }
    }
    const std::string_view mode = argc < 2 ? "--frozen" : argv[1];
    if (mode != "--frozen" && mode != "--holy-freeze-slow" && mode != "--conviction-list" && mode != "--merc-conviction" && mode != "--merc-holy-freeze"
        && mode != "--merc-defense-cut" && mode != "--pet-holy-freeze") {
        std::fputs("usage: test_holy_freeze_slow [--frozen | --holy-freeze-slow < CASES | --conviction-list < CASES | --merc-conviction < CASES"
                   " | --merc-holy-freeze < CASES | --merc-defense-cut < CASES | --pet-holy-freeze < CASES]\n",
                   stderr);
        return 1;
    }
    if (!have_data) {
        if (mode == "--frozen") {   // nothing ran: --frozen alone
            std::printf("SKIP: tests/conviction_list_cases.inc needs D2_MPQ_DIR\n");
            return D2D_TEST_SKIPPED;
        }
        std::fprintf(stderr, "%s needs D2_MPQ_DIR\n", argv[1]);
        return 1;
    }
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) {
        if (mode == "--frozen") {   // the frozen cases are 1.14d's; the made-up rows passed without an argument
            std::printf("SKIP: tests/conviction_list_cases.inc needs D2_PATCH_INSTALLER\n");
            return argc < 2 ? 0 : D2D_TEST_SKIPPED;
        }
        std::fprintf(stderr, "%s: the oracle is 1.14d's game.exe: set D2_PATCH_INSTALLER\n", argv[1]);
        return 1;
    }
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
    if (mode == "--frozen") {   // each throws on a difference
        frozen_conviction(*data, world);
        frozen_merc_conviction(*data, world);
        refused_merc_defense(*data, world);
        frozen_merc_defense(*data, world);
        frozen_merc_holy_freeze(*data, world);
        frozen_pet_holy_freeze(*data, world);
        revived_pet_holy_freeze(*data, world);
        return 0;
    }
    if (mode == "--merc-conviction") return merc_conviction_cases(*data, world, std::cin);
    if (mode == "--merc-holy-freeze") return merc_holy_freeze_cases(*data, world, std::cin);
    if (mode == "--merc-defense-cut") return merc_defense_cases(*data, world, std::cin);
    if (mode == "--pet-holy-freeze") return pet_holy_freeze_cases(*data, world, std::cin);
    return mode == "--conviction-list" ? conviction_cases(*data, world, std::cin) : slow_cases(*data, world);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_holy_freeze_slow: %s\n", error.what());
    return 1;
}
