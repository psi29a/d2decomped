// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Blade Fury's channel (srvstfunc 26 FUN_005d69d0, do 48 FUN_005d68a0) through the real casts and ticks: state 0xc for
// 21 frames, a blade every prgcalc1 (5) frames, each costing its mana as it's thrown (usemanaondo). A held press makes
// the state last 7 frames more and hurries nothing.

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
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kBladeFury = 266;

struct Rig {
    const GameData& data;
    d2d::rules::Rng rng{ 7 };
    Character character;
    std::unique_ptr<World> world;
    Level open;
    std::uint32_t now = 1000 * kTickMs;

    explicit Rig(const GameData& game_data) : data(game_data) {
        auto made = new_character(data, 6, "Headless", false, true, rng);
        character.character_class = 6;
        character.name = "Headless";
        character.header = std::move(made.header);
        character.stats = std::move(made.stats);
        character.items = std::move(made.items);
        character.panel = panel_stats(data, character.header, character.items, character.stats);
        world = std::make_unique<World>(&data, -1, -1);
        world->enter(character);
        open = *data.level(d2d::rules::level_ids::kBloodMoor);
        std::ranges::fill(open.walk, std::uint16_t(0));
        world->level = &open;
        world->fight.enter(&open);
        world->fight.skill_level = [](int) { return 1; };
        world->fight.skill_base = world->fight.skill_level;
        world->tick({}, now, now - kTickMs);
        now += kTickMs;
        world->actor->character.stats.values[d2d::d2s::kMaxMana] = std::int64_t(200) << 8;
        world->actor->character.stats.values[d2d::d2s::kMana] = std::int64_t(200) << 8;
    }
    [[nodiscard]] std::int64_t mana() const { return world->actor->character.stats.values[d2d::d2s::kMana]; }
    [[nodiscard]] int blades() const {
        const auto mine = [](const Missile& missile) { return missile.skill == kBladeFury; };
        return int(std::ranges::count_if(world->fight.missiles, mine) + std::ranges::count_if(world->fight.pending, mine));   // pending: made this frame
    }
    bool cast() {
        const auto* actor = world->actor;
        return world->fight.cast_missile(kBladeFury, actor->player.x + 3, actor->player.y, now);
    }
    void step() { now += kTickMs; world->tick({}, now, now - kTickMs); }
    // A blade thrown on the tick just run.
    [[nodiscard]] bool threw() const {
        const auto mine = [&](const Missile& missile) { return missile.skill == kBladeFury && missile.born == now; };
        return std::ranges::any_of(world->fight.missiles, mine) || std::ranges::any_of(world->fight.pending, mine);
    }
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
    const auto& fury = *data->skills.get(kBladeFury);
    const std::int64_t cost = d2d::rules::mana_cost(fury, 1);
    assert(cost > 0 && fury.srvdofunc == d2d::rules::ServerDoFunction::kBladeFury);

    // The ticks a blade leaves on, from the cast; `held` presses again every tick.
    const auto thrown = [&](bool held, int ticks) {
        Rig rig(*data);
        const auto start = rig.now;
        const auto before = rig.mana();
        const bool started = rig.cast();
        assert(started && rig.mana() == before);                      // nothing paid at the start
        std::vector<int> ticks_thrown;
        auto had = before;
        for (int tick = 0; tick < ticks && rig.world->actor->pmode >= 0; ++tick) {
            rig.step();
            if (held && rig.world->actor->channel == kBladeFury) static_cast<void>(rig.cast());
            if (rig.threw()) ticks_thrown.push_back(int((rig.now - start) / kTickMs));
            for (const auto& blade : rig.world->fight.missiles)      // drawn as the client's, 15 pixels up (FUN_004f25a0)
                assert(blade.skill != kBladeFury || (blade.look && blade.look->name == "bladefragment2" && blade.motion.position == std::array<std::int32_t, 3>{ 0, 0, 15 }));
            // A blade's mana goes as it's thrown, and on no other tick (which only regenerate).
            assert(rig.threw() ? had - rig.mana() > cost / 2 && had - rig.mana() <= cost : rig.mana() >= had);
            had = rig.mana();
        }
        assert(held || rig.world->actor->pmode < 0);
        return ticks_thrown;
    };
    const auto once = thrown(false, 200);
    assert(once.size() >= 2 && once.back() < 21);
    for (std::size_t i = 1; i < once.size(); ++i) assert(once[i] - once[i - 1] == 5);
    const auto held = thrown(true, 60);
    assert(held.front() == once.front() && held.back() > 50);
    for (std::size_t i = 1; i < held.size(); ++i) assert(held[i] - held[i - 1] == 5);
    // Short of the mana, no do runs (FUN_0056f7f0): no blade, and the channel's over.
    {
        Rig rig(*data);
        const bool started = rig.cast();
        assert(started);
        while (!rig.threw()) rig.step();
        rig.world->actor->character.stats.values[d2d::d2s::kMana] = 0;
        rig.world->actor->character.stats.values[d2d::d2s::kMaxMana] = 0;
        for (int tick = 0; tick < 12; ++tick) { rig.step(); assert(!rig.threw()); }
        assert(rig.world->actor->channel != kBladeFury);
    }
    std::printf("OK: Blade Fury throws every 5 frames: %zu let go, %zu held for 60\n", once.size(), held.size());
    return 0;
} catch (const std::exception& error) {
    std::printf("test_blade_fury: %s\n", error.what());
    return 1;
}
