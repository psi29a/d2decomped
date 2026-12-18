// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Shock Web (Skills.txt Shock Field, 256) in a game (do 43's FUN_005d5d70 -> FUN_005d5bf0): prgcalc1 of them, scattered within
// aurarangecalc of the target subtile by rules::scatter_targets on the caster's seed, set to
// {target x, 666} first; spots under 2 subtiles from the caster are not sent. The spots are
// game.exe's own through tools/emu/scatter_targets.py (test_catapult_hits). Needs the 1.14d game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missile_hits.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kAssassin, "Webs", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Webs";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    const auto& web = *data->skills.get(data->skills.by_name.at("Shock Field"));
    std::uint32_t now = 40000;
    world.tick({}, now, now - 40);
    world.fight.monsters.clear();
    auto& actor = *world.actor;
    for (const int lvl : { 1, 5, 20 }) {
        world.fight.skill_level = [&](int id) { return id == web.id ? lvl : 0; };
        world.fight.skill_base = world.fight.skill_level;
        world.fight.pending.clear();
        actor.cast_x = actor.player.x + 3; actor.cast_y = actor.player.y + 1;
        const std::pair from{ int(std::floor(actor.player.x * 5)), int(std::floor(actor.player.y * 5)) };
        const std::pair aimed{ int(std::floor(actor.cast_x * 5)), int(std::floor(actor.cast_y * 5)) };
        const int count = d2d::rules::eval_calc(data->skills, web.prgcalc[0], {}, web.id, lvl);
        const int radius = d2d::rules::eval_calc(data->skills, web.aurarange, {}, web.id, lvl);
        d2d::rules::Rng expected = actor.seed;
        const auto spots = d2d::rules::scatter_targets(expected, from, aimed, count, radius);
        world.fight.fire(web, now, world.fight.player_caster(web.id));
        assert(count > 1 && radius >= 2);
        assert(world.fight.pending.size() == spots.size());
        for (std::size_t index = 0; index < spots.size(); ++index) {
            const auto& sent = world.fight.pending[index];
            assert(sent.aim_at);
            assert(std::abs(sent.aim_at->first - (float(spots[index].first) + 0.5f) / 5) < 0.001f);
            assert(std::abs(sent.aim_at->second - (float(spots[index].second) + 0.5f) / 5) < 0.001f);
        }
        assert(actor.seed.low == expected.low && actor.seed.high == expected.high);   // the caster's seed, set from the target x
        std::printf("level %d: %d drawn, %zu sent\n", lvl, count, spots.size());
    }
    std::puts("OK: Shock Web scatters as FUN_005d5bf0 does on the caster's seed");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shock_web: %s\n", error.what());
    return 1;
}
