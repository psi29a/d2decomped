// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The gear's auras (item_aura, stat 151) in a town, from the game's start: the stat callback is on a unit before its
// items load (FUN_005348c0, a merc's FUN_00573cb0) and event 9 runs in any room (tools/emu/gear_aura_town.py). So an
// `immediate` row shows on its holder from the first tick, another from its first pulse, the merc's too, each once a
// perdelay, and leaving the town changes no pulse's time. In a town an aura is on no ally. Made-up data (test_data.hpp).
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kMight = 98, kMeditation = 120;
constexpr std::uint32_t kFriendly = 0x12003;        // Might's aurafilter: players and allies, none in a town

void open_ground(Level& level, int level_id) {
    constexpr int kCells = 40;
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(kCells, kCells, 0, 0);
    level.walk.assign(std::size_t(kCells) * 5 * kCells * 5, 0);
}

void aura_row(d2d::test::TestData& test, int id, const std::string& name, bool immediate) {
    auto& row = test.skill(id, name);
    row.aura = true;
    row.immediate = immediate;
    row.aurastate = row.auratarget = name;
    row.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
    row.aura_filter = kFriendly;
    row.aurarange.code = { { d2d::rules::Calc::Const, 20 } };
    test.state(name);
}

d2d::d2s::Item aura_item(int skill) {
    d2d::d2s::Item item;
    item.code = "test";
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = d2d::d2s::body_location::kRightArm;
    item.props.push_back({ .stat = d2d::rules::kStatItemAura, .param = skill, .value = 5 });
    return item;
}

}  // namespace

int main() try {
    d2d::test::TestData made;
    auto& data = made.data;
    made.monster(0, "merc");
    data.mon_npc[0].code = "RG";
    aura_row(made, kMight, "might", true);
    aura_row(made, kMeditation, "meditation", false);
    open_ground(data.town, d2d::rules::level_ids::kRogueEncampment);
    auto& moor = *(data.levels[d2d::rules::level_ids::kBloodMoor] = std::make_unique<Level>());
    open_ground(moor, d2d::rules::level_ids::kBloodMoor);

    Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Paladin";
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    character.items.push_back(aura_item(kMight));
    World world(&data, -1, -1);
    world.enter(character);
    auto& actor = *world.actor;
    auto& fight = world.fight;
    actor.player.x = actor.player.y = 10;
    actor.target_x = actor.target_y = 10;
    Monster merc;
    merc.type = 0;
    merc.hit_points = merc.stats.hit_points = 100;
    merc.unit.x = 11; merc.unit.y = 10;
    actor.merc = std::move(merc);
    actor.character.merc_items = { aura_item(kMeditation) };
    for (auto* items : { &actor.character.items, &actor.character.merc_items }) for (auto& item : *items) item.flags = 0;   // no Items.txt row to require

    std::uint32_t now = 1000 * kTickMs;
    const auto tick = [&] { now += kTickMs; world.tick({}, now, now - kTickMs); };
    const auto event = [&](bool of_merc) {
        const auto found = std::ranges::find(actor.gear_aura_events, of_merc, &Fight::Hero::GearAuraEvent::merc);
        assert(found != actor.gear_aura_events.end());
        return found->next;
    };
    const auto shows = [&](std::string_view state, bool of_merc) { return std::ranges::contains(fight.gear_aura_states(actor, of_merc), state); };

    tick();
    assert(d2d::rules::level_ids::is_town(world.level->id));
    assert(shows("might", false) && !shows("meditation", true));       // at once; from its first pulse
    assert(std::ranges::contains(world.view().aura_states, std::string_view("might")));
    int pulses = 0;
    for (int frame = 0; frame < 100; ++frame) {
        const auto due = event(true);
        tick();
        if (event(true) != due) { ++pulses; assert(now >= due && shows("meditation", true)); }
    }
    assert(pulses >= 2);
    assert(shows("might", false) && actor.gear_auras.size() == 2 && actor.gear_aura_events.size() == 2);

    // Each on its holder only: a town's rooms are passed over for an ally (aurafilter 0x2000).
    const auto covering = [&] { return fight.friendly_auras(actor.player.x, actor.player.y).size(); };
    const auto each_its_own = [&] {
        const auto players = fight.friendly_auras(actor.player.x, actor.player.y);
        const auto mercs = fight.friendly_auras(actor.merc->unit.x, actor.merc->unit.y, &*actor.merc);
        return players.size() == 1 && players[0].skill->id == kMight && players[0].by_hero
            && mercs.size() == 1 && mercs[0].skill->id == kMeditation && !mercs[0].by_hero;
    };
    assert(each_its_own());
    const auto apart = actor.merc->unit.x;
    actor.merc->unit.x = actor.player.x;                               // on one spot: still each its caster's own
    assert(each_its_own());
    actor.merc->unit.x = apart;

    // Out of the town between two pulses: the same clocks.
    const auto might_due = event(false), meditation_due = event(true);
    world.level = &moor;
    fight.enter(&moor);
    assert(covering() == 2);
    while (now + kTickMs < std::min(might_due, meditation_due)) {
        tick();
        assert(event(false) == might_due && event(true) == meditation_due);
    }

    // A new game's unit starts with none, and its gear arms them again.
    fight.new_game(0);
    assert(actor.gear_auras.empty() && actor.gear_aura_events.empty() && actor.gear_aura_sources.empty());
    fight.gear_worn(now);
    assert(shows("might", false));
    std::puts("OK: the gear's auras run in a town from the game's start, the player's and the merc's, one pulse a perdelay");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_aura_town: %s\n", error.what());
    return 1;
}
