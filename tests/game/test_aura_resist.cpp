// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A curse's or monster aura's resistance stat on a player goes on its total before the cap: FUN_005c3540 stores a
// player's value whole, FUN_00625480 sums it with the rest and FUN_0057be00 adds the penalty, floors at -100 and caps
// at 75 + the max stat (95 at most), so gear over the cap holds a lowering off. d2d's fighter keeps the total and the
// cap (Fighter::res_total / res_max) and rules::add_resist puts the state's stat on it, as strike.cpp does for the
// player's states and Fight::monster_auras for a monster's aura. tools/emu/aura_resist.py runs the cases with game.exe.
// `--resist CASES`: prints `id effres` for each case line. No game data (test_data.hpp).

#include <ai/units.hpp>
#include <combat.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

// A case `id elem base max v diff exp pen` (tools/emu/aura_resist.py): the fighter as strike.cpp builds the player's
// (the panel's total with the penalty, its cap), then the state's stat.
int effective(int elem, int base, int max_stat, int value, int diff, int exp, int pen) {
    constexpr std::array<int, 3> kClassicPenalty{ 0, -20, -50 };
    const auto element = std::size_t(elem);
    d2d::rules::Fighter fighter;
    fighter.res_total[element] = base + (exp != 0 ? pen : kClassicPenalty[std::size_t(diff)]);
    fighter.res_max[element] = std::min(75 + max_stat, 95);
    fighter.res[element] = std::clamp(fighter.res_total[element], -100, fighter.res_max[element]);
    d2d::rules::add_resist(fighter, element, value);
    return fighter.res[element];
}

// game.exe's values (aura_resist.py game) for these lines.
struct Pin { const char* line; int res; };
constexpr std::array<Pin, 8> kPins{ {
    { "1169 0 150 0 -85 0 1 0", 65 },      // over the cap: 150 - 85 = 65 (the old cap-first order gave -10)
    { "1170 0 150 0 -85 2 1 -100", -35 },  // Hell's -100 on the total too
    { "1177 0 150 0 -150 0 1 0", 0 },
    { "1178 0 150 0 -150 2 1 -100", -100 }, // the floor
    { "1181 0 150 0 25 0 1 0", 75 },       // a raise stays at the cap
    { "1039 0 110 0 -60 1 0 0", 30 },      // a classic game's Nightmare: -20
    { "4012 2 90 5 -30 2 0 0", 10 },       // cold, max 5 (cap 80), classic Hell: -50
    { "9004 0 150 30 25 0 1 0", 95 },      // max 30: 95 at most
} };

int run_line(const std::string& line, int& id) {
    std::istringstream words(line);
    int elem = 0, base = 0, max_stat = 0, value = 0, diff = 0, exp = 0, pen = 0;
    if (!(words >> id >> elem >> base >> max_stat >> value >> diff >> exp >> pen) || elem < 0 || elem > 3 || diff < 0 || diff > 2)
        throw std::runtime_error("bad case line: " + line);
    return effective(elem, base, max_stat, value, diff, exp, pen);
}

}   // namespace

int main(int argc, char** argv) try {
    if (argc == 3 && std::string(argv[1]) == "--resist") {
        std::ifstream cases(argv[2]);
        if (!cases) throw std::runtime_error(std::string("cannot read ") + argv[2]);
        for (std::string line; std::getline(cases, line);) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            int id = 0;
            const int res = run_line(line, id);
            std::printf("%d %d\n", id, res);
        }
        return 0;
    }
    for (const auto& pin : kPins) {
        int id = 0;
        const int res = run_line(pin.line, id);
        if (res != pin.res) std::printf("pin %d: %d, game.exe %d\n", id, res, pin.res);
        assert(res == pin.res);
    }
    std::puts("ok: a state's resistance on a player's total, then the penalty, the floor and the cap (FUN_0057be00)");

    // A boss's enemy aura over a player foe (Fight::monster_auras): a made-up one, fire -85, on a player whose gear gives
    // 150 fire (its total; the cap 75): 65 under it, as game.exe's.
    d2d::test::TestData test;
    constexpr int kZombie = 1, kConviction = 123;
    test.monster(kZombie, "zombie");
    auto& conviction = test.skill(kConviction, "Conviction");
    conviction.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    conviction.aura = true;
    conviction.aurarange.code = { { d2d::rules::Calc::Const, 40 } };
    conviction.aurastat[0] = 39;
    conviction.aura_calc[0].code = { { d2d::rules::Calc::Const, -85 } };
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    auto& hero = *world.actor;
    hero.player.x = hero.player.y = 8;
    auto& boss = fight.monsters.emplace_back();
    boss.type = kZombie; boss.id = 500; boss.stats.hit_points = boss.hit_points = 100; boss.mode = "NU";
    boss.unit.x = 9; boss.unit.y = 8;
    boss.aura = kConviction; boss.aura_lvl = 1;
    std::vector<Foe> foes(1);
    auto& player = foes[0];
    player.x = player.y = 8; player.alive = true;
    player.fighter.res_total = { 150, 40, 0, 0 };
    player.fighter.res_max = { 75, 75, 75, 75 };
    player.fighter.res = { 75, 40, 0, 0 };
    fight.monster_auras(foes, 1000);
    std::printf("under the aura: fire %d\n", player.fighter.res[0]);
    assert(player.fighter.res[0] == 65);
    std::puts("ok: a monster's enemy aura lowers a player foe's fire total, then the cap");

    // A pet is on its owner's side (FUN_00554200 resolves a summon to its owner, FUN_0058f0d0), so the boss's aura
    // takes it too, as a monster: no cap, and a lowering of a base (its MonStats row's) of 100 or more counts a fifth
    // (FUN_005c3540). Fire: a base of 50 plus Summon Resist's 50 (not base) takes the whole cut; lightning: a base of 120.
    test.monster(kZombie, "zombie").diff[0].res = { 0, 0, 50, 120, 0, 0 };
    Fight::Pet golem;
    golem.where = &open;
    golem.monster.type = kZombie; golem.monster.id = 900; golem.monster.stats.hit_points = golem.monster.hit_points = 100;
    golem.monster.mode = "NU"; golem.monster.unit.x = 8; golem.monster.unit.y = 9;
    golem.res = { 100, 120, 0, 0 };
    conviction.aurastat[1] = 41;
    conviction.aura_calc[1].code = { { d2d::rules::Calc::Const, -85 } };
    std::vector<Foe> pet_foes{ fight.pet_foe(golem) };
    fight.monster_auras(pet_foes, 1000);
    std::printf("pet under the aura: fire %d, lightning %d\n", pet_foes[0].fighter.res[0], pet_foes[0].fighter.res[1]);
    assert(pet_foes[0].fighter.res[0] == 15 && pet_foes[0].fighter.res[1] == 103);   // 100 - 85; 120 - 85 / 5 (-17)
    std::puts("ok: a monster's enemy aura on a pet: no cap, a fifth on a base of 100 or more");

    // In the frame: the boss's aura runs over the pet foes as well (a made-up damage pulse, 40 fire, on the pet at fire 100
    // less the aura's 85: it takes some of it). Before, the pets were added after the aura ran and took none.
    conviction.etype = 0;
    conviction.emin = conviction.emax = 40;
    boss.aura_next = 0;
    auto& pet = hero.pets.emplace_back(golem);
    pet.monster.hit_points = pet.monster.stats.hit_points = 1000;
    fight.world(true, 2000, 0.04f, Crowd{});
    std::printf("pet after the frame: %d of 1000\n", hero.pets.empty() ? -1 : hero.pets[0].monster.hit_points);
    assert(!hero.pets.empty() && hero.pets[0].monster.hit_points < 1000);
    std::puts("ok: the frame's aura takes the pets");

    // Two bosses' same enemy aura over one foe: one stat list per aura state on a unit (FUN_005cedc0 -> FUN_0056e970), the
    // higher level's (the first's at a tie), not both. A made-up fire cut of 10 per level, on a foe at 60 (cap 75).
    conviction.etype = -1;
    conviction.aurastat[1] = -1;
    conviction.aura_calc[0].code = { { d2d::rules::Calc::Operand, 16 }, { d2d::rules::Calc::Const, -10 }, { d2d::rules::Calc::Mul } };
    hero.pets.clear();
    fight.monsters.clear();
    for (const int lvl : { 3, 5 }) {
        auto& caster = fight.monsters.emplace_back();
        caster.type = kZombie; caster.id = 600 + lvl; caster.stats.hit_points = caster.hit_points = 100; caster.mode = "NU";
        caster.unit.x = 9; caster.unit.y = 8; caster.aura = kConviction; caster.aura_lvl = lvl;
    }
    const auto fire_under = [&] {
        std::vector<Foe> one(1);
        one[0].x = one[0].y = 8; one[0].alive = true;
        one[0].fighter.res_total[0] = one[0].fighter.res[0] = 60;
        one[0].fighter.res_max[0] = 75;
        fight.monster_auras(one, 3000);
        return one[0].fighter.res[0];
    };
    const int higher = fire_under();
    fight.monsters[1].aura_lvl = 3;
    const int tie = fire_under();
    std::printf("two bosses' aura: levels 3 and 5 -> fire %d, both 3 -> %d\n", higher, tie);
    assert(higher == 10 && tie == 30);   // 60 - 50 (not 60 - 30 - 50), 60 - 30 (not -60 together)
    std::puts("ok: one list per aura state on a foe, the higher level's");

    // A pet's list (and the merc's) is put by a boss's pulse and lasts to the frame after its next one, as a player's
    // (Hero::conviction): out of reach the cut stays till then, and a weaker boss's pulse meanwhile is refused.
    fight.monsters.clear();
    hero.pets.emplace_back(golem);
    conviction.auratarget = "conviction";                            // its list's state (FUN_005cf3a0's +0x82)
    {
        auto& strong = fight.monsters.emplace_back();
        strong.type = kZombie; strong.id = 700; strong.stats.hit_points = strong.hit_points = 100; strong.mode = "NU";
        strong.unit.x = 9; strong.unit.y = 8; strong.aura = kConviction; strong.aura_lvl = 5; strong.aura_next = 0;
    }
    const auto pet_fire = [&](std::uint32_t now) {
        std::vector<Foe> one{ fight.pet_foe(hero.pets[0]) };
        fight.monster_auras(one, now);
        return one[0].fighter.res[0];
    };
    assert(pet_fire(4000) == 50);                                    // 100 - 50
    const auto held = hero.pets[0].conviction;
    assert(held.level == 5 && held.until == fight.monsters[0].aura_next + 40);
    fight.monsters[0].unit.x = 60;                                   // gone out of reach (and away from the players)
    {
        auto& weak = fight.monsters.emplace_back();
        weak.type = kZombie; weak.id = 701; weak.stats.hit_points = weak.hit_points = 100; weak.mode = "NU";
        weak.unit.x = 9; weak.unit.y = 8; weak.aura = kConviction; weak.aura_lvl = 2; weak.aura_next = 0;
    }
    assert(pet_fire(4040) == 50 && hero.pets[0].conviction.level == 5);   // still the strong one's; the weak one's refused
    assert(pet_fire(held.until) == (held.until >= fight.monsters[1].aura_next ? 80 : 100));
    std::puts("ok: a pet keeps a boss's Conviction list from its pulse to the frame after the next");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_aura_resist: %s\n", error.what());
    return 1;
}
