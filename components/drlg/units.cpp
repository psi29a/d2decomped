// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for units.hpp.
#include "units.hpp"

#include "obj_preset.hpp"

#include <ds1.hpp>
#include <object_ids.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::drlg {

std::vector<Unit> ds1_units(const d2d::ds1::Map& map, const UnitIds& ids) {
    std::vector<Unit> list;
    const int version = map.version(), act = std::clamp(int(map.act()) - 1, 0, 4);
    for (const auto& object : map.objects()) {
        Unit unit{ object.type, object.id, 0, object.x, object.y, version > 5 ? std::uint32_t(object.flags) : 0u };
        for (const auto& point : object.path) {
            unit.path.emplace_back(point.x - object.x, point.y - object.y);
            unit.actions.push_back(point.action);
        }
        if (unit.type == unit_type::kMonster) {
            if (version < 5) continue;
            unit.mode = 1;
            // The act's MonPreset rows (FUN_00659b40), then the row's id by its kind
            // (FUN_00659b80: a MonPlace row past MonStats and SuperUniques, a
            // superunique past MonStats; game.exe keeps n for any other kind).
            const auto& table = ids.monpreset[std::size_t(act)];
            if (unit.id >= 0 && unit.id < int(table.size())) {
                const auto [kind, id] = table[std::size_t(unit.id)];
                unit.id = kind == 0 ? id + ids.monstats + ids.superuniques : kind == 1 ? id : kind == 2 ? id + ids.monstats : -1;
            }
            // Monsters that are objects (FUN_00665950 by act): Act 3's 0x129 /
            // 0x16e objects 0x17e / 0x194, Act 5's 0x202 object 0x1cd and
            // 0x219..0x21b 0x3f5 less the id.
            const int as_object = unit.id < 0 || unit.id >= ids.monstats ? -1
                                : act == 2 ? (unit.id == 0x129 ? 0x17e : unit.id == 0x16e ? 0x194 : -1)
                                : act == 4 ? (unit.id == 0x202 ? 0x1cd : unit.id >= 0x219 && unit.id <= 0x21b ? 0x3f5 - unit.id : -1) : -1;
            if (as_object >= 0) { unit.type = unit_type::kObject; unit.id = as_object; unit.mode = 0; }
        } else if (unit.type == unit_type::kObject) {
            if (version < 6) { if (unit.id == 0x23d) unit.id = -1; }
            else unit.id = unit.id < 150 ? int(kObjPreset[std::size_t(act)][std::size_t(unit.id)]) : unit.id - 150;
        }
        if (unit.id < 0) continue;
        list.insert(list.begin(), unit);
    }
    return list;
}

bool rolled_unit(const Unit& unit, const UnitIds& ids) {
    if (unit.type == unit_type::kMonster) {
        if (unit.id < ids.monstats) return unit.id == 0xcc || unit.id == 0xcd || unit.id == 0x173 || unit.id == 0x174;
        const int place = unit.id - ids.monstats - ids.superuniques;
        return place == 0x21 || place == 0x22 || place == 0x23;
    }
    return unit.type == unit_type::kObject && (unit.id == 0xc4 || unit.id == 0x105 || unit.id == 0x245);
}

// FUN_006663c0, which FUN_00667890 runs on the client's DRLG only (room flag 0x40000, from act +0x8c bit 0:
// FUN_00642ae0, FUN_0066b3e0) the first time a room of the preset comes up. A grid over the DS1's first floor
// layer, rows width + 1 apart (FUN_0067cd30); along its first row, each cell of main index 2 / sub-index 0x18
// gets a sound column (FUN_006661a0) and the river rows (FUN_00666220) from it, and the scan skips the four
// columns after it. Def 27 takes one of each from the column left of the preset. Units in the order made;
// FUN_0066bf30 puts each at the front of the preset's list. tools/emu/drlg_river.py runs it on the presets.
std::vector<Unit> river_rows(int def, const d2d::ds1::Map& map, int preset_x, int preset_y, int width, int height) {
    namespace object_ids = d2d::rules::object_ids;
    std::vector<Unit> made;
    if (map.floors().empty()) return made;
    const auto& floor = map.floors().front().cells;
    const auto cell = [&](int x, int y) -> std::uint32_t {             // FUN_0067c570
        const long index = long(y) * (width + 1) + x;
        return index >= 0 && std::size_t(index) < floor.size() ? d2d::ds1::Map::word(floor[std::size_t(index)]) : 0u;
    };
    const auto main_index = [](std::uint32_t word) { return int(word >> 20 & 0x3f); };
    const auto sub_index = [](std::uint32_t word) { return int(word >> 8 & 0xff); };
    // FUN_006661a0: a sound every 8 tiles down the column, over the DS1's height less one (its +0x10).
    const auto sounds = [&](int column) {
        for (int y = preset_y * 5; y < (preset_y + map.height() - 1) * 5; y += 40)
            made.push_back({ unit_type::kObject, object_ids::kRiverSound, 0, column * 5, y, 1 });
    };
    // FUN_00666220: on every row, River1, three River2 and River3 a subtile column apart from the tile left of
    // `column`; after a floor cell of main index 4 with one of these sub-indices, three rows go by.
    constexpr std::array kRow{ object_ids::kRiver1, object_ids::kRiver2, object_ids::kRiver2, object_ids::kRiver2, object_ids::kRiver3 };
    constexpr std::array kBanks{ 0, 4, 8, 0x10, 0x1d, 0x27 };
    const auto rows = [&](int column) {
        for (int row = 0; row < height; ++row) {
            const int x = (preset_x + column) * 5 - 5, y = (preset_y + row) * 5;
            for (std::size_t step = 0; step < kRow.size(); ++step)
                made.push_back({ unit_type::kObject, kRow[step], 0, x + int(step) * 5, y, 1 });
            const auto word = cell(std::max(column, 0), row);
            if (main_index(word) == 4 && std::ranges::contains(kBanks, sub_index(word))) row += 3;
        }
    };
    if (def == 27) {
        sounds(preset_x);
        rows(-1);
        return made;
    }
    for (int column = 0; column < width; ++column) {
        const auto word = cell(column, 0);
        if (main_index(word) != 2 || sub_index(word) != 0x18) continue;
        sounds(preset_x + column + 1);
        rows(column);
        column += 4;
    }
    return made;
}

}  // namespace d2d::drlg
