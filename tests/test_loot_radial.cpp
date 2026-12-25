// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/loot_radial.cpp
// Pure controller input decisions; no game parity claim.
#include "input/loot_radial.hpp"
#include "skills/pad.hpp"

#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <exception>
#include <limits>

int main() try {
    using d2d::client::loot_radial::Model;
    using d2d::client::loot_radial::State;
    const std::array<int, 10> ids{ 101, 102, 103, 104, 105, 106, 107, 108, 201, 202 };
    const auto push = [](Model& wheel, int sector, float how_far = 1.f) {
        const float angle = d2d::client::skillpad::wedge_center(sector, int(wheel.page_size()));
        wheel.aim(std::cos(angle) * how_far, std::sin(angle) * how_far);
    };
    const auto keep = [](Model& wheel, auto here, [[maybe_unused]] bool some_left) {
        const bool left = wheel.keep(here);
        assert(left == some_left);
    };
    Model wheel(ids);
    assert(wheel.selected_id() == 101 && wheel.page_size() == 8 && wheel.page_count() == 2);   // the best is lit

    // A stick already pushed as the wheel opens chooses nothing till it's let go.
    push(wheel, 4);
    assert(wheel.selected_id() == 101);
    wheel.aim(0.f, 0.f);
    push(wheel, 4, .2f);
    assert(wheel.selected_id() == 101);
    push(wheel, 4);
    assert(wheel.selected_id() == 105 && wheel.selected_sector() == 4);
    wheel.aim(0.f, 0.f);
    assert(wheel.selected_id() == 105 && wheel.next() == -1);                  // letting go takes nothing
    wheel.aim(std::numeric_limits<float>::quiet_NaN(), 0.f);
    assert(wheel.selected_id() == 105);

    // Taking lights the next one, under a stick still held too.
    push(wheel, 4);
    wheel.take();
    assert(wheel.next() == 105 && wheel.state(4) == State::Asked && wheel.selected_id() == 106);
    push(wheel, 4);
    assert(wheel.selected_id() == 106);
    wheel.take();
    assert(wheel.next() == 105 && wheel.selected_id() == 107);                 // they wait in line

    // A taken item's place stays, empty; the stick over it lights nothing.
    keep(wheel, [](int id) { return id != 105; }, true);
    assert(wheel.next() == 106 && wheel.page_size() == 8 && wheel.left() == 9 && wheel.state(4) == State::Gone);
    wheel.aim(0.f, 0.f);
    push(wheel, 4);
    assert(wheel.selected_id() == 107);
    // One that wouldn't come can be asked for again.
    wheel.refuse(106);
    assert(wheel.next() == -1 && wheel.state(5) == State::Refused);
    wheel.step(-1);
    assert(wheel.selected_id() == 106);
    wheel.take();
    assert(wheel.next() == 106);
    wheel.refuse(106);

    // The d-pad goes round over the pages and past the empty places.
    wheel.step(-1);
    wheel.step(-1);
    assert(wheel.selected_id() == 104);                                        // 105 is gone
    wheel.change_page(1);
    assert(wheel.page() == 1 && wheel.selected_id() == 201 && wheel.page_size() == 2);
    wheel.step(1);
    wheel.step(1);
    assert(wheel.page() == 0 && wheel.selected_id() == 101);

    // The d-pad under a held stick: a tremble keeps its choice, a real move is the stick's again.
    wheel.reset(ids);
    wheel.aim(0.f, 0.f);
    push(wheel, 4);
    wheel.step(1);
    push(wheel, 4, .9f);
    assert(wheel.selected_id() == 106);
    push(wheel, 2);
    assert(wheel.selected_id() == 103);
    push(wheel, 3);
    wheel.take();
    push(wheel, 1);                                                            // a move right after a take counts at once
    assert(wheel.selected_id() == 102);
    // A page of two under the held stick: its parts are bigger, and the stick hasn't chosen one.
    wheel.aim(0.f, -1.f);                                                      // up, where the first part starts
    wheel.aim(-.7f, .1f);                                                      // to the left
    wheel.change_page(1);
    wheel.aim(-.7f, .1f);
    wheel.aim(-.72f, .08f);
    assert(wheel.selected_id() == 201);
    wheel.aim(.7f, .1f);
    wheel.aim(-.7f, .1f);                                                      // over and back: now it has
    assert(wheel.selected_id() == 202);

    // Everything that fits, best first; a page left empty is passed over.
    wheel.reset(ids);
    wheel.take_all([](int id) { return id != 102; });
    assert(wheel.next() == 101 && wheel.state(1) == State::Refused && wheel.state(9) == State::Asked);
    keep(wheel, [](int id) { return id == 102 || id == 202; }, true);
    assert(wheel.next() == 202 && wheel.left() == 2);
    wheel.refuse(202);
    keep(wheel, [](int id) { return id == 102; }, true);
    assert(wheel.selected_id() == 102);
    wheel.change_page(1);
    assert(wheel.page() == 0);
    keep(wheel, [](int) { return false; }, false);
    assert(wheel.left() == 0);
    Model none({});
    none.take();
    none.step(1);
    none.aim(0.f, 0.f);
    none.aim(1.f, 0.f);
    assert(none.selected_id() == -1 && none.next() == -1 && none.page_size() == 0);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_loot_radial: %s\n", error.what());
    return 1;
}
