// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0052d240 frees a room1 only when FUN_0061a3f0 -> FUN_0061ba30 agrees (room_may_go): not pinned (room2
// flag 0x400000, FUN_0061aed0(room, 0); an open portal's ends, FUN_0056d130 / FUN_00535430, but the
// CairnStones missile's own, FUN_005a9930), and a town
// (or the Arreat Summit) goes only while none of its rooms is in a player's depth-1 near set. Oracle:
// tools/emu/room_free_gate.py. The sweeps part needs the game's MPQs.
#include <act1/cain.hpp>
#include <act2/seven_tombs.hpp>
#include <act5/prison.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <spawning.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// One room's middle, in cells off the level's origin.
std::pair<float, float> centre(const Level& level, std::size_t room) {
    const auto rect = level_room(level, room);
    assert(rect);
    return { float(rect->x) + float(rect->width) / 2, float(rect->y) + float(rect->height) / 2 };
}

// Sweeps `count` times (each call is one frame; the sweep runs every 12th).
std::vector<std::pair<const Level*, std::size_t>> sweeps(const GameData& data, Spawning& spawning, int count, std::span<const RoomPosition> players,
                                                          std::span<const RoomPosition> pins) {
    std::vector<std::pair<const Level*, std::size_t>> gone;
    for (int frame = 0; frame < count * 12; ++frame)
        for (const auto& entry : sweep_idle_rooms(data, spawning, players, pins)) gone.push_back(entry);
    return gone;
}

// The decision itself: FUN_0061ba30's three refusals.
void gate_table() {
    namespace ids = d2d::rules::level_ids;
    assert(room_may_go(ids::kBloodMoor, false, false, false));
    assert(!room_may_go(ids::kBloodMoor, true, false, false));                  // pinned (0x400000)
    assert(!room_may_go(ids::kBloodMoor, false, true, true));                   // status 0 / 1
    assert(room_may_go(ids::kBloodMoor, false, false, true));                   // another room of the level near: no matter outdoors
    for (const int town : { 1, 0x28, 0x4b, 0x67, 0x6d, ids::kArreatSummit }) {
        assert(!room_may_go(town, false, false, true));                         // a room of the level still near
        assert(room_may_go(town, false, false, false));
    }
}

// Which open portal ends pin their rooms (World::pinned_rooms): every slot but 6 (Duriel's, object 100) and, the
// stones done, 2 (FUN_005a9930); a cage's too (FUN_005888d0). Made-up data.
void pin_rule() {
    const d2d::test::TestData test;
    World world(&test.data, -1, -1);
    const Level& level = test.data.town;
    assert(world.pinned_rooms().empty());                                       // none open
    for (const bool stones_done : { false, true }) {
        world.cain.stones_done = stones_done;
        for (std::size_t slot = 0; slot < world.portal.size(); ++slot) {
            world.portal[slot] = { &level, 3, 4, 0 };
            const auto pins = world.pinned_rooms();
            assert(pins.size() == (slot == 6 || (slot == 2 && stones_done) ? 0u : 1u));
            assert(pins.empty() || (pins.front().level == &level && pins.front().cell_x == 3 && pins.front().cell_y == 4));
            world.portal[slot] = {};
        }
    }
    world.cage_portal[0] = { &level, 5, 6, 0 };
    assert(world.pinned_rooms().size() == 1);
}

// The quests' pins (World::pinned_rooms): the staff's two while the way down's timer runs (FUN_0059dd80 /
// FUN_0059d870), the open gibbet's (FUN_00593480), the thawed Anya's (FUN_0058abc0), Baal's light's
// (FUN_0058df20 / FUN_005ad970), the Countess's treasure's (FUN_005954f0 / FUN_005abeb0).
void quest_pins(const GameData& data) {
    namespace ids = d2d::rules::level_ids;
    World world(&data, -1, -1);
    const auto pinned = [&](const Level* level, float x, float y) {
        const auto pins = world.pinned_rooms();
        return std::ranges::any_of(pins, [&](const RoomPosition& pin) { return pin.level == level && pin.cell_x == x && pin.cell_y == y; });
    };
    // The staff tomb, whichever of the seven holds the orifice.
    const Level* tomb = nullptr;
    for (int id = ids::kFirstTalRashasTomb; id <= ids::kLastTalRashasTomb && !tomb; ++id) {
        const auto* level = data.level(id);
        populate_level(data, world.fight.spawning, *level);
        if (std::ranges::contains(level->npcs, d2d::rules::operate_fn::kOrifice, &Npc::operate_fn)) tomb = level;
    }
    assert(tomb);
    const auto& orifice = *std::ranges::find(tomb->npcs, d2d::rules::operate_fn::kOrifice, &Npc::operate_fn);
    world.tombs.true_tomb = tomb->id;
    assert(world.pinned_rooms().empty());
    world.tombs.timer_started = true;
    assert(world.pinned_rooms().size() == 2 && pinned(tomb, orifice.x, orifice.y) && pinned(tomb, orifice.x - 13.f / 5, orifice.y + 3.f / 5));
    world.tombs.lair_open = true;                                               // the way opened: both cleared
    assert(world.pinned_rooms().empty());
    world.tombs.lair_open = false;
    world.tombs.later = true;                                                   // placed in an earlier game: InitFn 21's timer
    assert(world.pinned_rooms().empty());
    world.tombs = {};

    const auto* tristram = data.level(ids::kTristram);
    populate_level(data, world.fight.spawning, *tristram);
    const auto gibbet = std::ranges::find(tristram->npcs, d2d::rules::operate_fn::kGibbet, &Npc::operate_fn);
    assert(gibbet != tristram->npcs.end());
    const std::pair<const Level*, int> cage{ tristram, int(gibbet - tristram->npcs.begin()) };
    world.operated.try_emplace(cage, 0U);
    assert(world.pinned_rooms().size() == 1 && pinned(tristram, gibbet->x, gibbet->y));
    world.operated.clear();

    world.treasure.push_back({ tristram, cage.second, 2, d2d::rules::Rng{ 1 } });   // any object stands for a chest
    assert(world.pinned_rooms().size() == 1 && pinned(tristram, gibbet->x, gibbet->y));
    world.treasure.front().left = 0;                                            // the spawner ended
    assert(world.pinned_rooms().empty());
    world.treasure.clear();

    world.fana = cage;                                                          // any object stands for hers
    assert(world.pinned_rooms().empty());                                       // not thawed
    world.prison.thawing = true;
    assert(pinned(tristram, gibbet->x, gibbet->y));
    world.prison.thawing = false;
    world.prison.thaw_step = 2;                                                 // and for good after
    assert(pinned(tristram, gibbet->x, gibbet->y));
    world.fana = { nullptr, -1 };

    const auto* chamber = data.level(ids::kWorldstoneChamber);
    world.baal_fell = { 7.f, 9.f };
    assert(world.pinned_rooms().empty());
    world.tyrael_at = 1;
    assert(world.pinned_rooms().size() == 1 && pinned(chamber, 7.f, 9.f));
}

}   // namespace

// A pinned room outlives the sweeps that free its neighbours and goes the sweep after the pin clears; a town
// keeps every room while a player holds one of them.
int main() try {
    gate_table();
    pin_rule();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::puts("FAIL: load_game_data failed"); return 1; }
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    quest_pins(*data);
    {   // A pin on the arrival room holds it while the rest go.
        const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
        assert(moor && !moor->rooms.empty());
        World world(&*data, -1, -1);
        const auto [at_x, at_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
        world.arrive(moor, at_x, at_y, "a test");
        auto& spawning = world.fight.spawning;
        const auto& live = spawning.levels.at(moor).live;
        std::vector<std::size_t> held_up;
        for (std::size_t room = 0; room < live.size(); ++room)
            if (live[room]) held_up.push_back(room);
        assert(held_up.size() >= 2);
        const auto [pin_x, pin_y] = centre(*moor, held_up.front());
        const std::vector<RoomPosition> pins{ { moor, pin_x, pin_y } };
        const auto gone = sweeps(*data, spawning, 12, {}, pins);
        assert(!std::ranges::contains(gone, std::pair<const Level*, std::size_t>{ moor, held_up.front() }));
        assert(spawning.levels.at(moor).live[held_up.front()]);                      // pinned: still up, ageing
        for (std::size_t index = 1; index < held_up.size(); ++index) assert(!spawning.levels.at(moor).live[held_up[index]]);
        const auto later = sweeps(*data, spawning, 1, {}, {});                   // the pair closed (FUN_00535430): gone at once
        assert(std::ranges::contains(later, std::pair<const Level*, std::size_t>{ moor, held_up.front() }));
    }
    {   // World::tick pins red portal ends too (FUN_0056d130) and a cage's (FUN_005888d0), not the CairnStones
        // missile's own end (FUN_005a9930, the stones done).
        const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
        const auto* town = data->level(d2d::rules::level_ids::kRogueEncampment);
        for (const auto& [slot, stones_done, stays] : { std::tuple{ 4, false, true }, std::tuple{ 2, false, true }, std::tuple{ 2, true, false },
                                                        std::tuple{ -1, false, true } }) {   // -1: a cage's
            World world(&*data, -1, -1);
            const auto [at_x, at_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
            world.arrive(moor, at_x, at_y, "a test");
            auto& spawning = world.fight.spawning;
            const auto& live = spawning.levels.at(moor).live;
            const auto first_up = std::ranges::find(live, true);
            assert(first_up != live.end());
            const auto room = std::size_t(first_up - live.begin());
            const auto [pin_x, pin_y] = centre(*moor, room);
            (slot < 0 ? world.cage_portal[0] : world.portal[std::size_t(slot)]) = { moor, pin_x, pin_y, 0 };
            world.cain.stones_done = stones_done;
            const auto [to_x, to_y] = town->nearest_free(float(town->ds1.width()) / 2, float(town->ds1.height()) / 2);
            world.arrive(town, to_x, to_y, "a test");
            for (std::uint32_t frame = 1; frame <= 400; ++frame) world.tick({}, 1000 + frame * 40, 1000 + (frame - 1) * 40);
            assert(spawning.levels.at(moor).live[room] == stays);
        }
    }
    {   // A town keeps every room while a player holds one of them (and frees them once none is).
        const auto* town = data->level(d2d::rules::level_ids::kRogueEncampment);
        assert(town);
        World world(&*data, -1, -1);
        const auto [from_x, from_y] = town->nearest_free(2, 2);
        world.arrive(town, from_x, from_y, "a test");
        auto& spawning = world.fight.spawning;
        const auto [to_x, to_y] = town->nearest_free(float(town->ds1.width()) - 14, float(town->ds1.height()) - 8);
        player_moved(*data, spawning, *town, to_x, to_y, false);
        const auto& live = spawning.levels.at(town).live;
        const std::size_t rooms_up = std::size_t(std::ranges::count(live, true));
        const std::vector<RoomPosition> stands{ { town, to_x, to_y } };
        assert(rooms_up > near_rooms(*data, *town, to_x, to_y).size());      // the first spot's rooms are up too, beyond the new near set
        const auto gone = sweeps(*data, spawning, 12, stands, {});
        assert(gone.empty() && std::size_t(std::ranges::count(live, true)) == rooms_up);
        const auto left = sweeps(*data, spawning, 12, {}, {});                    // the player left: every town room goes
        assert(left.size() == rooms_up && !std::ranges::contains(live, true));
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_room_free_gate: %s\n", error.what());
    return 1;
}
