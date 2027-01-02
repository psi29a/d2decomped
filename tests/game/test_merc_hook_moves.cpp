// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The merc's item event hooks follow each of its gear moves (0x61, FUN_0054d430 ->
// FUN_0054d130), not only the tick's: its helm taken off and put back in one batch
// files the helm's key again, newest, so it runs first. Needs the game data; SKIPs
// without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata_load.hpp>
#include <item_events.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <tuple>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);

    constexpr int kHit = d2d::rules::kStatSkillOnHit;
    constexpr int kHelmKey = 3 * 64 + 1, kArmorKey = 5 * 64 + 1;
    d2d::rules::Rng rng(7);
    auto made = new_character(*data, d2d::d2s::kPaladin, "Hooks", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Hooks";
    character.expansion = true;
    character.header = made.header;
    character.header.merc_type = 0;                         // an act 1 rogue: a helm and an armor, no weapon slot asked for
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    for (const auto& [code, slot, key] : { std::tuple{ "cap", d2d::d2s::body_location::kHead, kHelmKey },
                                           std::tuple{ "qui", d2d::d2s::body_location::kTorso, kArmorKey } }) {
        auto& item = character.merc_items.emplace_back();
        item.code = code;
        item.identified = true;
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = slot;
        item.props.push_back({ .stat = kHit, .param = key, .value = 10 });
    }
    World world(&*data, -1, -1);
    world.enter(character);
    auto& actor = *world.actor;
    auto& merc = actor.merc.emplace();
    merc.hit_points = 100;
    actor.merc_st.level = 30;
    actor.merc_st.str = actor.merc_st.dex = 100;
    for (auto& item : actor.character.merc_items) item.flags = 0;   // the requirements pass's marks, not this test's

    const std::array hit{ kHit };
    std::uint32_t now = 1000 * kTickMs;
    world.fight.gear_worn(now);
    const auto filed = world.fight.worn_hooks(true, hit);
    assert((filed == std::vector<d2d::rules::ItemHook>{ { kHit, kArmorKey, 10 }, { kHit, kHelmKey, 10 } }));

    const std::vector<Order> batch{ Order{ actor.id, cmd::MercItem{ d2d::d2s::body_location::kHead } }, Order{ actor.id, cmd::MercItem{ 0 } } };
    world.tick(batch, now + kTickMs, now);
    now += kTickMs;
    const bool back_on = !actor.held && actor.character.merc_items.size() == 2;
    assert(back_on);
    const auto refiled = world.fight.worn_hooks(true, hit);
    assert((refiled == std::vector<d2d::rules::ItemHook>{ { kHit, kHelmKey, 10 }, { kHit, kArmorKey, 10 } }));
    std::puts("OK: the merc's helm off and on in one batch: its hook filed newest");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_hook_moves: %s\n", error.what());
    return 1;
}
