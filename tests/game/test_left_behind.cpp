// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster whose room is freed (FUN_0052d240, 132 frames with no player near) is put away (FUN_005431f0) and back as the
// room is (FUN_005424f0): standing, its states gone, its life as it was, or all of it from 7500 frames on (0x542819).
// Its think starts over: only a sand maggot keeps a word (rules::back_from_record).
// An open town portal pins its room (FUN_0056d130), so there the monsters stay up.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* root = std::getenv("D2_MPQ_DIR");
    if (!root || !fs::exists(fs::path(root) / "d2data.mpq")) {
        std::printf("SKIP: no d2data.mpq in D2_MPQ_DIR\n");
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    constexpr int seed = 4660;
    auto data = load_game_data(root, patch ? fs::path(patch) : fs::path{}, seed);
    assert(data);
    if (!data->patched) {
        std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n");
        return D2D_TEST_SKIPPED;
    }
    d2d::rules::Rng rng(seed);
    auto fresh = new_character(*data, d2d::d2s::kAmazon, "Leader", false, true, rng);
    Character character;
    character.name = "Leader";
    character.character_class = d2d::d2s::kAmazon;
    character.header = std::move(fresh.header);
    character.stats = fresh.stats;
    character.items = std::move(fresh.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    character.fresh = true;
    character.expansion = true;

    set_map_seed(*data, seed, 0);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& hero = world.lead();
    world.act_as(hero);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    const auto* town = data->level(d2d::rules::level_ids::kRogueEncampment);
    assert(moor && town);
    const auto [spot_x, spot_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    std::uint32_t now = 3000 * kTickMs;
    const auto run = [&](int ticks) { for (int tick = 0; tick < ticks; ++tick, now += kTickMs) world.tick({}, now + kTickMs, now); };
    const auto fallen = data->monsters.by_id.find("fallen1");
    assert(fallen != data->monsters.by_id.end());
    constexpr int kWounded = 4000, kWhole = 10000;

    // A wounded, poisoned Fallen mid-swing beside the hero, left for `ticks`: back on the level, before its first frame there.
    const auto leave_for = [&](int ticks, int type) -> Monster& {
        world.arrive(moor, spot_x, spot_y, "a portal");
        run(1);
        world.fight.monsters.clear();
        auto& foe = world.fight.monsters.emplace_back();
        foe.id = 1000;
        foe.type = type;
        foe.npc = data->mon_npc[std::size_t(foe.type)];
        foe.stats.hit_points = kWhole;
        foe.hit_points = kWounded;
        foe.unit.x = hero.player.x + 0.4f;
        foe.unit.y = hero.player.y;
        foe.poison_rate = 0.001;
        foe.poison_until = now + 1'000'000;
        foe.laid_until = now + 1'000'000;                   // Spider Lay's state, 0x16 (FUN_005c9c10)
        foe.ai_state = 1; foe.ai_state2 = 2; foe.ai_state3 = 3;
        foe.ai_command = 1;                                 // a shaman's or a kin's call to charge
        foe.no_exp = foe.no_drop = true;
        set_mode(*data, foe, "A1", now);
        foe.left_mode = "GH";
        world.arrive(town, town->start.first, town->start.second, "town");
        run(ticks);
        const auto& left = world.fight.kept.at(moor);
        assert(left.size() == 1);
        std::printf("%d ticks away: %s, mode %s\n", ticks, left.front().away ? "put away" : "up", std::string(left.front().mode).c_str());
        std::fflush(stdout);
        const bool pinned = world.portal[0].level != nullptr;
        assert(left.front().away.has_value() == (ticks > 144 && !pinned));
        assert(!left.front().away || !left.front().targetable());
        world.arrive(moor, spot_x, spot_y, "a portal");
        return world.fight.monsters.front();
    };

    auto* foe = &leave_for(500, fallen->second);
    assert(!foe->away && foe->targetable());
    assert(foe->ai_state == 0 && foe->ai_state2 == 0 && foe->ai_state3 == 0 && foe->ai_command == 0 && foe->left_mode == "NU");
    assert(foe->no_exp && foe->no_drop);
    assert(foe->mode == "NU" && foe->hit_points == kWounded && foe->poison_until <= now && foe->laid_until <= now);

    foe = &leave_for(7700, fallen->second);
    assert(!foe->away && foe->mode == "NU" && foe->hit_points == kWhole);

    foe = &leave_for(60, fallen->second);                    // its room still up: its states too
    assert(!foe->away && foe->hit_points == kWounded && foe->poison_until > now && foe->laid_until > now);
    assert(foe->ai_state == 1 && foe->ai_state3 == 3 && foe->ai_command == 1 && foe->left_mode == "GH");

    const auto maggot = data->monsters.by_id.find("sandmaggot1");
    assert(maggot != data->monsters.by_id.end());
    foe = &leave_for(500, maggot->second);                  // the eggs it has laid; its kill gives experience again
    assert(!foe->away && foe->ai_state == 0 && foe->ai_state2 == 0 && foe->ai_state3 == 3 && !foe->no_exp && foe->no_drop);

    world.portal[0].level = moor;
    world.portal[0].x = spot_x;
    world.portal[0].y = spot_y;
    foe = &leave_for(500, fallen->second);
    assert(!foe->away && foe->hit_points == kWounded && foe->poison_until > now);
    const auto returned = now;
    run(1);
    assert(world.fight.monsters.front().mode != "A1" || world.fight.monsters.front().unit.mode_ms >= returned);   // the old swing's over
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_left_behind: %s\n", error.what());
    return 1;
}
