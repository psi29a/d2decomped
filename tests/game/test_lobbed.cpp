// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What's thrown in an arc, with the game data: a throwing potion and a lobbed skill (Skills.txt lob) land where they're
// aimed (FUN_0056ee90, drawn as FUN_004cdc30's) and not at their Range, and a
// catapult's ball falls on its spot (FUN_004f01f0).

#include <ai.hpp>
#include <ai/internal.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <motion.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;

namespace {

// Up from `height`, down on the ground as its Range runs out, highest between.
void arcs(const Missile& thrown, int height) {
    const int frames = int(thrown.dies - thrown.born) / 40;
    assert(thrown.motion.toss.frames == frames && thrown.motion.toss.height == height && thrown.motion.ahead == 1);
    if (frames < 6) return;
    const auto rise = [&](int step) { return -d2d::rules::motion_draw(thrown.motion, step).z; };
    assert(rise(frames / 2) > rise(1) && rise(frames / 2) > rise(frames - 2) && rise(frames) == 0);
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, 4, "Headless", false, true, made_rng);
    Character character;
    character.character_class = 4;
    character.name = "Headless";
    character.header = std::move(made_character.header);
    character.stats = made_character.stats;
    character.items = std::move(made_character.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    const Level& level = *world.level;
    auto& actor = *world.actor;

    // A javelin flies its Range; an Oil Potion lands on the subtile it was thrown at, ten on.
    namespace body = d2d::d2s::body_location;
    const auto* throwing = data->skills.get(2);
    assert(throwing && throwing->srvdofunc == d2d::rules::ServerDoFunction::kThrow);
    actor.cast_x = actor.player.x + 2.f; actor.cast_y = actor.player.y;
    for (const char* code : { "jav", "opm" }) {
        std::erase_if(actor.character.items, [](const d2d::d2s::Item& item) { return item.slot == body::kRightArm || item.slot == body::kLeftArm; });
        d2d::d2s::Item held;
        held.code = code; held.location = d2d::d2s::item_location::kEquipped; held.slot = body::kRightArm; held.id = 9102; held.quantity = 5;
        actor.character.items.push_back(std::move(held));
        fight.pending.clear();
        fight.throw_hand(*throwing, 1, body::kRightArm, 0);
        assert(fight.pending.size() == 1);
        const auto& thrown = fight.pending.back();
        const int frames = int(thrown.dies - thrown.born) / 40;
        if (throwing_potion(*data, code)) {
            // Ten subtiles << 16 over its path velocity (16 << 8 at 75 %) << 4.
            assert(frames == (10 << 16) / ((16 << 8) * 75 / 100 << 4));
            arcs(thrown, kLobHeight);
            assert(thrown.dir == (((level.world_x + level.world_y) * 5 + subtile(actor.cast_x) + subtile(actor.cast_y)) & 63));
        } else assert(frames == thrown.info->range && thrown.motion.none());
    }

    // Fire Blast's bomb: the lob column.
    const auto* blast = data->skills.get(skill_id(*data, "Fire Trauma"));
    assert(blast && blast->lob && !throwing->lob);
    fight.pending.clear();
    fight.fire(*blast, 0, { .x = actor.player.x, .y = actor.player.y, .level = 1, .to_x = actor.player.x + 3.f, .to_y = actor.player.y });
    assert(!fight.pending.empty());
    arcs(fight.pending.back(), kLobHeight);
    // At the thrower's own feet it's down in a frame.
    fight.pending.clear();
    fight.fire(*blast, 0, { .x = actor.player.x, .y = actor.player.y, .level = 1, .to_x = actor.player.x, .to_y = actor.player.y });
    assert(!fight.pending.empty() && fight.pending.back().dies - fight.pending.back().born == 40);

    // A catapult's ball: level with its spot across as it lands, from cltcalc1 (16) a frame up.
    const auto& cold_ball = data->missiles.at("catapult cold ball");
    for (const int side : { 0, 1, 2, 3 }) {
        Missile ball;
        ball.info = &cold_ball;
        ball.dies = std::uint32_t(cold_ball.range) * 40;
        catapult_fall(ball, side, 16);
        assert(ball.motion.position[2] == 16 * cold_ball.range && d2d::rules::motion_draw(ball.motion, 0).z == -16 * (cold_ball.range - 1));
        const auto down = d2d::rules::motion_draw(ball.motion, cold_ball.range - 1);
        assert(down.x == 0 && down.y == 0 && down.z == 0);
    }

    std::printf("OK: thrown to land, and falling\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lobbed: %s\n", error.what());
    return 1;
}
