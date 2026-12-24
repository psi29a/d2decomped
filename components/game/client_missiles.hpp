// SPDX-License-Identifier: GPL-3.0-or-later
// What a missile lays only for the eye: its client functions (Missiles.txt
// pCltDoFunc, pCltHitFunc) that make sights the server knows nothing of.
#pragma once

#include "ai/units.hpp"
#include "level.hpp"

#include <shake.hpp>

#include <cstdint>
#include <optional>
#include <vector>

namespace d2d::game {

struct ClientMissiles {
    const Level& level;
    std::uint32_t now_ms = 0;
    std::vector<Missile>& laid;
    std::vector<int>& undrawn;   // the owners a hit 34 stops drawing (its unit's +0xc8 bit 0x40000), by id
    const std::vector<Missile>* flying = nullptr;            // the level's missiles: a show's piece finds its control there
    std::vector<d2d::rules::Quake>* quakes = nullptr;        // the shakes its shows ask of who sees them
};

// One client frame of its pCltDoFunc, after its step.
void client_missile_do(const ClientMissiles& client, Missile& missile);
// Its pCltHitFunc as it goes off; `on_unit`: it struck one.
void client_missile_hit(const ClientMissiles& client, Missile& missile, bool on_unit);
// One frame of a blizzard's centre: the shard that falls, if one does (its rows by Id in clt_sub_rows).
std::optional<Missile> client_shard(const Level& level, Missile& centre, int radius, int every, int age, std::uint32_t now_ms);
// How a fire a maker lays looks (client do 6): one of the maker's three rows, most unlit.
void fire_look(const Level& level, Missile& maker, Missile& fire);

}  // namespace d2d::game
