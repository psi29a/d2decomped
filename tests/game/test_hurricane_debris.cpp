// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Hurricane's debris through the REAL Fight and World ticks (Fight::hurricane_debris, states.cpp): the
// client's state func 90 (FUN_004f1c80) makes cltcalc1 x 3 of FUN_004f1a30 a frame round the druid, each a
// draw of its client seed & 7 for one of 8 spots 7 subtiles round its subtile (0x6dbfa8 / 0x6dbfc8), a
// draw % 3 for cltmissileb / c / a (0 / 1 / 2), and a height rand(cltcalc2) (FUN_004da1d0, up); missile do
// 60 (FUN_004d8400) then keeps each going round the druid's subtile as it was. Only sights: no game seed is
// stepped, nothing struck. None in town (FUN_0061ab00). On a joined game the host's state on the player
// (Hero::host_states, its 0xa8 stats 0x15e / 0x15f) makes them as the own one. The client player's seed is
// made with it (FUN_00466200 on S->C 0x59): at the game's start and in each new act.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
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
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Rig {
    const GameData& data;
    d2d::rules::Rng rng{ 7 };
    Character character;
    std::unique_ptr<World> world;
    Level open;
    std::uint32_t now = 1000 * kTickMs;

    Rig(const GameData& game_data, int level_id) : data(game_data) {
        auto made = new_character(data, 5, "Headless", false, true, rng);
        character.character_class = 5;
        character.name = "Headless";
        character.header = made.header;
        character.stats = made.stats;
        character.items = std::move(made.items);
        character.panel = panel_stats(data, character.header, character.items, character.stats);
        world = std::make_unique<World>(&data, -1, -1);
        world->enter(character);
        open = *data.level(level_id);
        std::ranges::fill(open.walk, std::uint16_t(0));
        world->level = &open;
        world->fight.enter(&open);
        world->fight.skill_level = [](int) { return 1; };
        world->fight.skill_base = world->fight.skill_level;
        world->tick({}, now, now - kTickMs);
        now += kTickMs;
    }
    void step() { now += kTickMs; world->tick({}, now, now - kTickMs); }
    [[nodiscard]] std::vector<const Missile*> debris(std::uint32_t born) const {
        std::vector<const Missile*> made;
        for (const auto& missile : world->fight.missiles)
            if (missile.info && missile.info->clt_do == 60 && missile.born == born) made.push_back(&missile);
        return made;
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
    const auto& hurricane = *data->skills.get(int(data->skills.by_name.at("Hurricane")));
    assert(hurricane.clt_missile_abc[0] == "hurricaneswoosh" && hurricane.clt_missile_abc[1] == "hurricanerock" && hurricane.clt_missile_abc[2] == "hurricanetree");
    const int per_frame = d2d::rules::eval_calc(data->skills, hurricane.clt_calc[0], {}, hurricane.id, 1) * 3;
    const int height = d2d::rules::eval_calc(data->skills, hurricane.clt_calc[1], {}, hurricane.id, 1);
    assert(per_frame == 9 && height == 75);

    // Out of town: the first frame's 9 as FUN_004f1a30 draws them from the pinned client seed.
    {
        Rig rig(*data, d2d::rules::level_ids::kBloodMoor);
        auto& unit = rig.world->actor->player;
        unit.client_seed = d2d::rules::Rng{ 0x1234 };
        unit.client_seeded = true;
        d2d::rules::Rng expect = unit.client_seed;
        const auto game_seed = rig.world->fight.spawning.game;
        assert(rig.world->fight.start_state(hurricane, 1, rig.now));
        rig.step();
        const auto made = rig.debris(rig.now);
        assert(int(made.size()) == per_frame);
        const int centre_x = int(std::floor(unit.x * 5)), centre_y = int(std::floor(unit.y * 5));
        static constexpr int kRoundX[8] = { 7, 5, 0, -5, -7, -5, 0, 5 }, kRoundY[8] = { 0, 5, 7, 5, 0, -5, -7, -5 };
        static constexpr std::size_t kRow[3] = { 1, 2, 0 };            // % 3: b, c, a
        for (const auto* piece : made) {
            const auto spot = std::size_t(expect(8));
            const std::size_t row = kRow[std::size_t(expect(3))];
            const int height_drawn = expect(height);
            assert(piece->info->name == hurricane.clt_missile_abc[row]);
            assert(int(std::floor(piece->x * 5)) == centre_x + kRoundX[spot] && int(std::floor(piece->y * 5)) == centre_y + kRoundY[spot]);
            assert(piece->motion_z == -height_drawn && piece->visual_only && !piece->seed);
        }
        assert(rig.world->fight.spawning.game.low == game_seed.low && rig.world->fight.spawning.game.high == game_seed.high);   // no game draw
        // Going round: 8 frames on, each first-frame piece still stands within 3 subtiles of the 7-subtile circle
        // (a straight flight at hurricanerock's 18 would be 7.5 subtiles out of it by then).
        const auto first = rig.now;
        for (int frame = 0; frame < 8; ++frame) rig.step();
        int round = 0;
        for (const auto* piece : rig.debris(first)) {
            const float apart = std::hypot(std::floor(piece->x * 5) - float(centre_x), std::floor(piece->y * 5) - float(centre_y));
            std::printf("  %s %.2f subtiles out\n", piece->info->name.c_str(), apart);
            assert(apart > 4 && apart < 10);
            ++round;
        }
        assert(round > 0);
        std::printf("out of town: %d debris a frame, still round the druid 8 frames on\n", per_frame);
    }
    // In town: none (FUN_0061ab00).
    {
        Rig rig(*data, d2d::rules::level_ids::kRogueEncampment);
        rig.world->fight.start_state(hurricane, 1, rig.now);
        rig.step();
        assert(std::ranges::none_of(rig.world->fight.missiles, [](const Missile& missile) { return missile.info && missile.info->clt_do == 60; }));
    }
    // A joined game: no state of the player's own, the host's makes them.
    {
        Rig rig(*data, d2d::rules::level_ids::kBloodMoor);
        assert(rig.world->actor->player.client_seeded);                  // made with the game's start
        rig.world->actor->host_states.emplace_back("hurricane", Fight::SelfState{ .skill = hurricane.id, .level = 1 });
        rig.step();
        assert(int(rig.debris(rig.now).size()) == per_frame);
        rig.world->actor->host_states.clear();
        rig.step();
        assert(rig.debris(rig.now).empty());
        rig.world->actor->host_states.emplace_back("hurricane", Fight::SelfState{ .skill = hurricane.id, .level = 1 });
        rig.world->enter(rig.character);                                 // left for a game of its own: the host's gone with it
        assert(rig.world->actor->host_states.empty());
        std::printf("joined: the host's state makes them\n");
    }
    // A new act: the client player made anew, its seed from its new room.
    {
        Rig rig(*data, d2d::rules::level_ids::kBloodMoor);
        auto& unit = rig.world->actor->player;
        unit.client_seed = d2d::rules::Rng{ 0x1234 };
        const auto pinned = unit.client_seed;
        const auto* lut = data->level(d2d::rules::level_ids::kLutGholein);
        assert(lut);
        rig.world->arrive(lut, float(lut->start.first), float(lut->start.second), "a test");
        assert(unit.client_seeded && (unit.client_seed.low != pinned.low || unit.client_seed.high != pinned.high));
        const auto kept = unit.client_seed;
        constexpr int kRockyWaste = 41;                                  // Levels.txt: act 2, outside Lut Gholein
        rig.world->arrive(data->level(kRockyWaste), 20, 20, "a test");  // the same act: kept
        assert(unit.client_seed.low == kept.low && unit.client_seed.high == kept.high);
        std::printf("a new act makes the client player's seed anew, a level of the same act keeps it\n");
    }
    // Split levels (a player going alone, World::go_alone): the same.
    {
        Rig rig(*data, d2d::rules::level_ids::kBloodMoor);
        rig.world->split_levels = true;
        auto& unit = rig.world->actor->player;
        unit.client_seed = d2d::rules::Rng{ 0x1234 };
        const auto pinned = unit.client_seed;
        const auto* lut = data->level(d2d::rules::level_ids::kLutGholein);
        rig.world->arrive(lut, float(lut->start.first), float(lut->start.second), "a test");
        rig.step();
        assert(unit.client_seeded && (unit.client_seed.low != pinned.low || unit.client_seed.high != pinned.high));
        std::printf("split levels: a new act makes it anew too\n");
    }
    std::printf("OK: Hurricane's debris\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
