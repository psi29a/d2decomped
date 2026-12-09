// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Scroll and tome counts through the real World (world/tomes.cpp): the
// join counts the bags but not the stash (FUN_00531040 -> FUN_00560200,
// 0x56039b); a lift to the cursor takes the item off on any page
// (FUN_00560420), the stash's too; a put on a free spot adds, but not in
// the stash (FUN_00560200); a scroll onto a tome adds 1 to the tome's
// skill (FUN_0055ef20 -> FUN_0055c070), from the hand or off the ground
// (FUN_00560020); the View carries the counts.
// Needs the data; SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <tome_count.hpp>
#include <world.hpp>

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

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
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

    std::printf("ok: tome counts follow the moves (join, lifts, puts, a scroll into a tome, a pickup)\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_tome_count_world: %s\n", error.what());
    return 1;
}
