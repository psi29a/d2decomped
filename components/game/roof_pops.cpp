// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for roof_pops.hpp.
#include "roof_pops.hpp"

#include <level.hpp>
#include <pops.hpp>

#include <cstddef>
#include <cstdint>
#include <span>

namespace d2d::game {

namespace {

// FUN_0066b980: (x, y) in the rect {x, y, width, height}, its right and bottom edges out.
bool inside(int left, int top, int width, int height, int x, int y) {
    return x >= left && y >= top && x < left + width && y < top + height;
}

}  // namespace

RoofPops::LevelState& RoofPops::state(const Level& level) {
    auto& kept = levels_[&level];
    if (kept.timers.size() != level.pop_presets.size()) {
        kept.timers.assign(level.pop_presets.size(), {});
        for (std::size_t preset = 0; preset < level.pop_presets.size(); ++preset) kept.timers[preset].assign(level.pop_presets[preset].zones.size(), 0);
    }
    if (kept.lays != level.lays) {                      // its rooms laid again: new tiles, as game.exe's rooms come up fresh
        kept.lays = level.lays;
        kept.tiles.clear();
    }
    return kept;
}

// FUN_00667060 (the room in EBX, the zone's rect in ECX, `ends` in EDI): each tile of the room's wall array
// (room +0x54: +0x14, +0x18 of them; roofs and lower walls with the walls) in the zone's rect grown a tile each
// way ({x - 1, y - 1, width + 2, height + 2}), at its cell in the room plus the room's (+0x34 / +0x38):
// - one with flag 0x200 (Level::kPopShown): show (2nd argument 0) clears +0x24 bit 2 and flag 8, so it shows;
//   hide (1) sets +0x24 bit 2 and its timer +0x2c to `ends`, and a wall draw (FUN_004df1c0, the lower walls'
//   FUN_004dedf0; not the roofs' FUN_004dea70) flags it 8 once the clock passes that;
// - else one without 0x100 (Level::kPopNever) whose DT1 style (FUN_00604b90) is the zone's roof style: +0x24 bit
//   1, alpha from 0xff to 0 (show 0) or from 0 to 0xff (1), ending at `ends` less what the alpha has gone already.
// The draws step it: on a driver below 4 (DAT_00712ccc, FUN_00477730; d2d draws game.exe's software path) the
// roofs' and walls' set the alpha to its end at once, and alpha 0 flags the tile 0x400, not drawn. So a roof pops
// out and back, no fade. The lower walls' draw never steps the alpha: they don't pop by roof style (a flag-0x200
// one still shows and hides).
void RoofPops::apply(const Level& level, int room, const d2d::drlg::PopZone& zone, bool show, std::uint32_t ends, std::uint32_t now) {
    if (room < 0 || std::size_t(room) >= level.room_tiles.size() || level.picks.empty()) return;
    auto& tiles = state(level).tiles;
    const auto& shown = level.shown();
    const int width = level.ds1.width();
    for (const auto& listed : level.room_tiles[std::size_t(room)][1]) {
        if (listed.cell >= shown.size() || listed.pick >= shown[listed.cell].size()) continue;
        const auto& pick = shown[listed.cell][listed.pick];
        const int x = int(listed.cell % std::uint32_t(width)), y = int(listed.cell / std::uint32_t(width));
        if (!inside(zone.x - 1, zone.y - 1, zone.width + 2, zone.height + 2, x, y)) continue;
        const auto key = std::uint64_t(listed.cell) << 16 | listed.pick;
        if (pick.pops & Level::kPopShown) {
            auto& tile = tiles[key];
            if (tile.hiding && now >= tile.hide_at) tile = {};   // flag 8 again before this call
            if (show) { tile.hiding = true; tile.hide_at = ends; }
            else { tile.hiding = false; tile.shown = true; }
        } else if (!(pick.pops & Level::kPopNever) && pick.tile && pick.tile->style == zone.roof) {
            tiles[key].popped = !show;
        }
    }
}

// FUN_006671e0 (the room in ECX, x in EDX, then y and `new_room` on the stack), from FUN_0061acd0 as the
// controlled player (DAT_007a6a70: FUN_00463dd0, FUN_00463de0) moves (FUN_004654c0, FUN_00460de0: new_room when its room changed).
// The player's zone: in a preset room (+0x48 2) the first zone of its preset (room +0x20 -> +8; +0x40 count,
// +0x44 ids, +0x48 roof styles, +0x4c timers, +0x50 rects) whose rect in subtiles, {x * 5, y * 5, width * 5 +
// PopPad, height * 5 + PopPad} (PopPad: the LvlPrest record +0x3c), holds the player; id 0 when none. Then over
// the player's room's near list (+0x2c, +8), each preset room with its tiles up (+0x30), each zone of its preset:
// a zone not the player's (another preset, or another id) whose timer is set shows its roofs in that room (now +
// 500); one of the player's preset and id hides them, if its timer is 0 (now + 500), or, with `new_room`, again
// (its timer). If any of that ran, every near preset room's zones then get their timers: the player's now + 500,
// the rest 0. So a zone shows its roofs once the player has left every zone of its preset and id, and two zones
// of one preset and id (Lut Gholein's palace, style 13, and its stairs, 12: id 2) hide their roofs together.
void RoofPops::moved(const Level& level, int room, int x, int y, std::span<const NearRoom> around, bool new_room, std::uint32_t now) {
    const int player_preset = room >= 0 && std::size_t(room) < level.room_pops.size() ? level.room_pops[std::size_t(room)] : -1;
    int player_id = 0;
    if (player_preset >= 0)
        for (const auto& zone : level.pop_presets[std::size_t(player_preset)].zones) {
            const int pad = level.pop_presets[std::size_t(player_preset)].pad;
            if (inside(zone.x * 5, zone.y * 5, zone.width * 5 + pad, zone.height * 5 + pad, x, y)) { player_id = zone.id; break; }
        }
    const std::uint32_t soon = now + 500;
    const auto preset_of = [](const Level& near_level, int near_room) {
        return near_room >= 0 && std::size_t(near_room) < near_level.room_pops.size() ? near_level.room_pops[std::size_t(near_room)] : -1;
    };
    const auto mine = [&](const Level& near_level, int preset, const d2d::drlg::PopZone& zone) {
        return &near_level == &level && preset == player_preset && zone.id == player_id;
    };
    bool ran = false;
    for (const auto& [near_level, near_room] : around) {
        const int preset = near_level ? preset_of(*near_level, near_room) : -1;
        if (preset < 0 || near_level->room_tiles.size() <= std::size_t(near_room) || near_level->room_tiles[std::size_t(near_room)][1].empty()) continue;
        const auto& zones = near_level->pop_presets[std::size_t(preset)].zones;
        for (std::size_t index = 0; index < zones.size(); ++index) {
            const std::uint32_t timer = state(*near_level).timers[std::size_t(preset)][index];
            if (!mine(*near_level, preset, zones[index])) {
                if (timer) { apply(*near_level, near_room, zones[index], true, soon, now); ran = true; }
            } else if (!timer || new_room) {
                apply(*near_level, near_room, zones[index], false, timer ? timer : soon, now);
                ran = true;
            }
        }
    }
    if (!ran) return;
    for (const auto& [near_level, near_room] : around) {
        const int preset = near_level ? preset_of(*near_level, near_room) : -1;
        if (preset < 0) continue;
        const auto& zones = near_level->pop_presets[std::size_t(preset)].zones;
        auto& timers = state(*near_level).timers[std::size_t(preset)];
        for (std::size_t index = 0; index < zones.size(); ++index) timers[index] = mine(*near_level, preset, zones[index]) ? soon : 0;
    }
}

// The draws' flags 0x408 from a pop: a kPopShown tile hidden (flag 8) until shown, and again once its timer passes
// (not a roof: FUN_004dea70 never reads that timer); any other popped one at alpha 0 (0x400), but a lower wall
// (16..19), whose draw keeps its alpha.
// 0x4def80
bool RoofPops::hidden(const Level& level, std::uint32_t cell, std::size_t index, const Level::Pick& pick, std::uint32_t now) const {
    const auto kept = levels_.find(&level);
    const Tile* tile = nullptr;
    if (kept != levels_.end() && kept->second.lays == level.lays)
        if (const auto found = kept->second.tiles.find(std::uint64_t(cell) << 16 | index); found != kept->second.tiles.end()) tile = &found->second;
    if (pick.pops & Level::kPopShown) return !tile || !tile->shown || (tile->hiding && pick.orient != 15 && now >= tile->hide_at);
    return tile && tile->popped && pick.orient < 16;
}

}  // namespace d2d::game
