// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Meteor's centre on the client: do 9 (FUN_004d39c0) lays the meteor and its tail at age 0, launched back
// across and up so they land as the centre's CltParam1 frames run out, and grows the centre's light to its
// skill's calc1; hit 18 (FUN_004cf9b0) as it goes off lays the explosions on the cross, the white light
// (radius 12, the skill's Range) and the fires on the scatter table. No game data: Meteor's rows typed in.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <motion.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

Level open_level() {
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);          // 80 x 80 subtiles, nothing blocked
    open.walk.assign(80 * 80, 0);
    return open;
}

void update(const Level& level, std::vector<Missile>& missiles, std::uint32_t now_ms) {
    d2d::rules::Rng rng(7);
    std::array<Foe, 1> foes{};
    foes[0].x = foes[0].y = 70.f;
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
}

int subtile(float cells) { return int(std::floor(cells * 5)); }

}  // namespace

int main() try {
    const Level open = open_level();
    GameData::MissileInfo meteor, tail, explode, white, fire;
    meteor.name = "meteor"; meteor.range = 60;
    tail.name = "meteortail"; tail.range = 60;
    explode.name = "meteorexplode"; explode.range = 16; explode.light = 13;
    white.name = "whitelightmissile"; white.range = 10; white.light = 5;
    fire.name = "firemedium"; fire.range = 90; fire.light = 3;
    GameData::MissileInfo centre_row;
    centre_row.name = "meteorcenter"; centre_row.range = 60; centre_row.light = 4; centre_row.always_explode = true;
    centre_row.clt_do = 9; centre_row.clt_hit = 18;
    centre_row.clt_params = { 59, 25, 15, 0, 0 };
    centre_row.clt_hit_pars = { 5, 3, 0 };
    centre_row.clt_sub_info = &meteor; centre_row.clt_sub2_info = &tail;
    centre_row.clt_hit_subs = { &explode, &white, &fire, nullptr };

    d2d::rules::Skill skill;                          // Meteor: Param3 30, Param4 15
    skill.par[2] = 30; skill.par[3] = 15;
    Missile centre;
    centre.info = &centre_row; centre.x = 8.1f; centre.y = 8.3f;    // subtile (40, 41)
    centre.born = 0; centre.dies = 60 * 40; centre.level = 3;
    meteor_centre(centre, skill, 6, 3);
    assert(centre.clt_light_to == 6 && centre.clt_hit_range == 60);
    Missile no_skill = centre;
    meteor_centre(no_skill, skill, 0, 0);
    assert(no_skill.clt_light_to == 1 && no_skill.clt_hit_range == 0);

    // Age 0: the meteor and its tail where the centre stands, 15 x 59 back and 25 x 59 up, landing on frame 59.
    std::vector<Missile> missiles{ centre };
    update(open, missiles, 0);
    assert(missiles.size() == 3);
    for (std::size_t made = 1; made < 3; ++made) {
        const auto& piece = missiles[made];
        assert(piece.info == (made == 1 ? &meteor : &tail) && piece.visual_only && piece.x == centre.x && piece.y == centre.y);
        assert(piece.motion.position == (std::array<std::int32_t, 3>{ -885, 0, 1475 }));
        assert(piece.motion.velocity == (std::array<std::int32_t, 3>{ 15, 0, -25 }));
        const auto landed = d2d::rules::motion_draw(piece.motion, 59);
        assert(landed.x == 0 && landed.y == 0 && landed.z == 0 && d2d::rules::motion_draw(piece.motion, 58).z == -25);
    }
    assert(missiles[0].light == -1);
    assert(missiles[0].frame == -1);                  // the server burst's gate (Fight's hit 14) left for it

    // A player's centre (Fight::launch's `pending`) first updates at age 1: its pieces laid then, born with it.
    Missile late_centre = centre;
    std::vector<Missile> late{ std::move(late_centre) };
    update(open, late, 40);
    assert(late.size() == 3 && late[1].born == 0 && late[2].born == 0 && late[1].dies == 60 * 40);
    update(open, late, 80);
    assert(late.size() == 3);

    // The light: 60 / 6 = every 10th frame (age + 1), up one from the row's 4 while under 6.
    std::vector<Missile> lit{ centre };
    for (std::uint32_t age = 1; age < 30; ++age) {
        update(open, lit, age * 40);
        const int want = age < 9 ? -1 : age < 19 ? 5 : 6;
        assert(lit[0].light == want);
    }

    // Its end (AlwaysExplode): 5 explosions on the cross, the white light, 3 fires on the scatter table.
    std::vector<Missile> end;
    auto& ending = end.emplace_back(std::move(centre));
    ending.born = 0; ending.dies = 40;
    update(open, end, 40);
    std::vector<std::pair<const GameData::MissileInfo*, std::array<int, 3>>> laid;   // row, subtile off x / y, light
    for (const auto& piece : end)
        if (piece.info != &meteor && piece.info != &tail)
            laid.push_back({ piece.info, { subtile(piece.x) - 40, subtile(piece.y) - 41, piece.light } });
    const std::vector<std::pair<const GameData::MissileInfo*, std::array<int, 3>>> want{
        { &explode, { 0, 0, 0 } }, { &explode, { 4, 0, 0 } }, { &explode, { 0, 4, 0 } }, { &explode, { -4, 0, 0 } }, { &explode, { 0, -4, 0 } },
        { &white, { 0, 0, 12 } },
        { &fire, { 2, -2, 0 } }, { &fire, { -2, -2, 0 } }, { &fire, { 0, 2, 0 } } };
    assert(laid == want);
    for (const auto& piece : end) {
        if (piece.info == &white || piece.info == &fire) assert(piece.dies - piece.born == 60 * 40);
        if (piece.info == &explode) assert(piece.dies - piece.born == 16 * 40);
    }
    std::printf("OK: Meteor's client do 9 and hit 18\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_meteor_client: %s\n", error.what());
    return 1;
}
