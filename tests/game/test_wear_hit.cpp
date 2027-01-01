// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Fight::wear against game.exe's FUN_00559e30 (tools/emu/wear_hit.py --emit):
// durability, quantity, the break and the player's seed. A classic game's
// throwing weapons don't wear (0x559e88). Needs the MPQs (D2_MPQ_DIR; the
// 1.14d ones with D2_PATCH_INSTALLER).

#include <cstdint>   // NOLINT(misc-include-cleaner): the cases' own type

#include "wear_hit_cases.inc"

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

// Replays the cases against d2d; skips without the 1.14d MPQs.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    World world(&*data, -1, -1);
    world.enter(character);

    int failures = 0;
    for (const auto& expected : kWearCases) {
        d2d::d2s::Item item{ .code = expected.code };
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = d2d::d2s::body_location::kRightArm;
        item.durability = expected.durability;
        item.max_durability = expected.maximum;
        item.quantity = expected.quantity;
        item.identified = true;
        item.version = expected.version;
        if (expected.indestructible != 0) item.props.push_back({ d2d::d2s::kIndestructible, 0, 1 });
        world.actor->character.items = { std::move(item) };
        world.actor->seed = d2d::rules::Rng{ expected.seed };
        world.fight.game_expansion = expected.expansion != 0;
        world.fight.wear(0, 0);
        const auto& items = world.actor->character.items;
        const auto& seed = world.actor->seed;
        const bool gone = items.empty();
        const int durability = gone ? expected.after : items.front().durability;
        const int quantity = gone ? expected.left : items.front().quantity;
        const int broke = !gone && (items.front().flags & 0x100U) != 0 ? 1 : 0;
        // A spent stack's last one: d2d takes it off (out_of_ammo), game.exe
        // leaves it at 0 for FUN_00580310 to take. Anything else stays, broken or not.
        const auto base = data->rules.item_base.find(expected.code);
        const bool stack = base != data->rules.item_base.end() && base->second.stackable && expected.quantity > 0;
        const bool spent = gone && stack && expected.left == 0 && expected.after == 0;
        if (seed.low == expected.low && seed.high == expected.high
            && (spent || (!gone && durability == expected.after && quantity == expected.left && broke == expected.broke)))
            continue;
        if (++failures <= 30)
            std::printf("differs: %s dur %d/%d qty %d exp %d v%d seed %u: dur %d qty %d broke %d seed %u (game.exe %d %d %d %u)\n",
                        expected.code, expected.durability, expected.maximum, expected.quantity, expected.expansion, expected.version,
                        expected.seed, durability, quantity, broke, seed.low, expected.after, expected.left, expected.broke, expected.low);
    }
    std::printf("%zu cases, %d differences\n", std::size(kWearCases), failures);
    return failures == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("error: %s\n", error.what());
    return 1;
}
