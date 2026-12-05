// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A skill missile flies at the point it was sent (Fight::launch's aim_at), through the REAL casts and
// World ticks: every caller of FUN_0059fa30 passes a target, and with none missile_fly takes the start
// plus (1, 1) (3828b968d), straight down the screen. Cast east: Arctic Blast's flames (do 19,
// FUN_005c8ca0, from breath_do) and Molten Boulder's boulder (hit 48's HitSubMissile1 at the
// point the emerge was sent, FUN_005ac550's row) stay on the caster's row and move east.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

// Casts `name` 3 cells east of a level-5 druid on an open Blood Moor and runs 40 frames. Returns how
// many of `row`'s missiles it saw; each sighting must be on the caster's subtile row and east of it.
int flown_east(const GameData& data, std::string_view name, std::string_view row) {
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, 5, "Headless", false, true, rng);
    character.character_class = 5;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    world->fight.skill_level = [](int) { return 5; };
    world->fight.skill_base = world->fight.skill_level;
    std::uint32_t now = 1000 * kTickMs;
    world->tick({}, now, now - kTickMs);
    now += kTickMs;
    world->actor->character.stats.values[d2d::d2s::kMaxMana] = std::int64_t(100000) << 8;
    world->actor->character.stats.values[d2d::d2s::kMana] = std::int64_t(50000) << 8;
    const float from_x = world->actor->player.x, from_y = world->actor->player.y;
    const int skill = int(data.skills.by_name.at(std::string(name)));
    world->apply(cmd::UseSkill{ .skill = skill, .x = from_x + 3, .y = from_y }, now);
    int seen = 0;
    for (int frame = 0; frame < 40; ++frame) {
        now += kTickMs;
        world->tick({}, now, now - kTickMs);
        for (const auto& missile : world->fight.missiles) {
            if (!missile.info || missile.info->name != row) continue;
            ++seen;
            assert(std::floor(missile.y * 5) == std::floor(from_y * 5));   // its row: not (1, 1) a frame
            assert(missile.x >= from_x - 0.2f);
        }
    }
    return seen;
}

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    assert(flown_east(*data, "Arctic Blast", "arcticblast1") > 0);
    assert(flown_east(*data, "Molten Boulder", "moltenboulder") > 0);
    std::printf("OK: Arctic Blast and Molten Boulder fly at the point they're sent\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
