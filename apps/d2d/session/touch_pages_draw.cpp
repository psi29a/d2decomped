// SPDX-License-Identifier: GPL-3.0-or-later
// The half-screen panel's pages drawn: what they share, More, the quests, and the questions.
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/potions.hpp"
#include "input/touch/sign.hpp"
#include "panels/party.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "panels/panels.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"

#include <d2s_items.hpp>
#include <font.hpp>
#include <gamedata.hpp>
#include <quests.hpp>
#include <speech_box.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

namespace d2d::client {

/** The four tabs down the side, points to spend counted on theirs, and Close under them. */
void ClientSession::draw_touch_tabs(const TouchPainter& paint, const touch::PanelFrame& frame, touch::Page page, int pressed, bool close_down) const {
    using touch::Page, touch::Sign;
    static constexpr std::array<TouchPainter::Face, touch::kTabs.size()> kFaces{ { { "Bag", Sign::Sword }, { "Skills", Sign::Skills }, { "Stats", Sign::Person }, { "More", Sign::Options } } };
    for (std::size_t tab = 0; tab < frame.tabs.size(); ++tab) {
        const auto& box = frame.tabs[tab];
        const auto which = touch::kTabs[tab];
        const bool open = which == page || (which == Page::More && page >= Page::Quests);
        paint.icon_button(box, kFaces[tab], open ? TouchPainter::Stone::Chosen : TouchPainter::Stone::Plain, pressed == int(tab));
        const auto hero_now = touch_plan_hero();
        const int points = which == Page::Skills ? touch_plan.skills_left(hero_now) : which == Page::Stats ? touch_plan.stats_left(hero_now) : 0;
        const bool news = which == Page::More && quest_log.touch_notice.active();
        if (points <= 0 && !news) continue;
        const float x = std::round(box.x + box.width - 14.f), y = std::round(box.y + 14.f);
        paint.points(x, y, 10.f, points);
    }
    paint.icon_button(frame.close, { .words = "Close" }, TouchPainter::Stone::Plain, close_down);
}

/** The life globe with how many potions are left for it. */
void ClientSession::draw_touch_life(const TouchPainter& paint, const touch::Box& box) const {
    if (!box.shown()) return;
    const auto& values = character.stats.values;
    const touch::Box whole{ std::round(box.x), std::round(box.y), std::round(box.width), std::round(box.width) };
    paint.round_button(whole, touch_colours::kEdgeGold, [&](const touch::Box& inside) { paint.globe(inside, view.poisoned ? TouchPainter::Globe::Poisoned : TouchPainter::Globe::Life, values[d2d::d2s::kLife], values[d2d::d2s::kMaxLife], 0); });
    const int potions = touch::summarize_touch_potions(touch_potions()).healing;
    paint.badge(whole, std::to_string(potions), potions == 0 ? touch_colours::kFoe : touch_colours::kPlain);
}

void ClientSession::draw_touch_ask(const TouchPainter& paint, const touch::AskWindow& window, const std::array<std::string_view, 4>& words, bool meant) const {
    using namespace touch_colours;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    paint.window(window.window);
    paint.well(window.words);
    const float larger = window.words.height / 68.3f;        // a larger window's words grow with it
    const float middle = window.words.centre_y(), raised = words[1].empty() ? 0.f : 13.f * larger, room = window.words.width - 12.f;
    const auto& first = float(large.measure(words[0])) <= room ? large : font;
    const float first_scale = std::min(room / float(std::max(first.measure(words[0]), 1)), larger);
    paint.words_larger(first, window.words.centre_x(), std::round(middle - raised - float(first.line_height()) * first_scale * .5f), words[0], kLit, first_scale);
    if (!words[1].empty()) {
        const float scale = std::min((window.words.width - 16.f) / float(std::max(font.measure(words[1]), 1)), 1.35f * larger);
        paint.words_larger(font, window.words.centre_x(), std::round(middle + 16.f * larger - float(font.line_height()) * scale * .5f), words[1], kPlain, scale);
    }
    paint.stone_button(window.yes, words[2], meant ? TouchPainter::Stone::Lit : TouchPainter::Stone::Plain, touch_press.on({ touch::PagePart::Yes }));
    paint.stone_button(window.no, words[3], TouchPainter::Stone::Plain, touch_press.on({ touch::PagePart::No }));
}

void ClientSession::draw_touch_quests(TouchPainter& paint, const touch::PageLayout& page) {
    using namespace touch_colours;
    using touch::PagePart;
    const auto& font = scene->font;
    const auto& large = scene->font24.line_height() > 0 ? scene->font24 : scene->font;
    const auto down = [&](PagePart part, int index = 0) { return touch_press.on({ part, index }); };
    paint.stone_button(page.box(PagePart::Back), "Back", TouchPainter::Stone::Plain, down(PagePart::Back));
    static constexpr std::array<std::string_view, 5> kActs{ "Act I", "Act II", "Act III", "Act IV", "Act V" };
    for (int act = 0; act < (character.expansion ? 5 : 4); ++act)
        paint.stone_button(page.box(PagePart::Act, act), kActs[std::size_t(act)], act == quest_log.act ? TouchPainter::Stone::Chosen : d2d::rules::quest_act_open(quest_bits(), act, character.expansion) ? TouchPainter::Stone::Plain : TouchPainter::Stone::Dead, down(PagePart::Act, act), "Act III");

    // Each quest in its arch, as the game's log has them (draw_quest_log), larger.
    const QuestEntry* picked = nullptr;
    QuestText picked_text;
    for (const auto& entry : kQuestLog) {
        if (entry.act != quest_log.act) continue;
        const auto cell = page.box(PagePart::Quest, entry.slot);
        const auto text = quest_text(quest_bits(), entry.quest, quest_state());
        const auto quest = std::size_t(entry.quest);
        const bool held_down = down(PagePart::Quest, entry.slot);
        std::uint32_t frame = text.shown == 2 ? 26U : text.shown <= 1 ? 24U : held_down ? 25U : 0U;
        if (text.shown == 0 && !quest_log.seen[quest]) {
            questdone_sound = quest_done_step(quest_log, entry.quest, now_ms) || questdone_sound;
            frame = std::uint32_t(quest_log.frame[quest]);
        }
        const auto& icons = scene->quest_icons[std::size_t(entry.icon)];
        if (scene->quest_sockets.frames_per_direction() == 0 || !cell.shown()) continue;
        const auto& arch = scene->quest_sockets.frame(0, 0);
        const float scale = cell.height / float(arch.height), left = std::round(cell.centre_x() - float(arch.width) * scale * .5f);
        const touch::Box whole{ left, std::round(cell.y), std::round(float(arch.width) * scale), std::round(cell.height) };
        if (frame < icons.frames_per_direction()) {
            const auto& icon = icons.frame(0, frame);
            const float wide = float(icon.width) * scale, high = float(icon.height) * scale;
            paint.art({ left + 4.f * scale, whole.y + whole.height - 5.f * scale - high, wide, high }, icon, {});
        }
        paint.art(whole, arch, {});
        if (entry.slot == quest_log.slot && text.shown != 2) {
            paint.glow_frame(whole);
            picked = &entry;
            picked_text = text;
        }
    }

    const auto told = page.box(PagePart::Told);
    paint.well(told);
    bool speaks = false;
    if (picked) {
        quest_log.touch_notice.review(picked->quest);
        speaks = picked_text.speech && picked_text.speech != 0xe8c && picked_text.speech != 0xe8d && !quest_log.replaying();
        paint.words_within(large, told.width - 24.f, told.centre_x(), told.y + told.height * .17f, string_id(*scene, std::uint16_t(picked->name)), kLit);
        if (quest_log.replaying()) {
            if (d2d::rules::speech_option(g_npc_speech).text) draw_touch_said(paint, quest_log.replay, { told.x, told.y + told.height * .3f, told.width, told.height * .7f }, font);
        } else if (picked_text.string) {
            const auto width = [&](char16_t code) { const auto* glyph = font.find(code); return glyph ? int(glyph->width) : 0; };
            const auto lines = d2d::font::wrap_edit_box(quest_words(*scene, picked_text), int(told.width) - 60, width, scene->language);
            const float room = told.height * .66f, step = std::min(24.f, room / float(std::max<std::size_t>(lines.size(), 1)));
            float y = told.y + told.height * .46f - float(font.line_height()) * .5f;
            for (const auto& line : lines) {
                paint.words_centred(font, told.centre_x(), std::round(y), line, kPlain);
                y += step;
            }
        }
    } else paint.words_centred(font, told.centre_x(), std::round(told.centre_y() - float(font.line_height()) * .5f), "No quest", kOld);
    paint.stone_button(page.box(PagePart::Again), "Replay", speaks ? TouchPainter::Stone::Plain : TouchPainter::Stone::Dead, speaks && down(PagePart::Again));
}

void ClientSession::draw_touch_page(const Canvas& framebuffer, TouchPainter& paint) {
    using touch::PagePart;
    const auto which = touch_page();
    const auto page = touch::page_layout(which);
    paint.level = 1.f;
    draw_touch_stick(paint);
    paint.level = 1.f;
    paint.panel(page.frame.panel);
    draw_touch_tabs(paint, page.frame, which, touch_press.spot.part == PagePart::Tab && touch_press.inside && touch_press.finger != -1 ? touch_press.spot.index : -1, touch_press.on({ PagePart::Close }));
    draw_touch_life(paint, page.box(PagePart::Globe));
    if (which == touch::Page::Skills) draw_touch_skills(framebuffer, paint, page);
    else if (which == touch::Page::Stats) draw_touch_stats(paint, page);
    else if (which == touch::Page::Quests) draw_touch_quests(paint, page);
    else if (which == touch::Page::Waypoint) draw_touch_waypoint(paint, page);
    else if (which == touch::Page::Party) draw_touch_party(paint, page);
    else {
        // The controller's pictures, and a sign where it has none.
        using touch::Sign;
        static constexpr std::array<TouchPainter::Face, std::size_t(touch::MoreEntry::Count)> kEntries{ {
            { "Quests", Sign::Quest }, { "Map", Sign::Map }, { "Party", Sign::Party }, { "Mercenary", Sign::Mercenary }, { "Assign Skills", Sign::Skills },
            { "Layout", Sign::Layout }, { "Options", Sign::Options }, { "Help", Sign::Help }, { "Save and Exit", Sign::Exit } } };
        for (std::size_t at = 0; at < kEntries.size(); ++at)
            paint.icon_button(page.box(PagePart::Entry, int(at)), kEntries[at], touch_more_live(touch::MoreEntry(at)) ? TouchPainter::Stone::Plain : TouchPainter::Stone::Dead, touch_press.on({ PagePart::Entry, int(at) }));
    }
    if (touch_page_ask == PageAsk::None) {
        const auto under = page.box(PagePart::Entry, int(touch::MoreEntry::SkillButtons));   // on More, under that row's words
        if (const auto tree = page.box(PagePart::Tree); tree.shown()) {   // on Skills, over the foot of the tree: the picked skill's words stay to read
            draw_touch_told(paint, tree.centre_x(), tree.y + tree.height - 20.f, page.frame.panel.x + 8.f);
            return;
        }
        draw_touch_told(paint, page.frame.panel.centre_x(), under.shown() ? under.y + under.height + 2.f : touch::viewport_height * .5f);
        return;
    }
    paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .6f);
    if (touch_page_ask == PageAsk::Exit) draw_touch_ask(paint, touch::ask_window(true), { "Save and Exit?", "", "Exit", "Stay" });
    else if (touch_page_ask == PageAsk::Hostile) {
        const auto rows = party_rows();
        const auto found = std::ranges::find(rows, touch_hostile_to, &PartyPanel::Row::id);
        draw_touch_ask(paint, touch::ask_window(true), { "Go hostile to " + (found == rows.end() ? std::string("them") : found->name) + "?", "", "Yes", "No" });
    } else {
        const int planned = touch_plan.total();
        draw_touch_ask(paint, touch::ask_window(true), { "Apply " + std::to_string(planned) + (planned == 1 ? " point?" : " points?"), "", "Apply", "Undo" });
    }
}

}  // namespace d2d::client
