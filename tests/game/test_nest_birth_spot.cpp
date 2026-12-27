// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where a Nest's young come out: round the caster's own spot plus its MonStats spawnx / spawny (FUN_005cbd10 ->
// FUN_0056e620 -> FUN_0063ea70), not the point its think cast Nest at (Blood Raven's, a vile mother's).
// The cases are game.exe's answers (tools/emu/monsk_nest.py); the real monster_update on made-up rows.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct NestCase { int x, y, aim_x, aim_y, spawn_x, spawn_y, spot_x, spot_y; };

#include "../nest_birth_cases.inc"

constexpr int kNestSkill = 167;
constexpr int kMotherRow = 0x12a;
constexpr int kRowLimit = 0x200;
constexpr int kOrigin = 40;                                        // subtiles, mid-level

// A subtile's centre in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// One think of an `ai_name` monster with Nest (spawnx / spawny off the case), its target 10 subtiles east; true when it
// cast, `spot` then where its young will be spawned round and `mark` the spot stamped.
bool lay(const std::string& ai_name, const NestCase& nest, std::uint32_t seed, std::pair<int, int>& spot, std::pair<int, int>& mark) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
    data.mon_bin[kMotherRow] = kMotherRow;
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);
    fixture.skill(kNestSkill, "Nest").srvdofunc = d2d::rules::ServerDoFunction::kNest;
    data.mon_seqs["SQ"] = { { "S1", 0, 1 } };
    auto& type = fixture.monster(kMotherRow, "mother1");
    type.ai_name = ai_name;
    type.size = 3;
    type.can_walk = true;
    type.velocity = 4;
    type.spawn = "young1";
    type.spawn_x = nest.spawn_x;
    type.spawn_y = nest.spawn_y;
    type.skill[0] = "Nest";
    type.sk_mode[0] = "SQ";
    type.diff[0].aidist = 40;
    type.diff[0].aip = { 10, 5, 100, 100, 0, 0, 15, 0 };
    fixture.monster(kMotherRow + 1, "young1").ai_name = "VileDog";

    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level.walk.assign(80 * 80, 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 16, .height = 16 });
    d2d::rules::Rng spawn{ 0x5eed }, game_rng{ seed };
    const Crowd crowd;
    std::vector<Missile> shots;
    std::vector<Monster> pack;
    pack.push_back(make_monster(data, kMotherRow, centre(kOrigin), centre(kOrigin), spawn, 0));
    pack[0].id = 1;
    pack[0].aware = true;
    pack[0].seed = d2d::rules::Rng{ seed };
    if (ai_name == "BloodRaven") pack[0].ai_state = 200;                // past every raise roll
    std::array<Foe, 1> foes{};
    foes[0].x = centre(kOrigin + 10);
    foes[0].y = centre(kOrigin);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
    if (pack[0].skill != kNestSkill) return false;
    spot = { pack[0].skill_x, pack[0].skill_y };
    mark = { int(pack[0].landing_mark.x * 5), int(pack[0].landing_mark.y * 5) };
    return true;
}

}  // namespace

int main() try {
    for (const auto& ai_name : { std::string("BloodRaven"), std::string("VileMother") }) {
        std::ptrdiff_t cast = 0;
        for (std::size_t index = 0; index < std::size(kNestCases); ++index) {
            const auto& nest = kNestCases[index];
            std::pair<int, int> spot, mark;
            if (!lay(ai_name, nest, std::uint32_t(index) + 1, spot, mark)) continue;
            ++cast;
            const std::pair<int, int> want{ kOrigin + nest.spot_x - nest.x, kOrigin + nest.spot_y - nest.y };
            if (spot != want) {
                std::printf("%s case %zu: spot (%d, %d), game.exe's (%d, %d)\n", ai_name.c_str(), index, spot.first, spot.second, want.first, want.second);
                return 1;
            }
            // The vile mother's lay stamps the spot (FUN_005cbd10).
            if (ai_name == "VileMother") assert(mark == want);
        }
        std::printf("%s: %td of %zu cases cast Nest\n", ai_name.c_str(), cast, std::size(kNestCases));
        assert(cast > 0);
    }
    std::puts("OK: a Nest's young come out round the caster's spot plus spawnx / spawny");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_nest_birth_spot: %s\n", error.what());
    return 1;
}
