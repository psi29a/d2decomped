// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock rows that name a Skill: each monster's shot carries that skill's element (FUN_0064b860, row +0x194), not
// its own or its caster's: ShamanIce's glacialspike, PrimeBolt's chargedstrikebolt, HydraMissile's hydra and
// the catapult's charged bolts (hit 38's sub).
#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

// Each stock row's shot, then the catapult's bolts in play.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());
    const auto skill_of = [&](std::string_view name) { return data->skills.get(data->skills.by_name.at(std::string(name))); };
    // The element a skill's record holds at `lvl`, as monster_blow reads it (whole points).
    const auto element_of = [&](const d2d::rules::Skill& skill, int lvl) {
        const auto damage = d2d::rules::row_damage(skill.etype, skill.emin, skill.emax, skill.emin_lev, skill.emax_lev, skill.hitshift, skill.elen, skill.elen_lev, lvl);
        return std::pair{ damage.elo >> 8, damage.ehi >> 8 };
    };
    const auto carries = [&](const d2d::rules::MonStats& stats, const d2d::rules::Skill& skill, int lvl) {
        const auto [low, high] = element_of(skill, lvl);
        std::printf("  element %d..%d, %s's %d..%d\n", stats.elements[0].min, stats.elements[0].max, skill.name.c_str(), low, high);
        std::fflush(stdout);
        return stats.elements[0].type == d2d::rules::el_type_of_skill(skill.etype) && stats.elements[0].min == low && stats.elements[0].max == high;
    };

    std::vector<Missile> made;
    for (const auto& [row, cast, damaging] : { std::tuple{ "glacialspike", "ShamanIce", "Glacial Spike" },
                                               std::tuple{ "chargedstrikebolt", "PrimeBolt", "Charged Strike" },
                                               std::tuple{ "hydra", "HydraMissile", "Hydra" } }) {
        made.clear();
        andariel_missile(*data, Monster{}, row, 1, 0, 0, made, 5, skill_of(cast));
        assert(made.size() == 1 && made[0].skill == skill_of(cast)->id && carries(made[0].src, *skill_of(damaging), 5));
    }

    d2d::rules::Rng rng{ 7 };
    auto character_made = new_character(*data, d2d::d2s::kAmazon, "Rows", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kAmazon;
    character.name = "Rows";
    character.header = character_made.header;
    character.stats = character_made.stats;
    character.items = character_made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level& moor = const_cast<Level&>(*data->level(d2d::rules::level_ids::kBloodMoor));
    float base_x = -1, base_y = -1;
    for (float y = 4.f; y < float(moor.ds1.height()) - 4.f && base_x < 0; y += 1.f)
        for (float x = 12.f; x < float(moor.ds1.width()) - 6.f && base_x < 0; x += 1.f) {
            bool clear = room_of(moor, x, y) >= 0;
            for (float dy = -1.f; clear && dy <= 1.f; dy += 0.2f)
                for (float dx = -10.f; clear && dx <= 3.f; dx += 0.2f) clear = !moor.blocked_here(x + dx, y + dy, 0x3c01);
            if (clear) { base_x = x; base_y = y; }
        }
    assert(base_x > 0);
    world->level = &moor;
    world->fight.enter(&moor);
    world->actor->player.x = base_x - 6.f; world->actor->player.y = base_y;
    std::uint32_t now = 1000 * kTickMs;
    world->tick({}, now, now - kTickMs);
    auto& fight = world->fight;
    const auto run_until = [&](std::string_view row) -> const Missile* {
        for (int frame = 0; frame < 400; ++frame) {
            now += kTickMs;
            world->tick({}, now, now - kTickMs);
            for (const auto& missile : fight.missiles)
                if (missile.info && missile.info->name == row && !missile.visual_only) return &missile;
        }
        return nullptr;
    };
    using MonType = decltype(data->monsters.types)::value_type;
    const auto spotter = std::ranges::find(data->monsters.types, std::string_view("catapultspotter1"), &MonType::id);
    assert(spotter != data->monsters.types.end());
    fight.monsters.clear();
    fight.missiles.clear();
    fight.monsters.push_back(make_monster(*data, int(spotter - data->monsters.types.begin()), base_x, base_y, rng, 0, true, 1, moor.id));
    fight.monsters[0].id = 0x7ffff1;
    // The catapult's charged ball bursts: its bolts name Charged Bolt, so their row's 9..14 isn't dealt.
    fight.monsters[0].next_act = 0xffffffffu;
    andariel_missile(*data, fight.monsters[0], "catapultchargedball", -2.f, 0.f, now, fight.missiles, 5, skill_of("Catapult Charged Ball"));
    assert(fight.missiles.size() == 1 && fight.missiles[0].hit_count);
    const auto* bolt = run_until("catapultchargedballbolt");
    assert(bolt && carries(bolt->src, *skill_of("Charged Bolt"), bolt->level));
    std::printf("test_monster_row_skill: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monster_row_skill: %s\n", error.what());
    return 1;
}
