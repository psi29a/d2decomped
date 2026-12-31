// SPDX-License-Identifier: GPL-3.0-or-later
// S->C packets about units the client already has: where they stand, their
// life, stats and mods, an item's stat (GAME/SCmd.cpp's client handlers,
// docs/research/re/scmd-client-verified.md). s2c.hpp has the rest. Sans-IO:
// each reads one packet, nullopt (or empty) for another id or a short one.
#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <utility>
#include <vector>

namespace d2d::net::d2gs::s2c {

// 0x95 / 0x96: where the host's copy of us is walking to; own_vitals (s2c.hpp) has the place it is at.
auto own_goal(std::span<const std::uint8_t> packet) -> std::optional<std::pair<std::uint16_t, std::uint16_t>>;

// 0x16: where the players near us stand.
struct UnitSpot { std::uint8_t type = 0; std::uint32_t id = 0; std::uint16_t x = 0, y = 0; };
auto near_units(std::span<const std::uint8_t> packet) -> std::vector<UnitSpot>;

// 0x9e..0xa2: a monster's stat set, or added to.
struct MonsterStat { std::uint32_t id = 0; std::uint8_t stat = 0; std::uint32_t value = 0; bool add = false; };
auto monster_stat(std::span<const std::uint8_t> packet) -> std::optional<MonsterStat>;

// 0xab: a unit's life of 128, and as the roster's percentage.
struct UnitLife { std::uint8_t type = 0; std::uint32_t id = 0; std::uint8_t life = 0, percent = 0; };
auto unit_life(std::span<const std::uint8_t> packet) -> std::optional<UnitLife>;

// 0x57: a monster turned unique, its name's seed, first three mods and whether it is a champion too.
struct MonsterMods { std::uint32_t id = 0; std::uint16_t name_seed = 0; std::array<std::uint8_t, 3> mods{}; bool champion = false; };
auto monster_mods(std::span<const std::uint8_t> packet) -> std::optional<MonsterMods>;

// 0x3e: an item's stat; without `set` the client only checks it.
struct ItemStat { std::uint32_t id = 0; bool set = false; std::uint16_t stat = 0; std::uint32_t value = 0; std::uint16_t param = 0; };
auto item_stat(std::span<const std::uint8_t> packet) -> std::optional<ItemStat>;

}  // namespace d2d::net::d2gs::s2c
