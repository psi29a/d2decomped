// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Mind Blast cast (FUN_005d76e0 and its walk's FUN_005d7680) through
// Fight::spot, against game.exe's answers (tools/emu/mind_blast_cast.py): one
// physical roll for every unit, then the conversion's two draws unit by unit,
// and the knockback on those it strikes. Made-up rows (test_data.hpp) with row
// 273's Params and ResultFlags: no game data.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

struct BlastCase { const char* line; const char* answer; };
#include "../mind_blast_cast_cases.inc"

constexpr int kBlast = 1, kConversion = 2;
constexpr int kLife = 100000 << 8;
constexpr std::uint32_t kNow = 40000;

}  // namespace

int main() try {
    d2d::test::TestData made;
    for (const int row : { 0, 1 }) {
        auto& type = made.monster(row, row == 0 ? "swaps" : "stays");
        type.can_walk = type.can_get_hit = type.can_knock_back = true;
        type.switch_ai = row == 0;
    }
    made.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
    made.skill(kConversion, "Conversion");
    auto& blast = made.skill(kBlast, "Mind Blast");
    blast.srvdofunc = ServerDoFunction::kMindBlast;
    blast.par[2] = kPar3;
    blast.par[3] = kPar4;
    blast.par[4] = kPar5;
    blast.par[5] = kPar6;
    blast.result_flags = kResultFlags;
    blast.hitshift = 8;
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    World world(&made.data, 2, 2);
    world.level = &field;
    auto& fight = world.fight;
    fight.enter(&field);
    for (const auto& [line, answer] : kBlastCases) {
        std::istringstream input(line);
        int level = 0, radius = 0, low = 0, high = 0, held = 0;
        std::uint32_t seed = 0, end_low = 0, end_high = 0;
        std::string units;
        input >> level >> radius >> low >> high >> seed >> held >> units;
        blast.aurarange.code = { { d2d::rules::Calc::Const, radius } };
        blast.mindam = low;
        blast.maxdam = high;
        fight.monsters.clear();
        for (std::size_t k = 0; k < units.size(); ++k) {
            auto& monster = fight.monsters.emplace_back();
            monster.type = units[k] == 'e' ? 0 : 1;
            monster.id = 90 + int(k);
            monster.unit.x = 8.1f;
            monster.unit.y = 8.1f;
            monster.hit_points = monster.stats.hit_points = kLife >> 8;
            monster.stats.level = 1;
            if (held != 0) monster.states.push_back({ kConversion, level, kNow + 40 });
        }
        world.actor->seed = d2d::rules::Rng{ seed };
        world.actor->character.stats.values[d2d::d2s::kLevel] = 99;
        const Fight::Caster caster{ .x = 6.f, .y = 6.f, .level = level, .target = 0, .to_x = 8.1f, .to_y = 8.1f };
        fight.spot(blast, kNow, caster);
        std::istringstream out(answer);
        int walk = 0, chance = 0;
        out >> end_low >> end_high >> walk >> chance;
        assert(world.actor->seed.low == end_low && world.actor->seed.high == end_high);
        for (const auto& monster : fight.monsters) {
            std::string word;
            out >> word;
            assert(!word.empty());
            if (word.front() == 'T') {
                const auto until = kNow + std::uint32_t(std::stoi(word.substr(2))) * 40;
                assert(monster.align == 2 && monster.states.size() == 1 && monster.states.front().until == until);
            } else {
                const int physical = std::stoi(word.substr(2));
                assert(monster.align == 0 && monster.life_fine() == kLife - physical);
                assert(monster.mode == "KB");       // result flag 8
            }
        }
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_mind_blast_cast: %s\n", error.what());
    return 1;
}
