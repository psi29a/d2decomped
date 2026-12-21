// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A summon cast in town through World::apply: FUN_0056f640 refuses a skill
// in town only when its InTown flag (Skills +5 bit 0) is clear, so Summon
// Spirit Wolf (InTown 1) comes out in the Rogue Encampment, and Raise
// Skeleton (InTown 0) starts nothing there.
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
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
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>

using namespace d2d::game;

namespace {

constexpr std::uint32_t kTickMs = 40;

// The pets a level-30 Druid has 5 s after casting `name` at level 5 in `level_id`.
std::size_t pets_after_cast(const GameData& data, const char* name, int level_id) {
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kDruid, "Headless", false, true, rng);
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    character.stats.values[d2d::d2s::kLevel] = 30;
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(level_id);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    world->fight.skill_level = [](int) { return 5; };
    world->fight.skill_base = world->fight.skill_level;
    std::uint32_t now = 100000;
    world->tick({}, now, now - kTickMs);   // a level's first tick fills in its rooms' walk flags
    now += kTickMs;
    auto* actor = world->actor;
    actor->character.stats.values[d2d::d2s::kMaxMana] = actor->character.stats.values[d2d::d2s::kMana] = std::int64_t(500) << 8;
    world->apply(cmd::UseSkill{ data.skills.by_name.at(name), actor->player.x + 3, actor->player.y, -1, true }, now);
    for (int tick = 1; tick <= 125; ++tick) world->tick({}, now + std::uint32_t(tick) * kTickMs, now + std::uint32_t(tick - 1) * kTickMs);
    return actor->pets.size();
}

}   // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    using d2d::rules::level_ids::kBloodMoor;
    using d2d::rules::level_ids::kRogueEncampment;
    assert(data->skills.get(data->skills.by_name.at("Summon Spirit Wolf"))->in_town);
    assert(!data->skills.get(data->skills.by_name.at("Raise Skeleton"))->in_town);
    const std::size_t wolves_out = pets_after_cast(*data, "Summon Spirit Wolf", kBloodMoor);
    const std::size_t wolves_in = pets_after_cast(*data, "Summon Spirit Wolf", kRogueEncampment);
    const std::size_t skeletons_in = pets_after_cast(*data, "Raise Skeleton", kRogueEncampment);
    std::printf("Spirit Wolf: %zu in the Blood Moor, %zu in town; Raise Skeleton in town: %zu\n", wolves_out, wolves_in, skeletons_in);
    assert(wolves_out == 1 && wolves_in == 1 && skeletons_in == 0);
    std::printf("OK: an InTown summon is cast in town\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
