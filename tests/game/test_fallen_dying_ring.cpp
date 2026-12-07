// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Fallen's dying scan (FUN_005f02c0 0x5f02fd..0x5f03d6) reads, in each room of its own room's near list, only the
// four units last to start dying there (room +0x38, FUN_0061afa0, filled by DT's start FUN_005a6ff0), one still in DT
// within 15 (FUN_005dc530). With a fifth death in the room the first is off the ring, so a Fallen beside it doesn't
// see it. Needs the game data (a Blood Moor room).

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <functional>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    Level here = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(here.walk, std::uint16_t(0));
    const int fallen_row = data->monsters.row("fallen1"), zombie_row = data->monsters.row("zombie1");
    assert(fallen_row >= 0 && zombie_row >= 0);
    // A room big enough for the Fallen, one dying at its side and four more beyond 15 subtiles, all in it.
    int room = -1;
    float left = 0, top = 0;
    for (std::size_t index = 0; room < 0; ++index) {
        const auto rect = level_room(here, index);
        assert(rect || index < 4096);
        if (rect && rect->width >= 8 && rect->height >= 8) { room = int(index); left = float(rect->x); top = float(rect->y); }
    }
    const float fallen_x = left + 1.5f, fallen_y = top + 1.5f;
    // The Fallen's ai state after its first think, with `deaths` units started dying in turn: the first at its side,
    // the rest at the room's far corner.
    const auto state_after = [&](int deaths) {
        d2d::rules::Rng rng{ 5 };
        std::vector<Monster> pack{ make_monster(*data, fallen_row, fallen_x, fallen_y, rng, 0) };
        pack[0].id = 1;
        Spawning spawning;                                             // the rooms' rings, as Fight::world keeps them
        spawning.each_unit = [&](const std::function<void(const Level&, const Monster&)>& visit) {
            for (const auto& unit : pack) visit(here, unit);
        };
        for (int k = 0; k < deaths; ++k) {
            const float at_x = k == 0 ? fallen_x + 0.6f : left + 6.5f + 0.3f * float(k), at_y = k == 0 ? fallen_y : top + 6.5f;
            auto& dying = pack.emplace_back(make_monster(*data, zombie_row, at_x, at_y, rng, 0));
            dying.id = 2 + k;
            assert(room_of(here, dying.unit.x, dying.unit.y) == room);
            dying.hit_points = 0;
            set_mode(*data, dying, "DT", 0);
        }
        auto& fallen = pack[0];
        assert(room_of(here, fallen.unit.x, fallen.unit.y) == room);
        fallen.aware = true;
        fallen.next_act = 40;                                          // it thinks on the first frame, while they're in DT
        std::array<Foe, 1> foes{};
        foes[0].x = fallen_x - 5.f; foes[0].y = fallen_y;              // in sight, out of melee
        const Crowd crowd;
        std::vector<Missile> missiles;
        for (std::uint32_t frame = 1; frame <= 200 && fallen.ai_state == 0; ++frame)
            monster_update(*data, here, fallen, foes, rng, frame * 40, 0.04f, crowd, missiles, pack, nullptr, nullptr, nullptr, nullptr, 0, &spawning);
        return fallen.ai_state;
    };
    assert(state_after(4) == 1);                                       // the one at its side is on the ring: it flees
    std::puts("OK: a Fallen sees a dying one among its room's last four deaths");
    assert(state_after(5) == 0);                                       // four deaths since: it's off the ring
    std::puts("OK: a fifth death in the room takes the first off the Fallen's dying scan");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_fallen_dying_ring: %s\n", error.what());
    return 1;
}
