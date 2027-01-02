// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What the merc wears reaches the client: World::view carries it, so the
// Hireling screen's slots show an item once given (cmd::MercItem, 0x61), and
// the view codec keeps it for a joined game (this part needs the game data).

#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <level.hpp>
#include <replication.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    {
        d2d::test::TestData test;
        World world(&test.data, -1, -1);
        Level open;
        open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        open.walk.assign(80 * 80, 0);
        world.level = &open;
        world.fight.enter(&open);
        assert(world.view().merc_items.empty());
        d2d::d2s::Item cap;
        cap.id = 7;
        cap.code = "cap";
        cap.location = d2d::d2s::item_location::kEquipped;
        cap.slot = d2d::d2s::body_location::kHead;
        world.actor->character.merc_items.push_back(std::move(cap));
        const auto view = world.view();
        assert(view.merc_items.size() == 1 && view.merc_items[0].id == 7 && view.merc_items[0].slot == d2d::d2s::body_location::kHead);
    }
    std::puts("OK: the view has what the merc wears");

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP the rest: no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);
    d2d::rules::Rng rng{ 7 };
    auto seed = rng;
    auto helm = d2d::rules::generate_item(data->rules, "cap", 1, 2, rng, &seed);
    helm.id = 9;
    helm.location = d2d::d2s::item_location::kEquipped;
    helm.slot = d2d::d2s::body_location::kHead;
    View sent;
    sent.level = &data->town;
    sent.has_character = true;
    sent.header = new_character(*data, d2d::d2s::kSorceress, "Hirer", false, true, rng).header;
    sent.merc_items.push_back(std::move(helm));
    ViewEncoder encoder;
    View received;
    const auto worn = encode_view(*data, sent, encoder);
    const bool worn_read = apply_view(*data, worn, received);
    assert(worn_read);
    assert(received.items.empty() && received.merc_items.size() == 1);
    assert(received.merc_items[0].id == 9 && received.merc_items[0].code == "cap" && received.merc_items[0].slot == d2d::d2s::body_location::kHead);
    sent.merc_items.clear();                                  // taken off again
    const auto bare = encode_view(*data, sent, encoder);
    const bool bare_read = apply_view(*data, bare, received);
    assert(bare_read);
    assert(received.merc_items.empty());
    std::puts("OK: it crosses the view codec");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
