// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// In play: a level's MonStats SetBoss parties are their leader's (FUN_005b2830), and a dead leader's list is
// handed on with BossXfer (FUN_0058f530) or given up without it (LAB_0058f660), from DT's start
// (Fight::boss_events). Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

namespace filesystem = std::filesystem;
using namespace d2d::game;

// A Fallen party's hand-on, then a Fallen Shaman's and a unique's groups given up.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const filesystem::path data_dir = mpq_dir ? filesystem::path(mpq_dir) : filesystem::path(home ? home : "") / "Workspace/private/diablo2";
    if (!filesystem::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? filesystem::path(patch) : filesystem::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto* moor = data->level(2);
    assert(moor);
    World world(&*data, -1, -1);
    auto& fight = world.fight;
    world.arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
    assert(fight.mon_level == moor);
    for (int y = 2; y < moor->ds1.height(); y += 8)
        for (int x = 2; x < moor->ds1.width(); x += 8) fight.rooms_up(*moor, float(x), float(y), true);
    auto& monsters = fight.monsters;
    const auto type_of = [&](const Monster& monster) -> const d2d::rules::MonType& { return data->monsters.types[std::size_t(monster.type)]; };

    // A party of at least two besides its leader, one that hands on (Fallen).
    int leader = -1;
    std::vector<std::size_t> members;
    for (std::size_t index = 0; index < monsters.size() && members.size() < 2; ++index) {
        const auto& monster = monsters[index];
        if (monster.party_owner != monster.id || !type_of(monster).boss_xfer) continue;
        leader = int(index);
        members.clear();
        for (std::size_t other = 0; other < monsters.size(); ++other)
            if (other != index && monsters[other].party_owner == monster.id) members.push_back(other);
    }
    assert(leader >= 0 && members.size() >= 2);                           // the party is its leader's
    for (const auto member : members) assert(monsters[member].leader == leader);

    for (auto& monster : monsters) monster.fx_mode = monster.mode;
    auto kill = [&](std::size_t index, std::uint32_t now_ms) {
        monsters[index].hit_points = 0;
        set_mode(*data, monsters[index], "DT", now_ms);
        fight.boss_events({}, now_ms);
    };
    kill(std::size_t(leader), 1000);
    const auto heir = *std::ranges::max_element(members, {}, [&](std::size_t index) { return monsters[index].id; });
    assert(monsters[heir].party_owner == monsters[heir].id);              // the last made leads now, itself its owner
    assert(monsters[heir].leader == int(heir));                           // so its think leads itself
    for (const auto member : members) {
        assert(monsters[member].party_owner == monsters[heir].id);
        assert(monsters[member].leader == int(heir));
    }
    assert(monsters[std::size_t(leader)].party_owner == monsters[heir].id);   // the dead one is in the list

    // Three units of one row made as a group at `monsters`' end, the first their leader.
    d2d::rules::Rng rng{ 3 };
    auto group = [&](const char* row, d2d::rules::Boss boss) {
        const std::size_t first = monsters.size();
        for (int k = 0; k < 3; ++k) {
            auto made = make_monster(*data, data->monsters.row(row), 20.f + float(k), 20.f, rng, 0, true);
            made.boss = k > 0 && boss == d2d::rules::Boss::unique ? d2d::rules::Boss::minion : boss;
            made.leader = int(first);
            made.fx_mode = made.mode;
            fight.add_monster(std::move(made));
        }
        return first;
    };

    // A SetBoss party without BossXfer (FallenShaman's) is given up.
    const std::size_t shaman = group("fallenshaman1", d2d::rules::Boss::none);
    assert(type_of(monsters[shaman]).set_boss && !type_of(monsters[shaman]).boss_xfer);
    for (std::size_t index = shaman; index < shaman + 3; ++index) monsters[index].party_owner = monsters[shaman].id;
    kill(shaman, 2000);
    for (std::size_t index = shaman + 1; index < shaman + 3; ++index) {
        assert(monsters[index].party_owner == -1);
        assert(monsters[index].leader == -1);
    }

    // A unique's minions lose it, BossXfer row or not (its attach has no hand-on bit, FUN_005a09e0).
    const std::size_t unique = group("fallen1", d2d::rules::Boss::unique);
    assert(type_of(monsters[unique]).boss_xfer);
    assert(monsters[unique + 1].party_owner == monsters[unique].id && monsters[unique + 2].party_owner == monsters[unique].id);
    kill(unique, 3000);
    for (std::size_t index = unique + 1; index < unique + 3; ++index) {
        assert(monsters[index].party_owner == -1);
        assert(monsters[index].leader == -1);
    }
    std::puts("OK: a dead leader's pack");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pack_leader_death: %s\n", error.what());
    return 1;
}
