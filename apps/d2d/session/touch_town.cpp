// SPDX-License-Identifier: GPL-3.0-or-later
// The pages a town leads to, for thumbs: the waypoint, the party with the chat, an NPC's menu.
#include "input/touch/feel.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_paint.hpp"

#include "common.hpp"
#include "netgame.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <ai.hpp>
#include <d2s_items.hpp>
#include <font.hpp>
#include <hire.hpp>
#include <party_hover.hpp>
#include <protocol.hpp>
#include <speech_box.hpp>
#include <text_units.hpp>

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

using touch::PagePart;
constexpr int kLoot = 1, kMute = 4, kHostile = 8;             // the Party screen's boxes
constexpr TouchColour kHereBlue{ 58, 104, 236 }, kUnfound{ 74, 74, 74 }, kRed{ 255, 90, 74 };

const d2d::font::Font& large_of(const Scene& scene) { return scene.font24.line_height() > 0 ? scene.font24 : scene.font; }

float middle_of(const touch::Box& box, const d2d::font::Font& font) { return std::round(box.centre_y() - float(font.line_height()) * .5f); }

/** As much of `text` as fits, its end dots where it was cut. */
std::string cut_to(const d2d::font::Font& font, std::string text, float width) {
    if (float(font.measure(text)) <= width) return text;
    while (!text.empty() && float(font.measure(text + "...")) > width) d2d::tbl::pop_unit(text);
    return text + "...";
}

/** Whether we may turn hostile now, as the Party screen's own box: level 9, in town. */
bool may_turn(const PartyPanel::Row& row, const PartyPanel::Own& own) {
    return !own.fixed && own.level >= 9 && own.in_town && d2d::rules::party_box_click(kHostile, row.flags, row.level).type != 0;
}

std::string_view join_words(int relation) {
    switch (relation) {
        case 0: return "Invite";
        case 2: return "Accept";
        case 3: return "Leave";
        case 4: return "Cancel";
        default: return {};
    }
}

}  // namespace

void ClientSession::touch_party_click(const PartyPanel::Click& click) {
    if (lan_game()) { lan_party_click(click); return; }
    if (!net_game) return;
    if (click.kind == PartyPanel::Click::kButton) net_game->party_button(click.player);
    else if (click.kind == PartyPanel::Click::kFlag) net_game->relation(click.player, click.flag);
}

/** The player in the party's row under a spot, 0 for none. */
auto ClientSession::touch_row_at(touch::PageSpot spot) const -> std::uint32_t {
    if (spot.part < PagePart::Member || spot.part > PagePart::Hostile) return 0;
    const auto rows = party_rows();
    const auto listed = std::size_t(touch_rows + spot.index);
    return listed < rows.size() ? rows[listed].id : 0;
}

void ClientSession::touch_town_act(touch::PageSpot spot) {
    const auto rows = spot.part >= PagePart::Member && spot.part <= PagePart::Hostile ? party_rows() : std::vector<PartyPanel::Row>{};
    const auto listed = std::size_t(touch_rows + spot.index);
    const auto* row = listed < rows.size() && rows[listed].id == touch_row_id ? &rows[listed] : nullptr;   // the list may have moved under the finger
    const auto own = party_own();
    switch (spot.part) {
        case PagePart::Act:
            if (spot.index == 4 && !character.expansion) break;
            if (!waypoint_act_open(character.header, spot.index)) { touch_tell("You haven't been there yet"); break; }
            waypoint.tab = spot.index;
            touch_play_ui_click(touch::UiClick::Quest, 40 + spot.index);
            break;
        case PagePart::Place: {
            const auto& places = scene->waypoint_levels[std::size_t(waypoint.tab)];
            if (std::size_t(spot.index) >= places.size()) break;
            const auto& place = places[std::size_t(spot.index)];
            if (level && place.level == level->id) { touch_shut_pages(); break; }        // already there
            if (!character.header.waypoint(character.header.active_difficulty(), place.waypoint)) { touch_tell("You haven't found this waypoint"); break; }
            send(cmd::Waypoint{ waypoint.npc, place.level });
            touch_shut_pages();
            break;
        }
        case PagePart::Join:
            if (row && !own.fixed && !join_words(row->relation).empty()) { touch_party_click({ PartyPanel::Click::kButton, row->id, 0 }); touch_play_ui_click(touch::UiClick::Quest, 50 + spot.index); }
            break;
        case PagePart::Loot:
            if (row && !own.fixed) { touch_party_click({ PartyPanel::Click::kFlag, row->id, own.hardcore ? kLoot : kMute }); touch_play_ui_click(touch::UiClick::Quest, 60 + spot.index); }
            break;
        case PagePart::Hostile:
            if (!row || own.fixed) break;
            if (!may_turn(*row, own)) { touch_tell(!own.in_town ? "Only from town" : "Both need to be level 9"); break; }
            touch_hostile_to = row->id;
            if ((row->flags & kHostile) != 0) touch_party_click({ PartyPanel::Click::kFlag, row->id, kHostile });    // peace needs no question
            else touch_page_ask = PageAsk::Hostile;
            break;
        case PagePart::Say:
            touch_type_again = chat_typing.has_value();      // the phone's keyboard was put away
            if (!chat_typing) chat_typing = std::string{};
            break;
        case PagePart::Done: touch_close_page(); break;
        default: break;
    }
}

void ClientSession::draw_touch_waypoint(const TouchPainter& paint, const touch::PageLayout& page) const {
    using namespace touch_colours;
    static constexpr std::array<std::string_view, 5> kActs{ "Act I", "Act II", "Act III", "Act IV", "Act V" };
    for (int act = 0; act < (character.expansion ? 5 : 4); ++act)
        paint.stone_button(page.box(PagePart::Act, act), kActs[std::size_t(act)], act == waypoint.tab ? TouchPainter::Stone::Chosen : waypoint_act_open(character.header, act) ? TouchPainter::Stone::Plain : TouchPainter::Stone::Dead, touch_press.on({ PagePart::Act, act }), "Act III");
    const auto& places = scene->waypoint_levels[std::size_t(waypoint.tab)];
    const auto& font = scene->font;
    const auto& large = large_of(*scene);
    for (std::size_t at = 0; at < places.size() && at < std::size_t(touch::kPlaces); ++at) {
        const auto box = page.box(PagePart::Place, int(at));
        const bool here = level && places[at].level == level->id, found = here || character.header.waypoint(character.header.active_difficulty(), places[at].waypoint);
        paint.well(box);
        if (found && touch_press.on({ PagePart::Place, int(at) })) paint.glow_frame(box);
        const float mark = box.x + 22.f;
        paint.disc(mark, std::round(box.centre_y()), 11.f, kEdge);
        paint.disc(mark, std::round(box.centre_y()), 9.f, found ? kHereBlue : kUnfound);
        const auto name = lookup_string(*scene, std::string_view(places[at].name));
        const std::string words = name ? u16_to_utf8(*name) : places[at].name;
        const auto& face = float(large.measure(words)) <= box.width - 52.f ? large : font;
        static_cast<void>(paint.words(face, box.x + 42.f, here ? std::round(box.y + box.height * .36f - float(face.line_height()) * .5f) : middle_of(box, face), words, here ? kLit : found ? kPlain : kOld));   // their ends aren't needed
        if (here) static_cast<void>(paint.words(font, box.x + 42.f, std::round(box.y + box.height * .72f - float(font.line_height()) * .5f), "You are here", kTitle));
    }
}

void ClientSession::draw_touch_party(const TouchPainter& paint, const touch::PageLayout& page) const {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    const auto& font = scene->font;
    const auto& large = large_of(*scene);
    const auto rows = party_rows();
    const auto own = party_own();
    static constexpr std::array<std::string_view, 7> kClasses{ "Amazon", "Sorceress", "Necromancer", "Paladin", "Barbarian", "Druid", "Assassin" };
    const auto who = [&](const touch::Box& box, float room, const std::string& name, const std::string& more, const TouchColour& colour) {
        static_cast<void>(paint.words(large, box.x + 12.f, std::round(box.y + box.height * .3f - float(large.line_height()) * .5f), cut_to(large, name, room), colour));   // their ends aren't needed
        static_cast<void>(paint.words(font, box.x + 12.f, std::round(box.y + box.height * .68f - float(font.line_height()) * .5f), cut_to(font, more, room), kOld));
    };
    const auto what = [&](int cls, int hero_level) { return "Level " + std::to_string(hero_level) + " " + std::string(kClasses[std::size_t(std::clamp(cls, 0, 6))]); };
    const auto top = page.box(PagePart::Own);
    paint.well(top);
    who(top, top.width - 24.f, own.name, what(int(character.header.cls), own.level), kLit);
    if (rows.empty()) {
        const auto first = page.box(PagePart::Member, 0);
        paint.well(first);
        paint.words_centred(font, first.centre_x(), std::round(first.centre_y() - float(font.line_height()) * .5f), own.fixed ? "You play alone here" : "No one else is here", kPlain);
    }
    for (int at = 0; at < touch::kMembers && std::size_t(touch_rows + at) < rows.size(); ++at) {
        const auto& row = rows[std::size_t(touch_rows + at)];
        const auto box = page.box(PagePart::Member, at), join = page.box(PagePart::Join, at);
        paint.well(box);
        const bool with_us = row.party != 0xffff && row.party == own.party;
        const auto place = with_us && !row.area.empty() ? what(row.cls, row.level) + ", " + row.area : what(row.cls, row.level);
        who(box, (own.fixed ? box.x + box.width : join.x) - box.x - 20.f, row.name, place, row.hostile ? kRed : with_us ? kCure : kPlain);
        if (own.fixed) continue;
        const auto button = [&](PagePart part, std::string_view words, Stone kind) { paint.stone_button(page.box(part, at), words, kind, kind != Stone::Dead && touch_press.on({ part, at }), "Hostile"); };
        const auto words = join_words(row.relation);
        if (!words.empty()) button(PagePart::Join, words, row.relation == 3 ? Stone::Plain : Stone::Lit);
        const bool set = (row.flags & (own.hardcore ? kLoot : kMute)) != 0;
        button(PagePart::Loot, own.hardcore ? "Loot" : "Mute", set ? Stone::Lit : Stone::Plain);
        const bool may = may_turn(row, own);
        button(PagePart::Hostile, (row.flags & kHostile) != 0 ? "Peace" : "Hostile", may ? Stone::Warns : Stone::Dead);
    }
    if (const int more = int(rows.size()) - touch::kMembers; more > 0)
        paint.words_centred(font, top.x + top.width - 70.f, std::round(top.centre_y() - float(font.line_height()) * .5f), std::to_string(touch_rows + 1) + "-" + std::to_string(touch_rows + touch::kMembers) + " of " + std::to_string(rows.size()), kPlain);
    paint.stone_button(page.box(PagePart::Say), "Chat", Stone::Plain, touch_press.on({ PagePart::Say }) && !chat_typing);   // opens the line at the top, which has the Send
}

/** A line typed from the fight or the Party page: a box at the top, over the phone's keyboard, that goes with Send or a tap beside it. */
bool ClientSession::touch_quick_chat() const {
    return chat_typing && touch::touch_interface_visible(touch_enabled, last_device) && touch_hides_classic_hud() && scene && have_world
        && !gold_box && !game_menu.open && npc_menu.npc < 0 && speech.npc < 0 && !coop_hud_hidden() && (touch_page() == touch::Page::None || touch_page() == touch::Page::Party);
}

bool ClientSession::touch_chat_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const auto line = touch::chat_line();
    const auto part = line.send.contains(x, y) ? PagePart::Send : line.say.contains(x, y) ? PagePart::Say : PagePart::None;
    if (phase == touch::Phase::Down) {
        if (touch_press.finger != -1) return true;
        if (!line.window.contains(x, y)) { chat_typing.reset(); return true; }
        touch_press = { finger, { part }, true };
    }
    if (!touch_press.owns(finger)) return true;
    touch_press.inside = part == touch_press.spot.part;
    if (phase != touch::Phase::Up && phase != touch::Phase::Cancel) return true;
    const auto press = std::exchange(touch_press, {});
    if (phase == touch::Phase::Cancel || !press.inside) return true;
    if (part == PagePart::Say) touch_type_again = true;      // the phone's keyboard was put away
    if (part == PagePart::Send) { focus_keys.push_back(SDLK_RETURN); touch_feel(touch::Feel::Tick); }
    return true;
}

void ClientSession::draw_touch_quick_chat(const TouchPainter& paint) const {
    using namespace touch_colours;
    const auto line = touch::chat_line();
    const auto& font = scene->font;
    paint.window(line.window);
    paint.well(line.say);
    auto words = chat_typing.value_or(std::string{});        // their end is what's being written
    while (!words.empty() && float(font.measure(words + "_")) > line.say.width - 24.f) words.erase(0, d2d::tbl::first_units(words, 1).size());
    static_cast<void>(paint.words(font, line.say.x + 12.f, middle_of(line.say, font), words + "_", kPlain));   // its end isn't needed
    paint.outline(line.say, kSecond, 2);
    paint.stone_button(line.send, "Send", words.empty() ? TouchPainter::Stone::Plain : TouchPainter::Stone::Lit, touch_press.on({ PagePart::Send }));
}

bool ClientSession::touch_speaks() const {
    return touch::touch_interface_visible(touch_enabled, last_device) && touch_hides_classic_hud() && scene && speech.npc >= 0 && d2d::rules::speech_option(g_npc_speech).text && !game_menu.open && !coop_hud_hidden();
}

/** What an NPC says, in `words`. Longer than that, it goes up at the voice's pace. */
void ClientSession::draw_touch_said(const TouchPainter& paint, const Speech& said, const touch::Box& words, const d2d::font::Font& font) const {
    const auto width = [&](char16_t code) { const auto* glyph = font.find(code); return glyph ? int(glyph->width) : 0; };
    // The game's own lines are for its narrow box: run together here, a gap where it has an empty one.
    std::vector<std::string> lines;
    std::string whole;
    const auto wrapped = [&] {
        for (auto& line : d2d::font::wrap_edit_box(whole, int(words.width) - 40, width, scene->language)) lines.push_back(std::move(line));
        whole.clear();
    };
    for (const auto& line : said.lines) {
        if (line.find_first_not_of(" \r") == std::string::npos) {
            if (!whole.empty()) { wrapped(); lines.emplace_back(); }
        } else whole += (whole.empty() || whole.ends_with(' ') ? "" : " ") + line;
    }
    wrapped();
    while (!lines.empty() && lines.back().empty()) lines.pop_back();
    const float step = float(font.line_height()) + 5.f, room = words.height - 28.f, tall = step * float(lines.size());
    const float spoken = float(said.offset_px(now_ms)) / float(std::max(int(said.lines.size()) - 1, 1) * 18 + 0x70);
    const float scrolled = std::round(std::clamp(spoken * tall - room * .5f, 0.f, std::max(0.f, tall - room)));
    for (std::size_t at = 0; at < lines.size(); ++at) {
        const float y = words.y + 14.f + step * float(at) - scrolled;
        if (y < words.y + 6.f || y + float(font.line_height()) > words.y + words.height - 6.f) continue;
        static_cast<void>(paint.words(font, words.x + 20.f, y, lines[at], touch_colours::kPlain));   // its end isn't needed
    }
}

/** What an NPC says, on a page of its own. */
void ClientSession::draw_touch_speech(const TouchPainter& paint) const {
    using namespace touch_colours;
    const auto window = touch::speech_window();
    const auto& font = scene->font30.line_height() > 0 ? scene->font30 : large_of(*scene);
    paint.window(window.window);
    paint.well(window.words);
    paint.well(window.name);
    if (level && speech.npc < int(level->npcs.size())) {
        const auto& name = level->npcs[std::size_t(speech.npc)].name;
        const auto& title = paint.largest(name, window.name.width - 12.f, window.name.height);
        paint.words_centred(title, window.name.centre_x(), middle_of(window.name, title), name, kLit);
    }
    draw_touch_said(paint, speech, window.words, font);
    paint.stone_button(window.skip, "Skip", TouchPainter::Stone::Lit, false);
}

bool ClientSession::touch_talks() const {
    return touch::touch_interface_visible(touch_enabled, last_device) && scene && npc_menu.npc >= 0 && speech.npc < 0 && !game_menu.open && !coop_hud_hidden();
}

/** The hire list's rows by -1 - row, else the lines there are to choose; the last one closes it. */
auto ClientSession::touch_menu_choices() const -> std::vector<int> {
    std::vector<int> choices;
    if (npc_menu.list)
        for (std::size_t row = 0; row < npc_menu.list->rows.size(); ++row)
            if (npc_menu.list->rows[row].arg >= 0) choices.push_back(-1 - int(row));
    for (std::size_t line = 0; line < npc_menu.lines.size(); ++line)
        if (!npc_menu.lines[line].header) choices.push_back(int(line));
    return choices;
}

/** Who the hire list's row is, with the price; none for a row that's only words. */
auto ClientSession::touch_offer(int row) const -> const d2d::rules::MercOffer* {
    if (!npc_menu.list || row < 0 || std::size_t(row) >= npc_menu.list->rows.size()) return nullptr;
    const auto found = std::ranges::find(hire_offers, npc_menu.list->rows[std::size_t(row)].arg, &d2d::rules::MercOffer::name);
    return found == hire_offers.end() ? nullptr : &*found;
}

auto ClientSession::touch_talk_window() const -> touch::TalkWindow {
    return touch::talk_window(int(touch_menu_choices().size()), int(std::ranges::count_if(npc_menu.lines, [](const auto& line) { return line.header; })));
}

constexpr std::uint32_t kAskWaits = 400;                     // so a double tap on a mercenary doesn't answer the question

/** A finger while an NPC's menu is up: a button does its work as it's let go, a tap beside the window shuts it. */
bool ClientSession::touch_talk_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const auto window = touch_talk_window();
    const auto choices = touch_menu_choices();
    const auto under = [&] {
        if (touch_hire >= 0) {
            const auto ask = touch::ask_window(true);
            return ask.yes.contains(x, y) ? 1 : ask.no.contains(x, y) ? 0 : -2;
        }
        for (std::size_t at = 0; at < window.choices.size(); ++at) if (window.choices[at].contains(x, y)) return int(at);
        return window.window.contains(x, y) ? -2 : -1;       // the stone, or the game
    };
    if (phase == touch::Phase::Down) {
        if (touch_menu_finger != -1) return true;
        touch_menu_finger = finger;
        touch_menu_down = touch_hire >= 0 && wall_ms - touch_hire_ms < kAskWaits ? -2 : under();
        return true;
    }
    if (finger != touch_menu_finger) return true;
    if (phase == touch::Phase::Move) return true;
    touch_menu_finger = -1;
    if (const int down = std::exchange(touch_menu_down, -2); phase == touch::Phase::Up && down != -2 && down == under()) {
        if (const int row = std::exchange(touch_hire, -1); row >= 0) {
            if (down == 1 && npc_menu.list && std::size_t(row) < npc_menu.list->rows.size()) {
                send(cmd::Hire{ npc_menu.list->rows[std::size_t(row)].arg });
                npc_menu = {};
            }
        } else {
            const int line = down < 0 ? -1 : choices[std::size_t(down)];
            if (down < 0 || line >= 0) touch_menu_line = line;
            else if (touch_offer(-1 - line)) { touch_hire = -1 - line; touch_hire_ms = wall_ms; }   // it costs gold: asked first
        }
        touch_play_ui_click(touch::UiClick::Quest, 70 + down);
    }
    return true;
}

void ClientSession::draw_touch_talk(const TouchPainter& paint) const {
    using namespace touch_colours;
    using Stone = TouchPainter::Stone;
    const auto window = touch_talk_window();
    const auto choices = touch_menu_choices();
    const auto& font = scene->font;
    paint.window(window.window);
    paint.well(window.name);
    const auto headers = std::ranges::count_if(npc_menu.lines, [](const auto& line) { return line.header; });
    float y = window.name.centre_y() - 22.f * float(headers) * .5f + 11.f;
    for (const auto& line : npc_menu.lines) {
        if (!line.header) continue;
        paint.words_within(headers == 1 ? paint.largest(line.text, window.name.width - 12.f, window.name.height) : font, window.name.width - 12.f, window.name.centre_x(), y, line.text, line.red ? kRed : kLit);
        y += 22.f;
    }
    const auto hire_words = [&](int row) -> std::array<std::string, 3> {
        const auto& shown = npc_menu.list->rows[std::size_t(row)].lines;
        const auto* offer = touch_offer(row);
        if (!offer) return { shown[0], shown[1], {} };
        const auto found = scene->mercs.find(offer->id);
        const std::string skill = shown[1].substr(std::min(shown[1].find_first_not_of(' '), shown[1].size()));
        return { (found != scene->mercs.end() ? merc_name(*scene, found->second, offer->name) + ", level " : "Level ") + std::to_string(offer->level),
                 "Life " + std::to_string(offer->life) + "  Defense " + std::to_string(offer->def), (skill.empty() ? "" : skill + ", ") + with_commas(offer->cost) + " gold" };
    };
    for (std::size_t at = 0; at < choices.size(); ++at) {
        const auto& box = window.choices[at];
        const bool pressed = touch_menu_finger != -1 && touch_menu_down == int(at);
        if (choices[at] < 0) {                               // who's for hire: two lines
            const auto lines = hire_words(-1 - choices[at]);
            const float step = std::min(18.f, (box.height - 10.f) / float(lines.size()));
            paint.stone_button(box, {}, Stone::Plain, pressed);
            for (std::size_t part = 0; part < lines.size(); ++part)
                paint.words_centred(font, box.centre_x(), std::round(box.centre_y() + (float(part) - 1.f) * step - float(font.line_height()) * .5f), cut_to(font, lines[part], box.width - 12.f), part == 0 ? kLit : kPlain);
            continue;
        }
        const auto& line = npc_menu.lines[std::size_t(choices[at])];
        const bool trades = line.action == NpcMenuState::kTrade || line.action == NpcMenuState::kGamble || line.action == NpcMenuState::kRespecOk;
        std::string words(line.text);                        // the game's "talk" is "Talk" here
        if (!words.empty() && words.front() >= 'a' && words.front() <= 'z') words.front() = char(words.front() - 'a' + 'A');
        paint.stone_button(box, words, trades ? Stone::Lit : Stone::Plain, pressed);
    }
    if (const auto* offer = touch_offer(touch_hire)) {
        const auto words = hire_words(touch_hire);
        const bool poor = character.stats.get(d2d::d2s::kGold) + character.stats.get(d2d::d2s::kGoldBank) < offer->cost;
        paint.fill({ 0.f, 0.f, touch::viewport_width, touch::viewport_height }, {}, .55f);
        draw_touch_ask(paint, touch::ask_window(true), { "Hire for " + with_commas(offer->cost) + " gold?", poor ? "You don't have that much." : view.merc_sheet ? merc_label + " goes, " + words[0] + " comes." : words[0] + ". " + words[1], "Hire", "Cancel" });
    }
}

}  // namespace d2d::client
