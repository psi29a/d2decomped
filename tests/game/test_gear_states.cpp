// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The states the gear's stat 98 holds on its wearer (Fight::gear_states_worn), a full set's: game.exe's own answers for
// a changed sum, a skill's state and a shift back by States.txt group (tools/emu/gear_state.py inc), then a made-up set
// in a World: its state on with the last piece, off with any one, in every channel that shows it; an act change's and
// a death's end of it; a new game's fresh start. Made-up data (test_data.hpp): the rule, not the game's numbers.
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_events.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

struct Step { int kind, row, value; };
struct Run { std::array<int, 8> groups; std::array<Step, 8> steps; std::array<int, 8> masks; };

constexpr Run kRuns[] = {
#include "../gear_state_cases.inc"
};

constexpr int kGearRows = 4;      // the rows the gear's stat names in the cases; the others are a skill's

d2d::game::Character wearer() {
    d2d::game::Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Wearer";
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kMaxLife] = character.stats.values[d2d::d2s::kLife] = 500 << 8;
    return character;
}

std::string row_name(std::size_t row) { return "row" + std::to_string(row); }

// The cases' eight rows, a skill for each that is a skill's.
int check_cases() {
    d2d::test::TestData test;
    for (std::size_t row = 0; row < 8; ++row) {
        test.state(row_name(row)).row = int(row);
        test.data.state_names.push_back(row_name(row));
        if (row >= kGearRows) test.skill(int(row), "Skill" + row_name(row)).aurastate = row_name(row);
    }
    d2d::game::World world(&test.data, -1, -1);
    world.enter(wearer());
    auto& fight = world.fight;
    auto& actor = *world.actor;
    int bad = 0;
    for (const auto& run : kRuns) {
        for (std::size_t row = 0; row < 8; ++row) test.data.states.at(row_name(row)).group = run.groups[row];
        actor.gear_states.clear();
        actor.self_states.clear();
        for (std::size_t at = 0; at < run.steps.size(); ++at) {
            const auto& step = run.steps[at];
            if (step.kind == 0) fight.gear_state_changed(step.row, false, step.value);
            else if (step.kind == 1) fight.add_state(*test.data.skills.get(step.row), 1, ~0u);
            else static_cast<void>(fight.shift_back(*test.data.skills.get(step.row)));   // what it ended shows in the mask
            int mask = 0;
            for (const auto& state : actor.gear_states) mask |= 1 << state.row;
            for (const auto& state : actor.self_states) mask |= 1 << state.skill;
            if (mask != run.masks[at] && ++bad <= 5) std::printf("step %zu: d2d %#x game.exe %#x\n", at, unsigned(mask), unsigned(run.masks[at]));
        }
    }
    return bad;
}

constexpr int kVampire = 1;       // the made-up MonStats row the set's state looks like

// A three-piece set whose full bonus names the state "vampire" (States.txt disguise, gfxtype 1).
void make_set(d2d::test::TestData& test) {
    test.monster(0, "zombie");
    test.monster(kVampire, "vampire");
    test.data.mon_npc[kVampire].code = "VA";
    test.data.mon_npc[kVampire].modes = 0xffff;
    auto& state = test.state("vampire");
    state.row = 1;
    state.group = 3;
    state.gfx_type = 1;
    state.gfx_class = kVampire;
    test.data.state_names = { "none", "vampire" };
    test.data.disguise_rows = { 1 };
    auto& rules = test.data.rules;
    rules.param_row = { { "vampire", 1 } };
    rules.properties["state"] = { { .func = 24, .stat = d2d::rules::kStatState } };
    rules.sets.resize(3);
    for (int row = 0; row < 3; ++row) { rules.sets[std::size_t(row)].set = 0; rules.sets[std::size_t(row)].member = row; }
    auto& bonus = rules.set_bonuses.emplace_back();
    bonus.pieces = 3;
    bonus.partial.resize(8);
    bonus.full.push_back({ .code = "state", .param = "Vampire", .min = 1, .max = 1 });
}

d2d::d2s::Item piece(int row) {
    d2d::d2s::Item item;
    item.code = "test";
    item.quality = 5;
    item.set_id = row;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = d2d::d2s::body_location::kFirst + row;
    return item;
}

void check_set() {
    d2d::test::TestData test;
    make_set(test);
    auto character = wearer();
    for (int row = 0; row < 3; ++row) character.items.push_back(piece(row));
    d2d::game::World world(&test.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    auto& items = actor.character.items;
    for (auto& item : items) item.flags = 0;                      // the requirements pass flags an item with no Items.txt row (0x4000)
    const auto shown = [&] {
        const auto held = fight.gear_states(actor, false);
        const auto view = fight.gear_aura_states(actor, false);   // the View's: its own, another player's
        const bool held_on = std::ranges::contains(held, std::string_view("vampire"));
        assert(std::ranges::contains(view, std::string_view("vampire")) == held_on);
        const auto look = fight.player_disguise(d2d::game::kModeNU);
        assert(look.has_value() == held_on && (!look || look->row == std::size_t(kVampire)));
        return held_on;
    };
    assert(!shown());
    fight.gear_worn(1000);                                        // the gear as it was saved
    assert(shown());
    const auto view = world.view();                               // what its own client draws, and a LAN game's others get
    assert(std::ranges::contains(view.aura_states, std::string_view("vampire")));
    auto& other = world.add_player();
    other.character = wearer();
    other.on_level = world.level;
    world.act_as(other);
    const auto seen = world.view();
    assert(seen.others.size() == 1 && std::ranges::contains(seen.others[0].states, std::string_view("vampire")) && seen.aura_states.empty());
    world.act_as(world.lead());

    items[1].location = d2d::d2s::item_location::kStored;         // any piece off
    fight.gear_worn(1040);
    assert(!shown());
    items[1].location = d2d::d2s::item_location::kEquipped;
    d2d::rules::restamp_worn_sets(items);
    fight.gear_worn(1080);
    assert(shown());

    fight.end_disguise(1120);                                     // an act change (FUN_00646020): the stat stays, the state goes
    assert(!shown());
    fight.gear_worn(1160);
    assert(!shown());
    d2d::rules::restamp_worn_sets(items);                         // the next item move's pass makes the set's list anew
    fight.gear_worn(1200);
    assert(shown());

    fight.die(1220);                                              // no plrstaydeath
    assert(!shown());
    actor.pmode = -1;
    d2d::rules::restamp_worn_sets(items);
    fight.gear_worn(1240);
    assert(shown());

    fight.new_game(0);
    assert(!shown());
    fight.gear_worn(1280);                                        // the same gear, a new unit
    assert(shown());
}

// An item with the stat twice, alike: each is a list of its own, so one of them alone changes the sum.
void check_alike() {
    d2d::test::TestData test;
    test.state("glow").row = 1;
    test.data.state_names = { "none", "glow" };
    const auto prop = [](int value) { return d2d::d2s::ItemProp{ .stat = d2d::rules::kStatState, .param = 1, .value = value }; };
    auto character = wearer();
    character.items.push_back(piece(0));
    d2d::game::World world(&test.data, -1, -1);
    world.enter(character);
    auto& item = world.actor->character.items[0];
    item.flags = 0;
    const auto glows = [&](std::vector<d2d::d2s::ItemProp> props) {
        item.props = std::move(props);
        world.fight.gear_worn(1000);
        return world.actor->gear_states.size() == 1;
    };
    const bool with_two = glows({ prop(1), prop(1), prop(-1) });
    assert(with_two);
    const bool with_one = glows({ prop(1), prop(-1) });
    assert(!with_one);
    const bool two_again = glows({ prop(1), prop(1), prop(-1) });
    assert(two_again);
}

// A state on the merc ends its own buff (Frozen Armor) of the same States.txt group, no other's.
void check_merc_buff() {
    constexpr int kOwnBuff = 7;
    d2d::test::TestData test;
    test.state("glow").row = 1;
    test.data.state_names = { "none", "glow" };
    test.state("glow").group = 3;
    test.state("armor").group = 3;
    test.skill(kOwnBuff, "Own buff").aurastate = "armor";
    d2d::game::World world(&test.data, -1, -1);
    world.enter(wearer());
    auto& actor = *world.actor;
    const auto kept = [&](int group, bool of_merc) {
        test.state("armor").group = group;
        actor.gear_states.clear();
        actor.merc_buff = { kOwnBuff, 1, ~0u };
        world.fight.gear_state_changed(1, of_merc, 1);
        return actor.merc_buff.skill == kOwnBuff;
    };
    const bool same_group = kept(3, true), other_group = kept(4, true), players = kept(3, false);
    assert(!same_group && other_group && players);
}

// The game's own six (Sets.txt FCode "state", loaded): each full set's list names its row, Trang-Oul's a look.
void check_tables(const d2d::game::GameData& data) {
    int glows = 0, disguises = 0;
    for (std::size_t set = 0; set < data.rules.set_bonuses.size(); ++set) {
        std::vector<d2d::d2s::Item> items;
        for (std::size_t row = 0; row < data.rules.sets.size(); ++row)
            if (data.rules.sets[row].set == int(set)) {
                items.push_back(piece(int(row)));
                items.back().code = data.rules.sets[row].code;
                items.back().slot = d2d::d2s::body_location::kFirst + int(items.size()) - 1;
            }
        for (const auto& prop : d2d::game::set_props(data, items, int(set))) {
            if (prop.stat != d2d::rules::kStatState) continue;
            const auto& name = data.state_names.at(std::size_t(prop.param));
            glows += name == "fullsetgeneric";
            const std::array held{ std::string_view(name) };
            const auto look = data.disguise_of(held, d2d::game::kModeNU);
            disguises += name == "monsterset" && look && look->row == 135;
        }
    }
    assert(glows == 5 && disguises == 1);
    assert(data.states.at("fullsetgeneric").over[0]);
}

}  // namespace

int main() try {
    if (const int bad = check_cases()) {
        std::printf("FAIL: %d steps differ from game.exe\n", bad);
        return 1;
    }
    check_set();
    check_alike();
    check_merc_buff();
    std::printf("OK: %zu runs of game.exe's gear states; a full set's state goes on and off with its pieces\n", std::size(kRuns));
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !std::filesystem::exists(std::filesystem::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: the game's own sets (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::load_game_data(mpq_dir, patch ? patch : "", 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: the game's own sets: 1.14d's (D2_PATCH_INSTALLER)"); return 0; }
    check_tables(*data);
    std::puts("OK: five full sets glow and Trang-Oul's is a vampire");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_states: %s\n", error.what());
    return 1;
}
