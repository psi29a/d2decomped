// SPDX-License-Identifier: GPL-3.0-or-later
// What only a client shows of a monster's cast: its cltstfunc's missiles as it starts and its cltdofunc's as it lands.
#pragma once

#include "ai/units.hpp"
#include "gamedata.hpp"

#include <rules.hpp>
#include <shake.hpp>
#include <skills.hpp>

#include <cstdint>
#include <string>
#include <vector>

namespace d2d::game {

struct Level;

struct SightLayer {
    const GameData& game_data;
    const Level& level;
    std::vector<Missile>& laid;
    std::uint32_t now_ms = 0;

    // A sight of a Missiles.txt row standing at (x, y): null, no such row.
    [[nodiscard]] Missile* lay(const std::string& row, int lvl, float x, float y) const;
    // Sent `off` subtiles on; a row with no velocity stands, facing that way.
    static void send(Missile& made, int off_x, int off_y);
    // `count` of `row` round (x, y), which comes out where the last one lies.
    void scatter_gore(const std::string& row, int lvl, float& x, float& y, int spread, int count, d2d::rules::Rng& seed) const;
};

struct MonsterCast {
    float x = 0, y = 0;         // the caster's cells
    int to_x = 0, to_y = 0;     // its target's subtile in the level
    int level = 1, facing = 0;  // 0..63
    int height = 0;             // its own motion's z, pixels up
};

struct Bleeder {
    float x = 0, y = 0;
    int facing = 0;              // 0..63
    int bleed = 0;               // MonStats2 bleed
    bool struck = false;         // in its get-hit: a third of the time
    int extra = 0;               // stat 0x8c: the drops in place of the count
    bool moves = true;           // its path has a velocity
};
// Blood round a monster (`seldom`: one time in 25).
void blood_trail(const SightLayer& sights, const Bleeder& bleeder, int count, bool seldom, d2d::rules::Rng& seed);

void monster_start_shows(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast);
void monster_do_shows(const SightLayer& sights, const d2d::rules::Skill& skill, const MonsterCast& cast, int calc1, d2d::rules::Rng& seed,
                      std::vector<d2d::rules::Quake>& quakes);
// The client lays its own of what the server's do makes, which goes unseen.
[[nodiscard]] bool client_lays_its_own(const d2d::rules::Skill& skill);
// A breath, its do run each client frame of its mode.
[[nodiscard]] bool client_breathes(const d2d::rules::Skill& skill);

}  // namespace d2d::game
