// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
#include "input/touch/layout.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>

namespace {
using namespace d2d::client::touch;

constexpr std::array kFight{ int(kAttackButton), int(kSkillFirst), kSkillFirst + 1, kSkillFirst + 2, kSkillFirst + 3, kSkillFirst + 4, kSkillFirst + 5, kSkillFirst + 6, kSkillFirst + 7, int(kLife), int(kMana),
                             int(kPage), int(kWeapon), int(kRejuvenation), int(kMenu), int(kMap), int(kInteract) };

// Every round control the state shows is whole on the safe area, and none is over another.
void check_apart(const Layout& layout) {
    for (std::size_t one = 0; one < kFight.size(); ++one) {
        const auto& box = layout[kFight[one]];
        if (!box.shown()) continue;
        assert(box.x >= safe_inset.left - .01f && box.x + box.width <= viewport_width - safe_inset.right + .01f);
        assert(box.y >= safe_inset.top - .01f && box.y + box.height <= viewport_height - safe_inset.bottom + .01f);
        assert(button_at(layout, box.centre_x(), box.centre_y()) == kFight[one]);
        for (std::size_t two = one + 1; two < kFight.size(); ++two) {
            const auto& other = layout[kFight[two]];
            if (!other.shown()) continue;
            const float apart = std::hypot(box.centre_x() - other.centre_x(), box.centre_y() - other.centre_y());
            if (apart < (box.width + other.width) / 2) std::fprintf(stderr, "%d over %d at %g\n", kFight[one], kFight[two], double(viewport_width));
            assert(apart >= (box.width + other.width) / 2);
        }
    }
}
} // namespace

int main() try {
    // Real screens in landscape, their height in millimetres: a Galaxy S24 Ultra, an iPhone 18 Pro, a Switch, a Switch Lite.
    struct Screen { float width, tall_mm; SafeInset inset; };
    for (const auto& screen : { Screen{ 1300, 72.4f, { 60, 0, 60, 21 } }, Screen{ 1300, 72.4f, {} }, Screen{ 1304, 66.9f, { 92, 0, 92, 30 } },
                                Screen{ 1066, 77.2f, {} }, Screen{ 1066, 68.5f, {} } }) {
        viewport_width = screen.width;
        safe_inset = screen.inset;
        const float millimetre = 600.f / screen.tall_mm;
        for (const bool second : { true, false })
            for (const auto& [hurt, drained] : { std::pair{ 0.f, 0.f }, std::pair{ .5f, .5f }, std::pair{ 1.f, 0.f }, std::pair{ 0.f, 1.f }, std::pair{ 1.f, 1.f } }) {
                layout_state = { .second_button = second, .weapon = true, .rejuvenation = true, .interact = true, .hurt = hurt, .drained = drained };
                const auto layout = layout_boxes();
                check_apart(layout);
                assert(layout[kPage].shown() == second);
                // What a fight needs is a fingertip wide; without the II button the skills have its room.
                for (int slot = 0; slot < kArcSkills; ++slot) assert(layout.skill(slot).width >= (second ? 8.7f : 10.f) * millimetre);
                for (const int globe : { int(kLife), int(kMana) }) assert(layout[globe].width >= 8.5f * millimetre);
                for (const int button : { int(kMenu), int(kMap) }) assert(layout[button].width >= 6.4f * millimetre);
                assert(layout[kLife].width >= (1.f + .5f * hurt) * 2 * 100 / 2.4f - .1f);
                assert(layout[kMana].width >= (1.f + .35f * drained) * 2 * 92 / 2.4f - .1f);
                // The left thumb keeps the stick: no control but it is on that half.
                for (const int button : kFight) assert(!layout[button].shown() || layout[button].x >= layout.move.x + layout.move.width);
                assert(layout.move_visual.x >= safe_inset.left && layout.move.contains(layout.move_visual.centre_x(), layout.move_visual.centre_y()));
                const auto warning = warning_place(layout, 33.f, 59.f);
                assert(warning.x > viewport_width * .5f && warning.x + warning.width <= layout[kChat].x - 10.f && warning.y >= safe_inset.top);
                layout_state.moved[std::size_t(kChat)] = { -50.f, 0.f };
                const auto moved = layout_boxes();
                assert(warning_place(moved, 33.f, 59.f).x + 33.f <= moved[kChat].x - 10.f);   // on past a button put in its way
                layout_state.moved[std::size_t(kChat)] = {};
                assert(layout.quest_track.y + layout.quest_track.height <= layout.move.y);
                for (const int globe : { int(kLife), int(kMana) })
                    for (const auto& column : belt_fan(layout[globe])) {
                        assert(column.x >= safe_inset.left && column.x + column.width <= viewport_width - safe_inset.right + .01f && column.y >= safe_inset.top);
                        assert(column.width >= 8.f * millimetre);
                    }
            }
        // The buttons a player may add: each has a place clear of the rest at their largest and of the hero, and the four of them of each other.
        for (const bool second : { true, false }) {
            layout_state = { .second_button = second, .weapon = true, .rejuvenation = true, .interact = true };
            const auto free = free_places();
            for (int extra = 0; extra < kExtraSkills; ++extra) {
                const auto button = std::size_t(kSkillFirst + kArcSkills + extra);
                assert(free[std::size_t(extra)] && !layout_boxes()[int(button)].shown());
                layout_state.extra |= 1U << extra;
                const auto standard = layout_boxes()[int(button)];
                layout_state.moved[button] = { free[std::size_t(extra)]->x - standard.x, free[std::size_t(extra)]->y - standard.y };
            }
            for (const float hurt : { 0.f, 1.f }) for (const float drained : { 0.f, 1.f }) {
                layout_state.hurt = hurt;
                layout_state.drained = drained;
                const auto layout = layout_boxes();
                check_apart(layout);
                for (int extra = 0; extra < kExtraSkills; ++extra) assert(layout.skill(kArcSkills + extra).width >= 8.7f * millimetre && !over_hero(layout.skill(kArcSkills + extra)));
            }
            assert(std::ranges::none_of(free_places(), [](const auto& place) { return place.has_value(); }));
            assert(over_hero(round_box(viewport_width * .5f, 233.f, 30.f)));
        }
        // Layout's window hides none for good: what was moved under it comes back beside it, and the standard places stay.
        layout_state = { .weapon = true, .rejuvenation = true, .interact = true };
        for (int button = 0; button <= kButtonCount; ++button) assert(!out_from_under(button));
        const auto window = arrange_place();
        const auto box_of = [](int button) { const auto layout = layout_boxes(); return button == kButtonCount ? layout.move_visual : layout[button]; };
        for (const int button : { int(kSkillFirst), kSkillFirst + 3, int(kAttackButton), int(kLife), int(kMenu), int(kButtonCount) }) {
            auto& place = button == kButtonCount ? layout_state.stick_moved : layout_state.moved[std::size_t(button)];
            place = { window.centre_x() - box_of(button).centre_x(), window.centre_y() - box_of(button).centre_y() };
            assert(under_arrange(box_of(button)));
            const auto out = out_from_under(button);
            assert(out);
            place = *out;
            if (out->x != 0.f || out->y != 0.f) assert(!under_arrange(box_of(button)) && !over_hero(box_of(button)) && !crowded_ever(button));
            assert(!out_from_under(button));
            place = {};
        }
        layout_state = {};
        const auto plain = layout_boxes();
        for (const int hidden : { int(kWeapon), int(kInteract), int(kRejuvenation) }) assert(!plain[hidden].shown());
        const std::array chips{ int(kChipBag), int(kChipSkills), int(kChipStats), int(kChipQuest), int(kChipBind) };
        for (const int chip : chips) {
            assert(chip_at(plain, plain[chip].centre_x(), plain[chip].centre_y()) == chip);
            assert(button_at(plain, plain[chip].centre_x(), plain[chip].centre_y()) == -1);
        }
        assert(std::abs(to_legacy_x(to_viewport_x(512.f)) - 512.f) < .01f);
    }
    // 640x480 and the plain 800x600: smaller, still whole and apart.
    for (const bool low : { true, false }) {
        viewport_width = band_width = low ? 640.f : 800.f;
        viewport_height = low ? 480.f : 600.f;
        for (const float inset : { 0.f, 24.f }) {
            safe_inset = { inset, inset, inset, inset };
            for (const bool second : { true, false }) { layout_state = { .second_button = second, .hurt = 1.f }; check_apart(layout_boxes()); }
        }
    }
    // A button made as large as it goes is still whole on the screen, one that wasn't moved too.
    safe_inset = {};
    for (const int button : { int(kMenu), int(kMap), int(kAttackButton), int(kSkillFirst) }) {
        layout_state = {};
        layout_state.sized[std::size_t(button)] = kLargest;
        const auto large = layout_boxes()[button];
        assert(large.x >= 0.f && large.y >= 0.f && large.x + large.width <= viewport_width && large.y + large.height <= viewport_height);
    }
    // With no clear place a hidden button stays where it is.
    viewport_width = band_width = 640.f;
    viewport_height = 480.f;
    safe_inset = { 96.f, 96.f, 96.f, 96.f };
    layout_state = {};
    layout_state.moved[kChat] = { -100.f, 50.f };
    const auto nowhere = out_from_under(kChat);
    assert(!nowhere && layout_state.moved[kChat].x == -100.f);
    // A place found for a button is clear of the globes as they are too, halfway grown.
    viewport_width = 1300.f;
    viewport_height = 600.f;
    safe_inset = {};
    layout_state = { .second_button = false, .drained = .5f };
    layout_state.moved[kMana] = { -40.4486f, -78.6436f };
    const auto half_grown = free_places();
    for (const auto& place : half_grown) {
        const auto globe = layout_boxes()[kMana];
        assert(!place || std::hypot(place->centre_x() - globe.centre_x(), place->centre_y() - globe.centre_y()) >= (place->width + globe.width) * .5f);
    }
    // So is one on a screen whose edges hold buttons back, and a button added there shows where it was offered.
    safe_inset = { 96.f, 96.f, 96.f, 96.f };
    layout_state = {};
    layout_state.moved[kChat] = { 240.f, 500.f };
    const auto held_back = free_places();
    assert(held_back[3]);
    for (int extra = 0; extra < kExtraSkills; ++extra) {
        const auto& place = held_back[std::size_t(extra)];
        if (!place) continue;
        const int button = kSkillFirst + kArcSkills + extra;
        const auto kept = layout_state;
        layout_state.extra |= 1U << extra;
        const auto own = layout_boxes()[button];
        layout_state.moved[std::size_t(button)] = { place->x - own.x, place->y - own.y };
        const auto shown = layout_boxes()[button];
        assert(std::abs(shown.x - place->x) < .01f && std::abs(shown.y - place->y) < .01f && !crowded(layout_boxes(), button));
        layout_state = kept;
    }
    safe_inset = {};
    // A dragged button goes with the finger all the way, and takes no other with it, whatever edge is held back.
    for (const float width : { 1300.f, 1067.f })
        for (const float foot : { 0.f, 12.f, 20.f, 40.f })
            for (const int dragged : { int(kWeapon), int(kMenu), int(kMap), int(kLife), int(kMana), int(kChat), int(kAttackButton), int(kRejuvenation) }) {
                viewport_width = width;
                safe_inset = { 0.f, 0.f, 0.f, foot };
                layout_state = { .weapon = true, .rejuvenation = true, .interact = true };
                const auto before = layout_boxes();
                for (float gone = 0.f; gone <= 300.f; gone += 10.f) {
                    layout_state.moved[std::size_t(dragged)] = { -gone, gone / 2 };
                    const auto after = layout_boxes();
                    for (const int button : kFight) {
                        const auto& was = before[button];
                        const float to_x = button == dragged ? std::max(was.x - gone, 0.f) : was.x;
                        const float to_y = button == dragged ? std::min(was.y + gone / 2, viewport_height - foot - was.height) : was.y;
                        assert(std::abs(after[button].x - to_x) < .01f && std::abs(after[button].y - to_y) < .01f);
                    }
                }
                layout_state.moved[std::size_t(dragged)] = {};
                layout_state.sized[std::size_t(dragged)] = kLargest;
                const auto large = layout_boxes();
                for (const int button : kFight) assert(button == dragged || (large[button].x == before[button].x && large[button].y == before[button].y));
            }
    safe_inset = {};
    // On a view narrower than a potion's button nothing breaks.
    viewport_width = 50.f;
    const auto narrow = belt_fan({ 0.f, 0.f, 40.f, 40.f });
    assert(narrow[0].x == 0.f);
    viewport_width = band_width = 800.f;
    viewport_height = 600.f;
    // The player's own places: kept, and never off the screen.
    safe_inset = { 10, 10, 10, 10 };
    layout_state = {};
    const auto standard = layout_boxes();
    layout_state.moved[kMana] = { -60, -20 };
    layout_state.moved[kAttackButton] = { 900, 900 };
    layout_state.stick_moved = { -900, 0 };
    const auto moved = layout_boxes();
    assert(std::abs(moved[kMana].x - (standard[kMana].x - 60)) < .01f && std::abs(moved[kMana].y - (standard[kMana].y - 20)) < .01f);
    assert(moved[kAttackButton].x + moved[kAttackButton].width <= 790.01f && moved[kAttackButton].y + moved[kAttackButton].height <= 590.01f);
    assert(moved.move_visual.x == 10.f);
    layout_state = {};
    assert(!crowded(standard, kMana) && !crowded(standard, kButtonCount));
    layout_state.moved[kMana] = { standard[kLife].x - standard[kMana].x, standard[kLife].y - standard[kMana].y };
    assert(crowded(layout_boxes(), kMana) && crowded(layout_boxes(), kLife));
    layout_state = {};
    // Room for the life globe grown whole, though it's small now.
    layout_state.weapon = true;
    const auto full = layout_boxes();
    layout_state.moved[kWeapon] = { full[kLife].centre_x() - full[kWeapon].centre_x(), full[kLife].y - full[kWeapon].y - full[kWeapon].height - 3.f };
    assert(!crowded(layout_boxes(), kWeapon) && crowded_ever(kWeapon) && layout_state.hurt == 0.f && !crowded_ever(kMana));
    layout_state = {};
    // Its own size, round the same middle.
    layout_state.sized[kMana] = 2;
    const auto sized = layout_boxes();
    assert(std::abs(sized[kMana].width - standard[kMana].width * 1.2f) < .01f && std::abs(sized[kMana].centre_x() - standard[kMana].centre_x()) < .01f);
    layout_state = {};
    assert(hurt_growth(.5f) == 0.f && hurt_growth(1.f) == 0.f && hurt_growth(.2f) == 1.f && hurt_growth(0.f) == 1.f);
    assert(std::abs(hurt_growth(.35f) - .5f) < .01f);
    safe_inset = {};
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
