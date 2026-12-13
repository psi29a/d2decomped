// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_005fd350, where a nest's young can come out (nest_spot_free): the BaseId's own spot (tools/emu/nest_spot.py
// runs the function; 3,003 cases in tests/nest_spot_cases.inc), and the collision test it asks (FUN_0064d9b0, size 2:
// the plus on that one spot, under mask 0x3c01 or 0x1c0 for 0x14e, units' bits 0x1000 and 0x2000 included).
// Made-up rows (test_data.hpp).

#include <ai/internal.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kCases[] = {
#include <nest_spot_cases.inc>
};

struct Spot { int base_dx, base_dy; };

Spot offset_of(int base) {
    switch (base) {
        case 0xCE: return { 0, 3 };
        case 0xE4: return { 0, 2 };
        case 0x14E: return { -2, -2 };
        case 0x210: return { 2, 4 };
        default: return { 0, 0 };
    }
}

Level make_level() {
    Level here;
    here.id = 2;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);                       // rooms over subtiles [0..74]
    here.walk.assign(80 * 80, 0);
    return here;
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.resize(0x500);
    for (std::size_t row = 0; row < data.mon_bin.size(); ++row) data.mon_bin[row] = row;   // game id == row
    int next_row = 0;
    const auto type_of = [&](int base) {
        static std::vector<std::pair<int, int>> made;
        for (const auto& [made_base, row] : made) if (made_base == base) return row;
        fixture.monster(next_row, "made" + std::to_string(next_row), base);
        made.emplace_back(base, next_row);
        return next_row++;
    };
    const Crowd empty;
    for (const char* line : kCases) {
        std::istringstream stream{ line };
        int base = 0, spot_x = 0, spot_y = 0, flag = 0, in_room = 0, blocked = 0, want = 0;
        const bool parsed = d2d::test::read_in(stream, base, 0, int(data.mon_bin.size() - 1))
            && d2d::test::read_in(stream, spot_x, -20, 200) && d2d::test::read_in(stream, spot_y, -20, 200)
            && d2d::test::read_in(stream, flag, 0, 1) && d2d::test::read_in(stream, in_room, 0, 1)
            && d2d::test::read_in(stream, blocked, 0, 1) && d2d::test::read_in(stream, want, 0, 1);
        assert(parsed);
        Level here = make_level();
        const auto [off_x, off_y] = offset_of(base);
        if (blocked && in_room) {
            const int write_x = spot_x + off_x, write_y = spot_y + off_y;
            const bool write_in_bounds = write_x >= 0 && write_x <= 79 && write_y >= 0 && write_y <= 79;
            assert(write_in_bounds);
            here.walk[std::size_t(write_y) * 80 + std::size_t(write_x)] = 0x0440;
        }
        const bool free_spot = nest_spot_free(data, here, empty, type_of(base), spot_x, spot_y, flag != 0);
        if (int(free_spot) != want) {
            std::fprintf(stderr, "base %#x at %d,%d flag %d room %d blocked %d: d2d %d game %d\n", base, spot_x, spot_y, flag, in_room, blocked, int(free_spot), want);
        }
        assert(int(free_spot) == want);
    }

    // The collision test is one plus on the spot: a unit two subtiles off does not take it, and
    // a hireling's or pet's footprint (bit 0x2000, pattern 3) does, as a monster's (0x1000) does.
    const int crownest = type_of(0xCE);
    const int base14e = type_of(0x14E);
    const Level here = make_level();
    const auto taken_by = [&](int monster_type, int center_x, int center_y, UnitShape shape, int off_x, int off_y) {
        UnitState unit;
        unit.x = Fine::centre(center_x + off_x); unit.y = Fine::centre(center_y + off_y);
        unit.shape = shape;
        Crowd crowd;
        crowd.units.push_back(&unit);
        return !nest_spot_free(data, here, crowd, monster_type, 20, 20, false);
    };
    const UnitShape monster = UnitShape::monster(1, false, false, false);
    const UnitShape owned = monster.owned();
    const bool mon_center = taken_by(crownest, 20, 23, monster, 0, 0);
    const bool mon_east = taken_by(crownest, 20, 23, monster, 1, 0);
    const bool mon_north = taken_by(crownest, 20, 23, monster, 0, -1);
    const bool mon_east2 = taken_by(crownest, 20, 23, monster, 2, 0);
    const bool mon_south2 = taken_by(crownest, 20, 23, monster, 0, 2);
    const bool mon_diag = taken_by(crownest, 20, 23, monster, 1, 1);
    const bool own_center = taken_by(crownest, 20, 23, owned, 0, 0);
    const bool own_east = taken_by(crownest, 20, 23, owned, 1, 0);
    const bool own_east2 = taken_by(crownest, 20, 23, owned, 2, 0);
    const bool own_diag = taken_by(crownest, 20, 23, owned, 1, 1);
    const bool mask1c0_mon = taken_by(base14e, 18, 18, monster, 0, 0);
    const bool mask1c0_own = taken_by(base14e, 18, 18, owned, 0, 0);   // 0x14e mask 0x1c0 ignores unit bits
    assert(mon_center && mon_east && mon_north);
    assert(!mon_east2 && !mon_south2 && !mon_diag);
    assert(own_center && own_east);
    assert(!own_east2 && !own_diag);
    assert(!mask1c0_mon && !mask1c0_own);
    std::puts("OK: nest_spot_free asks one plus at the BaseId's spot under mask 0x3c01 / 0x1c0 (FUN_005fd350)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_nest_spot: %s\n", error.what());
    return 1;
}
