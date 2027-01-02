// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/help.hpp"

#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client::touch {
namespace {

constexpr float kStep = 12.f, kApart = 6.f, kFromEdge = 6.f;
constexpr float kOutOfPlace = 50000.f, kCrosses = 500.f, kBehindPlate = 1200.f, kOverButton = 1500.f, kInsteadCosts = 60.f, kNearerAnother = 400.f, kTidy = 600.f, kLong = 90.f, kLongCosts = 5.f, kSteep = .8f, kRowCosts = 40.f;

Box grown(const Box& box, float margin) { return { box.x - margin, box.y - margin, box.width + 2 * margin, box.height + 2 * margin }; }
bool meet(const Box& one, const Box& other) { return one.x < other.x + other.width && other.x < one.x + one.width && one.y < other.y + other.height && other.y < one.y + one.height; }

HelpLine line_to(const Box& plate, const Box& control) {
    const float x = control.centre_x(), y = control.centre_y();
    const float from_x = std::clamp(x, plate.x, plate.x + plate.width), from_y = std::clamp(y, plate.y, plate.y + plate.height);
    const float away = std::max(std::hypot(x - from_x, y - from_y), 1.f), share = std::max(0.f, 1.f - control.width * .5f / away);
    return { from_x, from_y, from_x + (x - from_x) * share, from_y + (y - from_y) * share };
}

float side_of(const HelpLine& line, float x, float y) { return (line.to_x - line.from_x) * (y - line.from_y) - (line.to_y - line.from_y) * (x - line.from_x); }
bool cross(const HelpLine& one, const HelpLine& other) {
    return side_of(one, other.from_x, other.from_y) * side_of(one, other.to_x, other.to_y) < 0.f && side_of(other, one.from_x, one.from_y) * side_of(other, one.to_x, one.to_y) < 0.f;
}
/** How near a line comes to a point. */
float past(const HelpLine& line, float x, float y) {
    const float across = line.to_x - line.from_x, down = line.to_y - line.from_y, whole = across * across + down * down;
    const float share = whole <= 0.f ? 0.f : std::clamp(((x - line.from_x) * across + (y - line.from_y) * down) / whole, 0.f, 1.f);
    return std::hypot(line.from_x + across * share - x, line.from_y + down * share - y);
}
bool through(const HelpLine& line, const Box& box) {
    if (box.contains(line.from_x, line.from_y) || box.contains(line.to_x, line.to_y)) return true;
    const float right = box.x + box.width, foot = box.y + box.height;
    return cross(line, { box.x, box.y, right, foot }) || cross(line, { right, box.y, box.x, foot });
}

/** From rim to rim: each skill button added, and each of the first four that stands apart, to the nearest joined already. */
std::vector<HelpLine> skill_links(const Layout& layout) {
    constexpr float kTogether = 34.f;
    std::vector<HelpLine> out;
    std::vector<int> joined{ 0 }, left;
    for (int slot = 1; slot < kSkillButtons; ++slot) if (layout.skill(slot).shown()) left.push_back(slot);
    while (!left.empty()) {
        float least = std::numeric_limits<float>::max();
        int from = 0, next = left.front();
        for (const int slot : left)
            for (const int other : joined) {
                const auto &one = layout.skill(other), &two = layout.skill(slot);
                const float gap = std::hypot(one.centre_x() - two.centre_x(), one.centre_y() - two.centre_y()) - (one.width + two.width) * .5f;
                if (gap < least) { least = gap; from = other; next = slot; }
            }
        const auto &one = layout.skill(from), &two = layout.skill(next);
        if (next >= kArcSkills || least > kTogether) {
            const float across = two.centre_x() - one.centre_x(), down = two.centre_y() - one.centre_y(), whole = std::max(std::hypot(across, down), 1.f);
            const float begins = one.width * .5f / whole, ends = 1.f - two.width * .5f / whole;
            out.push_back({ one.centre_x() + across * begins, one.centre_y() + down * begins, one.centre_x() + across * ends, one.centre_y() + down * ends });
        }
        joined.push_back(next);
        std::erase(left, next);
    }
    return out;
}

/** The stick with its ring and the runner on top of it. */
Box stick_place(const Layout& layout) {
    const auto& stick = layout.move_visual;
    return stick.shown() ? round_box(stick.centre_x(), stick.centre_y(), 113.f * layout_scale()) : Box{};
}

/** The controls on the screen, the stick with them. */
std::vector<Box> controls_of(const Layout& layout) {
    std::vector<Box> out;
    for (int button = 0; button < kButtonCount; ++button)
        if (layout[button].shown() && !(button >= kChipBag && button <= kChipBind)) out.push_back(layout[button]);
    if (layout.move_visual.shown()) out.push_back(stick_place(layout));
    return out;
}

} // namespace

std::vector<HelpNote> help_notes(const Layout& layout, SecondSkills way) {
    std::vector<HelpNote> out;
    const auto add = [&](std::string_view name, std::string_view line, std::vector<Box> about, bool stick = false) {
        std::erase_if(about, [](const Box& box) { return !box.shown(); });
        if (!about.empty()) out.push_back({ name, line, std::move(about), {}, {}, stick });
    };
    const auto instead = [&](int first) {
        for (int slot = 0; slot < kArcSkills; ++slot) if (slot != first && layout.skill(slot).shown()) out.back().instead.push_back(layout.skill(slot));
    };
    add("Move", "Double-tap to run or walk", { stick_place(layout) }, true);
    if (const auto stick = stick_place(layout); stick.shown() && viewport_width >= 1000.f) {   // its ring, at the side towards the middle; a narrow screen has no room
        const float side = stick.centre_x() < viewport_width * .5f ? 1.f : -1.f;
        add("Stamina", "The ring shows what is left", { round_box(stick.centre_x() + side * stick.width * .4f, stick.centre_y(), stick.width * .03f) });
    }
    std::vector<Box> corners;                                // one line for those in a row, and one for each that's been moved off it
    const Box* before = nullptr;
    for (const int button : { int(kChat), int(kNames), int(kMap), int(kMenu) }) {
        const auto& box = layout[button];
        if (!box.shown()) continue;
        if (!before || std::hypot(box.centre_x() - before->centre_x(), box.centre_y() - before->centre_y()) > box.width * 1.6f) corners.push_back(box);
        before = &box;
    }
    add("Chat, item names, map, menu", "", std::move(corners));
    add("Other weapon", "", { layout[kWeapon] });
    add("Life potion", "Grows when you are hurt", { layout[kLife] });
    add("Mana potion", "", { layout[kMana] });
    add("Rejuvenation", "", { layout[kRejuvenation] });
    add("Get, talk, use", "Tap for one item, hold for more", { layout[kInteract] });
    add("Aim", "Hold a skill, then drag", { layout.skill(1) });
    if (out.back().name == "Aim") instead(1);
    add("Skills", way == SecondSkills::Flick ? "Tap: large skill. Flick: small skill" : way == SecondSkills::Button ? "Tap: large skill. II: small skill" : "Tap: large. Flick or II: small", { layout.skill(0) });
    if (out.back().name == "Skills") { out.back().links = skill_links(layout); instead(0); }
    add("Attack", "Hold to keep attacking", { layout[kAttackButton] });
    return out;
}

Box help_close() { return { safe_inset.left + 10.f, safe_inset.top + 10.f, 175.f, 75.f }; }
Box help_title() { const auto close = help_close(); return { close.x + close.width + 12.f, close.y, 250.f, 56.f }; }

HelpPlan help_plan(const Layout& layout, std::span<const HelpNote> notes, std::span<const HelpSize> sizes) {
    std::vector<HelpPlate> out(notes.size());
    const auto controls = controls_of(layout);
    const auto close = grown(help_close(), kApart), title = help_title();
    const float left = safe_inset.left + kFromEdge, top = safe_inset.top + kFromEdge;
    const auto stands_on = [&](std::size_t which, const Box& box) {
        float sum = 0.f;
        const auto room = grown(box, kApart);
        if (meet(box, close) || meet(box, title)) sum += kOutOfPlace;
        for (const auto& control : controls) if (meet(room, control)) sum += kOutOfPlace;
        for (std::size_t other = 0; other < out.size(); ++other) if (other != which && out[other].box.shown() && meet(room, out[other].box)) sum += kOutOfPlace;
        return sum;
    };
    const auto cost = [&](std::size_t which, const Box& box, const std::vector<HelpLine>& lines, const std::vector<Box>& about) {
        float sum = 0.f;
        for (std::size_t at = 0; at < lines.size(); ++at) {
            const auto& line = lines[at];
            const auto& own = about[at];
            const float length = std::hypot(line.to_x - line.from_x, line.to_y - line.from_y);
            sum += length + kLongCosts * std::max(length - kLong, 0.f) + kSteep * std::abs(line.to_y - line.from_y) * (notes[which].stick ? 0.f : 1.f);
            if (through(line, close) || through(line, title)) sum += kBehindPlate;
            for (const auto& control : controls)
                if ((control.x != own.x || control.y != own.y) && !control.contains(own.centre_x(), own.centre_y()) && past(line, control.centre_x(), control.centre_y()) < control.width * .5f + 2.f) sum += kOverButton;
        }
        // Beside another's button it would be read as that one's.
        const auto apart = [&](const Box& control) {
            const float x = std::clamp(control.centre_x(), box.x, box.x + box.width), y = std::clamp(control.centre_y(), box.y, box.y + box.height);
            return std::hypot(control.centre_x() - x, control.centre_y() - y) - control.width * .5f;
        };
        const float own = apart(about.front());
        if (std::ranges::any_of(controls, [&](const Box& control) { return std::ranges::find(about, control) == about.end() && !control.contains(about.front().centre_x(), about.front().centre_y()) && apart(control) < own - 4.f; })) sum += kNearerAnother;
        if (notes[which].stick) sum += std::abs(box.centre_x() - notes[which].about[0].centre_x()) * 2.f + (box.y > notes[which].about[0].y ? kOverButton : 0.f);
        for (const auto& note : notes)
            for (const auto& link : note.links) {
                if (through(link, grown(box, 2.f))) sum += kBehindPlate;
                for (const auto& line : lines) if (cross(line, link)) sum += kCrosses;
            }
        for (std::size_t other = 0; other < out.size(); ++other) {
            if (other == which || !out[other].box.shown()) continue;
            for (const auto& line : lines) {
                if (through(line, grown(out[other].box, 2.f))) sum += kBehindPlate;
                for (const auto& theirs : out[other].lines) if (cross(line, theirs)) sum += kCrosses;
            }
            for (const auto& theirs : out[other].lines) if (through(theirs, grown(box, 2.f))) sum += kBehindPlate;
        }
        return sum;
    };
    // Each in turn where it's best, then again now that the others have their places. Who goes first decides who's crowded
    // out, so several orders are tried, and the one with the fewest crossings stays.
    constexpr int kRounds = 3;
    const std::size_t middle = notes.size() / 2, last_note = notes.size() - 1;
    struct Order { bool back; std::size_t from; };
    HelpPlan kept;
    float cheapest = std::numeric_limits<float>::max();
    for (const auto& order : { Order{ true, 0 }, Order{ true, middle }, Order{ false, 0 }, Order{ false, middle }, Order{ false, last_note } }) {
        out.assign(notes.size(), {});
        for (int turn = 0; turn < kRounds * int(notes.size()); ++turn) {
            const std::size_t place = (std::size_t(turn) + order.from) % notes.size();
            const std::size_t which = order.back ? last_note - place : place;
            out[which] = {};
            const auto& size = sizes[which];
            HelpPlate best;
            float least = std::numeric_limits<float>::max();
            for (const bool row : { false, true }) {
                const float width = row ? size.row_width : size.width, height = row ? size.row_height : size.height;
                if (width <= 0.f) continue;
                const float lowest = viewport_height - safe_inset.bottom - kFromEdge - height, last = viewport_width - safe_inset.right - kFromEdge - width;
                // In steps, and at the far edges whatever the step.
                for (float y = top, next_y = 0.f; y <= lowest; y = next_y) {
                    next_y = y < lowest ? std::min(y + kStep, lowest) : lowest + 1.f;
                    for (float x = left, next_x = 0.f; x <= last; x = next_x) {
                        next_x = x < last ? std::min(x + kStep, last) : last + 1.f;
                        const float covers = stands_on(which, { x, y, width, height }) + (row ? kRowCosts : 0.f);
                        if (covers >= least) continue;
                        const auto attempt = [&](const std::vector<Box>& about, float more) {
                            HelpPlate tried{ { x, y, width, height }, row, {}, about };
                            for (const auto& control : about) tried.lines.push_back(line_to(tried.box, control));
                            if (const float sum = cost(which, tried.box, tried.lines, about) + more + covers; sum < least) { least = sum; best = std::move(tried); }
                        };
                        attempt(notes[which].about, 0.f);
                        for (const auto& other : notes[which].instead) attempt({ other }, kInsteadCosts);
                    }
                }
            }
            out[which] = std::move(best);
        }
        float sum = 0.f;
        for (std::size_t which = 0; which < out.size(); ++which)   // one the screen is too small for has no plate
            sum += out[which].box.shown() ? stands_on(which, out[which].box) + cost(which, out[which].box, out[which].lines, out[which].about) : kOutOfPlace;
        if (sum < cheapest) { cheapest = sum; kept = { out, sum < kTidy }; }
        if (kept.tidy) break;
    }
    return kept;
}

} // namespace d2d::client::touch
