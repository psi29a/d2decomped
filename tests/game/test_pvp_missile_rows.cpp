// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's support rows, their merc's missile and a shrine's potions on a hostile player (Fight::player_missile_hits):
// Battle Cry's hit 21 (FUN_005ab500) puts its state in the struck player's curse slot and takes the shrine booster out;
// Holy Bolt's hit 7 (FUN_005a9fb0, sHitPar2 1) passes them by; Guided Arrow's hit 10 (FUN_005aa650) passes them while
// its target lives and strikes them once it's gone; the merc's arrow strikes them; an exploding potion goes off on them
// and its burst takes them, a gas cloud poisons them once.
// Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <stdexcept>
#include <string>
#include <utility>

namespace filesystem = std::filesystem;
using namespace d2d::game;

namespace {

auto made_character(const GameData& data, const char* name, d2d::rules::Rng& rng) -> Character {
    auto made = new_character(data, 4, name, false, true, rng);
    Character character;
    character.character_class = 4;
    character.name = name;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    return character;
}

auto row_of(const GameData& data, const char* name) -> const GameData::MissileInfo& {
    const auto found = data.missiles.find(name);
    if (found == data.missiles.end()) throw std::runtime_error(std::string("no Missiles.txt row ") + name);
    return found->second;
}

auto skill_of(const GameData& data, const char* name) -> int {
    const auto found = data.skills.by_name.find(name);
    if (found == data.skills.by_name.end()) throw std::runtime_error(std::string("no Skills.txt row ") + name);
    return found->second;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const filesystem::path data_dir = mpq_dir ? filesystem::path(mpq_dir) : filesystem::path(home ? home : "") / "Workspace/private/diablo2";
    if (!filesystem::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? filesystem::path(patch) : filesystem::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    World world(&*data, -1, -1);
    world.enter(made_character(*data, "Striker", rng));
    auto& attacker = world.lead();
    auto& struck = world.add_player();
    struck.own_screen = true;
    world.act_as(struck);
    world.take_character(made_character(*data, "Struck", rng));
    world.act_as(attacker);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    const auto [moor_x, moor_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    world.arrive(moor, moor_x, moor_y, "a test");
    struck.player.x = attacker.player.x + 0.6f;
    struck.player.y = attacker.player.y;
    attacker.relations.add(attacker.id, struck.id, false);
    struck.relations.add(struck.id, attacker.id, false);
    attacker.relations.set(attacker.id, struck.id, d2d::rules::kRelationHostile, true);
    assert(world.fight.may_strike(struck));
    auto& fight = world.fight;
    const auto fresh = [&](const char* name, int skill) {
        Missile missile;
        missile.info = &row_of(*data, name);
        missile.skill = skill;
        missile.level = 1;
        missile.friendly = true;
        missile.caster = attacker.id;
        missile.x = struck.player.x;
        missile.y = struck.player.y;
        return missile;
    };

    // Battle Cry (hit 21): its state in the curse slot for auralen frames, the shrine booster out; it passes on.
    {
        const int battle_cry = skill_of(*data, "Battle Cry");
        auto missile = fresh("battlecry", battle_cry);
        struck.boost.shrine = 1;
        struck.curses[0] = {};
        const bool spent = fight.player_missile_hits(missile, struck, 1000);
        assert(!spent && struck.player_blows.empty());
        assert(struck.curses[0].skill == battle_cry && struck.curses[0].level == 1 && struck.curses[0].until > 1000);
        assert(struck.boost.shrine == 0);
        std::printf("battle cry: cursed till %u\n", struck.curses[0].until);
    }

    // Holy Bolt (hit 7, sHitPar2 1: the undead alone): it passes a player by.
    {
        auto missile = fresh("holybolt", skill_of(*data, "Holy Bolt"));
        const bool spent = fight.player_missile_hits(missile, struck, 1100);
        assert(!spent && struck.player_blows.empty());
    }

    // Guided Arrow (hit 10, tools/emu/guided_arrives.py): sent at a monster it passes the player, that one dead too; sent
    // at them, or on past its point, it strikes them.
    {
        auto& sought = fight.monsters.emplace_back();
        sought.hit_points = 10;
        sought.unit.x = attacker.player.x + 20.f;
        sought.unit.y = attacker.player.y;
        auto missile = fresh("guidedarrow", skill_of(*data, "Guided Arrow"));
        missile.target = int(fight.monsters.size()) - 1;
        const bool ended = fight.player_missile_hits(missile, struck, 1200);
        assert(!ended && struck.player_blows.empty());
        fight.monsters.back().hit_points = 0;
        const bool ended_dead = fight.player_missile_hits(missile, struck, 1220);
        assert(!ended_dead && struck.player_blows.empty());
        for (const bool hunted : { true, false }) {
        bool landed = false;
        for (std::uint32_t when = 1240; when < 1240 + 100 * 40 && !landed; when += 40) {
            auto again = fresh("guidedarrow", skill_of(*data, "Guided Arrow"));
            if (hunted) again.hunted = struck.id;
            else again.guide = Missile::Guide::kOnward;
            static_cast<void>(fight.player_missile_hits(again, struck, when));   // spent or not, the blow is what's checked
            for (const auto& blow : struck.player_blows) landed = landed || blow.taken.hit;
            struck.player_blows.clear();
        }
        assert(landed);
        }
        fight.monsters.clear();
    }

    // The merc's plain arrow strikes a player its owner is hostile to.
    {
        auto missile = fresh("arrow", -1);
        missile.by_merc = true;
        missile.min = missile.max = 5;
        missile.attack_rating = 100000;
        const bool spent = fight.player_missile_hits(missile, struck, 1300);
        assert(spent && !struck.player_blows.empty() && struck.player_blows[0].striker == attacker.id);
        struck.player_blows.clear();
    }

    // A shrine's exploding potion goes off on the player; its burst (sHitPar1 subtiles) takes them.
    {
        const auto& potion = row_of(*data, "explosivepotion");
        auto missile = fresh("explosivepotion", -1);
        missile.row = d2d::rules::row_damage(potion.etype, potion.emin, potion.emax, potion.emin_lev, potion.emax_lev, potion.hitshift, potion.elen, potion.elen_lev, 1);
        missile.burst = potion.hit_par1;
        const bool spent = fight.player_missile_hits(missile, struck, 1400);
        assert(spent && missile.frame >= 0 && struck.player_blows.size() == 1);
        struck.player_blows.clear();
    }

    // A gas cloud: its poison on the player once.
    {
        const auto& cloud_row = row_of(*data, "chokinggascloud");
        auto missile = fresh("chokinggascloud", -1);
        missile.row = d2d::rules::row_damage(cloud_row.etype, cloud_row.emin, cloud_row.emax, cloud_row.emin_lev, cloud_row.emax_lev, cloud_row.hitshift, cloud_row.elen, cloud_row.elen_lev, 1);
        missile.row_cloud = true;
        const bool first_ended = fight.player_missile_hits(missile, struck, 1500);
        assert(!first_ended && struck.player_blows.size() == 1);
        const bool again_ended = fight.player_missile_hits(missile, struck, 1540);   // once: the same cloud strikes no more
        assert(!again_ended && struck.player_blows.size() == 1);
        struck.player_blows.clear();
    }

    std::puts("pvp missile rows ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pvp_missile_rows: %s\n", error.what());
    return 1;
}
