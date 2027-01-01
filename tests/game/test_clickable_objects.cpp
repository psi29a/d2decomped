// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 3's stashes (OperateFn 51, LAB_00583f10) and Act 4's trapped souls (48,
// FUN_005869f0) operated in a World: their modes, timers, drops and the soul's
// fire. Needs the data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>  // IWYU pragma: keep (GameData::builder's type)
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <tuple>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto* steppes = data->level(d2d::rules::level_ids::kOuterSteppes);
    const auto* jungle = data->level(d2d::rules::level_ids::kSpiderForest);
    if (!steppes || !jungle || !data->builder) { std::printf("SKIP: levels not built\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);

    // `id` alone on a copy of `where`.
    const auto alone = [&](const Level& where, int id) {
        Level one = where;
        one.npcs.clear();
        auto seed = d2d::rules::Rng(99);
        add_object(*data, data->builder->objects, data->builder->obj_row, one, id, 60, 60, seed);
        assert(one.npcs.size() == 1);
        one.npcs[0].trap = 0;
        one.npcs[0].preoperated = false;
        return one;
    };
    // The player beside the level's object, nothing used yet.
    const auto stand_by = [&](const Level& where, const Npc& object) {
        world.level = &where;
        world.npc_states = npc_start(where);
        world.actor->player.x = object.x + 0.2f;
        world.actor->player.y = object.y;
        world.doors.clear();
        world.operated.clear();
        world.object_events.clear();
        world.loot.ground.clear();
    };
    const std::uint32_t start = 1000 * kTickMs;
    const auto& ground = world.loot.ground;

    // A stash: open at once, its drop Parm1 + 1 frames on, once.
    const Level one_stash = alone(*jungle, 186);
    const auto& stash = one_stash.npcs[0];
    assert(stash.operate_fn == d2d::rules::operate_fn::kJungleStash && stash.parm[1] == 34 && World::operable(stash.operate_fn));
    std::size_t most = 0;
    for (std::uint32_t seed = 1; seed < 60 && most == 0; ++seed) {            // until a round drops
        stand_by(one_stash, stash);
        stash.seed = d2d::rules::Rng{ seed };
        world.operate(0, start);
        assert(world.operated.contains({ &one_stash, 0 }) && world.object_events.size() == 1 && ground.empty());
        world.operate(0, start);                                               // open: nothing more
        assert(world.object_events.size() == 1);
        world.object_events_frame(start + 34 * kTickMs);
        assert(world.object_events.size() == 1 && ground.empty());
        world.object_events_frame(start + 35 * kTickMs);
        assert(world.object_events.empty());
        most = ground.size();
    }
    assert(most > 0);
    // Someone on its first landing spot: the same round lands beside them.
    const auto drop_spot = [&](std::uint32_t seed, const std::pair<float, float>* stood) {
        stand_by(one_stash, stash);
        if (stood) std::tie(world.actor->player.x, world.actor->player.y) = *stood;
        stash.seed = d2d::rules::Rng{ seed };
        world.operate(0, start);
        world.object_events_frame(start + 35 * kTickMs);
        assert(!ground.empty() && !world.loot.standing);
        return std::pair{ ground[0].x, ground[0].y };
    };
    std::uint32_t dropping = 0;
    do {
        stand_by(one_stash, stash);
        stash.seed = d2d::rules::Rng{ ++dropping };
        world.operate(0, start);
        world.object_events_frame(start + 35 * kTickMs);
    } while (ground.empty());
    const std::pair<float, float> away{ stash.x + 4.f, stash.y };
    const auto free_spot = drop_spot(dropping, &away);
    const auto taken_spot = drop_spot(dropping, &free_spot);
    assert(taken_spot != free_spot);
    std::printf("OK: a stash drops 35 frames after it's opened\n");

    // A soul: 90 in 100 its round and mode 5 (shut still when nothing drops), else it burns.
    const Level one_soul = alone(*steppes, 380);
    const auto& soul = one_soul.npcs[0];
    assert(soul.operate_fn == d2d::rules::operate_fn::kBurningSoul && World::operable(soul.operate_fn));
    assert(soul.frames[1] == 8 && soul.frames[3] == 7 && soul.parm[0] == 1);
    const auto object_seed = [](bool burns) {
        for (std::uint32_t seed = 1;; ++seed)
            if (d2d::rules::Rng probe{ seed }; (probe(100) >= 90) == burns) return d2d::rules::Rng{ seed };
    };
    const auto mode_now = [&] {
        const auto state = world.doors.find({ &one_soul, 0 });
        return state == world.doors.end() ? 0 : state->second.mode;
    };
    bool dropped = false, empty = false;
    for (std::uint32_t seed = 1; seed < 200 && !(dropped && empty); ++seed) {
        stand_by(one_soul, soul);
        soul.seed = d2d::rules::Rng{ seed };
        world.fight.spawning.objects = object_seed(false);
        world.operate(0, start);
        assert(world.object_events.empty() && mode_now() == (ground.empty() ? 0 : 5));
        (ground.empty() ? empty : dropped) = true;
    }
    assert(dropped && empty);
    bool struck = false, ended = false;
    constexpr std::int64_t kFull = std::int64_t{ 100 } << 8;
    for (std::uint32_t seed = 1; seed < 200 && !(struck && ended); ++seed) {
        stand_by(one_soul, soul);
        auto& life = world.actor->character.stats.values[d2d::d2s::kLife];
        life = kFull;
        soul.seed = d2d::rules::Rng{ seed };
        world.fight.spawning.objects = object_seed(true);
        world.operate(0, start);
        assert(mode_now() == 1 && ground.empty());
        for (int frame = 1; frame <= 45; ++frame) {
            const auto now = start + std::uint32_t(frame) * kTickMs;
            world.slime_doors_on(now);
            world.object_events_frame(now);
            assert(frame < 9 || mode_now() >= 2);                              // ON by FrameCnt1 + 1
            assert(frame >= 20 || life == kFull);                              // its burn is 20 frames on
            assert(frame >= 45 || ground.empty());                             // its round 25 more
        }
        struck |= life < kFull;
        if (ground.empty()) { assert(mode_now() == 2 && world.object_events.empty()); continue; }
        assert(mode_now() == 3);
        world.object_events_frame(start + 52 * kTickMs);
        assert(mode_now() == 3);
        world.object_events_frame(start + 53 * kTickMs);                       // FrameCnt3 + 1 on
        assert(mode_now() == 4 && world.object_events.empty());
        ended = true;
    }
    assert(struck && ended);
    std::printf("OK: a trapped soul drops, or burns its opener and drops after\n");

    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_clickable_objects: %s\n", error.what());
    return 1;
}
