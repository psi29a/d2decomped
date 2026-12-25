// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The gamepad's action mapping (apps/d2d/input/gamepad_map.hpp): dead zones, the
// walk direction, click edges, per-screen keys, panel hops and store
// buttons, and a pad that goes away.
#include "input/gamepad_map.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <map>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::client::pad;

namespace {
bool has(const Actions& actions, Key key) { return std::ranges::find(actions.keys, key) != actions.keys.end(); }
Sample with(Button which) { Sample sample; sample.held[std::size_t(which)] = true; return sample; }
}

int main() try {
    // Loot has its own modal Back/page edges even when field bindings cast on East.
    for (const bool swap_confirm : { false, true }) {
        Config config; config.swap_confirm = swap_confirm;
        Mapper mapper(config);
        const auto button = swap_confirm ? Button::South : Button::East;
        const Actions frame_1 = mapper.step(with(button), Context::Game, .016f);
        assert(frame_1.loot_cancel);
        const Actions frame_2 = mapper.step(with(button), Context::Game, .016f);
        assert(!frame_2.loot_cancel);
        (void)mapper.step({}, Context::Game, .016f);
        const Actions frame_3 = mapper.step(with(Button::Start), Context::Game, .016f);
        assert(frame_3.loot_cancel);
        (void)mapper.step({}, Context::Game, .016f);
        const Actions frame_4 = mapper.step(with(Button::DpadDown), Context::Game, .016f);
        assert(frame_4.loot_page == 1 && frame_4.loot_step == 0);
        const Actions frame_5 = mapper.step(with(Button::DpadDown), Context::Game, .3f);
        assert(frame_5.loot_page == 0);
        (void)mapper.step({}, Context::Game, .016f);
        const Actions frame_6 = mapper.step(with(Button::DpadLeft), Context::Game, .016f);
        assert(frame_6.loot_page == 0 && frame_6.loot_step == -1);
        // Confirm takes the lit item, once a press; X takes all.
        const auto confirm = swap_confirm ? Button::East : Button::South;
        const Actions take = mapper.step(with(confirm), Context::Game, .016f);
        assert(take.loot_take && !take.loot_all && !take.loot_cancel);
        const Actions take_held = mapper.step(with(confirm), Context::Game, .016f);
        assert(!take_held.loot_take);
        const Actions all = mapper.step(with(Button::West), Context::Game, .016f);
        assert(all.loot_all && !all.loot_take);
    }

    // Closing a loot modal cannot turn a held Back/attack button into a cast or walk.
    {
        Mapper mapper;
        (void)mapper.step(with(Button::South), Context::Game, .016f);
        mapper.consume_until_neutral();
        const auto held = mapper.step(with(Button::South), Context::Game, .016f);
        assert(held.skill_slot < 0 && !held.slot_down[0]);
        Sample stick; stick.lx = 1.f;
        const Actions frame_7 = mapper.step(stick, Context::Game, .016f);
        assert(!frame_7.move_active);
        (void)mapper.step({}, Context::Game, .016f);
        const Actions frame_8 = mapper.step(stick, Context::Game, .016f);
        assert(frame_8.move_active);
        const Actions frame_9 = mapper.step(with(Button::South), Context::Game, .016f);
        assert(frame_9.skill_slot == 0);
    }
    // Inside the dead zone nothing moves.
    {
        Mapper mapper;
        Sample drift; drift.lx = 0.1f; drift.ly = -0.08f; drift.rx = 0.12f;
        const Actions actions = mapper.step(drift, Context::Game, 0.016f);
        assert(!actions.move_active && !actions.aim_active && actions.snap_x == 0 && actions.snap_y == 0);
    }
    // Teleport preview distance needs stick magnitude separately from unit direction.
    {
        Mapper mapper;
        Sample stick; stick.rx = .55f;
        const auto half = mapper.step(stick, Context::Game, .016f);
        stick.rx = 1.f;
        const auto full = mapper.step(stick, Context::Game, .016f);
        assert(half.aim_active && full.aim_active && half.aim_x == full.aim_x);
        assert(half.aim_magnitude > 0 && half.aim_magnitude < full.aim_magnitude);
        assert(full.aim_magnitude == 1.f);
        const auto released = mapper.step({}, Context::Game, .016f);
        assert(!released.aim_active && released.aim_magnitude == 0);
    }
    // The left stick walks in the game, towards its direction, from a light push on.
    {
        Mapper mapper;
        Sample light; light.lx = 0.2f;
        const Actions actions = mapper.step(light, Context::Game, 0.016f);
        assert(actions.move_active && actions.move_x > 0.99f && std::abs(actions.move_y) < 1e-4f);
    }
    // A pad has no cursor: in the menus and a dialog both sticks step the choices as the d-pad does, in a panel the
    // right one, while the left one walks on.
    {
        for (const auto context : { Context::Menu, Context::Dialog, Context::Panel })
            for (const bool left : { true, false }) {
                Mapper mapper;
                (void)mapper.step({}, context, 0.016f);
                Sample stick; (left ? stick.ly : stick.ry) = 1.f;
                const Actions push = mapper.step(stick, context, 0.016f);
                const bool walks = left && context == Context::Panel;
                assert(push.snap_x == 0 && push.snap_y == (walks ? 0 : 1) && push.move_active == walks && (walks || !push.snap_held));
                assert(has(push, Key::Down) == (context != Context::Panel));
                const Actions held = mapper.step(stick, context, 0.016f);
                assert(held.snap_y == 0);
            }
    }
    // Held out it goes on, as often as the setting says; a hand that wavers off the line changes nothing.
    {
        const auto steps_in_a_second = [&](float speed) {
            Config config;
            config.cursor_speed = speed;
            Mapper mapper{ config };
            (void)mapper.step({}, Context::Panel, 0.01f);
            int steps_taken = 0;
            for (int frame = 0; frame < 100; ++frame) {
                Sample stick; stick.rx = .8f; stick.ry = frame % 2 == 0 ? .7f : -.7f;
                const Actions actions = mapper.step(stick, Context::Panel, 0.01f);
                assert(actions.snap_y == 0);
                steps_taken += actions.snap_x;
            }
            return steps_taken;
        };
        const int usual = steps_in_a_second(650.f), quick = steps_in_a_second(1300.f);
        assert(usual >= 6 && usual <= 7 && quick >= 11);
    }
    // The stick that walked up to someone is still out as their menu opens: it picks nothing till it's let go.
    {
        Mapper mapper;
        Sample stick; stick.ly = 1.f;
        (void)mapper.step({}, Context::Game, 0.016f);
        (void)mapper.step(stick, Context::Game, 0.016f);
        for (int frame = 0; frame < 60; ++frame) {
            const Actions actions = mapper.step(stick, Context::Dialog, 0.016f);
            assert(actions.snap_y == 0 && !actions.move_active);
        }
        (void)mapper.step({}, Context::Dialog, 0.016f);
        const Actions again = mapper.step(stick, Context::Dialog, 0.016f);
        assert(again.snap_y == 1);
    }
    // A dialog's lines have a button each, in their order; one bound to Attack / Use or Back there is left out.
    {
        Config config;
        assert(choice_buttons(config.bindings)[0] == Button::West && choice_buttons(config.bindings)[1] == Button::North);
        for (int index = 0; index < int(choice_buttons(config.bindings).size()); ++index) {
            Mapper mapper{ config };
            (void)mapper.step({}, Context::Dialog, 0.016f);
            const auto button = choice_buttons(config.bindings)[std::size_t(index)];
            Sample press;
            if (button == Button::LeftTrigger) press.left_trigger = 1.f;
            else if (button == Button::RightTrigger) press.right_trigger = 1.f;
            else press.held[std::size_t(button)] = true;
            const Actions picked = mapper.step(press, Context::Dialog, 0.016f);
            assert(picked.choice == index);
            const Actions picked_held = mapper.step(press, Context::Dialog, 0.016f);
            assert(picked_held.choice == -1);
        }
        config.bindings[Action::Primary] = { Button::South, Button::West };
        assert(choice_buttons(config.bindings)[0] == Button::North);
        Mapper mapper;
        const Actions menu = mapper.step(with(Button::North), Context::Menu, 0.016f);
        assert(menu.menu_button == Button::North && menu.choice == -1);
    }
    // A panel's click is one press edge, held down, then one release; in a menu the right trigger clicks too.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::South), Context::Panel, 0.016f);
        assert(actions.click_press && actions.click_down && !actions.click_release);
        actions = mapper.step(with(Button::South), Context::Panel, 0.016f);
        assert(!actions.click_press && actions.click_down);
        actions = mapper.step(Sample{}, Context::Panel, 0.016f);
        assert(actions.click_release && !actions.click_down);
        Sample trigger; trigger.right_trigger = 0.8f;
        const Actions frame_10 = mapper.step(trigger, Context::Menu, 0.016f);
        assert(frame_10.click_press);
        trigger.right_trigger = 0.4f;   // still held: between the press and release thresholds
        const Actions frame_11 = mapper.step(trigger, Context::Menu, 0.016f);
        assert(frame_11.click_down);
    }
    // A pad that goes away (an empty Sample) lets go of a held skill and a walk.
    {
        Mapper mapper;
        Sample held = with(Button::South); held.lx = 1.f;
        const Actions holding = mapper.step(held, Context::Game, 0.016f);
        assert(holding.move_active && holding.slot_down[0]);
        const Actions gone = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!gone.slot_down[0] && !gone.move_active);
    }
    // East casts its slot in the game; in a menu it's Esc, except on the title, where Esc quits.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::East), Context::Game, 0.016f);
        assert(actions.skill_slot == 1 && !actions.rclick_press && actions.keys.empty());
        mapper.step(Sample{}, Context::Game, 0.016f);
        actions = mapper.step(with(Button::East), Context::Menu, 0.016f);
        assert(!actions.rclick_press && has(actions, Key::Escape));
        mapper.step(Sample{}, Context::Menu, 0.016f);
        actions = mapper.step(with(Button::East), Context::Title, 0.016f);
        assert(actions.keys.empty() && !actions.click_press && !actions.rclick_press);
    }
    // A key is sent once per press, not every frame it's held.
    {
        Mapper mapper;
        const Actions frame_12 = mapper.step(with(Button::LeftStick), Context::Game, 0.016f);
        assert(has(frame_12, Key::ToggleRun));
        const Actions frame_13 = mapper.step(with(Button::LeftStick), Context::Game, 0.016f);
        assert(frame_13.keys.empty());
        mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions frame_14 = mapper.step(with(Button::LeftStick), Context::Game, 0.016f);
        assert(has(frame_14, Key::ToggleRun));
    }
    // The D-pad: the belt in the game, arrows in the menus; Start, let go, is the last panel, or closes one; held, the game menu; in the menus Enter.
    {
        Mapper mapper;
        const Actions frame_15 = mapper.step(with(Button::DpadLeft), Context::Game, 0.016f);
        assert(has(frame_15, Key::Belt3));
        mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions frame_16 = mapper.step(with(Button::DpadLeft), Context::Menu, 0.016f);
        assert(has(frame_16, Key::Left));
        mapper.step(Sample{}, Context::Menu, 0.016f);
        const Actions down = mapper.step(with(Button::Start), Context::Game, 0.016f);
        assert(!down.menus && !down.game_menu && !has(down, Key::Escape));
        const Actions let_go = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(let_go.menus && !has(let_go, Key::Escape));
        (void)mapper.step(with(Button::Start), Context::Panel, 0.016f);
        const Actions closes = mapper.step(Sample{}, Context::Panel, 0.016f);
        assert(has(closes, Key::Escape) && !closes.menus);
        for (const Context context : { Context::Game, Context::Panel }) {
            (void)mapper.step(with(Button::Start), context, 0.016f);
            const Actions held = mapper.step(with(Button::Start), context, kHoldMenuSeconds);
            assert(held.game_menu && !held.menus && held.keys.empty());
            // The menu it opened: the same press neither closes it nor counts again.
            const Actions still = mapper.step(with(Button::Start), Context::Dialog, kHoldMenuSeconds);
            const Actions after = mapper.step(Sample{}, Context::Dialog, 0.016f);
            assert(!still.game_menu && still.keys.empty() && !after.menus && after.keys.empty());
        }
        // There a press closes it at once, and letting go in the field opens nothing.
        const Actions esc = mapper.step(with(Button::Start), Context::Dialog, 0.016f);
        assert(has(esc, Key::Escape));
        const Actions left = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!left.menus && left.keys.empty());
        // View: the map let go, the skill wheel held.
        (void)mapper.step(with(Button::Back), Context::Game, 0.016f);
        const Actions map = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(has(map, Key::Automap) && !map.skill_picker);
        (void)mapper.step(with(Button::Back), Context::Game, 0.016f);
        const Actions wheel = mapper.step(with(Button::Back), Context::Game, kHoldMenuSeconds);
        assert(wheel.skill_picker && wheel.keys.empty());
        const Actions wheel_after = mapper.step(Sample{}, Context::Panel, 0.016f, SkillUi::Wheel);
        assert(!wheel_after.skill_picker && wheel_after.keys.empty());
        mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions frame_18 = mapper.step(with(Button::Start), Context::Title, 0.016f);
        assert(has(frame_18, Key::Return));
    }
    // Screen directions as world ones (isometric, 160x80 tiles): up the screen is (-x, -y), right is (+x, -y).
    {
        const WorldStep north = world_step(0, -1, 160, 80, 6.f);
        assert(north.x < -4.2f && north.y < -4.2f && std::abs(north.x - north.y) < 1e-4f);
        const WorldStep right = world_step(1, 0, 160, 80, 6.f);
        assert(right.x > 4.2f && right.y < -4.2f);
        assert(std::abs(std::hypot(right.x, right.y) - 6.f) < 1e-4f);
        const WorldStep none = world_step(0, 0, 160, 80, 6.f);
        assert(none.x == 0 && none.y == 0);
    }
    // Soft targeting: the nearest in the facing cone and in reach; the held target sticks.
    {
        const std::vector<Candidate> things{ { 1, 1.f, 0.f }, { 2, -1.f, 0.f }, { 3, 6.f, 0.f }, { 4, 0.f, 2.f } };
        assert(pick_target(0, 0, 1, 0, things, -1) == 0);       // facing +x: the one ahead, not behind (2) or far (3)
        assert(pick_target(0, 0, -1, 0, things, -1) == 1);
        assert(pick_target(0, 0, 0, 0, things, -1) == 0);       // no facing: nearest of any
        assert(pick_target(0, 0, 0, -1, things, -1) == -1);     // nothing that way
        assert(pick_target(0, 0, 1, 0, things, 4) == 3);        // sticky 4 (2 tiles off the cone) stays in sticky reach
        assert(pick_target(0, 0, 1, 0, things, 3) == 0);        // sticky 3 is out of sticky reach: back to the nearest
        assert(pick_target(0, 0, 1, 0, {}, -1) == -1);
        // A stick pointed away from the held target lets it go; the stick at rest keeps it.
        Aim steer;
        steer.steering = true;
        steer.angle_weight = kSteerAngleWeight;
        assert(pick_target(0, 0, 1, 0, things, 2, steer) == 0);      // held 2 is behind
        assert(pick_target(0, 0, 1, 0, things, 4, steer) == 0);      // held 4 is square to it
        assert(pick_target(0, 0, 1, 0, things, 2) == 1);
        const std::vector<Candidate> pair{ { 1, 1.f, 1.2f }, { 2, 2.f, 0.f } };
        assert(pick_target(0, 0, 1, 0, pair, -1) == 0);              // the nearer, angle not counted
        assert(pick_target(0, 0, 1, 0, pair, -1, steer) == 1);       // the one the stick points at
        const std::vector<Candidate> close{ { 1, 2.f, 0.3f }, { 2, 1.9f, -0.3f } };
        assert(pick_target(0, 0, 1, 0, close, 1, steer) == 0);       // side by side: the held one stays
        assert(pick_target(0, 0, 1, 0, close, -1, steer) == 1);
        // Interact's reach goes all round: ahead first, then whatever is left.
        const std::vector<Candidate> drops{ { 1, -1.f, 0.f }, { 2, 2.f, 0.f } };
        assert(pick_target(0, 0, 1, 0, drops, -1, use_aim(3.5f)) == 1);
        assert(pick_target(0, 0, 1, 0, std::span(drops).first(1), -1, use_aim(3.5f)) == 0);
        assert(pick_target(0, 0, 1, 0, drops, -1, use_aim(.5f)) == -1);
    }
    // A panel: the d-pad hops the cursor instead of using the belt; the shoulders step the panels.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::DpadRight), Context::Panel, 0.016f);
        assert(actions.snap_x == 1 && actions.snap_y == 0 && !has(actions, Key::Belt4));
        mapper.step(Sample{}, Context::Panel, 0.016f);
        actions = mapper.step(with(Button::DpadUp), Context::Panel, 0.016f);
        assert(actions.snap_x == 0 && actions.snap_y == -1);
        mapper.step(Sample{}, Context::Panel, 0.016f);
        const Actions frame_19 = mapper.step(with(Button::LeftShoulder), Context::Panel, 0.016f);
        assert(frame_19.tab_step == -1);
        const Actions frame_20 = mapper.step(with(Button::DpadRight), Context::Game, 0.016f);
        assert(frame_20.snap_x == 0);   // the field: the belt
    }
    // A store: X trades (not the character panel), the shoulders step the tabs; each once per press.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::West), Context::Shop, 0.016f);
        assert(actions.trade_press && !has(actions, Key::Character));
        const Actions frame_21 = mapper.step(with(Button::West), Context::Shop, 0.016f);
        assert(!frame_21.trade_press);
        mapper.step(Sample{}, Context::Shop, 0.016f);
        actions = mapper.step(with(Button::RightShoulder), Context::Shop, 0.016f);
        assert(actions.tab_step == 1 && !has(actions, Key::Automap));
        mapper.step(Sample{}, Context::Shop, 0.016f);
        const Actions frame_22 = mapper.step(with(Button::LeftShoulder), Context::Shop, 0.016f);
        assert(frame_22.tab_step == -1);
        mapper.step(Sample{}, Context::Shop, 0.016f);
        const Actions frame_23 = mapper.step(with(Button::DpadDown), Context::Shop, 0.016f);
        assert(frame_23.snap_y == 1);
        mapper.step(Sample{}, Context::Shop, 0.016f);
        actions = mapper.step(with(Button::East), Context::Shop, 0.016f);   // B leaves the store
        assert(has(actions, Key::Escape) && !actions.rclick_press);
    }
    // A dialog (NPC menu, game menu): B leaves, the d-pad both hops the cursor and steps by key.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::East), Context::Dialog, 0.016f);
        assert(has(actions, Key::Escape) && !actions.rclick_press);
        mapper.step(Sample{}, Context::Dialog, 0.016f);
        actions = mapper.step(with(Button::DpadDown), Context::Dialog, 0.016f);
        assert(actions.snap_y == 1 && has(actions, Key::Down) && !has(actions, Key::Belt2));
    }
    // A menu: the d-pad hops the cursor between buttons, and still sends its arrow.
    {
        Mapper mapper;
        const Actions actions = mapper.step(with(Button::DpadUp), Context::Title, 0.016f);
        assert(actions.snap_y == -1 && has(actions, Key::Up));
    }
    // The right stick's click goes back to a dialog's first choice; not in the field.
    {
        Mapper mapper;
        Actions actions = mapper.step(with(Button::RightStick), Context::Dialog, 0.016f);
        assert(actions.recentre_cursor && !actions.skill_picker);
        mapper.step(Sample{}, Context::Game, 0.016f);
        actions = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(!actions.recentre_cursor);
    }
    // The left trigger holds the second set with hysteresis, and never sends Swap Weapons' key.
    {
        Mapper mapper;
        Sample pulled; pulled.left_trigger = 1.f;
        Actions actions = mapper.step(pulled, Context::Game, 0.016f);
        assert(actions.modifier_held && !has(actions, Key::SwapWeapons));
        Sample eased; eased.left_trigger = 0.4f;    // between release (0.3) and press (0.5): still held
        const Actions frame_24 = mapper.step(eased, Context::Game, 0.016f);
        assert(frame_24.modifier_held);
        Sample let_go; let_go.left_trigger = 0.2f;
        const Actions frame_25 = mapper.step(let_go, Context::Game, 0.016f);
        assert(!frame_25.modifier_held);
    }
    // Hops: along the row before off it, never behind or onto the spot the cursor's on.
    {
        const std::vector<Point> grid{ { 0, 0 }, { 29, 0 }, { 58, 0 }, { 20, 29 }, { 0, 29 } };
        assert(snap_pick(0, 0, 1, 0, grid) == 1);               // right: the next in the row, not the nearer-diagonal (20, 29)
        assert(snap_pick(29, 0, 1, 0, grid) == 2);
        assert(snap_pick(58, 0, 1, 0, grid) == -1);             // the row's end: stay
        assert(snap_pick(0, 0, 0, 1, grid) == 4);               // down: straight below
        assert(snap_pick(0, 0, -1, 0, grid) == -1);
        assert(snap_pick(0, 0, 1, 0, {}) == -1);
    }
    // Co-op seats: in the order pads come, four at most; a pad that goes is
    // held for one of its key, which takes its seat back; a minute on, it's
    // free. Two pads of one model each keep their own seat.
    {
        Seats seats;
        const int seat_a = seats.connect("pad-a", 10);
        const int seat_b = seats.connect("pad-b", 11);
        const int seat_b_twin = seats.connect("pad-b", 12);
        const int seat_d = seats.connect("pad-d", 13);
        assert(seat_a == 0 && seat_b == 1 && seat_b_twin == 2 && seat_d == 3);
        const int seat_full = seats.connect("pad-e", 14);
        assert(seat_full == -1);
        const int seat_gone = seats.disconnect(12, 1000);
        assert(seat_gone == 2 && !seats.present(2) && seats.used(2) && seats.present(1));
        const int seat_held = seats.connect("pad-e", 15);
        assert(seat_held == -1);                                   // the seat is held for a pad-b
        const int seat_back = seats.connect("pad-b", 16);
        assert(seat_back == 2 && seats.present(2) && seats.pad(2) == 16);
        const int seat_left = seats.disconnect(11, 5000);
        assert(seat_left == 1);
        const std::vector<int> freed_early = seats.expire(5000 + Seats::kHoldMs - 1);
        assert(freed_early.empty());
        const std::vector<int> freed = seats.expire(5000 + Seats::kHoldMs);
        assert((freed == std::vector<int>{ 1 }) && !seats.used(1));
        const int seat_new = seats.connect("pad-e", 17);
        assert(seat_new == 1 && seats.seat_of(17) == 1);
        // The labels: the UI seat's pad in co-op while it's there, else the primary's.
        assert(seats.label_pad(true, 1) == 17 && seats.label_pad(false, 1) == -1 && seats.label_pad(true, 3) == 13);
        seats.disconnect(13, 6000);
        assert(seats.label_pad(true, 3) == -1);
        // A hand-over: seat 2's pad to seat 0, the colours with the pads.
        assert(seats.colour(0) == 0 && seats.colour(2) == 2);
        seats.swap(0, 2);
        assert(seats.pad(0) == 16 && seats.colour(0) == 2 && seats.pad(2) == 10 && seats.colour(2) == 0);
    }
    // Bindings: the defaults don't clash; d2d.cfg's pad_* round-trips; a bad
    // name or a clash is reported and the default kept.
    {
        assert(clashes(Bindings{}).empty());
        // Character create's classes and tick boxes are two groups.
        assert(create_step(false, false, true) && !create_step(false, true, true) && create_step(false, true, false) && !create_step(false, false, false) && create_step(true, false, false));
        assert(panel_free(Bindings{}, Button::Back) && !panel_free(Bindings{}, Button::South));   // View leaves a panel for the wheel
        Config config;
        config.bindings[Action::Inventory] = { Button::Back, Bindings::kNone };
        config.bindings[Action::QuestLog] = { Button::North, Bindings::kNone };
        config.swap_sticks = true;
        config.deadzone = 0.2f;
        std::map<std::string, std::string> cfg;
        for (const auto& [key, value] : save_config(config)) cfg[key] = value;
        const auto lookup = [&](const char* key) { const auto found = cfg.find(key); return found == cfg.end() ? nullptr : &found->second; };
        std::vector<std::string> problems;
        const Config round_trip = load_config(lookup, problems);
        assert(round_trip == config && problems.empty());
        cfg["pad_trade"] = "west,nowhere";
        cfg["pad_deadzone"] = "95";
        const Config partly = load_config(lookup, problems);
        assert(problems.size() == 2 && partly.bindings[Action::Trade] == Bindings{}[Action::Trade] && partly.deadzone == 0.15f);
        problems.clear();
        cfg["pad_trade"] = "west";
        cfg["pad_deadzone"] = "20";
        cfg["pad_inventory"] = "south";                            // Primary's, everywhere
        const Config clashing = load_config(lookup, problems);
        assert(clashing.bindings == Bindings{} && problems.size() == 1);
        Bindings dpad;
        dpad[Action::Character] = { Button::DpadUp, Bindings::kNone };   // the d-pad hops in a panel
        assert(clashes(dpad).size() == 1);                          // the hops; Belt1 is the field's
    }
    // The D2 Resurrected layout: A is Interact and still the second set's skill, LB names the drops,
    // View is the map, the right stick's click swaps weapons in the field and uses an item in a panel.
    {
        const Bindings layout = resurrected_bindings();
        assert(clashes(layout).empty() && shares_interact(layout, 0) && !shares_interact(layout, 1) && !shares_interact(Bindings{}, 0));
        Config config;
        config.bindings = layout;
        std::map<std::string, std::string> cfg;
        for (const auto& [key, value] : save_config(config)) cfg[key] = value;
        const auto lookup = [&](const char* key) { const auto found = cfg.find(key); return found == cfg.end() ? nullptr : &found->second; };
        std::vector<std::string> problems;
        assert(load_config(lookup, problems) == config && problems.empty());

        Mapper mapper{ config };
        Actions actions = mapper.step(with(Button::South), Context::Game, 0.016f);
        assert(actions.skill_slot == 0 && !actions.interact_press);   // the slot's press, played as Interact (played_sheet)
        mapper.step(Sample{}, Context::Game, 0.016f);
        actions = mapper.step(with(Button::LeftShoulder), Context::Game, 0.016f);
        assert(actions.show_items && actions.skill_slot == -1);
        const Actions names_off = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!names_off.show_items);
        actions = mapper.step(with(Button::Back), Context::Game, 0.016f);
        assert(has(actions, Key::Automap) && !actions.skill_picker);
        mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions swap_click = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(has(swap_click, Key::SwapWeapons));
        mapper.step(Sample{}, Context::Panel, 0.016f);
        actions = mapper.step(with(Button::RightStick), Context::Panel, 0.016f);
        assert(actions.rclick_press && !has(actions, Key::SwapWeapons));

        // A d2d.cfg from before Use Item was its own action: it goes where Interact was.
        cfg.clear();
        cfg["pad_skill_buttons"] = "1";
        cfg["pad_interact"] = "right_trigger";
        cfg["pad_main_skill"] = "right_stick";
        const Config before = load_config(lookup, problems);
        assert(problems.empty() && before.bindings[Action::UseItem] == before.bindings[Action::Interact]);
        // The map's own clash there is the map's: Use Item still goes along.
        cfg["pad_belt_1"] = "back";
        cfg["pad_skill_picker"] = "none";
        const Config map_clash = load_config(lookup, problems);
        assert(problems.empty() && map_clash.bindings[Action::UseItem] == map_clash.bindings[Action::Interact] && map_clash.bindings[Action::FieldAutomap][0] == Bindings::kNone);
        cfg.erase("pad_belt_1");
        cfg.erase("pad_skill_picker");
        cfg["pad_main_skill"] = "right_trigger";
        cfg["pad_skill_south"] = "none";
        cfg["pad_interact"] = "south";                             // a panel's click: Use Item keeps its own
        const Config own = load_config(lookup, problems);
        assert(problems.empty() && own.bindings[Action::Interact][0] == Button::South && own.bindings[Action::UseItem][0] == Button::RightStick);
    }
    // A rebound button does its new action, and the old one nothing.
    {
        Config config;
        config.bindings[Action::Inventory] = { Button::Back, Bindings::kNone };
        config.bindings[Action::QuestLog] = { Button::North, Bindings::kNone };
        Mapper mapper{ config };
        const Actions frame_26 = mapper.step(with(Button::Back), Context::Panel, 0.016f);
        assert(has(frame_26, Key::Inventory));
        (void)mapper.step(Sample{}, Context::Panel, 0.016f);
        const Actions north = mapper.step(with(Button::North), Context::Panel, 0.016f);
        assert(has(north, Key::QuestLog) && !has(north, Key::Inventory));
    }
    // Left-handed: the right stick walks, the left one aims (in the field) and moves the cursor.
    {
        Config config;
        config.swap_sticks = true;
        Mapper mapper{ config };
        Sample sticks; sticks.rx = 1.f; sticks.ly = 1.f;
        const Actions field = mapper.step(sticks, Context::Game, 0.016f);
        assert(field.move_active && field.move_x > 0.99f && field.aim_active && field.aim_y > 0.99f);
        (void)mapper.step({}, Context::Panel, 0.016f);
        const Actions panel = mapper.step(sticks, Context::Panel, 0.016f);
        assert(panel.snap_y == 1 && panel.snap_x == 0 && panel.move_active && !panel.aim_active);
    }
    // Swapped confirm: east clicks in the menus and south backs out.
    {
        Config config;
        config.swap_confirm = true;
        Mapper mapper{ config };
        const Actions frame_27 = mapper.step(with(Button::East), Context::Menu, 0.016f);
        assert(frame_27.click_press);
        (void)mapper.step(Sample{}, Context::Menu, 0.016f);
        const Actions south = mapper.step(with(Button::South), Context::Menu, 0.016f);
        assert(has(south, Key::Escape) && !south.click_press);
    }
    // In the field A is a slot, RT is the main skill, the right stick's
    // click interacts, and View held opens the wheel. A panel still clicks with A.
    {
        Mapper mapper;
        const Actions south = mapper.step(with(Button::South), Context::Game, 0.016f);
        assert(south.skill_slot == 0 && !south.click_press && !has(south, Key::Inventory));
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        Sample trigger; trigger.right_trigger = 1.f;
        const Actions main_skill = mapper.step(trigger, Context::Game, 0.016f);
        assert(main_skill.main_skill && main_skill.main_skill_down && !main_skill.click_press);
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions interact = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(interact.interact_press && !interact.skill_picker);
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        (void)mapper.step(with(Button::Back), Context::Game, 0.016f);
        const Actions wheel = mapper.step(with(Button::Back), Context::Game, kHoldMenuSeconds);
        assert(wheel.skill_picker && !wheel.interact_press);
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions frame_28 = mapper.step(with(Button::South), Context::Panel, 0.016f);
        assert(frame_28.click_press);
        (void)mapper.step(Sample{}, Context::Panel, 0.016f);
        const Actions frame_29 = mapper.step(with(Button::RightShoulder), Context::Shop, 0.016f);
        assert(frame_29.tab_step == 1);
    }
    // LT alone never swaps weapons, however short; LT held and the right stick's click does, and doesn't interact.
    {
        Sample trigger;
        trigger.left_trigger = 1.f;
        Sample both = trigger;
        both.held[std::size_t(Button::RightStick)] = true;
        for (const int second_set : { 0, 1 }) {
            Config config;
            config.second_set = second_set;
            Mapper mapper{ config };
            const Actions with_set = mapper.step(trigger, Context::Game, 0.016f);
            assert(with_set.modifier_held);
            const Actions swapped = mapper.step(both, Context::Game, 0.016f);
            assert(swapped.swap_press && !swapped.interact_press);
            const Actions swap_held = mapper.step(both, Context::Game, 0.016f);
            assert(!swap_held.swap_press);     // one a click
            const Actions done = mapper.step(Sample{}, Context::Game, 0.016f);
            assert(!done.swap_press && !done.modifier_held && done.keys.empty());   // a set that a press changes is back too
        }
        Mapper mapper;
        const Actions tapped = mapper.step(trigger, Context::Game, 0.016f), let_go = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!tapped.swap_press && !let_go.swap_press && !has(let_go, Key::SwapWeapons));
        const Actions alone = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(alone.interact_press && !alone.swap_press);
        (void)mapper.step(Sample{}, Context::Panel, 0.016f);
        const Actions in_panel = mapper.step(both, Context::Panel, 0.016f);
        assert(!in_panel.swap_press);
        // Not where that click has a swap or a second skill of its own.
        assert(swap_chord(Bindings{}) && !swap_chord(resurrected_bindings()));
        Bindings skill_there;
        skill_there[Action::Interact] = { Bindings::kNone, Bindings::kNone };
        skill_there[Action::SkillLeft] = { Button::RightStick, Bindings::kNone };
        assert(!swap_chord(skill_there));
    }
    // LT held and the left stick's click opens the chat line, and doesn't toggle running; alone it toggles, in a panel it's no chat.
    {
        Sample both;
        both.left_trigger = 1.f;
        both.held[std::size_t(Button::LeftStick)] = true;
        Mapper mapper;
        const Actions chat = mapper.step(both, Context::Game, 0.016f);
        const Actions chat_held = mapper.step(both, Context::Game, 0.016f);
        assert(chat.chat_press && !has(chat, Key::ToggleRun) && !chat_held.chat_press);
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions run = mapper.step(with(Button::LeftStick), Context::Game, 0.016f);
        assert(!run.chat_press && has(run, Key::ToggleRun));
        (void)mapper.step(Sample{}, Context::Shop, 0.016f);
        const Actions in_shop = mapper.step(both, Context::Shop, 0.016f);
        assert(!in_shop.chat_press);
        Bindings skill_there;
        skill_there[Action::ToggleRun] = { Bindings::kNone, Bindings::kNone };
        skill_there[Action::SkillLeft] = { Button::LeftStick, Bindings::kNone };
        assert(chat_chord(Bindings{}) && !chat_chord(skill_there));
    }
    // A cfg that only sets the flag gets the defaults, including RT and the
    // slots. One the old layout saved (no flag, its own pad_primary) is
    // reported and gets the defaults, not its Attack / Use on the face buttons.
    {
        std::map<std::string, std::string> cfg{ { "pad_skill_buttons", "1" } };
        const auto lookup = [&](const char* key) { const auto found = cfg.find(key); return found == cfg.end() ? nullptr : &found->second; };
        std::vector<std::string> problems;
        const Config loaded = load_config(lookup, problems);
        assert(problems.empty() && loaded.bindings == Bindings{});
        assert(loaded.bindings[Action::MainSkill][0] == Button::RightTrigger);
        assert(loaded.bindings[Action::Primary][0] == Button::South);
        cfg = { { "pad_primary", "south,right_trigger" }, { "pad_inventory", "north" }, { "pad_deadzone", "20" } };
        const Config old = load_config(lookup, problems);
        assert(problems.size() == 1 && old.bindings == Bindings{} && old.deadzone == 0.2f);
        problems.clear();
        cfg = { { "pad_skill_buttons", "0" }, { "pad_quest_log", "none" } };   // no pad_primary: still the old layout's
        const Config partial = load_config(lookup, problems);
        assert(problems.size() == 1 && partial.bindings == Bindings{});
        problems.clear();
        cfg = { { "pad_deadzone", "20" } };                                     // no button lines: nothing to report
        const Config settings_only = load_config(lookup, problems);
        assert(problems.empty() && settings_only.deadzone == 0.2f);
    }
    // A held d-pad repeats in a panel after the delay, and the field's belt does not.
    {
        Mapper field;
        Sample right = with(Button::DpadRight);
        int belts = 0;
        for (int frame = 0; frame < 20; ++frame) if (has(field.step(right, Context::Game, 0.05f), Key::Belt4)) ++belts;
        const Actions frame_41 = field.step(right, Context::Game, 0.05f);
        assert(belts == 1 && frame_41.snap_x == 0);
        field.step(Sample{}, Context::Panel, 0.05f);
        Mapper panel;
        const Actions frame_42 = panel.step(right, Context::Panel, 0.05f);
        assert(frame_42.snap_x == 1);
        int extra = 0;
        for (int frame = 0; frame < 5; ++frame) extra += panel.step(right, Context::Panel, 0.05f).snap_x;
        assert(extra == 0);
        const Actions frame_43 = panel.step(right, Context::Panel, 0.10f);
        assert(frame_43.snap_x == 1);
        const Actions frame_44 = panel.step(Sample{}, Context::Panel, 0.05f);
        assert(frame_44.snap_x == 0);
    }
    // X drops in the inventory and buys in a shop.
    {
        Mapper skill;
        const Actions dropped = skill.step(with(Button::West), Context::Panel, 0.016f);
        assert(dropped.drop_press && !has(dropped, Key::Character));
        skill.step(Sample{}, Context::Shop, 0.016f);
        const Actions bought = skill.step(with(Button::West), Context::Shop, 0.016f);
        assert(bought.trade_press && !bought.drop_press);
        // The left stick's click on an item screen (repair, the stash's Send all): one press, then what holds it.
        skill.step(Sample{}, Context::Shop, 0.016f);
        const Actions repair = skill.step(with(Button::LeftStick), Context::Shop, 0.016f);
        const Actions repair_held = skill.step(with(Button::LeftStick), Context::Shop, 0.016f);
        assert(repair.stick_press && repair.stick_down && !repair_held.stick_press && repair_held.stick_down);
        skill.step(Sample{}, Context::Panel, 0.016f);
        const Actions elsewhere = skill.step(with(Button::LeftStick), Context::Panel, 0.016f);
        assert(elsewhere.stick_press && elsewhere.stick_down);     // the stash's Send all (ClientSession::drive_pad_stow)
        skill.step(Sample{}, Context::Game, 0.016f);
        const Actions in_field = skill.step(with(Button::LeftStick), Context::Game, 0.016f);
        assert(!in_field.stick_press);
    }
    // LT and the belt: the mercenary's potion.
    {
        Mapper mapper;
        Sample both = with(Button::DpadLeft);
        both.left_trigger = 1.f;
        const Actions fed = mapper.step(both, Context::Game, 0.016f);
        assert(fed.merc_belt == 2 && fed.keys.empty());
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions own = mapper.step(with(Button::DpadLeft), Context::Game, 0.016f);
        assert(own.merc_belt == -1 && has(own, Key::Belt3));
    }
    // The second set by a press: on until the next one.
    {
        Config config;
        config.second_set = 1;
        Mapper mapper{ std::move(config) };
        Sample trigger;
        trigger.left_trigger = 1.f;
        const Actions set_on = mapper.step(trigger, Context::Game, 0.016f);
        assert(set_on.modifier_held);
        const Actions kept = mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions merc = mapper.step(with(Button::DpadUp), Context::Game, 0.016f);
        assert(kept.modifier_held && merc.merc_belt == 0);
        // The press back, a potion with it: the hero's own.
        Sample with_potion = trigger;
        with_potion.held[std::size_t(Button::DpadLeft)] = true;
        const Actions own = mapper.step(with_potion, Context::Game, 0.016f), after = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!own.modifier_held && own.merc_belt == -1 && has(own, Key::Belt3) && !after.modifier_held);
        // Held as a panel closes, it isn't a press.
        (void)mapper.step(trigger, Context::Panel, 0.016f);
        const Actions closed = mapper.step(trigger, Context::Game, 0.016f);
        assert(!closed.modifier_held);
    }
    // Interact on one slot's button and one of its own: the slot's is the slot's press, the other is Interact.
    {
        Config config;
        config.bindings[Action::Interact] = { Button::South, Button::RightStick };
        assert(shares_interact(config.bindings, 0) && !shares_interact(config.bindings, 1));
        Mapper mapper{ config };
        const Actions slot = mapper.step(with(Button::South), Context::Game, 0.016f);
        assert(slot.skill_slot == 0 && !slot.interact_press && !slot.interact_down);
        const Actions click = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(click.interact_press && click.interact_down);
        config.bindings[Action::Interact] = { Button::South, Button::East };
        assert(shares_interact(config.bindings, 0) && shares_interact(config.bindings, 1));
    }
    // The map on the wheel's button and one of its own: only the shared one waits to see whether it's held.
    {
        Config config;
        config.bindings[Action::FieldAutomap] = { Button::Back, Button::RightStick };
        config.bindings[Action::Interact] = { Bindings::kNone, Bindings::kNone };
        Mapper mapper{ config };
        const Actions at_once = mapper.step(with(Button::RightStick), Context::Game, 0.016f);
        assert(has(at_once, Key::Automap));
        (void)mapper.step(Sample{}, Context::Game, 0.016f);
        const Actions waits = mapper.step(with(Button::Back), Context::Game, 0.016f), tapped = mapper.step(Sample{}, Context::Game, 0.016f);
        assert(!has(waits, Key::Automap) && has(tapped, Key::Automap));
    }
    // A shop's own use of a button gives way to an action bound to it.
    {
        Config config;
        Mapper plain{ config };
        Sample trigger;
        trigger.left_trigger = 1.f;
        const Actions jumps = plain.step(trigger, Context::Shop, 0.016f);
        assert(jumps.side_jump);
        config.bindings[Action::Trade] = { Button::LeftTrigger, Bindings::kNone };
        Mapper trades{ std::move(config) };
        const Actions trade = trades.step(trigger, Context::Shop, 0.016f);
        assert(!trade.side_jump);
        const Actions compares = trades.step(with(Button::North), Context::Shop, 0.016f);
        assert(compares.compare_press);
    }
    // Who has the screen: in the game a moved mouse doesn't take it from the pad, a click or a key does.
    assert(!mouse_takes_over(0, true, true, true) && mouse_takes_over(0, false, true, true) && mouse_takes_over(0, true, false, true));
    assert(!mouse_takes_over(1, false, true, true) && mouse_takes_over(1, true, true, false));   // "Controller" needs a pad
    // Aim assist: a foe 60 degrees off the stick is taken as standard and strong, not light; without the stick nothing changes.
    {
        const std::array<Candidate, 1> foes{ { { 7, 1.f, 1.732f } } };
        const auto with_assist = [&](int assist, bool steering) {
            Aim aim;
            aim.steering = steering;
            return pick_target(0, 0, 1, 0, foes, -1, assisted(aim, assist));
        };
        assert(with_assist(0, true) == 0 && with_assist(1, true) == 0 && with_assist(2, true) == -1 && with_assist(2, false) == 0);
        const std::array<Candidate, 1> side{ { { 7, .4f, 1.95f } } };
        Aim aim;
        aim.steering = true;
        assert(pick_target(0, 0, 1, 0, side, -1, aim) == -1 && pick_target(0, 0, 1, 0, side, -1, assisted(aim, 1)) == 0);
        assert(place_pull(1) > place_pull(0) && place_pull(2) == 0.f);
    }
    // A hit shakes by its size; healing, a small hit and a new character don't.
    {
        HitShake shake;
        const float fresh = shake.step(100, 100), scratch = shake.step(97, 100);
        assert(fresh == 0.f && scratch == 0.f);
        const float hit = shake.step(77, 100), healed = shake.step(90, 100), worse = shake.step(20, 100);
        assert(hit > .3f && hit < 1.f && healed == 0.f && worse > hit);
        const float other = shake.step(10, 200), nobody = shake.step(0, 0);
        assert(other == 0.f && nobody == 0.f);
    }
    // A on the character list starts that save. A on a button does not.
    assert(starts_character(true, false, 2, 0, 4));
    assert(starts_character(true, false, -1, 1, 4));
    assert(!starts_character(true, true, 2, 1, 4));
    assert(!starts_character(true, true, -1, 1, 4));
    assert(!starts_character(false, false, 2, 1, 4));
    assert(!starts_character(true, false, -1, -1, 4));
    assert(!starts_character(true, false, -1, 0, 0));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gamepad: %s\n", error.what());
    return 1;
}