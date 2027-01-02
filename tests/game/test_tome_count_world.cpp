// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Scroll and tome counts through the real World (world/tomes.cpp): the
// join counts the bags but not the stash (FUN_00531040 -> FUN_00560200,
// 0x56039b); a lift to the cursor takes the item off on any page
// (FUN_00560420), the stash's too; a put on a free spot adds, but not in
// the stash (FUN_00560200); a scroll onto a tome adds 1 to the tome's
// skill (FUN_0055ef20 -> FUN_0055c070), from the hand or off the ground
// (FUN_00560020); the View carries the counts; the stash's close counts again (FUN_0055fa40); an
// identify's gates (FUN_00561ed0). The closes' rebuild and the identify's gates run on made-up
// tables too (test_data.hpp); the rest needs the data and SKIPs that part without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <tome_count.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

int id_of(const World& world, const std::string& code, int panel) {
    const auto found = std::ranges::find_if(world.actor->character.items, [&](const d2d::d2s::Item& item) {
        return item.code == code && item.location == d2d::d2s::item_location::kStored && item.panel == panel;
    });
    assert(found != world.actor->character.items.end());
    return found->id;
}

// The stash's close (C->S 0x4f 0x12, FUN_00564d50) and the Cube's (0x17, FUN_00566ae0) count the
// bags again (FUN_0055fa40): every stored scroll and tome zeroes its skill, then those on page 0 add.
void close_rebuilds() {
    d2d::test::TestData fixture;
    auto& tables = fixture.data.rules;
    constexpr int kScrollSkill = 217, kBookSkill = 218;
    tables.book_skills = { std::pair{ kScrollSkill, kBookSkill } };
    tables.item_info["tsc"].type = "scro";
    tables.item_info["tbk"].type = "book";
    World world(&fixture.data, -1, -1);
    auto& actor = *world.actor;
    const auto stored = [](const char* code, int panel, int quantity) {
        d2d::d2s::Item item;
        item.code = code;
        item.tome = 0;
        item.quantity = quantity;
        item.location = d2d::d2s::item_location::kStored;
        item.panel = panel;
        return item;
    };
    actor.character.items = { stored("tbk", d2d::d2s::item_panel::kInventory, 5), stored("tsc", d2d::d2s::item_panel::kStash, 0) };
    for (const bool cube : { false, true }) {
        actor.tomes.set(kBookSkill, 2);              // short of the bags' 5
        actor.tomes.set(kScrollSkill, 1);            // the stash's scroll, counted
        world.apply(cmd::CloseStorage{ cube }, 1000);
        assert(actor.tomes.count(kBookSkill) == 5);
        assert(actor.tomes.count(kScrollSkill) == 0);
    }
}

// An identify (C->S 0x27, FUN_00561ed0) reads nothing with an item in the hand (0x561fc6), nor on
// an item off the bags and body (0x561fe7), where a stored tome still loses a charge (0x562047).
void identify_gates() {
    d2d::test::TestData fixture;
    auto& tables = fixture.data.rules;
    constexpr int kScrollSkill = 217, kBookSkill = 218;
    tables.book_skills = { std::pair{ kScrollSkill, kBookSkill } };
    tables.item_info["isc"].type = "scro";
    tables.item_info["ibk"].type = "book";
    World world(&fixture.data, -1, -1);
    auto& actor = *world.actor;
    const auto made = [](int id, const char* code, int location, int quantity) {
        d2d::d2s::Item item;
        item.id = id;
        item.code = code;
        item.tome = 0;
        item.quantity = quantity;
        item.location = location;
        item.panel = d2d::d2s::item_panel::kInventory;
        return item;
    };
    constexpr int kTome = 1, kTarget = 2;
    namespace where = d2d::d2s::item_location;
    for (const int target_at : { where::kStored, where::kBelt }) {
        auto target = made(kTarget, "rin", target_at, 0);
        target.identified = false;
        actor.character.items = { made(kTome, "ibk", where::kStored, 3), std::move(target) };
        actor.held = made(3, "rin", where::kCursor, 0);
        world.apply(cmd::IdentifyWith{ kTome, kTarget }, 1000);
        assert(actor.character.items[0].quantity == 3 && !actor.character.items[1].identified);
        actor.held.reset();
        actor.tomes.set(kBookSkill, 3);
        world.apply(cmd::IdentifyWith{ kTome, kTarget }, 1000);
        assert(actor.character.items[0].quantity == 2);
        assert(actor.character.items[1].identified == (target_at == where::kStored));
        assert(actor.tomes.count(kBookSkill) == (target_at == where::kStored ? 2 : 3));
    }
}

}  // namespace

int main() try {
    close_rebuilds();
    identify_gates();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("ok: the closes' rebuild, the identify's gates; SKIP: the rest, no d2data.mpq (D2_MPQ_DIR)\n"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());
    if (!data->patched) { std::printf("ok: the closes' rebuild, the identify's gates; SKIP: the rest needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return 0; }
    const auto& tables = data->rules;

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Tomes", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Tomes";
    character.header = made.header;
    character.stats = made.stats;
    std::erase_if(made.items, [](const d2d::d2s::Item& item) { return item.location != d2d::d2s::item_location::kEquipped; });
    character.items = made.items;
    namespace panel = d2d::d2s::item_panel;
    const auto add = [&](const char* code, int quantity, int grid, int column) {
        auto item = d2d::rules::generate_item(tables, code, 1, 2, rng);
        item.quantity = quantity;
        item.location = d2d::d2s::item_location::kStored;
        item.panel = grid;
        item.column = column;
        item.row = 0;
        character.items.push_back(std::move(item));
    };
    add("tbk", 10, panel::kInventory, 0);
    add("tbk", 5, panel::kStash, 0);
    add("tsc", -1, panel::kInventory, 2);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    const auto tome = std::ranges::find(actor->character.items, std::string("tbk"), &d2d::d2s::Item::code);
    const auto first_scroll = std::ranges::find(actor->character.items, std::string("tsc"), &d2d::d2s::Item::code);
    assert(tome != actor->character.items.end() && first_scroll != actor->character.items.end());
    const int book_skill = d2d::rules::tome_skill(tables, *tome);
    const int scroll_skill = d2d::rules::tome_skill(tables, *first_scroll);
    assert(book_skill >= 0 && scroll_skill >= 0 && book_skill != scroll_skill);
    assert(actor->tomes.count(book_skill) == 10);   // the stash's 5 not counted
    assert(actor->tomes.count(scroll_skill) == 1);  // a scroll's missing quantity reads 0: 1

    std::uint32_t now = 1000 * kTickMs;
    // Out of the stash: its 5 come off a count that never had them.
    const int stashed = id_of(world, "tbk", panel::kStash);
    world.apply(cmd::ToCursor{ stashed }, now);
    assert(actor->held && actor->held->id == stashed);
    assert(actor->tomes.count(book_skill) == 5);
    // Into the bags on a free spot: added.
    world.apply(cmd::ToGrid{ panel::kInventory, 5, 0 }, now);
    assert(!actor->held && actor->tomes.count(book_skill) == 10);
    // Back to the stash: off at the lift, nothing at the put.
    world.apply(cmd::ToCursor{ stashed }, now);
    world.apply(cmd::ToGrid{ panel::kStash, 2, 0 }, now);
    assert(!actor->held && actor->tomes.count(book_skill) == 5);

    // The scroll to the cursor (its count to 0), then onto the bags' tome.
    const int scroll = id_of(world, "tsc", panel::kInventory);
    world.apply(cmd::ToCursor{ scroll }, now);
    assert(actor->tomes.count(scroll_skill) == 0);
    const int carried_tome = id_of(world, "tbk", panel::kInventory);
    world.apply(cmd::ScrollToBook{ carried_tome }, now);
    assert(!actor->held && actor->tomes.count(book_skill) == 6);

    // A scroll off the ground into the bags' tome (FUN_00560020 ->
    // FUN_0055ef20): +1 on the tome's skill, none on the scroll's.
    const bool dropped = world.loot.put({ .code = "tsc" }, actor->player.x, actor->player.y, 1, world.fight.spawning.game, now);
    assert(dropped);
    const int picked = world.loot.ground.back().id;
    world.apply(cmd::Pickup{ picked }, now);
    for (int tick = 0; tick < 50 && world.loot.index_of(picked) >= 0; ++tick) {
        world.tick({}, now + kTickMs, now);
        now += kTickMs;
    }
    assert(world.loot.index_of(picked) < 0);
    assert(actor->tomes.count(book_skill) == 7 && actor->tomes.count(scroll_skill) == 0);

    const auto view = world.view();
    assert(view.tome_counts == actor->tomes.entries);

    // The stash's close (C->S 0x4f 0x12, FUN_00564d50) counts the bags again (FUN_0055fa40): the tome that went
    // into the stash and back left its count short of what the bags hold.
    auto rebuilt = actor->tomes;
    static_cast<void>(d2d::rules::tome_rebuild(data->rules, rebuilt, actor->character.items));   // the changes it reports: only the counts are checked
    assert(rebuilt.entries != actor->tomes.entries);
    world.apply(cmd::CloseStorage{ false }, now);
    assert(actor->tomes.entries == rebuilt.entries);
    world.apply(cmd::CloseStorage{ true }, now);   // the Cube's (0x17, FUN_00566ae0): the same rebuild
    assert(actor->tomes.entries == rebuilt.entries);

    std::printf("ok: tome counts follow the moves (join, lifts, puts, a scroll into a tome, a pickup) and the stash's close\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_tome_count_world: %s\n", error.what());
    return 1;
}
