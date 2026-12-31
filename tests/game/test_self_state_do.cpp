// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The self state do (FUN_005c9480) as game.exe ran it (tools/emu/self_state_do.py): through Fight::start_state on
// the real rows, how long the state lasts and what it adds to the player's stats (Fight::update_fighters).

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
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

using namespace d2d::game;

namespace {

constexpr int kFadeStat = 181;

struct Stat { int stat = 0, value = 0; };
struct Case { int skill, level, frames; std::array<Stat, 8> stats; };

constexpr Case kCases[] = {
#include "../self_state_do_cases.inc"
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
    auto& actor = *world.actor;
    const std::uint32_t now = 1000 * kTickMs;
    int failed = 0;
    for (const auto& want : kCases) {
        const auto* skill = data->skills.get(want.skill);
        assert(skill && skill->srvdofunc == d2d::rules::ServerDoFunction::kSelfState);
        const int id = want.skill, level = want.level;
        fight.skill_level = [id, level](int asked) { return asked == id ? level : 0; };
        fight.skill_base = fight.skill_level;
        actor.self_states.clear();
        fight.update_fighters(now);
        const auto before = actor.psum;
        const bool started = fight.start_state(*skill, level, now);
        assert(started && actor.self_states.size() == 1);
        const auto& state = actor.self_states.front();
        const int frames = state.until == ~0u ? 0 : int((state.until - now) / kTickMs);
        const std::uint32_t until = want.frames == 0 ? ~0u : now + std::uint32_t(want.frames) * kTickMs;
        fight.update_fighters(now);
        std::array<int, d2d::rules::StatSum{}.size()> want_sum{};
        bool fade = false;
        for (const auto& [stat, value] : want.stats) {
            if (stat == kFadeStat) fade = value != 0;           // d2d keeps it as the state's name (GameData::fade_states)
            else if (value != 0) want_sum[std::size_t(stat)] = value;
        }
        bool ok = state.until == until && fade == std::ranges::contains(data->fade_states, skill->aurastate);
        for (std::size_t stat = 0; stat < want_sum.size(); ++stat) {
            const auto added = actor.psum[stat] - before[stat];
            if (added == want_sum[stat]) continue;
            ok = false;
            if (failed < 8) std::printf("skill %d level %d stat %zu: %d, game.exe %d\n", id, level, stat, int(added), want_sum[stat]);
        }
        if (!ok) {
            if (failed++ < 8) std::printf("skill %d level %d: %d frames, game.exe %d\n", id, level, frames, want.frames);
        }
    }
    if (failed) { std::printf("%d of %zu differ\n", failed, std::size(kCases)); return 1; }
    std::printf("OK: %zu self state casts as game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
