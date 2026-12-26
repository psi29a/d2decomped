// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Client do 2 (blood, FUN_004d33e0): in view it keeps its Range at 0x80 less the step (127 frames), off the screen
// (client px from its top left outside 0..width, 0..height + 0x40) it is taken off; with no view its Range runs out.

#include "../case_input.hpp"

#include <ai/units.hpp>
#include <client_missiles.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr std::uint32_t kNow = 1'000'000;

// One client frame of a blood splash at (x, y) cells, born 5 frames ago with 3 left; `view` null: none given.
Missile frame_at(const GameData::MissileInfo& blood, float x, float y, const ClientView* view) {
    Level level;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(200 * 200, 0);
    std::vector<Missile> laid;
    std::vector<int> undrawn;
    const ClientMissiles client{ level, kNow, laid, undrawn, nullptr, nullptr, view };
    Missile missile;
    missile.info = &blood;
    missile.x = x; missile.y = y;
    missile.born = kNow - 5 * 40;
    missile.dies = kNow + 3 * 40;
    client_missile_do(client, missile);
    return missile;
}

// `CASES`: one line `id left top width height sx sy` (the spot in act subtiles) in; prints `id in|out` as tools/emu/client_blood_view.py does.
int run_cases(const char* path) {
    GameData::MissileInfo blood;
    blood.clt_do = 2; blood.anim_len = 10; blood.anim_speed = 256;
    std::ifstream file(path);
    if (!file) throw std::runtime_error("can't open " + std::string(path));
    std::string id;
    ClientView view;
    int sub_x = 0, sub_y = 0, count = 0;
    while (d2d::test::read_case(file, id, view.left, view.top, view.width, view.height, sub_x, sub_y)) {
        if (++count > d2d::test::kMaxCases) return 1;
        const Missile missile = frame_at(blood, float(sub_x) / 5, float(sub_y) / 5, &view);
        std::printf("%s %s\n", id.c_str(), missile.dies == kNow ? "out" : "in");
    }
    return 0;
}

}  // namespace

// Checks the in-view, off-screen and no-view cases; with a case file, prints d2d's verdicts instead.
int main(int argc, char** argv) try {
    if (argc > 1) return run_cases(argv[1]);
    GameData::MissileInfo blood;
    blood.clt_do = 2; blood.anim_len = 10; blood.anim_speed = 256;
    // (20, 20) is px (0, 1600): the screen 800 x 560 with its top left at (-400, 1300).
    const ClientView screen{ -400, 1300, 800, 560 };
    const Missile kept = frame_at(blood, 20.f, 20.f, &screen);
    assert(kept.dies == kNow + 127 * 40 && !kept.unseen);
    const ClientView edge{ -400, 1600 - 560 - 0x40, 800, 560 };   // px y is exactly height + 0x40 down: still in
    assert(frame_at(blood, 20.f, 20.f, &edge).dies == kNow + 127 * 40);
    const ClientView past{ -400, 1600 - 560 - 0x40 - 1, 800, 560 };   // one px further: off
    assert(frame_at(blood, 20.f, 20.f, &past).dies == kNow && frame_at(blood, 20.f, 20.f, &past).unseen);
    const ClientView above{ -400, 1601, 800, 560 };                  // px y a pixel above the top: off
    assert(frame_at(blood, 20.f, 20.f, &above).dies == kNow);
    const ClientView right{ 1, 1300, 800, 560 };                     // px x a pixel left of the left edge: off
    assert(frame_at(blood, 20.f, 20.f, &right).dies == kNow);
    const ClientView left_out{ -801, 1300, 800, 560 };               // px x one past the width: off
    assert(frame_at(blood, 20.f, 20.f, &left_out).dies == kNow);
    const Missile none = frame_at(blood, 20.f, 20.f, nullptr);
    assert(none.dies == kNow + 3 * 40 && !none.unseen);

    // Flown (missiles_update): there past its Range in view, gone once the screen moves off it; with no screen the Range ends it.
    const auto flown = [&](const ClientView* view, int frames) {
        Level level;
        level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
        level.walk.assign(200 * 200, 0);
        std::vector<Missile> missiles(1);
        missiles[0].info = &blood;
        missiles[0].x = missiles[0].y = 20.f;
        missiles[0].born = kNow;
        missiles[0].dies = kNow + 8 * 40;
        d2d::rules::Rng rng{ 1 };
        for (int frame = 1; frame <= frames; ++frame)
            missiles_update(level, missiles, std::span<Foe>{}, rng, kNow + std::uint32_t(frame) * 40, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                            [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {}, NoOwnerSeed{}, NoLeech{}, NoHeal{}, NoUndrawn{}, nullptr, view);
        return missiles;
    };
    const auto held = flown(&screen, 300), leaving = flown(&past, 1);
    assert(held.size() == 1 && !held[0].unseen);
    assert(leaving.size() == 1 && leaving[0].unseen);                 // not drawn that frame (World::view), off the list the next
    assert(flown(&past, 2).empty());
    assert(flown(nullptr, 7).size() == 1 && flown(nullptr, 9).empty());
    std::puts("OK: blood stays while its spot is on the screen");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
