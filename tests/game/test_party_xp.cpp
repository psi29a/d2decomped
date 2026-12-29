// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d party XP gather and share verification (Issue #1271):
// - FUN_0057e5a0: mode-only liveness, unsigned dx*dx + dy*dy <= 0x1900 (80
//   subtiles), dead_x/mem_x != 0 guard, max 8 members, stat 0xc sum
// - FUN_0057e6c0: 0 or 0-sum awards nothing; 1 survivor awards killer full
//   unshared exp; 2..8 survivors share exp + int32((n-1)*exp*0x59)/256 via
//   float(total)/float(sum) * level truncated to int32
// Zero-MPQ test using d2d::test::TestData.

#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <monsters.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct PartyXpCase {
    int kind;
    int exp;
    int dead_x;
    int dead_y;
    int mem_x;
    int mem_y;
    int mode;
    int gone;
    int dead_present;
    int want_count;
    std::array<int, 8> levels;
    std::array<int, 8> awards;
    const char* name;
};

constexpr PartyXpCase kCases[] = {
#include "../party_xp_cases.inc"
};

constexpr int kKindGather = 0;
constexpr int kKindShare = 1;

float subtile_centre(int subtile) {
    return (float(subtile) + 0.5f) / 5.0f;
}

void init_exp_table(GameData& data) {
    data.max_level = 99;
    data.exp_next.assign(100, 0);
    data.exp_ratio.assign(100, 256);
    data.exp_ratio_shift = 8;
    for (std::size_t lvl = 0; lvl < data.exp_next.size(); ++lvl) {
        data.exp_next[lvl] = std::int64_t(lvl) * 10000000;
    }
    data.monsters.types.resize(4);
    data.mon_npc.resize(4);
    data.monsters.types[1].id = "fixture";
    data.monsters.types[1].killable = true;
    data.mon_npc[1].name = "Fixture";
}

Fight::Hero make_hero(int id, int party, int level, int x_subtile, int y_subtile, int pmode) {
    Fight::Hero hero;
    hero.id = id;
    hero.party = party;
    hero.pmode = pmode;
    hero.player.x = subtile_centre(x_subtile);
    hero.player.y = subtile_centre(y_subtile);
    hero.character.character_class = d2d::d2s::kAmazon;
    hero.character.name = "Hero" + std::to_string(id);
    hero.character.stats.values[d2d::d2s::kLevel] = level;
    hero.character.stats.values[d2d::d2s::kExp] = 0;
    return hero;
}

std::int64_t killed_xp_for(int dead_x, int dead_y, int mem_x, int mem_y, int mode, int exp) {
    d2d::test::TestData fixtures;
    init_exp_table(fixtures.data);
    World world(&fixtures.data, -1, -1);
    auto& fight = world.fight;
    auto& mon = fight.monsters.emplace_back();
    mon.type = 1;
    mon.id = 1;
    mon.no_drop = true;
    mon.stats.level = 10;
    mon.stats.exp = exp;
    mon.unit.x = subtile_centre(dead_x);
    mon.unit.y = subtile_centre(dead_y);

    Fight::Hero killer = make_hero(0, 1, 10, dead_x, dead_y, kModeNU);
    Fight::Hero member = make_hero(1, 1, 10, mem_x, mem_y, mode == kModeDT ? kModeDT : mode == kModeDD ? kModeDD : kModeNU);
    fight.heroes = { &killer, &member };
    fight.act_as(killer);
    fight.killed(0, 1000, true, Fight::KillRecord::none);
    return member.character.stats.get(d2d::d2s::kExp);
}

void verify_single_nonkiller_gives_killer_full_xp() {
    d2d::test::TestData fixtures;
    init_exp_table(fixtures.data);
    World world(&fixtures.data, -1, -1);
    auto& fight = world.fight;
    auto& mon = fight.monsters.emplace_back();
    mon.type = 1;
    mon.id = 1;
    mon.no_drop = true;
    mon.stats.level = 10;
    mon.stats.exp = 250;
    mon.unit.x = subtile_centre(100);
    mon.unit.y = subtile_centre(100);

    // Killer is dead (excluded by gather), sole surviving member is at monster.
    Fight::Hero killer = make_hero(0, 1, 10, 100, 100, kModeDT);
    Fight::Hero member = make_hero(1, 1, 35, 100, 100, kModeNU);
    fight.heroes = { &killer, &member };
    fight.act_as(killer);
    fight.killed(0, 1000, true, Fight::KillRecord::none);
    assert(killer.character.stats.get(d2d::d2s::kExp) == 250);
    assert(member.character.stats.get(d2d::d2s::kExp) == 0);
}

}  // namespace

int main() try {
    int share_replayed = 0;
    int gather_replayed = 0;

    for (const auto& spec : kCases) {
        if (spec.kind == kKindShare) {
            std::vector<int> levels(spec.levels.begin(), spec.levels.begin() + spec.want_count);
            const auto shares = d2d::rules::party_shares(spec.exp, levels);
            assert(int(shares.size()) == spec.want_count);
            for (int idx = 0; idx < spec.want_count; ++idx) {
                assert(shares[std::size_t(idx)] == spec.awards[std::size_t(idx)]);
            }
            ++share_replayed;
            continue;
        }
        assert(spec.kind == kKindGather);
        // FUN_0057e5a0 skips dead_x == 0, mem_x == 0, and gone; d2d checks
        // distance and dead() (DT/DD) for live level positions (never 0).
        if (!spec.dead_present || spec.dead_x == 0 || spec.mem_x == 0 || spec.gone != 0) {
            continue;
        }
        const std::int64_t member_xp = killed_xp_for(spec.dead_x, spec.dead_y, spec.mem_x, spec.mem_y, spec.mode, 100);
        // Two level-10 heroes on a level-10 monster: float(134) / float(20) * 10 truncates to 66.
        if (spec.want_count == 1) {
            assert(member_xp == 66);
        } else {
            assert(member_xp == 0);
        }
        ++gather_replayed;
    }

    verify_single_nonkiller_gives_killer_full_xp();
    std::printf("party xp: %d share cases, %d gather cases replayed, 1 non-killer survivor check passed\n",
                share_replayed, gather_replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
