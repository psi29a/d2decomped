// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What's thrown in an arc, with the game data: a throwing potion and a lobbed skill (Skills.txt lob) land where they're
// aimed (FUN_0056ee90, drawn as FUN_004cdc30's) and not at their Range, Molten Boulder comes up and bounces
// (FUN_004d0eb0), a catapult's ball falls on its spot (FUN_004f01f0), Izual and the Maggot Queen go with their sights
// (FUN_0046bc10, FUN_0046bb10), a Leap is in the air (FUN_004c8670), and a slinger's potion lands (FUN_004af2e0).

#include <ai.hpp>
#include <ai/internal.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <motion.hpp>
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
#include <tuple>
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

    // A javelin flies its Range. Oil and Choking Gas potions land on the aimed subtile, ten on.
    namespace body = d2d::d2s::body_location;
    const auto* throwing = data->skills.get(2);
    assert(throwing && throwing->srvdofunc == d2d::rules::ServerDoFunction::kThrow);
    actor.cast_x = actor.player.x + 2.f; actor.cast_y = actor.player.y;
    for (const char* code : { "jav", "ops", "gpm" }) {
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

    // Molten Boulder: the emerging one's end sends the rolling one, which bounces twice at half its speed each.
    const auto* boulders = data->skills.get(skill_id(*data, "Molten Boulder"));
    assert(boulders);
    const auto& emerging = data->missiles.at("moltenboulderemerge");
    fight.pending.clear();
    auto& emerged = fight.launch(emerging, *boulders, 1, actor.player.x, actor.player.y, 3.f, 0, emerging.range, 0);
    emerged.target_x = actor.player.x + 3.f; emerged.target_y = actor.player.y;
    Missile ended = emerged;
    fight.pending.clear();
    fight.burst(ended, 200);
    const auto rolling = std::ranges::find_if(fight.pending, [](const Missile& made) { return made.info->name == "moltenboulder"; });
    assert(rolling != fight.pending.end());
    assert((rolling->motion.toss == d2d::rules::Toss{ 0, 10, 0, false, 2, 50 }) && rolling->motion.ahead == 0);
    assert(d2d::rules::motion_after(rolling->motion, 5).bounces == 2 && d2d::rules::motion_after(rolling->motion, 30).bounces == 0);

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

    // The deaths: a sight on each, and its first frame's.
    for (const auto& [bin_row, name, laid] : { std::tuple{ 0x100, "izual control", "izual mist loop" }, std::tuple{ 0x11c, "queendeathcenter", "queendeathglob" } }) {
        Monster boss;
        boss.type = int(data->mon_bin.at(std::size_t(bin_row)));
        boss.unit.x = actor.player.x; boss.unit.y = actor.player.y;
        boss.unit.dir = 6;                                   // up the screen, 32 of a missile's 64
        fight.missiles.clear();
        fight.quest_death(boss, 0);
        const auto sight = std::ranges::find_if(fight.missiles, [&](const Missile& made) { return made.info->name == name; });
        assert(sight != fight.missiles.end() && sight->visual_only && sight->dir == 32 && !sight->info->clt_rows.empty() && sight->info->clt_rows[0]->name == laid);
    }
    fight.missiles.clear();

    // In the air half way through a Leap, out on the Blood Moor; on the ground after it.
    const auto* moor = data->level(2);
    assert(moor && moor->ds1.width() > 0);
    const auto [spot_x, spot_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    world.arrive(moor, spot_x, spot_y, "test");
    fight.monsters.clear();
    fight.skill_level = [](int) { return 10; };
    actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    const int leap = skill_id(*data, "Leap");
    const float from_x = actor.player.x, from_y = actor.player.y;
    const bool started = fight.cast_missile(leap, from_x + 2.f, from_y, 1000);
    assert(started && actor.last_paid == 2 << 8);
    int flown = 0, highest = 0, last_z = 0;
    for (std::uint32_t now = 1040; now <= 4000; now += 40) {
        world.tick({}, now, now - 40);
        const auto& jump = actor.player.jump;
        if (jump.frames == 0) continue;
        ++flown;
        d2d::rules::MotionRecord arc;
        arc.toss = jump;
        last_z = -d2d::rules::motion_draw(arc, actor.player.jump_step).z;
        highest = std::max(highest, last_z);
        assert((jump == d2d::rules::leap_toss(10, data->run_velocity[4])));
    }
    // Off its feet for the ten subtiles' flight, up and back down, and there.
    assert(flown >= 15 && flown <= 20 && highest > 60 && last_z <= highest / 4);
    assert(!actor.leap && actor.player.jump.frames == 0 && std::abs(float(actor.player.x) - from_x - 2.f) < 0.21f);
    // A slinger's potion: the server's flies straight on, unseen; the one that shows hits nothing and lands where it was aimed.
    const auto slinger = std::ranges::find_if(data->monsters.types, [](const auto& type) { return type.miss_a1 == "pantherpotorange" || type.miss_a2 == "pantherpotorange"; });
    assert(slinger != data->monsters.types.end());
    actor.character.stats.values[d2d::d2s::kLife] = 10000 << 8;
    d2d::rules::Rng rng(3);
    fight.monsters.clear();
    fight.missiles.clear();
    fight.monsters.push_back(make_monster(*data, int(slinger - data->monsters.types.begin()), float(actor.player.x) + 2.f, float(actor.player.y), rng, 0));
    const Missile *server = nullptr, *shown = nullptr;
    for (std::uint32_t tick = 4040; tick < 24000 && !shown; tick += 40) {
        world.tick({}, tick, tick - 40);
        for (const auto& missile : fight.missiles)
            if (missile.info && missile.info->id == 0xee) (missile.visual_only ? shown : server) = &missile;
    }
    assert(server && shown && server->unseen && !shown->unseen);
    assert(server->motion.none() && shown->motion.toss.height == kLobHeight && shown->dies < server->dies);
    fight.monsters.clear();
    fight.missiles.clear();

    // Killed in the air: down where it was, and not carried on to the landing.
    const bool again = fight.cast_missile(leap, float(actor.player.x) - 2.f, actor.player.y, 30000);
    assert(again);
    std::uint32_t now = 30040;
    for (; (actor.player.jump.frames == 0 || actor.player.jump_step < 5) && now < 32000; now += 40) world.tick({}, now, now - 40);
    assert(actor.leap && actor.player.jump.frames > 0);
    fight.die(now);
    const float fell_x = actor.player.x;
    assert(!actor.leap && actor.player.jump.frames == 0);
    for (const std::uint32_t end = now + 1000; now < end; now += 40) world.tick({}, now, now - 40);
    assert(float(actor.player.x) == fell_x && actor.player.jump.frames == 0);
    std::printf("OK: thrown to land, bouncing, falling, dying and leaping\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lobbed: %s\n", error.what());
    return 1;
}
