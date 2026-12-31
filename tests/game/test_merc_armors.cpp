// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The hireling's item-cast armors' aura events (FUN_005c9480 -> FUN_0056e740, registered on whatever unit casts):
// Bone Armor (FUN_005c6370) and Cyclone Armor (FUN_005c87a0) take from their pool on its frame's blows, and
// Chilling Armor (FUN_005cab40) answers a ReturnFire missile from where it stands. Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <span>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// The merc's foe this frame with one landed blow of `physical` and `elemental` whole points.
Foe struck_merc(Fight& fight, int physical, int elemental, std::uint32_t now) {
    Foe foe = fight.merc_foe(now);
    d2d::rules::StruckBlow blow;
    blow.damage = physical + elemental;
    blow.physical = physical;
    blow.elemental = elemental;
    blow.struck_event = false;
    foe.damage = blow.damage;
    foe.hits = 1;
    foe.blows.push_back(blow);
    return foe;
}

}  // namespace

// Bone and Cyclone Armor's pools (FUN_005c6370, FUN_005c87a0), then Chilling Armor's bolt (FUN_005cab40).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded) { std::puts("SKIP: no game data"); return D2D_TEST_SKIPPED; }
    if (!loaded->patched) { std::puts("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kSorceress, "Mira", true, true, rng);
    character.name = "Mira";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    auto& actor = *world->actor;
    const std::uint32_t now = 100000;

    Monster hireling;
    hireling.hit_points = 100;
    hireling.mode = "NU";
    hireling.unit.x = actor.player.x + 3; hireling.unit.y = actor.player.y;
    actor.merc = hireling;
    actor.merc_st.level = 30;
    actor.merc_st.life = 100;

    // Bone Armor takes the physical, Cyclone Armor the elements; a spent pool ends the state.
    for (const auto& [name, elemental] : { std::pair{ "Bone Armor", false }, std::pair{ "Cyclone Armor", true } }) {
        const auto* skill = data.skills.get(data.skills.by_name.at(name));
        actor.merc_self_states.clear();
        actor.merc->hit_points = 100;
        const bool taken = fight.item_cast({ .skill = skill->id, .level = 1, .merc = true }, now);
        assert(taken && actor.merc_self_states.size() == 1 && actor.merc_self_states[0].given);
        const int pool = (*actor.merc_self_states[0].given)[0] >> 8;
        assert(pool > 5);

        std::array<Foe, 2> side{ Foe{}, struck_merc(fight, elemental ? 0 : 5, elemental ? 5 : 0, now) };
        fight.hurt_side(std::span<Foe>(side), now);
        assert(actor.merc->hit_points == 100 && actor.merc_self_states.size() == 1);
        assert((*actor.merc_self_states[0].given)[0] >> 8 == pool - 5);

        // The other kind of damage goes past it.
        std::array<Foe, 2> past{ Foe{}, struck_merc(fight, elemental ? 3 : 0, elemental ? 0 : 3, now) };
        fight.hurt_side(std::span<Foe>(past), now);
        assert(actor.merc->hit_points == 97 && (*actor.merc_self_states[0].given)[0] >> 8 == pool - 5);

        std::array<Foe, 2> last{ Foe{}, struck_merc(fight, elemental ? 0 : pool + 2, elemental ? pool + 2 : 0, now) };
        fight.hurt_side(std::span<Foe>(last), now);
        assert(actor.merc->hit_points == 97 - 7 && actor.merc_self_states.empty());   // the 5 left over, and the 2 more
    }
    std::printf("OK: the merc's Bone and Cyclone Armor absorb until spent\n");

    // Chilling Armor's bolt, the merc's, from where it stands; the player has none of its own.
    const auto* chilling = data.skills.get(data.skills.by_name.at("Chilling Armor"));
    actor.merc_self_states.clear();
    const bool chilled = fight.item_cast({ .skill = chilling->id, .level = 5, .merc = true }, now);
    assert(chilled && actor.merc_self_states.size() == 1);
    auto& shooter = fight.monsters.emplace_back();
    shooter.type = data.monsters.row("zombie1");
    assert(shooter.type >= 0);
    shooter.npc = data.mon_npc[std::size_t(shooter.type)];
    shooter.id = 9100;
    shooter.hit_points = shooter.stats.hit_points = 500;
    shooter.unit.x = actor.merc->unit.x + 6; shooter.unit.y = actor.merc->unit.y;
    set_mode(data, shooter, "NU", now);
    Foe shot = fight.merc_foe(now);
    shot.fired_by.push_back(9100);
    fight.pending.clear();
    fight.return_fire(shot, now);
    assert(fight.pending.size() == 1 && fight.pending[0].by_merc && fight.pending[0].skill == chilling->id);
    assert(fight.pending[0].x == float(actor.merc->unit.x) && fight.pending[0].y == float(actor.merc->unit.y));
    assert(!fight.casting_merc);
    // A dead merc answers nothing.
    actor.merc->hit_points = 0;
    actor.merc->mode = "DT";
    fight.pending.clear();
    fight.return_fire(shot, now);
    assert(fight.pending.empty());
    std::printf("OK: the merc's Chilling Armor answers a ReturnFire missile\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_armors: %s\n", error.what());
    return 1;
}
