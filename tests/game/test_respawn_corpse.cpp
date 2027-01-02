// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player respawns only once their corpse lies there with their gear: game.exe's death end (FUN_0057fca0) makes the
// corpse (FUN_0057f700 at 0x57fd1c), then sets mode 0x11 (0x57fd8e), the one mode C->S 0x41 is taken in (FUN_0054d750,
// 0x54c107). Needs the game's MPQs (D2_MPQ_DIR, the 1.14d ones with D2_PATCH_INSTALLER).
//  - `R` (C->S 0x41) and `E` (the death has played) in every order of tests/respawn_corpse_cases.inc, tools/emu/
//    respawn_corpse.py's: the corpses and whether the player is up again, as game.exe's. `--orders < cases` prints them;
//  - the same in one tick, for a LAN host's player on their own level and in single player;
//  - a dead player's click on a corpse does nothing, and what they were walking to is forgotten at the respawn.

#include "../case_input.hpp"
#include "../respawn_corpse_cases.inc"

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

Character made_character(const GameData& data) {
    constexpr int kBarbarian = 4;
    d2d::rules::Rng rng(7);
    auto made = new_character(data, kBarbarian, "Headless", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.panel = panel_stats(data, made.header, made.items, made.stats);
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    return character;
}

// A player who has just died in the Blood Moor, one tick into it.
struct Dying {
    std::unique_ptr<World> world;
    const Level* moor = nullptr;
    std::uint32_t now = 1000;
    std::ptrdiff_t gear = 0;

    Dying(const GameData& data, const Character& character, bool split) : world(std::make_unique<World>(&data, -1, -1)), moor(data.level(d2d::rules::level_ids::kBloodMoor)) {
        assert(moor);
        world->enter(character);
        world->arrive(moor, moor->start.first >= 0 ? moor->start.first : float(moor->ds1.width()) / 2, moor->start.second >= 0 ? moor->start.second : float(moor->ds1.height()) / 2, "a test");
        world->split_levels = split;
        gear = worn();
        assert(gear > 0);
    }
    World::Player& player() const { return world->lead(); }
    std::ptrdiff_t worn() const { return std::ranges::count(player().character.items, d2d::d2s::item_location::kEquipped, &d2d::d2s::Item::location); }
    bool in_town() const { return d2d::rules::level_ids::is_town(world->level_of(player())->id); }
    void tick(std::span<const Order> orders = {}) { world->tick(orders, now + kTickMs, now); now += kTickMs; }
    void order(Command command) { const std::vector<Order> orders{ { player().id, std::move(command) } }; tick(orders); }
    void die() {
        player().character.stats.values[d2d::d2s::kLife] = 0;
        world->fight.set_pmode(kModeDT, now);
        tick();
        assert(player().pmode == kModeDT && player().last_pmode == kModeDT);
    }
    // To the tick before the one the death ends in.
    void play_out() { while (now + kTickMs < player().pmode_until) tick(); assert(player().pmode == kModeDT); }
};

struct After { int corpses = 0, up = 0; };

// The steps in order; an `E` with an `R` right after it goes in one tick when `together`.
After steps(const GameData& data, const Character& character, std::string_view order, bool split, bool together) {
    Dying dying(data, character, split);
    dying.die();
    for (std::size_t at = 0; at < order.size(); ++at) {
        if (order[at] == 'E') {
            if (dying.player().pmode == kModeDT) dying.play_out();
            const bool both = together && at + 1 < order.size() && order[at + 1] == 'R';
            if (both) { dying.order(cmd::Resurrect{}); ++at; }
            else dying.tick();
        } else {
            dying.order(cmd::Resurrect{});
        }
    }
    const bool risen = !dying.world->fight.dead() && dying.player().pmode != kModeDT && dying.player().pmode != kModeDD;
    const auto& corpses = dying.player().corpses;
    // The gear is in one place: on the player with no corpse, else on it.
    const std::ptrdiff_t on_corpse = corpses.empty() ? 0 : std::ptrdiff_t(corpses.front().items.size());
    if (dying.worn() + on_corpse != dying.gear || (!corpses.empty() && dying.worn() != 0)) throw std::runtime_error("the gear isn't all on the corpse: " + std::string(order));
    if (risen != dying.in_town()) throw std::runtime_error("up again and not in town, or dead there: " + std::string(order));
    return { int(corpses.size()), risen ? 1 : 0 };
}

bool order_ok(std::string_view order) {
    return !order.empty() && order.size() <= 6 && std::ranges::all_of(order, [](char step) { return step == 'E' || step == 'R'; }) && std::ranges::count(order, 'E') <= 1;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "" : argv[1];
    if (argc > 2 || (!mode.empty() && mode != "--orders")) { std::fprintf(stderr, "usage: test_respawn_corpse [--orders < cases]\n"); return 2; }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto character = made_character(*data);

    if (mode == "--orders") {
        std::string order;
        int count = 0;
        while (d2d::test::read_case(std::cin, order)) {
            if (!order_ok(order)) throw std::invalid_argument("not steps: " + order);
            const After after = steps(*data, character, order, false, true);
            std::printf("%s | %d %d\n", order.c_str(), after.corpses, after.up);
            ++count;
        }
        if (count == 0) throw std::runtime_error("no case on stdin");
        return 0;
    }

    int differ = 0;
    for (const auto& row : kRespawnCorpseCases)
        for (const bool split : { false, true })
            for (const bool together : { false, true }) {
                const After after = steps(*data, character, row.order, split, together);
                if (after.corpses == row.corpses && after.up == row.up) continue;
                ++differ;
                std::fprintf(stderr, "differs: %s split %d together %d: game %d %d, d2d %d %d\n", row.order, int(split), int(together), row.corpses, row.up, after.corpses, after.up);
            }
    assert(differ == 0);
    std::printf("OK: every order of the death's end and Resurrect: up again only with the corpse made, the gear on it\n");

    // A corpse of the player's from before, where their town's start is on its own level's map: walked to as they die, it
    // isn't taken by getting up in town (a level of one's own: the turn is still the moor's then). Nor is one clicked dead.
    for (const bool split : { false, true }) {
        Dying dying(*data, character, split);
        auto& player = dying.player();
        const auto [town_x, town_y] = data->town.nearest_free(data->town.start.first, data->town.start.second);
        auto& old = player.corpses.emplace_back();
        old.level = dying.moor; old.x = town_x; old.y = town_y;
        old.items.push_back({ .code = "cap", .location = d2d::d2s::item_location::kEquipped, .slot = 1 });
        player.take_corpse = 0;
        player.take_portal = 0;
        dying.die();
        dying.play_out();
        dying.tick();
        assert(player.pmode == kModeDD && player.corpses.size() == 2);
        dying.order(cmd::Resurrect{});
        assert(dying.in_town() && player.corpses.size() == 2 && dying.worn() == 0);
        assert(player.take_corpse == -1 && player.take_portal == -1 && !player.player.walking && player.player.path.empty());

        Dying clicked(*data, character, split);
        clicked.die();
        clicked.play_out();
        clicked.tick();
        assert(clicked.player().corpses.size() == 1);
        clicked.order(cmd::Interact{ -3000 });
        assert(clicked.player().take_corpse == -1 && clicked.player().corpses.size() == 1 && clicked.worn() == 0);
    }
    std::printf("OK: a corpse clicked while dead, or walked to before, isn't taken by the respawn\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_respawn_corpse: %s\n", error.what());
    return 1;
}
