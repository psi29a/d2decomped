// SPDX-License-Identifier: GPL-3.0-or-later
// The fight's touch controls drawn: stone rings round the skills and globes, the second skills on their edges, the
// life bar over the hero, and what the thumb has in hand.
#include "input/touch/fade.hpp"
#include "input/touch/feedback.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/potions.hpp"
#include "input/touch/sign.hpp"
#include "input/touch/tap.hpp"
#include "input/touch/theme.hpp"
#include "panels/panels.hpp"
#include "render/canvas.hpp"
#include "render/perspective.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <hud_globe.hpp>
#include <item_price.hpp>
#include <skills.hpp>
#include <text_units.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {
using touch::Box;

constexpr float kSecondRadius = 16.f, kSecondOut = 19.f;     // the second skill's picture, and how far it comes out under a thumb
constexpr float kStaminaRing = 92.f;                         // round the stick
constexpr int kGhostEveryMs = 6000, kGhostMs = 900;

/** Nearly dead: both sides of the screen a dark red for as long as life is low, the redder the less is left. Never the top or foot, which are a blow's, and the sides stay its own then. */
void low_life_sides(const TouchPainter& paint, float strength) {
    constexpr TouchColour kDarkRed{ 150, 6, 6 };
    constexpr int kSteps = 16;
    constexpr float kWide = 87.f;
    for (int step = 0; step < kSteps; ++step) {
        const float seen = .6f * (.3f + .7f * strength) * (1.f - float(step) / kSteps);
        const float side = std::round(kWide * float(step) / kSteps), across = std::round(kWide * float(step + 1) / kSteps) - side;
        paint.fill({ side, 0, across, touch::viewport_height }, kDarkRed, seen);
        paint.fill({ touch::viewport_width - side - across, 0, across, touch::viewport_height }, kDarkRed, seen);
    }
}

/** Being hit: a bright red frame all round the screen, by how far the nearest edge is; without `sides`, which low life has then. */
void hit_frame(const TouchPainter& paint, float strength, bool sides) {
    constexpr TouchColour kRed{ 190, 16, 10 };
    constexpr float kDeep = 62.f, kStep = 2.f;
    const float width = touch::viewport_width, height = touch::viewport_height;
    for (float in = 0.f; in < kDeep; in += kStep) {
        const float seen = .84f * strength * std::pow(1.f - (in + kStep * .5f) / kDeep, 1.7f);
        paint.fill({ in, in, width - 2.f * in, kStep }, kRed, seen);
        paint.fill({ in, height - in - kStep, width - 2.f * in, kStep }, kRed, seen);
        if (!sides) continue;
        paint.fill({ in, in + kStep, kStep, height - 2.f * (in + kStep) }, kRed, seen);
        paint.fill({ width - in - kStep, in + kStep, kStep, height - 2.f * (in + kStep) }, kRed, seen);
    }
}

/** Over the hero at (x, y) while hurt, larger as life runs out. */
void life_bar(const TouchPainter& paint, float x, float y, float life) {
    if (life >= 1.f) return;
    using namespace touch_colours;
    const float grown = 1.f + .35f * touch::hurt_growth(life), width = std::round(77.f * grown), height = std::round(10.f * grown);
    const touch::Box bar{ std::round(x - width * .5f), y - 78.f - height, width, height };
    paint.fill({ bar.x - 2, bar.y, bar.width + 4, bar.height }, kGold);        // its corners are round
    paint.fill({ bar.x - 1, bar.y - 1, bar.width + 2, bar.height + 2 }, kGold);
    paint.fill({ bar.x, bar.y - 2, bar.width, bar.height + 4 }, kGold);
    paint.fill(bar, { 18, 7, 6 });
    const float filled = std::max(2.f, std::round(bar.width * life)), half = std::floor(bar.height * .5f);
    paint.fill({ bar.x, bar.y, filled, half }, { 255, 106, 74 });
    paint.fill({ bar.x, bar.y + half, filled, bar.height - half }, { 176, 20, 14 });
}

/** Why the hero's weapon won't do for `skill`: a bow of the right kind in hand lacks only its arrows. */
std::string weapon_reason(const Scene& scene, const Character& character, const d2d::rules::Skill& skill) {
    constexpr std::uint32_t kBroken = 0x100, kTooMuch = 0x4000;   // its requirements aren't met
    for (const auto& item : character.items) {
        const auto info = item.location == d2d::d2s::item_location::kEquipped ? scene.rules.item_info.find(item.code) : scene.rules.item_info.end();
        if (info == scene.rules.item_info.end() || (item.slot != d2d::d2s::body_location::kRightArm && item.slot != d2d::d2s::body_location::kLeftArm)) continue;
        if (std::ranges::none_of(skill.itype_a, [&](const auto& wanted) { return !wanted.empty() && d2d::rules::type_is(scene.rules, info->second.type, wanted); })) continue;
        if ((item.flags & kBroken) != 0) return "broken weapon";
        if ((item.flags & kTooMuch) != 0) return "can't use this weapon";
        const auto type = scene.rules.types.find(info->second.type);
        if (type != scene.rules.types.end() && !type->second.shoots.empty()) return type->second.shoots == "xboq" ? "no bolts" : "no arrows";
    }
    const auto& wanted = skill.itype_a[0];
    if (wanted == "bow" || wanted == "miss") return "needs a bow";   // without what it shoots: too long a line
    if (wanted == "abow") return "needs an Amazon bow";
    if (wanted == "xbow") return "needs a crossbow";
    return "needs " + std::string(skillpad::weapon_words(wanted));
}

}  // namespace

/** With the skill list up, in a fight: the hero's life, the sides while it's low, and a frame while blows land, which goes after the last. */
void ClientSession::draw_touch_hurt(const TouchPainter& paint) const {
    const float life = touch_life_share();
    if (life < touch::kLowLife) low_life_sides(paint, 1.f - life / touch::kLowLife);
    constexpr float kFadeMs = 600.f;
    if (const auto left = std::int32_t(touch_list.hurt_until - wall_ms); left > 0) hit_frame(paint, std::min(1.f, float(left) / kFadeMs), life >= touch::kLowLife);
    const float off_x = view.player.x - cam_x, off_y = view.player.y - cam_y;
    const auto feet = Perspective{ int(touch::viewport_width) }.unit(int(touch::viewport_width) / 2 + int((off_x - off_y) * kIsoW / 2), camera_screen_y() + int((off_x + off_y) * kIsoH / 2));
    life_bar(paint, float(feet.x), float(feet.y), life);
}

/**
 * Whether pressing `skill` does nothing now: by the game's own status of it, as its two buttons show it, and by what the
 * touch controls ask besides: a town portal in the bag, a body to raise, an area that lets Teleport.
 */
bool ClientSession::touch_skill_refused(int skill) const {
    using d2d::rules::ServerDoFunction;
    const auto* info = skill >= 0 ? scene->skills.get(skill) : nullptr;
    if (!info || view.dead) return false;
    if (skillpad::portal_name(info->name)) return !skillbar.portal_available;
    const bool barred = skill != 0 && skillbar.in_town && !info->in_town;
    if (skillbar.icon_colour({ skill, -1 }, barred) == SkillBar::IconColour::kRed) return true;
    if (!skillbar.status && !refusal(skill).empty()) return true;            // a LAN joiner's World can't be asked: mana, at least
    if (info->srvdofunc == ServerDoFunction::kTeleport) return level && level->teleport == 0;
    if (!info->target_corpse && info->srvdofunc != ServerDoFunction::kCorpseExplosion) return false;
    return std::ranges::none_of(view.monsters, [&](const auto& body) {        // as far as resolve_skill looks for one
        return body.usable_corpse() && std::hypot(body.unit.x - view.player.x, body.unit.y - view.player.y) < 12.f;
    });
}

/** Why pressing `skill` does nothing now, in a few words; none when it would go. */
std::string ClientSession::touch_refusal(int skill) const {
    using d2d::rules::ServerDoFunction;
    const auto why_not = refusal(skill);
    const bool refused = touch_skill_refused(skill);
    if (!refused && why_not.empty()) return {};
    const auto* info = scene->skills.get(skill);
    const auto why = [&]() -> std::string {
        if (skillpad::portal_name(info->name)) return skillbar.in_town ? "not in town" : "no scrolls";
        if (skill != 0 && skillbar.in_town && !info->in_town) return "not in town";
        if (d2d::game::skill_refused(*scene, character, skill)) return weapon_reason(*scene, character, *info);
        if (!why_not.empty()) return "not enough mana";
        switch (skillbar.status ? skillbar.status(skill, {}) : 0) {   // Fight::skill_status's reasons
            case 0: return info->srvdofunc == ServerDoFunction::kTeleport ? "not here" : "no body near";
            case 1: return "not enough mana";
            case 2: return "wrong weapon";
            case 4: return "not in this form";
            default: return "not ready";
        }
    };
    return touch_skill_name(skill) + ": " + why();
}

/** The press that cast `skill` is still held: only its own cooldown keeps it from going again. */
bool ClientSession::touch_casting(int skill) const {
    constexpr int kCooling = 8;
    return touch_skill_hold.struck && skillbar.status && skillbar.status(skill, {}) == kCooling;
}

bool ClientSession::touch_pressed(int button) const { return touch_input.feedback.sample(std::size_t(button), wall_ms).kind == touch::FeedbackKind::Pressed; }

void ClientSession::draw_touch_feedback(const TouchPainter& paint) const {
    const auto chrome = touch::layout_boxes();
    const bool field = touch_shows_field_controls();
    for (int button = 0; button < touch::kButtonCount; ++button) {
        const bool chip = button >= touch::kChipBag && button <= touch::kChipBind;
        if (chip ? field || store.npc >= 0 : !field && button != touch::kMenu && button != touch::kMap
                && touch_bind == TouchBindPhase::Off && touch_assign == skillpad::kUnset) continue;
        const touch::Box& box = chrome[button];
        const auto sample = touch_input.feedback.sample(std::size_t(button), wall_ms);
        if (!sample.active || !box.shown()) continue;
        const bool held_down = sample.kind == touch::FeedbackKind::Pressed;
        const TouchColour colour = sample.kind == touch::FeedbackKind::Cancelled ? touch_colours::kGrey
                                 : sample.kind == touch::FeedbackKind::Rejected ? touch_colours::kFoe
                                 : button < touch::kSkillButtons && !touch_input.second_in_hand() ? touch_colours::kFirst : touch_colours::kSecond;
        const float seen = std::clamp(sample.strength, 0.f, 1.f);
        if (!held_down || chip) paint.button_glow(box, colour, seen);
        // A round button in hand is lit as it's drawn; an answer lights the whole of it, as a thumb hides its middle.
        if (!held_down) paint.disc(std::round(box.centre_x()), std::round(box.centre_y()), std::floor(box.width / 2 - 2.f), colour, seen / 4);
    }
}

/** The last thing told, on a plate round (x, y) and right of `left`, for its second and a half. */
void ClientSession::draw_touch_told(const TouchPainter& paint, float x, float y, float left) const {
    if (touch_told.empty() || std::int32_t(touch_told_until - wall_ms) <= 0) return;
    const auto& font = scene->font;
    const float from = std::max(left, touch::safe_inset.left + 8.f), room = touch::viewport_width - touch::safe_inset.right - 8.f - from;
    const float width = std::min(float(font.measure(touch_told)) + 28.f, room);
    const touch::Box plate{ std::round(std::clamp(x - width * .5f, from, from + room - width)), std::round(y - 18.f), width, 36.f };
    paint.plate(plate, touch_told_no ? touch_colours::kFoe : touch_colours::kGold, .92f);
    paint.words_within(font, width - 24.f, plate.centre_x(), y, touch_told, touch_told_no ? TouchColour{ 255, 190, 160 } : touch_colours::kLit);
}

/** The stick: under the thumb, wherever it came down; at rest, where to put it. */
void ClientSession::draw_touch_stick(TouchPainter& paint) const {
    paint.level = touch_fades.level(touch::Fading::Stick);
    const float scale = touch::layout_scale(), outer = std::floor(kStaminaRing * scale), knob = std::floor(touch::kStickInner * scale);
    const bool in_hand = touch_input.move_held();
    using Sprint = TouchPainter::Sprint;
    const touch::Box rest = touch::layout_boxes().move_visual;
    const float x = std::round(in_hand ? touch_input.stick_x : rest.centre_x()), y = std::round(in_hand ? touch_input.stick_y : rest.centre_y());
    // The ring is the stamina, and the runner on it is lit while running is on: by the game's own state, however it was turned on.
    const auto stamina = character.stats.values[d2d::d2s::kStamina], most = character.stats.values[d2d::d2s::kMaxStamina];
    const float share = most > 0 ? float(stamina) / float(most) : 0.f;
    const auto colour = touch::stamina_colour(stamina, most, view.stamina_blue);
    const bool low = colour[1] == 0 && colour[2] == 0;       // the game's own bar is red now
    const auto sprint = share <= 0.f ? Sprint::Spent : !run_toggled() ? Sprint::Walks : low ? Sprint::RunsLow : Sprint::Runs;
    paint.stamina_ring(x, y, outer, share, low ? TouchColour{ 214, 40, 26 } : colour[2] == 255 ? TouchColour{ 92, 120, 255 } : colour, sprint);
    paint.runner(x, y - std::round(outer * 88.f / 92.f), 20.f * scale, sprint);
    paint.stick_knob(std::round(x + (in_hand ? touch_input.knob_x * touch::kStickTravel * scale : 0.f)), std::round(y + (in_hand ? touch_input.knob_y * touch::kStickTravel * scale : 0.f)), knob);
}

void ClientSession::draw_touch_field(const Canvas& framebuffer, TouchPainter& paint) {
    using namespace touch_colours;
    const auto chrome = touch::layout_boxes();
    const auto& small = scene->font_small;
    const float life = touch_life_share();
    const auto level_of = [&](touch::Fading group) { paint.level = touch_fades.level(group); };
    const Perspective camera{ fb_width(framebuffer) };
    const auto on_screen = [&](float x, float y) {
        return camera.unit(fb_width(framebuffer) / 2 + int((x - cam_x - y + cam_y) * kIsoW / 2), camera_screen_y() + int((x - cam_x + y - cam_y) * kIsoH / 2));
    };
    const auto feet = on_screen(view.player.x, view.player.y);
    const float hero_x = float(feet.x), hero_y = float(feet.y);
    const auto name_of = [&](int skill) { return touch_skill_name(skill); };

    if (!view.dead && life < touch::kLowLife) low_life_sides(paint, 1.f - life / touch::kLowLife);

    // Where the skill in hand would go: a soft line until an enemy has it, whose red outline says the rest.
    const bool cancelling = touch_input.cancelling(), second = touch_input.second_in_hand();
    if (touch_input.aiming && touch_input.dragged && touch_input.preview.placed() && touch_input.preview.unit < 0 && !cancelling && !view.dead) {
        const auto aim = on_screen(touch_input.preview.x, touch_input.preview.y);
        const float across = float(aim.x) - hero_x, down = float(aim.y) - hero_y, length = std::hypot(across, down);
        constexpr float kFromFeet = 14.f, kSeen = .72f;
        if (length > kFromFeet) {
            const float from_x = hero_x + across * kFromFeet / length, from_y = hero_y + down * kFromFeet / length;
            paint.line(from_x + 1.f, from_y + 1.f, float(aim.x) + 1.f, float(aim.y) + 1.f, kDark, false, kSeen * .6f);
            paint.line(from_x, from_y, float(aim.x), float(aim.y), kAim, false, kSeen);
        }
    }

    // The life bar over the hero while hurt; over it the skill's name, or what was called off.
    if (!view.dead) life_bar(paint, hero_x, hero_y, life);
    const auto hero_label = [&](std::string_view words, const TouchColour& colour, const TouchColour& line, int second_skill = skillpad::kEmpty) {
        constexpr float kHigh = 32.f, kPicture = 24.f, kBeside = 40.f;
        const float aside = second_skill == skillpad::kEmpty ? 0.f : kBeside;   // its picture, over the plate's left end
        const auto& face = paint.largest(words, touch::viewport_width * .5f, std::min(kHigh, float(std::max(scene->font24.line_height(), 1))));
        const float width = std::round(float(face.measure(words)) + 28.f + aside);
        const touch::Box plate{ std::round(hero_x - width * .5f), std::round(hero_y - 135.f - kHigh * .5f), width, kHigh };
        paint.plate(plate, line);
        paint.words_centred(face, plate.centre_x() + aside * .5f, std::round(plate.centre_y() - float(face.line_height()) * .5f), words, colour);
        if (aside <= 0.f) return;
        paint.round_button(touch::round_box(plate.x + 18.f, std::round(plate.centre_y()), kPicture), kSecond, [&](const touch::Box& inside) {
            if (paint.has_skill_icon(second_skill)) paint.skill(inside, second_skill);
            else if (skillpad::binds_action(second_skill)) paint.action(inside, second_skill);
        });
    };
    constexpr TouchColour kSecondLine{ 226, 178, 92 }, kFirstLine{ 126, 118, 104 };
    const auto& globe_press = touch_input.globe_press;
    const auto entries = touch_potions();
    const auto belt_item = [&](int column) -> const d2d::d2s::Item* {
        const auto found = std::ranges::find_if(character.items, [&](const auto& item) { return item.location == d2d::d2s::item_location::kBelt && item.column == column; });
        return found == character.items.end() ? nullptr : &*found;
    };
    if (globe_press.fan_open() && globe_press.column() >= 0) {
        if (const auto* potion = belt_item(globe_press.column())) {
            const auto lines = item_lines(*scene, *potion, int(character.stats.get(d2d::d2s::kLevel)));   // its name comes first
            if (!lines.empty()) hero_label(d2d::tbl::plain_text(lines.front().text), kLightGold, kFirstLine);
        }
    } else if (const auto& label = touch_input.label; !view.dead && (touch_input.aiming || label.shown(wall_ms))) {
        // The skill in hand, or the one just let go, and why it wouldn't go; the plain attack says nothing.
        const int skill = touch_input.aiming ? touch_input.preview.skill : label.skill;
        if (touch_input.aiming ? cancelling : label.cancelled) hero_label("Nothing cast", kGrey, kGrey);
        else if (const auto why = skill <= 0 ? std::string{} : !touch_input.aiming ? touch_why : touch_casting(skill) ? std::string{} : touch_refusal(skill); !why.empty()) hero_label(why, kLess, kLess);
        else if (skill > 0 && (touch_input.aiming ? second : label.second)) hero_label(name_of(skill), kSecond, kSecondLine, skill);
        else if (skill > 0) hero_label(name_of(skill), kPlain, kFirstLine);
    }

    draw_touch_stick(paint);
    draw_touch_portrait_hold(paint);

    // A globe held, everything else steps back for the belt round it.
    const float back = globe_press.fan_open() ? .25f : 1.f;
    paint.dim = back;

    level_of(touch::Fading::Menus);
    const auto& stats = character.stats;
    // Map, Menu, item names and chat; the Menu's red number is points to spend.
    const auto corner = [&](int button, touch::Sign sign, bool lit = false, int light = 4) { paint.round_button(chrome[button], lit || touch_pressed(button) ? kSecond : kEdgeGold, [&](const touch::Box& inside) { paint.action(inside, sign, light); }); };
    corner(touch::kMap, touch::Sign::Map, automap.open);
    corner(touch::kMenu, touch::Sign::Options);
    if (touch_hides_classic_hud() && !touch_helping()) {      // round the Menu, how far the hero is to the next level
        const int hero_level = int(stats.get(d2d::d2s::kLevel));
        float gained = 0.f;
        if (hero_level >= 1 && std::size_t(hero_level) < scene->exp_next.size()) {
            const auto next = std::int64_t(scene->exp_next[std::size_t(hero_level)]), previous = std::int64_t(scene->exp_next[std::size_t(hero_level - 1)]);
            if (next > previous) gained = float(std::int64_t(stats.values[d2d::d2s::kExp]) - previous) / float(next - previous);
        }
        paint.gauge_ring(chrome[touch::kMenu], gained);
    }
    const bool told_of = touch_arranging || touch_helping();  // seen whole, whatever goes on
    if (touch_shows_field_controls() || told_of) {
        corner(touch::kNames, touch::Sign::Tag, false, touch_settings.names ? 4 : 2);   // dark and struck out: names are off
        if (const auto& names = chrome[touch::kNames]; !touch_settings.names)
            for (const float aside : { -1.f, 0.f, 1.f }) paint.line(names.centre_x() - names.width * .22f + aside, names.centre_y() + names.width * .22f, names.centre_x() + names.width * .22f + aside, names.centre_y() - names.width * .22f, kFoe, false);
        corner(touch::kChat, touch::Sign::Speech);
    }
    if (const auto points = stats.get(d2d::d2s::kStatPts) + stats.get(d2d::d2s::kSkillPts); points > 0 || quest_log.touch_notice.active()) {
        const touch::Box& box = chrome[touch::kMenu];
        const float x = std::round(box.centre_x() + box.width * .36f), y = std::round(box.centre_y() - box.width * .36f);
        paint.points(x, y, 11.f, points);
    }
    if (!touch_shows_field_controls() && !told_of) { paint.level = 1.f; draw_touch_feedback(paint); return; }

    // Quests: a few seconds as an area is entered or a quest moves on.
    paint.level = 1.f;
    if (touch_hides_classic_hud() && !quest_log.open && !told_of) {
        std::vector<std::pair<std::string, std::string>> cards;
        std::string told = std::to_string(level ? level->id : -1);
        for (const auto& entry : kQuestLog) {
            if (entry.act != view_act() || cards.size() >= 2) continue;
            const auto text = quest_text(quest_bits(), entry.quest, quest_state());
            if (text.shown != 3 && text.shown != 1) continue;
            std::string body = text.string ? string_id(*scene, std::uint16_t(text.string)) : std::string{};
            if (d2d::tbl::unit_count(body) > 42) body = std::string(d2d::tbl::first_units(body, 41)) + ".";
            told += body;
            cards.emplace_back(string_id(*scene, std::uint16_t(entry.name)), std::move(body));
        }
        if (told != touch_quests_told) {
            touch_quests_told = std::move(told);
            touch_quests_until = wall_ms + 6000;
        }
        if (!cards.empty() && touch_quests_shown()) {
            const touch::Box& track = chrome.quest_track;
            const float height = 8.f + 38.f * float(cards.size());
            paint.fill({ track.x, track.y, track.width, height }, {}, .4f);
            float y = track.y + 6.f;
            for (const auto& [title, body] : cards) {
                static_cast<void>(paint.words(small, track.x + 6, y, title, kLightGold));     // where the lines end isn't needed
                static_cast<void>(paint.words(small, track.x + 6, y + 15, body, { 230, 225, 215 }));
                y += 38.f;
            }
        }
    }

    const float scale = touch::layout_scale();
    // The attack button and the four skills. A skill's other one sits on its edge, on the attack button's side.
    level_of(touch::Fading::Skills);
    using Finish = TouchPainter::Finish;
    const auto picture = [&](const touch::Box& box, int skill, const TouchColour& line, bool pressed = false, const d2d::d2s::Item* weapon = nullptr) {
        const bool refused = !weapon && touch_skill_refused(skill);
        paint.round_button(box, refused ? kEdgeOff : line, [&](const touch::Box& inside) {
            if (weapon) { paint.ground_disc(inside); paint.item_in_round(inside, *weapon, pressed); }
            else if (paint.has_skill_icon(skill)) paint.skill(inside, skill, refused ? Finish::Off : pressed ? Finish::Pressed : Finish::Silver);
            else if (skillpad::binds_action(skill)) paint.action(inside, skill);
            else if (skill >= 0) paint.words_centred(small, box.centre_x(), box.centre_y() - 6.f, d2d::tbl::first_units(name_of(skill), 7), kLightGold);
        });
        if (skill > 0 && skill == view.aura && !pressed) {   // it's on
            const bool lit = !refused && line != kEdgeGold;      // as all are with the second skills up: paler among those
            paint.button_glow(box, lit ? TouchColour{ 255, 246, 214 } : kSecond, lit ? 1.f : .7f);
        }
    };
    const touch::Box& attack = chrome[touch::kAttackButton];
    const auto* weapon_held = touch_bound_skill(touch::kAttackBind) == 0 ? touch_hand_weapon() : nullptr;
    picture(attack, touch_bound_skill(touch::kAttackBind), touch_input.alternate ? kSecond : touch_input.attack_down ? kFirst : kEdgeGold, touch_input.attack_down, weapon_held);   // the plain attack is the weapon's
    const bool flicks = touch_settings.lesson.way != touch::SecondSkills::Button;
    int teach = -1;
    for (int slot = 0; slot < touch::kSkillButtons; ++slot) {
        const touch::Box& box = chrome.skill(slot);
        if (!box.shown()) continue;
        const bool in_hand = touch_input.pressed_button() == slot, swapped = in_hand && second, stays = touch_input.alternate;
        const int first = touch_bound_skill(slot), other = touch_bound_skill(slot, true);
        const int shown = swapped ? other : first;
        const auto& state = in_hand && cancelling ? kGrey : swapped != stays ? kSecond : in_hand ? kFirst : kEdgeGold;
        if (shown == skillpad::kEmpty) paint.empty_place(box, state);
        else picture(box, shown, state, in_hand && !cancelling);
        if (!flicks || other == skillpad::kEmpty) continue;
        const float away = std::hypot(attack.centre_x() - box.centre_x(), attack.centre_y() - box.centre_y());
        const float toward_x = (attack.centre_x() - box.centre_x()) / away, toward_y = (attack.centre_y() - box.centre_y()) / away;
        const float out = box.width * .5f - 2.f + (in_hand ? kSecondOut : 0.f), radius = kSecondRadius * scale;
        const float x = std::round(box.centre_x() + toward_x * out), y = std::round(box.centre_y() + toward_y * out);
        if (in_hand) paint.line(box.centre_x() + toward_x * box.width * .5f, box.centre_y() + toward_y * box.width * .5f, x, y, kSecond, false);
        const int beside = swapped ? first : other;
        if (!touch_skill_refused(beside)) paint.pointer(x, y, std::floor(radius), toward_x, toward_y, { 196, 154, 84 });
        picture(touch::round_box(x, y, std::floor(radius) + 1.f), beside, in_hand && cancelling ? kGrey : kEdgeGold);
        if (teach < 0) teach = slot;
    }
    if (teach >= 0 && touch_settings.lesson.shows_word() && !touch_helping()) {
        const touch::Box& box = chrome.skill(teach);
        paint.words_centred(small, box.centre_x(), std::min(box.y + box.height + 4.f, touch::viewport_height - 14.f), "Flick", kSecond);
        // A ghost thumb shows how, now and then, until the first one has worked.
        if (const int since = int(wall_ms % kGhostEveryMs); touch_settings.lesson.good == 0 && !touch_arranging && since < kGhostMs && touch_input.pressed_button() < 0) {
            const float along = std::min(1.f, float(since) / 500.f) * .75f;
            const float x = std::round(box.centre_x() + (attack.centre_x() - box.centre_x()) * along), y = std::round(box.centre_y() + (attack.centre_y() - box.centre_y()) * along);
            paint.disc(x, y, 22.f, { 255, 240, 220 }, .35f);
            paint.button_glow(touch::round_box(x, y, 22.f), kSecond, .9f);
        }
    }
    if (const touch::Box& page = chrome[touch::kPage]; page.shown()) {
        const bool kept = touch_input.alternate && !touch_input.alternate_once;   // for one skill only the skills are lit
        paint.round_button(page, kept || touch_pressed(touch::kPage) ? kSecond : kEdgeGold, [&](const touch::Box& inside) { paint.ground_disc(inside); });
        paint.numeral(page, !touch_input.alternate, touch_input.alternate ? kFirst : kSecond);
    }

    // The weapon to switch to, and what is in reach.
    if (const touch::Box& weapon = chrome[touch::kWeapon]; weapon.shown()) {
        paint.round_button(weapon, touch_pressed(touch::kWeapon) ? kSecond : kEdgeGold, [&](const touch::Box& inside) {
            paint.ground_disc(inside);
            if (const auto* spare = touch_spare_weapon()) paint.item_in_round(inside, *spare, true);
        });
        const float side = std::round(weapon.width * .46f);
        paint.figure({ std::round(weapon.x + weapon.width - side * .92f), std::round(weapon.y + weapon.height - side * .92f), side, side }, touch::Sign::Swap, 4);
    }
    paint.level = 1.f;
    draw_touch_use(paint, chrome[touch::kInteract]);

    // The globes: they show the pool and drink for it.
    const auto summary = touch::summarize_touch_potions(entries);
    const auto globe = [&](int button, TouchPainter::Globe kind, std::int64_t now, std::int64_t most, int preview, int stock, bool wanted = false) {
        const touch::Box& box = chrome[button];
        if (!box.shown()) return;
        paint.dim = button == globe_press.button() ? 1.f : back;
        const touch::Box whole{ std::round(box.x), std::round(box.y), std::round(box.width), std::round(box.height) };
        paint.round_button(whole, touch_pressed(button) ? kSecond : kEdgeGold, [&](const touch::Box& inside) {
            paint.globe(inside, kind, now, most, preview);
            if (stock > 0) return;
            paint.disc(inside.centre_x(), inside.centre_y(), std::floor(inside.width * .5f), { 70, 68, 66 }, .6f);
            paint.words_centred(small, inside.centre_x(), inside.centre_y() - 5.f, "Empty", { 230, 225, 215 });
        });
        if (wanted && !touch_pressed(button)) paint.button_glow(whole, kPurple, 1.f);
        paint.badge(whole, std::to_string(stock), stock == 0 ? kFoe : kPlain);
    };
    const auto& values = stats.values;
    level_of(touch::Fading::Life);
    globe(touch::kLife, view.poisoned ? TouchPainter::Globe::Poisoned : TouchPainter::Globe::Life, values[d2d::d2s::kLife], values[d2d::d2s::kMaxLife],
          d2d::rules::globe_preview_rows(view.life_preview), summary.healing);
    level_of(touch::Fading::Mana);
    globe(touch::kMana, TouchPainter::Globe::Mana, values[d2d::d2s::kMana], values[d2d::d2s::kMaxMana], d2d::rules::globe_preview_rows(view.mana_preview), summary.mana);
    paint.level = life < .5f ? 1.f : touch_fades.level(touch::Fading::Skills);
    globe(touch::kRejuvenation, TouchPainter::Globe::Purple, 1, 1, 0, summary.rejuvenation, !touch_arranging && summary.rejuvenation > 0 && summary.healing == 0 && life < .5f);   // it's the one to drink
    paint.level = paint.dim = 1.f;

    // A globe held: the belt's columns round it.
    if (globe_press.fan_open()) {
        const auto fan = touch::belt_fan(chrome[globe_press.button()]);
        const bool chilled = view.chilled;
        for (int column = 0; column < 4; ++column) {
            const touch::Box& box = fan[std::size_t(column)];
            const auto* potion = belt_item(column);
            const bool cure = potion && touch::cures(potion->code, view.poisoned, chilled), under = globe_press.column() == column;
            paint.round_button(box, under ? kSecond : cure ? kCure : kEdgeGold, [&](const touch::Box& inside) { if (potion) paint.item(inside, *potion, .08f); });
        }
    }

    // Where the last tap landed: gold for a walk or a use, red for an attack.
    if (const float phase = touch_mark.phase(wall_ms); phase >= 0.f)
        for (const float out : { 0.f, 2.f })
            paint.ring(std::round(touch_mark.x), std::round(touch_mark.y), std::floor(8.f + phase * 18.f) + out, touch_mark.means == touch::TapMeans::Attack ? kFoe : kSecond, 1.f - phase);
    draw_touch_told(paint, touch_arranging ? touch::arrange_window().window.centre_x() : touch::viewport_width * .5f, touch::viewport_height * (touch_arranging ? .53f : .62f));

    if (const auto prompt = touch_prompt(); prompt.window.window.shown() && !touch_arranging) draw_touch_ask(paint, prompt.window, { prompt.words, prompt.more_words, prompt.yes_words, prompt.no_words });
    draw_touch_feedback(paint);
}

}  // namespace d2d::client
