// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A weapon's aura (stat 151) goes with its character: another one enters (World::enter) and nothing shows it in the camp,
// where an aura on the enemies is drawn too. Needs the game's MPQs (D2_MPQ_DIR, the 1.14d ones with D2_PATCH_INSTALLER);
// test_new_game_reset has the rest of the player, on made-up data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

Character made_character(const GameData& data, int cls, const char* name) {
    d2d::rules::Rng rng(7);
    auto made = new_character(data, cls, name, false, true, rng);
    Character character;
    character.character_class = cls;
    character.name = name;
    character.panel = panel_stats(data, made.header, made.items, made.stats);
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    return character;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch_path = patch ? fs::path(patch) : fs::path{};
    auto data = load_game_data(data_dir, patch_path, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const int might = data->skills.by_name.at("Might"), holy_freeze = data->skills.by_name.at("Holy Freeze");
    constexpr int kSorceress = 1, kBarbarian = 4;

    // An aura on the enemies shows on its wearer in town too; Might's aurafilter takes nobody there.
    const auto shows = [&](const World& world, int skill) { return std::ranges::contains(world.view().aura_states, std::string_view(data->skills.get(skill)->aurastate)); };
    auto wearer = made_character(*data, kBarbarian, "Wearer");
    const auto weapon = std::ranges::find_if(wearer.items, [](const d2d::d2s::Item& item) {
        return item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kRightArm; });
    assert(weapon != wearer.items.end());
    weapon->props.push_back({ .stat = d2d::rules::kStatItemAura, .param = might, .value = 17 });
    weapon->props.push_back({ .stat = d2d::rules::kStatItemAura, .param = holy_freeze, .value = 5 });
    const auto second = made_character(*data, kSorceress, "Second");

    auto played = std::make_unique<World>(&*data, -1, -1);
    played->enter(wearer);
    std::uint32_t now = 1000;
    const auto run = [&](World& world, int frames) { for (int frame = 0; frame < frames; ++frame, now += kTickMs) world.tick({}, now + kTickMs, now); };
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor && !shows(*played, holy_freeze));
    played->arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
    run(*played, 60);                                // out of town its events run, each within its perdelay
    assert(!played->fight.dead() && shows(*played, holy_freeze) && shows(*played, might));
    played->enter(second);
    run(*played, 50);                                // in the camp, where no aura pulses (and none was looked at again)
    assert(!shows(*played, holy_freeze) && !shows(*played, might));
    assert(played->lead().gear_auras.empty() && played->lead().gear_aura_events.empty() && played->lead().gear_aura_sources.empty());
    std::printf("OK: a weapon's aura goes with its character: the next one's game starts without it\n");

    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_new_game_player: %s\n", error.what());
    return 1;
}
