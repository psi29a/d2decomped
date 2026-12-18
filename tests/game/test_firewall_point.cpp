// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A fire wall (srvdofunc 24, FUN_005c9ea0: CountessFirewall) is laid at its point as it fires: the target unit's spot
// then (FUN_00553540, FUN_0045adf0 / FUN_0045ae20, 0x5c9f01..0x5c9f1f), not where it stood when the cast began. A
// target that moves during the cast gets the makers on its new spot. Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    const int caster_row = data->monsters.row("summoner");
    assert(caster_row >= 0);
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    // A cast of `skill` begun with the target at the cast point, fired with it at (12.3, 10.5): the missiles' start.
    const auto wall = [&](const char* skill, bool chased, bool target_alive) {
        Level here;
        here.id = d2d::rules::level_ids::kArcaneSanctuary;
        here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        here.walk.assign(80 * 80, 0);
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> player{};
        d2d::rules::Rng rng{ 7 };
        std::vector<Monster> pack{ make_monster(*data, caster_row, 8.3f, 8.7f, rng, 0) };
        auto& caster = pack[0];
        caster.aware = true;
        caster.skill = data->skills.by_name.at(skill);
        caster.skill_x = subtile(10.1f); caster.skill_y = subtile(8.1f);   // where the target stood at the start
        caster.chase = chased ? -2 : -1;                                 // the player's Foe::id
        set_mode(*data, caster, "SC", 0);
        player[0].x = 12.3f; player[0].y = 10.5f;                        // where it is when the wall fires
        player[0].id = -2;
        player[0].alive = target_alive;
        for (std::uint32_t frame = 1; frame <= 100 && shots.empty(); ++frame)
            monster_update(*data, here, caster, player, rng, frame * 40, 0.04f, crowd, shots, pack);
        assert(!shots.empty());
        for (const auto& made : shots) assert(subtile(made.x) == subtile(shots.front().x) && subtile(made.y) == subtile(shots.front().y));
        return std::pair{ subtile(shots.front().x), subtile(shots.front().y) };
    };
    const std::pair moved{ subtile(12.3f), subtile(10.5f) }, start{ subtile(10.1f), subtile(8.1f) };
    assert(wall("CountessFirewall", true, true) == moved);
    assert(wall("VampireFirewall", true, true) == moved);             // the Summoner's and the Vampires' (do 24 too)
    std::puts("OK: a fire wall starts on its target's spot as it fires (CountessFirewall, VampireFirewall)");
    assert(wall("CountessFirewall", true, false) == moved);           // FUN_00553540 keeps a dead target
    std::puts("OK: on a target that died during the cast, its spot");
    assert(wall("CountessFirewall", false, true) == start);           // no target unit: the path's point
    std::puts("OK: with no target unit, the cast's own point");

    // The Countess's own walls at her path's points (countess_think: MonAct::point, FUN_005dead0 with no unit): the
    // point, not her foe (FUN_00553540 finds no unit on the path).
    {
        const int countess_row = data->monsters.row("corruptrogue3");
        assert(countess_row >= 0);
        Level here = *data->level(d2d::rules::level_ids::kBloodMoor);
        std::ranges::fill(here.walk, std::uint16_t(0));
        int room = -1;
        float left = 0, top = 0;
        for (std::size_t index = 0; room < 0; ++index) {
            const auto rect = level_room(here, index);
            assert(rect || index < 4096);
            if (rect && rect->width >= 8 && rect->height >= 8) { room = int(index); left = float(rect->x); top = float(rect->y); }
        }
        const Crowd crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng rng{ 9 };
        std::vector<Monster> pack{ make_monster(*data, countess_row, left + 2.5f, top + 2.5f, rng, 0) };
        auto& countess = pack[0];
        countess.special = 0xd;
        countess.home_x = countess.unit.x; countess.home_y = countess.unit.y;
        const std::pair point{ subtile(left + 4.1f), subtile(top + 2.3f) };
        countess.path = { point };
        countess.aware = true;
        countess.next_act = 40;
        std::array<Foe, 1> player{};
        player[0].x = left + 2.5f; player[0].y = top + 5.5f;            // in her room, in sight, out of melee
        for (std::uint32_t frame = 1; frame <= 200 && shots.empty(); ++frame)
            monster_update(*data, here, countess, player, rng, frame * 40, 0.04f, crowd, shots, pack);
        assert(!shots.empty());
        for (const auto& made : shots) assert((std::pair{ subtile(made.x), subtile(made.y) } == point));
        std::puts("OK: the Countess's own walls go on her path's point, not her foe");
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_firewall_point: %s\n", error.what());
    return 1;
}
