// SPDX-License-Identifier: GPL-3.0-or-later
#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/loot_chooser.hpp"
#include "input/loot_radial.hpp"
#include "input/pad_glyph.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/loot_wheel.hpp"
#include "items/loot_rank.hpp"
#include "panels/pad_prompt.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"
#include "skills/pad.hpp"
#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <font.hpp>
#include <items/inventory.hpp>
#include <items/item_text.hpp>
#include <items/loot.hpp>
#include <palette.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// How far an item on the open wheel may be, in tiles: twice the reach that
// lists them, as fetching one walks the character off its spot.
constexpr float kLootListReach = 7.f;

auto ClientSession::loot_choices(const PadPlayer& player_pad, const UnitState& unit, bool for_touch) const -> std::vector<LootChoice> {
    std::vector<LootChoice> choices;
    std::unordered_map<int, int> ranks;
    for (const auto& item : view.ground) {
        const std::array<pad::Candidate, 1> candidate{ pad::Candidate{ item.id, item.x, item.y } };
        if (pad::pick_target(unit.x, unit.y, player_pad.face_x, player_pad.face_y, candidate, -1, for_touch ? pad::Aim{ 3.5f, 3.5f, -.2f } : pad::use_aim(3.5f)) >= 0)
            choices.push_back({ item.id, item.label, item.rgb });
        if (scene) ranks[item.id] = loot_rank(scene->rules, item.item.code, shown_quality(item.rgb), item.gold > 0);
    }
    std::ranges::stable_sort(choices, std::greater{}, [&](const LootChoice& choice) { return ranks[choice.id]; });
    return choices;
}

auto ClientSession::open_loot_chooser(const PadPlayer& player_pad, const UnitState& unit, bool for_touch) -> bool {
    auto choices = loot_choices(player_pad, unit, for_touch);
    if (choices.size() < 2) return false;
    loot_chooser.start(std::move(choices), for_touch);
    if (for_touch) touch_feel(touch::Feel::Click);
    if (for_touch) loot_chooser.wheel.open(touch::layout_boxes()[touch::kInteract], loot_chooser.choices.size(), touch_get_hold.finger);
    touch_input.clear();
    touch_ground_finger = -1;
    touch_fingers = 0;
    pad.teleport.clear();
    return true;
}

/** What the thumb chose on its wheel: the hero walks to it. The slide that opened the wheel shuts it as well. */
void ClientSession::touch_loot(const touch::LootPick& pick, bool slid) {
    using Kind = touch::LootPick::Kind;
    if (pick.kind == Kind::All) { touch_take_all(); return; }
    const auto asked = [&](int id) { return id == touch_takes_now || std::ranges::contains(touch_takes, id); };
    auto choice = loot_chooser.choices.begin();
    if (pick.kind == Kind::Take && pick.index < loot_chooser.choices.size()) choice += std::ptrdiff_t(pick.index);
    else if (pick.kind == Kind::Next) {
        const auto left = [&](const LootChoice& one) { return !asked(one.id) && std::ranges::contains(view.ground, one.id, &Loot::GroundItem::id); };
        if (std::ranges::none_of(loot_chooser.choices, left)) return;
        choice = std::ranges::find_if(loot_chooser.choices, [&](const LootChoice& one) { return left(one) && bag_takes(one.id); });
    } else return;
    if (choice == loot_chooser.choices.end() || !bag_takes(choice->id)) touch_tell("No room in the bag");
    else {
        if (!asked(choice->id)) touch_takes.insert(touch_takes.begin(), choice->id);   // the last is the next
        loot_chooser.wheel.take_one_by_one();
    }
    if (slid) loot_chooser.clear();
}

/** Each drop of the wheel that there's room for, one after another: the hero walks to it. */
void ClientSession::touch_take_all() {
    touch_takes.clear();
    touch_takes_now = -1;
    for (const auto& choice : loot_chooser.choices) if (bag_takes(choice.id)) touch_takes.push_back(choice.id);
    std::ranges::reverse(touch_takes);
    if (touch_takes.empty()) touch_tell("No room in the bag");
    loot_chooser.clear();
}

/** The next one once the last is off the ground, or two seconds went by; a push on the stick ends it. */
void ClientSession::drive_touch_takes() {
    if (touch_takes.empty() && touch_takes_now < 0) return;
    if (!pad_field() || view.dead || touch_input.move_held() || touch_input.aiming) { touch_takes.clear(); touch_takes_now = -1; return; }
    const auto lies = [&](int id) { return std::ranges::contains(view.ground, id, &Loot::GroundItem::id); };
    if (touch_takes_now >= 0 && lies(touch_takes_now) && std::int32_t(wall_ms - touch_takes_until) < 0) return;
    touch_takes_now = -1;
    while (!touch_takes.empty() && touch_takes_now < 0) {
        const int next = touch_takes.back();
        touch_takes.pop_back();
        if (lies(next) && bag_takes(next)) touch_takes_now = next;
    }
    if (touch_takes_now < 0) return;
    touch_takes_until = wall_ms + 2000;
    send(cmd::Pickup{ touch_takes_now });
}

// Loot::take's own ask, on a copy of what's carried; gold, whether the purse is full or the party may share the pile.
bool ClientSession::bag_takes(int ground_id) const {
    const auto found = std::ranges::find(view.ground, ground_id, &Loot::GroundItem::id);
    if (!scene || found == view.ground.end()) return true;
    if (found->item.code == "gld") return character.stats.get(d2d::d2s::kGold) < character.stats.get(d2d::d2s::kLevel) * 10000 || !party_rows().empty();
    const int save_cls = std::max(character.character_class, 0);
    const auto& grid = scene->layouts().inv_layout[std::size_t(save_cls)];
    const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
    const auto worn_by = d2d::game::wearer(*scene, save_cls, character.items, character.stats);
    auto carried = character.items;
    auto item = found->item;
    return d2d::rules::pick_up(scene->rules, carried, item, grid.cols ? grid.cols : 10, grid.rows ? grid.rows : 4, boxes, &worn_by,
                               d2d::game::required_level(*scene, item, save_cls)) != d2d::rules::Pickup::kNoRoom;
}

void ClientSession::loot_pad_event(const pad::Actions& actions) {
    if (!looting()) return;
    if (!pad_field() || view.dead || actions.loot_cancel || actions.cancel || std::ranges::find(actions.keys, pad::Key::Escape) != actions.keys.end()) {
        loot_chooser.clear();
        return;
    }
    if (!actions.move_active) loot_chooser.may_walk = true;
    else if (loot_chooser.may_walk && !actions.skill_busy) {      // off he goes, with nothing to let go of first
        loot_chooser.clear();
        static_cast<void>(loot_chooser.take_controller_close());
        return;
    }
    const auto away = [&](int id) {
        const auto found = std::ranges::find(view.ground, id, &Loot::GroundItem::id);
        return found == view.ground.end() ? -1.f : std::hypot(found->x - view.player.x, found->y - view.player.y);
    };
    loot_chooser.keep([&](int id) { const float tiles = away(id); return tiles >= 0.f && tiles <= kLootListReach; });
    if (!loot_chooser.open) return;
    auto& wheel = loot_chooser.radial;
    if (actions.loot_page) wheel.change_page(actions.loot_page);
    if (actions.loot_step) wheel.step(actions.loot_step);
    wheel.aim(actions.aim_x * actions.aim_magnitude, actions.aim_y * actions.aim_magnitude);
    if (actions.loot_take) wheel.take();
    else if (actions.loot_all) wheel.take_all([&](int id) { return bag_takes(id); });
    // One at a time: a second pick-up's walk would replace the first's.
    constexpr std::uint32_t kWalkMs = 3000, kAtItMs = 700;
    constexpr float kAtIt = 1.5f;                                 // tiles
    if (loot_chooser.asked >= 0 && loot_chooser.asked == wheel.next()) {
        if (const float tiles = away(loot_chooser.asked); tiles < loot_chooser.asked_away - .1f) {      // on the way: a slow walk isn't a refusal
            loot_chooser.asked_away = tiles;
            loot_chooser.asked_until = std::max(loot_chooser.asked_until, now_ms + kAtItMs);
        }
        if (now_ms <= loot_chooser.asked_until) return;
        wheel.refuse(loot_chooser.asked);                         // still lying there
    }
    loot_chooser.asked = wheel.next();
    if (loot_chooser.asked < 0) return;
    send(cmd::Pickup{ loot_chooser.asked });
    loot_chooser.asked_away = away(loot_chooser.asked);
    loot_chooser.asked_until = now_ms + (loot_chooser.asked_away <= kAtIt ? kAtItMs : kWalkMs);
}

namespace {

// The name as the wheel says it: its quality in words first, for eyes that can't tell the colours apart.
[[nodiscard]] std::string wheel_name(const Loot::GroundItem& item, const LootChoice& choice, const d2d::rules::Tables& tables) {
    std::string name = choice.name.empty() ? "Item" : d2d::tbl::plain_text(choice.name);
    std::ranges::replace(name, '\n', ' ');
    const auto info = tables.item_info.find(item.item.code);
    if (info != tables.item_info.end() && info->second.type == "rune") return name;
    switch (shown_quality(choice.rgb)) {
        case 4: return "Magic " + name;
        case 5: return "Set " + name;
        case 6: return "Rare " + name;
        case 7: return shown_unique(tables, item.item.code, choice.rgb) ? "Unique " + name : std::move(name);
        case 8: return "Crafted " + name;
        default: return name;
    }
}

// A slot's edge: a plain item's as the skill tray's, else its colour, under the lit one's light.
[[nodiscard]] std::array<std::uint8_t, 3> slot_edge(const std::array<std::uint8_t, 3>& rgb) {
    if (shown_quality(rgb) == 2) return { 74, 64, 42 };
    return { std::uint8_t(rgb[0] * 2 / 3), std::uint8_t(rgb[1] * 2 / 3), std::uint8_t(rgb[2] * 2 / 3) };
}

}  // namespace

// The skill wheel's ring, with the items' pictures on it.
void ClientSession::draw_loot_wheel(const Canvas& framebuffer) const {
    const auto& wheel = loot_chooser.radial;
    const auto& palette = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto place = wheel_place(fb_width(framebuffer));
    const int count = int(wheel.page_size());
    draw_wheel_ring(framebuffer, *scene, place.centre_x, place.centre_y, place.inner, place.outer, count, wheel.selected_sector());
    for (int sector = 0; sector < count; ++sector) {
        const auto index = wheel.page() * loot_radial::kSectorsPerPage + std::size_t(sector);
        const auto& choice = loot_chooser.choices[index];
        const auto found = std::ranges::find(view.ground, choice.id, &Loot::GroundItem::id);
        if (wheel.state(index) == loot_radial::State::Gone || found == view.ground.end()) continue;
        const float angle = skillpad::wedge_center(sector, count);
        const int left = place.centre_x + int(std::lround(std::cos(angle) * float(place.ring))) - kWheelIcon / 2;
        const int top = place.centre_y + int(std::lround(std::sin(angle) * float(place.ring))) - kWheelIcon / 2;
        const bool coming = wheel.state(index) == loot_radial::State::Asked;
        darken_box(framebuffer, left, top, kWheelIcon, kWheelIcon, 1);
        if (const auto* sprite = scene->item_sprite(found->item); sprite && sprite->frames_per_direction() > 0)
            draw_fitted(framebuffer, sprite->frame(0, 0), scene->item_pal(found->item, palette), { left + 3, top + 3, kWheelIcon - 6, kWheelIcon - 6 }, coming ? 2 : 4);
        if (sector == wheel.selected_sector()) draw_frame(framebuffer, left - 2, top - 2, kWheelIcon + 4, kWheelIcon + 4, kPromptFrame);
        else draw_frame(framebuffer, left, top, kWheelIcon, kWheelIcon, slot_edge(choice.rgb));
    }
    const auto lit = std::ranges::find(loot_chooser.choices, wheel.selected_id(), &LootChoice::id);
    const auto lying = std::ranges::find(view.ground, wheel.selected_id(), &Loot::GroundItem::id);
    if (lit != loot_chooser.choices.end() && lying != view.ground.end()) {
        const int name_top = place.centre_y + place.inner - prompt_height() / 2 - 10;
        draw_prompt_plate(framebuffer, *scene, place.centre_x, name_top, wheel_name(*lying, *lit, scene->rules), lit->rgb);
        if (!bag_takes(lit->id)) draw_prompt_plate(framebuffer, *scene, place.centre_x, name_top - prompt_height() - 8, "No room", kPromptRed);
    }
    const auto confirm = pad_config.swap_confirm ? pad::Button::East : pad::Button::South, back = pad_config.swap_confirm ? pad::Button::South : pad::Button::East;
    const std::string pages = wheel.page_count() < 2 ? "" : "    " + pad::glyph(pad::Button::DpadUp) + " " + pad::glyph(pad::Button::DpadDown)
        + " Page " + std::to_string(wheel.page() + 1) + " of " + std::to_string(wheel.page_count());
    constexpr int kBar = 60;                            // the panel at the foot; no skill buttons over it now
    draw_wheel_prompts(framebuffer, *scene, place, ui_height() - kBar,
                       { pad::glyph(confirm) + " Pick up    " + pad::glyph(pad::Button::West) + " Take all    " + pad::glyph(back) + " Close",
                         pad::tilt_glyph(pad_config.swap_sticks ? pad::Button::LeftStick : pad::Button::RightStick) + " Choose" + pages });
}

void ClientSession::draw_loot(const Canvas& framebuffer) {
    if (!loot_chooser.open || !scene) return;
    if (last_device == touch::LastDevice::MouseKeyboard || !pad_field() || view.dead) { loot_chooser.clear(); return; }
    if (!loot_chooser.touch) draw_loot_wheel(framebuffer);   // a thumb's own: draw_touch
}

/** The drops round the Get button, best first from the left, and the name of the one under the thumb. */
void ClientSession::draw_touch_loot(const TouchPainter& paint) const {
    using namespace touch_colours;
    const auto& wheel = loot_chooser.wheel;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto whole = wheel.whole(), middle = wheel.centre();
    paint.disc(whole.centre_x(), whole.centre_y(), std::floor(whole.width * .5f), kDark, .62f);
    paint.round_button(middle, wheel.on_centre() ? kSecond : kEdgeGold, [](const touch::Box&) {});
    paint.words_centred(scene->font, middle.centre_x(), std::round(middle.centre_y() - float(scene->font.line_height()) * .5f), wheel.one_by_one() ? "Get" : "All", wheel.on_centre() ? kLit : kPlain);
    const auto lying = [&](std::size_t index) {
        const auto found = index < loot_chooser.choices.size() ? std::ranges::find(view.ground, loot_chooser.choices[index].id, &Loot::GroundItem::id) : view.ground.end();
        return found == view.ground.end() ? nullptr : &*found;
    };
    for (int at = 0; at < wheel.places(); ++at) {
        const auto box = wheel.place(at);
        const bool lit = wheel.lit() == at;
        if (wheel.turns(at)) {
            paint.ground(box);
            paint.words_centred(large, box.centre_x(), std::round(box.centre_y() - float(large.line_height()) * .5f), "+" + std::to_string(wheel.more()), lit ? kLit : kPlain);
        } else if (const auto* item = lying(wheel.index(at))) {
            const auto& choice = loot_chooser.choices[wheel.index(at)];
            const bool coming = choice.id == touch_takes_now || std::ranges::contains(touch_takes, choice.id);
            paint.ground(box);
            paint.item(box, item->item, .08f, true);
            if (coming) paint.fill(box, kDark, .6f);
            paint.outline(box, bag_takes(choice.id) ? TouchColour{ choice.rgb[0], choice.rgb[1], choice.rgb[2] } : kFoe, 2);
        } else continue;
        if (lit) paint.glow_frame(box);
    }
    const auto* item = wheel.lit() >= 0 && !wheel.turns(wheel.lit()) ? lying(wheel.index(wheel.lit())) : nullptr;
    if (!item) return;
    const auto& choice = loot_chooser.choices[wheel.index(wheel.lit())];
    const std::string name = wheel_name(*item, choice, scene->rules) + (bag_takes(choice.id) ? "" : ": no room");
    const auto& font = float(large.measure(name)) < 420.f ? large : scene->font;
    const float width = float(font.measure(name)) + 28.f, height = float(font.line_height()) + 14.f;
    const float left = std::clamp(whole.centre_x() - width * .5f, touch::safe_inset.left + 6.f, std::max(touch::safe_inset.left + 6.f, touch::viewport_width - touch::safe_inset.right - width - 6.f));
    const touch::Box plate{ std::round(left), std::round(std::max(touch::safe_inset.top + 4.f, whole.y - height - 4.f)), std::round(width), std::round(height) };
    paint.plate(plate, kDimGold, .92f);
    paint.words_centred(font, plate.centre_x(), plate.y + 7.f, name, TouchPainter::legible(choice.rgb));
}

} // namespace d2d::client
