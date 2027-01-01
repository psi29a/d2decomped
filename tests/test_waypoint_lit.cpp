// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: apps/d2d/session/waypoint_lit.cpp
// test-includes: apps/d2d
// d2d's lit waypoints (deviations.md #40, issue 1459): one the character had on coming onto the level is drawn in
// ON, by the toggle, and opens at the first click; the View's states stay as the game has them. Made-up levels
// (test_data.hpp). This does not run ClientSession.
#include "session/waypoint_lit.hpp"

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <string_view>
#include <variant>
#include <vector>

using namespace d2d::game;
using d2d::client::KnownWaypoints;

namespace {

constexpr int kColdPlains = 3, kStonyField = 4, kBloodMoor = 2;   // Levels.txt waypoints 1 and 2, and none

// A level with a torch-like object, then a waypoint, both unlit as FUN_00547210 makes them outside a town.
Level field(int id) {
    Level level;
    level.id = id;
    for (const int operate_fn : { 0, d2d::rules::operate_fn::kWaypoint }) {
        auto& object = level.npcs.emplace_back();
        object.root = "objects";
        object.mode = "NU";
        object.operate_fn = operate_fn;
    }
    return level;
}

// The modes drawn: the View's own when nothing is lit.
std::vector<std::string_view> modes(const KnownWaypoints& known, const GameData& tables, const std::vector<UnitState>& states) {
    std::vector<UnitState> drawn;
    known.light(tables, states, drawn);
    std::vector<std::string_view> out;
    for (const auto& state : drawn.empty() ? states : drawn) out.push_back(state.mode);
    return out;
}

// A game with `header`'s character by the waypoint of `here`.
std::unique_ptr<World> game_on(const GameData& tables, const Level& here, const d2d::d2s::Header& header) {
    Character character;
    character.name = "Headless";
    character.header = header;
    auto world = std::make_unique<World>(&tables, -1, -1);
    world->enter(character);
    world->level = &here;
    world->fight.enter(&here);
    world->loot.enter(&here);
    world->actor->player.x = 7.7f; world->actor->player.y = 8.1f;
    return world;
}

// A click on the waypoint: whether its panel opened.
bool click(World& world, std::uint32_t now_ms) {
    world.actor->events.clear();
    world.apply(cmd::Interact{ 1 }, now_ms);
    world.tick({}, now_ms, now_ms - kTickMs);
    return std::ranges::any_of(world.actor->events, [](const auto& event) {
        const auto* open = std::get_if<ev::OpenUI>(&event);
        return open != nullptr && open->kind == ev::OpenUI::waypoint;
    });
}

// The issue's steps: the Cold Plains' waypoint touched, the character saved and loaded, the waypoint walked to.
void reloaded() {
    constexpr std::uint32_t kNow = 1000 * kTickMs;
    d2d::test::TestData fixture;
    fixture.data.waypoint_levels[0] = { { 1, kColdPlains, "Cold Plains" } };
    fixture.data.item_tables.emplace();               // no items to write
    fixture.monster(0, "malah");                      // whose row a save looks up (World::saved_corpse)
    fixture.data.mon_bin.assign(0x202, 0);
    Level here = field(kColdPlains);
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    here.walk.assign(std::size_t{ 80 } * 80, 0);
    here.npcs[1].x = here.npcs[1].y = 8.1f;
    here.npcs[1].size_x = here.npcs[1].size_y = 2;
    d2d::d2s::Header fresh;
    fresh.name = "Headless";
    fresh.difficulty[0] = 0x80;
    for (const bool toggle : { false, true }) {
        d2d::client::g_lit_waypoints = toggle;
        auto first = game_on(fixture.data, here, fresh);
        first->lit_waypoints = toggle;
        const bool untouched_opens = click(*first, kNow);
        const bool second_opens = click(*first, kNow + kTickMs);
        assert(!untouched_opens && second_opens);          // never touched: lit, then opened, either way
        const auto saved = first->save_bytes({});
        assert(saved);
        const auto loaded = d2d::d2s::parse_header(*saved);
        assert(loaded.waypoint(0, 1));

        auto again = game_on(fixture.data, here, loaded);
        again->lit_waypoints = toggle;
        KnownWaypoints known;
        known.see(here, 1, again->actor->character.header);
        const auto shown = [&] { return modes(known, fixture.data, again->npc_states)[1]; };
        again->npc_states.assign(here.npcs.size(), {});
        assert(shown() == (toggle ? "ON" : "") && again->npc_states[1].mode.empty());
        const bool had_opens = click(*again, kNow);
        assert(had_opens == toggle);                       // lit as it looks: one click
        assert(again->operated.size() == 1);               // and lit for everyone now, as by any touch
        again->actor->waypoint_open = false;
        const bool lit_opens = click(*again, kNow + kTickMs);
        assert(lit_opens);
        assert(shown() == "ON");
    }
}

}  // namespace

int main() try {
    using Modes = std::vector<std::string_view>;
    GameData tables;
    tables.waypoint_levels[0] = { { 1, kColdPlains, "Cold Plains" }, { 2, kStonyField, "Stony Field" } };
    Level plains = field(kColdPlains), moor = field(kBloodMoor);
    const Level stony = field(kStonyField);
    plains.nearby = { { &moor, 0, 0 }, { &stony, 0, 0 } };
    std::vector<UnitState> states(6);                 // the plains', then the moor's and Stony Field's
    const Modes dark(6);

    d2d::d2s::Header header;
    header.waypoints[0][0] = 1U << 1U;                // Normal: the Cold Plains, not Stony Field
    KnownWaypoints known;
    known.see(plains, 1, header);
    assert(!d2d::client::g_lit_waypoints && modes(known, tables, states) == dark);   // off: as game.exe
    d2d::client::g_lit_waypoints = true;
    assert(modes(KnownWaypoints{}, tables, states) == dark);                         // no level yet
    assert((modes(known, tables, states) == Modes{ "", "ON", "", "", "", "" }));
    for (const auto& state : states) assert(state.mode.empty());                     // the game's own are left

    // It doesn't go out to light up again under a touch or an arrival, and one the game lit stays.
    for (const std::string_view mode : { "OP", "ON" }) {
        states[1].mode = mode;
        assert((modes(known, tables, states) == Modes{ "", "ON", "", "", "", "" }));
    }
    states[1].mode = {};

    // Stony Field's, first touched on this visit, waits for the game to light it: lit by the character from the next.
    header.waypoints[0][0] |= 1U << 2U;
    known.see(plains, 1, header);
    states[5].mode = "OP";
    assert((modes(known, tables, states) == Modes{ "", "ON", "", "", "", "OP" }));
    states[5].mode = {};
    known.see(moor, 1, header);
    known.see(plains, 1, header);
    assert((modes(known, tables, states) == Modes{ "", "ON", "", "", "", "ON" }));   // over the level's edge too

    // Another player of this screen, and a new game on the same level: their own.
    const d2d::d2s::Header fresh;
    known.see(plains, 2, fresh);
    assert(modes(known, tables, states) == dark);
    known.see(plains, 1, header);
    known = {};
    known.see(plains, 1, fresh);
    assert(modes(known, tables, states) == dark);

    // Nightmare's are its own.
    auto nightmare = header;
    nightmare.difficulty = { 0, 0x80, 0 };
    assert(nightmare.active_difficulty() == 1);
    known = {};
    known.see(plains, 1, nightmare);
    assert(modes(known, tables, states) == dark);

    // Fewer states than objects (a View still growing): no reach past them.
    known = {};
    known.see(plains, 1, header);
    states.resize(1);
    assert(modes(known, tables, states) == Modes(1));
    reloaded();
    std::puts("OK: a waypoint the character had is drawn lit, the game's own mode kept");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
