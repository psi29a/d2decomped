// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charged Bolt's do (FUN_005c9300) and Inferno's (FUN_005c8ca0) as game.exe ran them
// (tools/emu/skill_do_bolts.py): through Fight::fire and Fight::breath_do on the real rows, the missiles each
// do makes, their row, the bolts' indices and how long a flame lasts.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>

using namespace d2d::game;

namespace {

struct Case { int skill, level, count; const char* missile; int frames; };

constexpr Case kCases[] = {
#include "../skill_do_bolts_cases.inc"
};

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    Character character;
    const auto made = new_character(*data, 1, "Headless", false, true, rng);
    character.character_class = 1;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world{ &*data, -1, -1 };
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    std::uint32_t now = 1000 * kTickMs;
    int failed = 0;
    for (const auto& want : kCases) {
        const auto* skill = data->skills.get(want.skill);
        assert(skill);
        const int level = want.level;
        fight.skill_level = [level](int) { return level; };
        fight.skill_base = fight.skill_level;
        world.actor->cast_x = world.actor->player.x + 3;
        world.actor->cast_y = world.actor->player.y;
        const auto* info = &data->missiles.at(want.missile);
        fight.pending.clear();
        now += kTickMs;
        if (skill->srvdofunc == d2d::rules::ServerDoFunction::kScatteredBolts) {
            auto caster = fight.player_caster(skill->id);
            fight.fire(*skill, now, caster);
            bool ok = int(fight.pending.size()) == want.count;
            for (std::size_t k = 0; ok && k < fight.pending.size(); ++k)
                ok = fight.pending[k].info == info && fight.pending[k].bolt == int(k);
            if (!ok) { std::printf("skill %d level %d: %zu bolts, game.exe %d\n", want.skill, level, fight.pending.size(), want.count); ++failed; }
        } else {
            world.actor->channel_armed = false;
            fight.breath_do(*skill, now);   // the first do only arms
            const bool armed = fight.pending.empty() && world.actor->channel_armed;
            fight.breath_do(*skill, now);
            const bool one = fight.pending.size() == std::size_t(want.count) && fight.pending[0].info == info;
            const int frames = one ? int((fight.pending[0].dies - fight.pending[0].born) / kTickMs) : -1;
            if (!armed || !one || frames != want.frames) {
                std::printf("skill %d level %d: %d frames, game.exe %d (armed %d)\n", want.skill, level, frames, want.frames, int(armed));
                ++failed;
            }
        }
    }
    if (failed) return 1;
    std::printf("OK: %zu do 17 / do 19 cases as game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
