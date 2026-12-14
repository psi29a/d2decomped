// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: drlg
// FUN_0066d820's candidates through each DT1's key index (index_dt1_keys):
// the room's DT1s in list order, each one's matching tiles in reverse file
// order, 40 at most; a key no tile has falls to orientation 10's first.
#include <rules.hpp>
#include <tile_pick.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using d2d::drlg::Dt1File;
using d2d::drlg::Dt1Head;

namespace {

Dt1File file_of(std::vector<Dt1Head> tiles) {
    Dt1File file{ "made-up.dt1", std::move(tiles), {} };
    d2d::drlg::index_dt1_keys(file);
    return file;
}

}  // namespace

int main() try {
    const Dt1File first = file_of({ { 1, 2, 3, 1, 0 }, { 4, 0, 0, 1, 0 }, { 1, 2, 3, 2, 0 }, { 10, 0, 0, 1, 0 } });
    const Dt1File second = file_of({ { 1, 2, 3, 5, 0 } });
    const std::vector<const Dt1File*> list{ &first, &second };

    const auto found = d2d::drlg::tile_candidates(list, 1, 2, 3);
    assert(found.size() == 3);
    assert(found[0] == std::pair(&first, 2) && found[1] == std::pair(&first, 0) && found[2] == std::pair(&second, 0));
    const auto none = d2d::drlg::tile_candidates(list, 1, 2, 4);
    assert(none.empty());

    std::vector<Dt1Head> many(45, Dt1Head{ 7, 0, 0, 1, 0 });
    const Dt1File crowded = file_of(std::move(many));
    const std::vector<const Dt1File*> crowded_list{ &crowded, &second };
    const auto capped = d2d::drlg::tile_candidates(crowded_list, 7, 0, 0);
    assert(capped.size() == 40 && capped.front().second == 44 && capped.back().second == 5);

    d2d::rules::Rng rng{ 1 };
    const auto fallback = d2d::drlg::pick_tile(list, rng, 9, 0);
    assert(fallback == std::pair(&first, 3));             // nothing with it: orientation 10's

    std::puts("tile candidates: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_tile_candidates: %s\n", error.what());
    return 1;
}
