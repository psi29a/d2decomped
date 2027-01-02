// SPDX-License-Identifier: GPL-3.0-or-later
// Points on a touch screen: planned with plus and minus, skills and attributes together, and spent with one Apply.
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/point_plan.hpp"
#include "skills/tree.hpp"
#include "skills/tree_close.hpp"
#include "ui.hpp"

#include <character.hpp>
#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <font.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <skill_text.hpp>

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
constexpr int kTreeWide = 320, kTreeFoot = 479;              // the tree's right edge and foot, from its picture's top left
}

auto ClientSession::touch_plan_hero() const -> PlanHero {
    return { scene->rules, std::max(character.character_class, 0), character.stats, d2d::game::attribute_totals(character) };
}

/** Attributes first: a skill may need them. */
void ClientSession::touch_apply_plan() {
    const auto hero_now = touch_plan_hero();
    if (!touch_plan.holds(hero_now)) {
        touch_plan.clear();
        touch_tell("Points changed. Try again");
        return;
    }
    for (int id = 0; id < 4; ++id)
        if (const int count = touch_plan.stat(id); count > 0) send(cmd::StatPoint{ id, count });
    for (const int skill : touch_plan.order(hero_now)) send(cmd::SkillPoint{ skill });
    touch_plan.clear();
    touch_play_ui_click(touch::UiClick::Assignment, 300);
}

/** Why a skill takes no point: what comes first, or the level. */
auto ClientSession::touch_skill_needs(int index) const -> std::string {
    const auto cls = std::size_t(std::max(character.character_class, 0));
    const auto& skill = scene->rules.class_skills[cls][std::size_t(index)];
    const auto& ids = scene->skills.class_ids[cls];
    const auto points = [&](int other) { return int(character.stats.skills[std::size_t(other)]) + touch_plan.skill(other); };
    if (points(index) >= skill.max_level) return "Maximum level";
    for (const int first : skill.req) {
        if (first < 0 || points(first) > 0) continue;
        const auto* info = std::size_t(first) < ids.size() ? scene->skills.get(ids[std::size_t(first)]) : nullptr;
        return info ? "Requires " + info->name : "Requires another skill";
    }
    return "Requires level " + std::to_string(skill.req_level + points(index));
}

void ClientSession::touch_plan_skill(bool more) {
    if (touch_learn_skill < 0) { touch_tell("Tap a skill first"); return; }
    const auto hero_now = touch_plan_hero();
    if (more ? touch_plan.add_skill(hero_now, touch_learn_skill) : touch_plan.take_skill(hero_now, touch_learn_skill)) {
        touch_play_ui_click(touch::UiClick::Stats, touch_plan.total());
        return;
    }
    touch_tell(!more ? (touch_plan.skill(touch_learn_skill) > 0 ? "Required by another skill" : "Nothing to undo")
                     : touch_plan.skills_left(hero_now) <= 0 ? "No points left" : touch_skill_needs(touch_learn_skill));
}

namespace {
constexpr std::array kRowStats{ 0, 2, 3, 1 };                // strength, dexterity, vitality, energy, as the page has them
}

void ClientSession::touch_plan_stat(bool more, int row) {
    const auto hero_now = touch_plan_hero();
    const int id = kRowStats[std::size_t(std::clamp(row, 0, 3))];
    if (more ? touch_plan.add_stat(hero_now, id) : touch_plan.take_stat(hero_now, id)) {
        touch_play_ui_click(touch::UiClick::Stats, touch_plan.total());
        return;
    }
    touch_tell(more ? "No points left" : touch_plan.stat(id) > 0 ? "Required by a skill" : "Nothing to undo");
}

/** A tap on the game's own tree: its X, its three tabs, or the skill nearest the finger. */
void ClientSession::touch_tree_tap(float x, float y) {
    const auto tree = touch::page_layout(touch_page()).box(touch::PagePart::Tree);
    const int right = int(tree.x) + kTreeWide, foot = int(tree.y) + kTreeFoot, cls = std::max(character.character_class, 0);
    if (skill_tree_close(character.character_class, tree_tab, right, foot).contains(int(x), int(y))) { touch_close_page(); return; }
    if (const int tab = skill_tab_at(int(x), int(y), right, foot); tab > 0) {
        if (tab != tree_tab) { touch_learn_skill = -1; touch_play_ui_click(touch::UiClick::Skills, 10 + tab); }
        tree_tab = tab;
        return;
    }
    constexpr float kReach = 36.f;                           // from an icon's middle: the gaps between them are the nearest one's
    const auto& skills = scene->rules.class_skills[std::size_t(cls)];
    int nearest = -1;
    float least = kReach;
    for (std::size_t index = 0; index < skills.size(); ++index) {
        if (skills[index].page != tree_tab) continue;
        const auto [left, bottom] = skill_icon_at(skills[index], right, foot);
        const float away = std::hypot(x - float(left) - 24.f, y - float(bottom) + 24.f);
        if (away < least) { least = away; nearest = int(index); }
    }
    if (nearest >= 0 && nearest != touch_learn_skill) touch_play_ui_click(touch::UiClick::Skills, 100 + nearest);
    if (nearest >= 0) touch_learn_skill = nearest;
}

namespace {

float middle_of(const touch::Box& box, const d2d::font::Font& font) { return std::round(box.centre_y() - float(font.line_height()) * .5f); }

std::string points_words(int points) { return "Apply " + std::to_string(points); }   // short, so the large letters fit

}  // namespace

void ClientSession::draw_touch_skills(const Canvas& framebuffer, TouchPainter& paint, const touch::PageLayout& page) {
    using namespace touch_colours;
    using touch::PagePart;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto cls = std::size_t(std::max(character.character_class, 0));
    const auto down = [&](PagePart part, int index = 0) { return touch_press.on({ part, index }); };

    // The game's own tree, whole, its X in it.
    const auto tree = page.box(PagePart::Tree);
    const int right = int(tree.x) + kTreeWide, foot = int(tree.y) + kTreeFoot;
    SkillTreeTip no_tip;                                     // no mouse: it stays empty
    draw_skill_tree(framebuffer, *scene, int(cls), tree_tab, character.stats.skills, character.stats, d2d::game::attribute_totals(character), tip_env(), -1, -1, -1, right, &no_tip, foot);
    if (scene->store_buttons.frames_per_direction() > 11) {
        const auto close = skill_tree_close(character.character_class, tree_tab, right, foot);
        paint.art({ float(close.left), float(close.bottom - 31), 32.f, 32.f }, scene->store_buttons, 10U);
    }
    const auto& skills = scene->rules.class_skills[cls];
    const auto& ids = scene->skills.class_ids[cls];
    for (std::size_t index = 0; index < std::min<std::size_t>(skills.size(), 30); ++index) {
        const int points = touch_plan.skill(int(index));
        const bool picked = int(index) == touch_learn_skill;
        if (skills[index].page != tree_tab || (points == 0 && !picked)) continue;
        const auto [left, bottom] = skill_icon_at(skills[index], right, foot);
        const touch::Box icon{ float(left), float(bottom) - 47.f, 48.f, 48.f };
        if (picked) paint.glow_frame(icon);
        if (points > 0) {
            const touch::Box plate{ icon.x + 32.f, icon.y - 9.f, 28.f, 20.f };
            paint.well(plate, 1.f);
            paint.words_centred(font, plate.centre_x(), middle_of(plate, font), "+" + std::to_string(points), kLit);
        }
    }

    // What the skill picked does, now and next: the game's own words.
    const auto words = page.box(PagePart::Words);
    paint.well(words);
    const bool picked = touch_learn_skill >= 0 && std::size_t(touch_learn_skill) < std::min(ids.size(), skills.size());
    if (picked) {
        const auto place = std::size_t(touch_learn_skill);
        const auto env = tip_env();
        const int base = character.stats.skills[place], level_now = env.level ? env.level(ids[place]) : base;
        const bool learned = std::ranges::any_of(character.stats.skills, [](std::uint8_t points) { return points > 0; });
        auto lines = d2d::game::skill_tree_tip(*scene, env, ids[place], level_now, base >= skills[place].max_level, base == 0 && level_now > 0, learned, level_now <= 0);
        // The game puts "You have not learned this skill yet" over the name: here the name is the heading, and that is under it.
        const auto title = d2d::tbl::plain_text(d2d::game::skill_text::key_text(*scene, scene->skills.get(ids[place])->str_name));
        if (const auto found = std::ranges::find(lines, title, [](const auto& line) { return d2d::tbl::plain_text(line.text); }); found != lines.end()) std::rotate(lines.begin(), found, found + 1);
        struct Row { std::string text; TouchColour colour; };
        std::vector<Row> rows;
        const auto width = [&](char16_t code) { const auto* glyph = font.find(code); return glyph ? int(glyph->width) : 0; };
        const auto lay = [&](float scale) {
            rows.clear();
            for (const auto& line : lines) {
                const auto rgb = d2d::game::text_rgb(line.colour);
                const TouchColour colour{ rgb[0], rgb[1], rgb[2] };
                const auto text = d2d::tbl::plain_text(line.text);
                if (rows.empty() && !text.empty()) { rows.push_back({ text, { 40, 240, 40 } }); continue; }
                if (text.empty()) { if (!rows.empty() && !rows.back().text.empty()) rows.push_back({}); continue; }
                for (auto& part : d2d::font::wrap_edit_box(text, int((words.width - 16.f) / scale), width, scene->language)) rows.push_back({ std::move(part), colour });
            }
        };
        // A quarter larger than the game's own, or more where the whole text has room; what's longer slides with a finger. The name's line is higher.
        const float name_high = float(large.line_height()) + 6.f, room = words.height - 16.f;
        float scale = 1.f, high = 0.f, whole = 0.f;
        for (const float larger : { 1.4f, 1.25f }) {
            scale = larger;
            high = std::max(17.f, float(font.line_height()) * scale + 2.f);   // the letters stand 12 high
            lay(scale);
            whole = name_high + high * float(rows.size() - std::min<std::size_t>(rows.size(), 1));
            if (whole <= room) break;
        }
        if (std::exchange(touch_words.skill, touch_learn_skill) != touch_learn_skill) touch_words.slid = 0.f;
        touch_words.most = std::max(0.f, whole - room);
        touch_words.slid = std::clamp(touch_words.slid, 0.f, touch_words.most);
        const float top = words.y + 8.f, ends = top + room;
        float y = top - touch_words.slid;
        for (const auto& row : rows) {
            const float row_high = &row == &rows.front() ? name_high : high;
            const float past = std::max(top - y, y + row_high - ends);   // out of the box: gone a line further on, fading before
            if (past < row_high * .5f) {
                paint.dim = past > 1.f ? 1.f - past / (row_high * .5f) : touch_words.slid < touch_words.most - 1.f && y + 2 * row_high > ends ? .55f : 1.f;
                if (&row == &rows.front()) paint.words_within(large, words.width - 12.f, words.centre_x(), std::round(y) + float(large.line_height()) * .5f, row.text, row.colour);
                else paint.words_larger(font, words.centre_x(), y, row.text, row.colour, scale);
            }
            y += row_high;
        }
        paint.dim = 1.f;
    } else paint.words_centred(font, words.centre_x(), middle_of(words, font), "Tap a skill", kOld);

    const auto hero_now = touch_plan_hero();
    const int planned = picked ? touch_plan.skill(touch_learn_skill) : 0, all = touch_plan.total();
    auto trial = touch_plan;
    const bool more = picked && trial.add_skill(hero_now, touch_learn_skill);
    paint.minus_button(page.box(PagePart::Minus), planned > 0, down(PagePart::Minus));
    const auto box = page.box(PagePart::Planned);
    paint.well(box);
    const int left = touch_plan.skills_left(hero_now);
    const std::string number = std::to_string(left);
    const auto& number_colour = left > 0 ? kLit : kOld;
    if (box.height >= 60.f) {                                // the number over its word
        const float gap = std::round((box.height - float(large.line_height() + font.line_height())) / 3.f);
        paint.words_centred(large, box.centre_x(), box.y + gap, number, number_colour);
        paint.words_centred(font, box.centre_x(), box.y + 2.f * gap + float(large.line_height()), "left", kTitle);
    } else paint.words_centred(font, box.centre_x(), middle_of(box, font), number + " left", number_colour);
    paint.plus_button(page.box(PagePart::Plus), more, down(PagePart::Plus));
    using Stone = TouchPainter::Stone;
    paint.stone_button(page.box(PagePart::Assign), "Assign Skill", picked && skill_known(character.name, ids[std::size_t(touch_learn_skill)]) ? Stone::Plain : Stone::Dead, down(PagePart::Assign));
    paint.stone_button(page.box(PagePart::Apply), all > 0 ? points_words(all) : "Apply", all > 0 ? Stone::Lit : Stone::Dead, all > 0 && down(PagePart::Apply));
    paint.stone_button(page.box(PagePart::Reset), "Undo", all > 0 ? Stone::Plain : Stone::Dead, all > 0 && down(PagePart::Reset));
}

void ClientSession::draw_touch_stats(TouchPainter& paint, const touch::PageLayout& page) const {
    using namespace touch_colours;
    using touch::PagePart;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto& stats = character.stats;
    const auto cls = std::size_t(std::clamp(character.character_class, 0, 6));
    const float unit = page.frame.scale;
    const auto down = [&](PagePart part, int index = 0) { return touch_press.on({ part, index }); };
    const auto put = [&](const d2d::font::Font& with, float x, float y, std::string_view text, const TouchColour& colour) { static_cast<void>(paint.words(with, x, y, text, colour)); };   // its end isn't needed
    const auto put_right = [&](const d2d::font::Font& with, float x, float y, std::string_view text, const TouchColour& colour) { put(with, x - float(with.measure(text)), y, text, colour); };

    const auto fits = [&](std::string_view text, float room) -> const d2d::font::Font& { return float(large.measure(text)) <= room ? large : font; };
    const auto who = page.box(PagePart::Who);
    const float side = 13.f * unit;
    const std::string rank = "Level " + std::to_string(stats.get(d2d::d2s::kLevel)) + " " + std::string(kClassKey[kSaveClassToUi[cls]]);
    const auto& rank_font = fits(rank, who.width * .55f);
    const auto& name_font = fits(character.name, who.width - 3 * side - float(rank_font.measure(rank)));
    paint.well(who);
    put(name_font, who.x + side, middle_of(who, name_font), character.name, kTitle);
    put_right(rank_font, who.x + who.width - side, middle_of(who, rank_font), rank, kPlain);

    const auto hero_now = touch_plan_hero();
    const auto left = page.box(PagePart::PointsLeft);
    const int remaining = touch_plan.stats_left(hero_now);
    const auto& left_font = fits("Stat Points", left.width - 60.f * unit);
    paint.well(left);
    put(left_font, left.x + side, middle_of(left, left_font), "Stat Points", kTitle);
    put_right(large, left.x + left.width - side, middle_of(left, large), std::to_string(remaining), remaining > 0 ? kLit : kOld);

    static constexpr std::array<std::string_view, 4> kNames{ "Strength", "Dexterity", "Vitality", "Energy" };
    const auto totals = d2d::game::attribute_totals(character);
    // What was and, where the plan changes it, what will be: both ends of the arrow.
    for (int row = 0; row < 4; ++row) {
        const auto box = page.box(PagePart::Row, row);
        const int id = kRowStats[std::size_t(row)], points = touch_plan.stat(id), was = totals[std::size_t(id)];
        const float y = std::round(box.y + box.height * .7f - float(large.line_height()) * .5f);
        const auto& name_with = fits(kNames[std::size_t(row)], box.width - 2 * side);
        paint.well(box);
        put(name_with, box.x + side, std::round(box.y + box.height * .28f - float(name_with.line_height()) * .5f), kNames[std::size_t(row)], kPlain);
        put(large, box.x + side, y, std::to_string(was), points > 0 ? kOld : kPlain);
        if (points > 0) {
            const float arrow = box.x + side + float(large.measure(std::to_string(was))) + 8.f * unit;
            paint.arrow(arrow, box.y + box.height * .72f, 26.f * unit);
            put(large, arrow + 34.f * unit, y, std::to_string(was + points), kLit);
        }
        paint.minus_button(page.box(PagePart::RowMinus, row), points > 0, down(PagePart::RowMinus, row));
        paint.plus_button(page.box(PagePart::RowPlus, row), remaining > 0, down(PagePart::RowPlus, row));
    }

    // What the hero has, and what Apply would make of it. The game's server has the damage and the resistances: shown as they are.
    const auto values = page.box(PagePart::Values);
    paint.well(values);
    const int all = touch_plan.total();
    const float edge = 12.f * unit, step = values.height / 11.7f;
    float y = values.y + 9.f * unit;
    // The large letters where a line is wide enough for them, each half on its own.
    const auto on_line = [&](const d2d::font::Font& with) { return std::round(y + (float(font.line_height()) - float(with.line_height())) * .5f); };
    const std::string_view title = touch_plan.stat(0) + touch_plan.stat(1) + touch_plan.stat(2) + touch_plan.stat(3) > 0 ? "After" : "Now";
    paint.words_centred(large, values.centre_x(), on_line(large), title, kTitle);
    y += step;
    const auto line = [&](std::string_view name, const std::string& was, const std::string& now = {}, const TouchColour& colour = kPlain) {
        const float right = values.x + values.width - edge, room = values.width - 3 * edge;
        const bool changes = !now.empty() && now != was;
        const float arrow = 24.f * unit, gap = 6.f * unit;
        const float with_large = float(large.measure(changes ? was + now : was)) + (changes ? arrow + 2 * gap : 0.f);
        const auto& number = with_large <= room * .62f ? large : font;
        const float taken = float(number.measure(changes ? was + now : was)) + (changes ? arrow + 2 * gap : 0.f);
        const auto& name_with = fits(name, room - taken);
        put(name_with, values.x + edge, on_line(name_with), name, kPlain);
        if (changes) {
            const float text_left = right - float(number.measure(now)) - gap - arrow;
            put_right(number, right, on_line(number), now, kLit);
            paint.arrow(text_left, y + float(font.line_height()) * .5f, arrow);
            put_right(number, text_left - gap, on_line(number), was, kOld);
        } else put_right(number, right, on_line(number), was, colour);
        y += step;
    };
    const auto& panel = character.panel;
    const auto& hand = panel.attack[0];
    line("Damage", hand.damage ? std::to_string(hand.min) + "-" + std::to_string(hand.max) : "-");
    line("Attack Rating", hand.attack_rating > 0 ? std::to_string(hand.attack_rating) : "-");
    const int dexterity = totals[2];
    line("Defense", std::to_string(panel.defense), std::to_string(panel.defense + (dexterity + touch_plan.stat(2)) / 4 - dexterity / 4));
    const auto& gains = scene->class_gains[cls];
    const auto most = [&](std::string_view name, int stat, int points, int quarters, std::int64_t percent) {      // a class's gains are in quarters, a pool in 256ths
        const std::int64_t was = stats.values[std::size_t(stat)];
        line(name, std::to_string(was >> 8), std::to_string((was + std::int64_t(quarters) * 64 * points * (100 + percent) / 100) >> 8));
    };
    most("Life", d2d::d2s::kMaxLife, touch_plan.stat(3), gains.life_per_vit, panel.max_percent[0]);
    most("Stamina", d2d::d2s::kMaxStamina, touch_plan.stat(3), gains.stamina_per_vit, 0);
    most("Mana", d2d::d2s::kMaxMana, touch_plan.stat(1), gains.mana_per_energy, panel.max_percent[1]);
    paint.fill({ values.x + edge, std::round(y + 1.f), values.width - 2 * edge, 2.f }, { 140, 112, 62 });
    y += step * .35f;
    static constexpr std::array<std::string_view, 4> kResists{ "Fire Resist", "Cold Resist", "Lightning Resist", "Poison Resist" };
    for (std::size_t kind = 0; kind < kResists.size(); ++kind)
        line(kResists[kind], std::to_string(panel.res[kind]), {}, panel.res[kind] < 0 ? kLess : panel.res[kind] >= panel.res_cap[kind] ? kLit : kPlain);

    using Stone = TouchPainter::Stone;
    paint.stone_button(page.box(PagePart::Apply), all > 0 ? points_words(all) : "Apply", all > 0 ? Stone::Lit : Stone::Dead, all > 0 && down(PagePart::Apply));
    paint.stone_button(page.box(PagePart::Reset), "Undo", all > 0 ? Stone::Plain : Stone::Dead, all > 0 && down(PagePart::Reset));
}

}  // namespace d2d::client
