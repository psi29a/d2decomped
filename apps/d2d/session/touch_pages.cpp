// SPDX-License-Identifier: GPL-3.0-or-later
// The half-screen panel's pages for thumbs: which one is up, and what a touch on it does. docs/design/controller-touch.md "The pages".
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/help.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"

#include "common.hpp"
#include "netgame.hpp"
#include "panels/panels.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"
#include "skills/tree.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::client {

/** The page a finger plays with now; none where the game's own panels stand. */
auto ClientSession::touch_page() const -> touch::Page {
    using touch::Page;
    if (!touch::touch_interface_visible(touch_enabled, last_device) || !scene || !have_world || gold_box
        || game_menu.open || coop_hud_hidden() || touch_bind != TouchBindPhase::Off || touch_assign != skillpad::kUnset) return Page::None;
    if (touch_trading()) return touch_bag_layout().fits() ? Page::Bag : Page::None;
    const bool leaving = tree_open || char_open || quest_log.open || touch_more;   // a shop left for another page is there till the World has heard
    if (use_item.open()) return inv_open && touch::work_layout(touch_bag_layout()).shown() ? Page::Bag : Page::None;
    if ((inv_open || (store.npc >= 0 && !leaving) || touch_merc_up()) && !waypoint.open && !party.open) return touch_bag_layout().fits() ? Page::Bag : Page::None;
    const Page page = waypoint.open ? Page::Waypoint : party.open ? Page::Party : tree_open ? Page::Skills : char_open ? Page::Stats : quest_log.open ? Page::Quests : touch_more ? Page::More : Page::None;
    return page != Page::None && touch::page_layout(page).fits() ? page : Page::None;
}

void ClientSession::touch_shut_pages() {
    if (store.npc >= 0) touch_leave_shop();
    inv_open = tree_open = char_open = quest_log.open = touch_more = touch_list.open = stash_open = cube_open = false;
    waypoint.open = party.open = hireling.open = scroll.open = false;
    chat_typing.reset();
    identify_with = -1;
    touch_bag.clear();
    touch_page_ask = PageAsk::None;
}

/** One page in place of another, by the game's own switches: they refuse while an NPC talks. */
void ClientSession::touch_open_page(touch::Page page) {
    using touch::Page;
    if (touch_trading()) { if (page != Page::Bag) touch_tell("Trade first"); return; }
    if (touch_work().shown()) { if (page != Page::Bag) touch_tell("Cancel first"); return; }
    if ((page == touch_page() && !touch_merc_up()) || npc_menu.npc >= 0 || speech.npc >= 0) return;
    touch_shut_pages();
    touch_input.clear_buttons();
    touch_last_page = page;
    switch (page) {
        case Page::Bag: toggle_inventory(); touch_play_ui_click(touch::UiClick::Inventory, 1); break;
        case Page::Skills: toggle_skill_tree(); touch_play_ui_click(touch::UiClick::Skills, 1); break;
        case Page::Stats: toggle_character(); touch_play_ui_click(touch::UiClick::Stats, 1); break;
        case Page::Quests: toggle_quest_log(); touch_play_ui_click(touch::UiClick::Quest, 1); break;
        case Page::More: touch_more = true; touch_play_ui_click(touch::UiClick::Back, 1); break;
        case Page::Party: party.open = true; touch_rows = 0; touch_play_ui_click(touch::UiClick::Back, 2); break;
        default: break;
    }
}

/** The X, or a tap on the game. Points planned are asked about first, but never with an enemy near: the way out is quick then. */
void ClientSession::touch_close_page() {
    if (touch_trading()) { net_game->trade_cancel(); return; }
    if (touch_work().shown()) { touch_work_tap(touch::BagPart::WorkCancel); return; }
    const auto page = touch_page();
    if ((page == touch::Page::Skills || page == touch::Page::Stats) && !touch_plan.empty() && !touch_enemy_near()) {
        touch_page_ask = PageAsk::Points;
        return;
    }
    touch_shut_pages();
    touch_play_ui_click(touch::UiClick::Inventory, 0);
}

/** A finger on the game beside a page: the stick works there, and a quick tap closes the page. */
bool ClientSession::touch_game_press(std::int64_t finger, touch::Phase phase, float x, float y) {
    if (phase == touch::Phase::Down) {
        if (touch_game.finger != -1) return true;
        touch_game.begin(finger, -1, {}, x, y, wall_ms);
        if (!view.dead && touch::layout_boxes().move.contains(x, y)) touch_input.event(finger, phase, x, y, {}, false, false, wall_ms);
        return true;
    }
    if (!touch_game.owns(finger)) {
        if (!touch_input.moves(finger)) return false;        // the stick held since the fight goes on
        touch_input.event(finger, phase, x, y, {}, false, false, wall_ms);
        touch_input.field_tap = false;
        return true;
    }
    static_cast<void>(touch_game.move(x, y));                // asked as it's lifted
    touch_input.event(finger, phase, x, y, {}, false, false, wall_ms);
    touch_input.field_tap = false;                           // a tap closes the page: it walks nowhere
    if (phase == touch::Phase::Move) return true;
    const bool quick = phase == touch::Phase::Up && touch_game.quick(wall_ms);
    touch_game.clear();
    if (quick) touch_close_page();
    return true;
}

bool ClientSession::touch_page_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    using touch::PagePart;
    const auto spot_now = [&]() -> touch::PageSpot {
        if (touch_page_ask == PageAsk::None) {
            return touch::page_layout(touch_page()).spot(x, y);
        }
        const auto window = touch::ask_window(true);
        return { window.yes.contains(x, y) ? PagePart::Yes : window.no.contains(x, y) ? PagePart::No : PagePart::Panel };
    };
    if (phase != touch::Phase::Down) {
        if (!touch_press.owns(finger)) { static_cast<void>(touch_game_press(finger, phase, x, y)); return true; }   // the page has the rest
        const auto over = spot_now();
        touch_press.inside = over == touch_press.spot;
        touch_carries = touch_carries || std::hypot(x - touch_from_x, y - touch_from_y) > 12.f;
        const auto begun = touch_press.spot.part;
        const bool slides = touch_page() == touch::Page::Party && begun >= PagePart::Member && begun <= PagePart::Hostile && touch_page_ask == PageAsk::None;
        if (slides && touch_carries) {                       // the list goes with the finger
            const float row = touch::page_layout(touch::Page::Party).box(PagePart::Member).height;
            touch_rows = std::clamp(touch_rows_from + int(std::lround((touch_from_y - y) / std::max(row, 1.f))), 0, std::max(0, int(party_rows().size()) - touch::kMembers));
            touch_press.inside = false;
        }
        if (begun == PagePart::Words) touch_words.slid = std::clamp(touch_words.from + touch_from_y - y, 0.f, touch_words.most);
        if (phase == touch::Phase::Move) return true;
        const auto press = std::exchange(touch_press, {});
        if (phase == touch::Phase::Up && press.inside) touch_page_act(press.spot, x, y);
        return true;
    }
    const auto spot = spot_now();
    if (spot.part == PagePart::None) return touch_game_press(finger, phase, x, y);
    if (touch_press.finger != -1) return true;
    touch_press = { finger, spot, true };
    touch_row_id = touch_row_at(spot);
    touch_from_x = x;
    touch_from_y = y;
    touch_rows_from = touch_rows;
    touch_words.from = touch_words.slid;
    touch_carries = false;
    return true;
}

void ClientSession::touch_page_act(touch::PageSpot spot, float x, float y) {
    using touch::PagePart;
    switch (spot.part) {
        case PagePart::Yes:
        case PagePart::No: touch_answer(spot.part == PagePart::Yes); break;
        case PagePart::Tab: touch_open_page(touch::kTabs[std::size_t(spot.index)]); break;
        case PagePart::Close: touch_close_page(); break;
        case PagePart::Globe: touch_globe_tap({ touch::kLife, -1 }); break;
        case PagePart::Tree: touch_tree_tap(x, y); break;
        case PagePart::Minus:
        case PagePart::Plus: touch_plan_skill(spot.part == PagePart::Plus); break;
        case PagePart::RowMinus:
        case PagePart::RowPlus: touch_plan_stat(spot.part == PagePart::RowPlus, spot.index); break;
        case PagePart::Apply: if (!touch_plan.empty()) touch_apply_plan(); break;
        case PagePart::Reset:
            if (!touch_plan.empty()) touch_play_ui_click(touch::UiClick::Stats, 200);
            touch_plan.clear();
            break;
        case PagePart::Assign: {
            const auto& ids = scene->skills.class_ids[std::size_t(std::max(character.character_class, 0))];
            if (touch_learn_skill < 0 || std::size_t(touch_learn_skill) >= ids.size()) { touch_tell("Tap a skill first"); break; }
            const int skill = ids[std::size_t(touch_learn_skill)];
            if (!skill_known(character.name, skill)) { touch_tell("Learn it first"); break; }
            touch_open_list(skill);
            break;
        }
        case PagePart::Entry: touch_more_act(touch::MoreEntry(spot.index)); break;
        case PagePart::Back: touch_open_page(touch::Page::More); break;
        case PagePart::Act:
            if (touch_page() == touch::Page::Waypoint) { touch_town_act(spot); break; }
            if (!d2d::rules::quest_act_open(quest_bits(), spot.index, character.expansion)) { touch_tell("You haven't been there yet"); break; }
            quest_log_tab(quest_log, quest_bits(), quest_state(), spot.index, character.expansion);
            quest_log.replay = {};                           // another tab has its own words to say
            touch_play_ui_click(touch::UiClick::Quest, 10 + spot.index);
            break;
        case PagePart::Quest:
            for (const auto& entry : kQuestLog)
                if (entry.act == quest_log.act && entry.slot == spot.index && quest_text(quest_bits(), entry.quest, quest_state()).shown != 2) {
                    quest_log.remembered[std::size_t(quest_log.act)] = quest_log.slot = spot.index;
                    quest_log.replay = {};
                    touch_play_ui_click(touch::UiClick::Quest, 20 + spot.index);
                }
            break;
        case PagePart::Again:
            for (const auto& entry : kQuestLog)
                if (entry.act == quest_log.act && entry.slot == quest_log.slot)
                    if (const auto text = quest_text(quest_bits(), entry.quest, quest_state()); text.speech && text.speech != 0xe8c && text.speech != 0xe8d && !quest_log.replaying())
                        quest_log.replay = start_speech(*scene, 0, std::uint16_t(text.speech), now_ms);
            break;
        default: touch_town_act(spot); break;
    }
}

/** The answer to what's asked: over a page, or in the fight. */
void ClientSession::touch_answer(bool yes) {
    if (const auto asked = std::exchange(touch_page_ask, PageAsk::None); asked != PageAsk::None) {
        if (asked == PageAsk::Exit) { touch_exit = yes; return; }
        if (asked == PageAsk::Hostile) { if (yes) touch_party_click({ PartyPanel::Click::kFlag, touch_hostile_to, 8 }); return; }
        if (yes) touch_apply_plan();
        else touch_plan.clear();
        touch_shut_pages();
        return;
    }
    if (!touch_plan.empty() && !touch_enemy_near()) {
        if (yes) touch_apply_plan();
        else touch_plan.clear();
        return;
    }
    if (touch_ask != touch::FlickLesson::Ask::None) touch_settings.lesson.answer(std::exchange(touch_ask, touch::FlickLesson::Ask::None), yes);
    else if (yes) touch_settings.lesson.undo();
    else touch_settings.lesson.undo_fights = 0;
    touch_input.clear();
    touch_play_ui_click(touch::UiClick::Assignment, 100);
    save_touch_settings();
}

/** Whether there's something behind the entry now. */
bool ClientSession::touch_more_live(touch::MoreEntry entry) const {
    if (entry == touch::MoreEntry::Mercenary) return character.expansion && view.merc_sheet;
    return true;
}

void ClientSession::touch_more_act(touch::MoreEntry entry) {
    using touch::MoreEntry;
    if (!touch_more_live(entry)) { touch_tell("You have no mercenary"); return; }
    switch (entry) {
        case MoreEntry::Quests: touch_open_page(touch::Page::Quests); break;
        case MoreEntry::Map:
            touch_shut_pages();
            touch_toggle_map();
            break;
        case MoreEntry::Party: touch_open_page(touch::Page::Party); break;
        case MoreEntry::Mercenary:
            touch_shut_pages();
            hireling.open = true;
            touch_play_ui_click(touch::UiClick::Back, 3);
            break;
        case MoreEntry::SkillButtons: touch_open_list(skillpad::kUnset); break;
        case MoreEntry::MoveButtons: touch_open_arrange(); break;
        case MoreEntry::Options:
            touch_shut_pages();
            open_game_menu();
            touch_play_ui_click(touch::UiClick::Back, 4);
            break;
        case MoreEntry::Help:
            touch_shut_pages();
            toggle_help();
            break;
        case MoreEntry::SaveExit: touch_page_ask = PageAsk::Exit; break;
        default: break;
    }
}

auto ClientSession::touch_named(std::string_view name, const std::string& which) const -> touch::Box {
    using touch::PagePart;
    if (!scene) return {};
    const int index = !which.empty() && which.find_first_not_of("0123456789") == std::string::npos ? std::atoi(which.c_str()) : 0;
    const auto chrome = touch::layout_boxes();
    static constexpr std::array<std::string_view, touch::kButtonCount> kNames{ "skill0", "skill1", "skill2", "skill3", "skill4", "skill5", "skill6", "skill7", "attack", "life", "mana", "chipbag", "chipskills", "chipstats",
                                                                             "chipquest", "chipbind", "menu", "map", "page", "weapon", "interact", "rejuvenation", "names", "chat" };
    if (name == "beside") return touch_beside_box();
    if (controls.open && controls.by_touch && name != "menu" && name != "map") return touch_controls_named(name, index);
    if (const auto found = std::ranges::find(kNames, name); found != kNames.end()) return chrome[int(found - kNames.begin())];
    if (name == "stick") return chrome.move_visual;
    if (name == "yes" || name == "no") {
        if (touch_page_ask == PageAsk::None && !touch_prompt().window.window.shown()) return {};
        const auto window = touch_page_ask != PageAsk::None ? touch::ask_window(true) : touch_prompt().window;
        return name == "yes" ? window.yes : window.no;
    }
    if (name == "helpclose") return touch_helping() ? touch::help_close() : touch::Box{};
    if (name == "tradeyes") return touch_trade_ask().yes;
    if (name == "tradeno") return touch_trade_ask().no;
    if (touch_arranging) {
        const auto window = touch::arrange_window();
        return name == "second" && index < 3 ? window.ways[std::size_t(index)] : name == "smaller" ? window.smaller : name == "larger" ? window.larger
             : name == "add" && index < touch::kExtraSkills ? touch_free[std::size_t(index)].value_or(touch::Box{}) : name == "remove" ? window.remove : name == "undo" ? window.undo : name == "standard" ? window.standard : name == "done" ? window.done : touch::Box{};
    }
    if (touch_list.open) return touch_list_named(name, index);
    const auto page = touch_page();
    if (page == touch::Page::Skills && name == "treetab" && index >= 1 && index <= 3) {
        const auto tree = touch::page_layout(page).box(PagePart::Tree);
        return { tree.x + 232.f, tree.y + 324.f - float(index - 1) * 108.f, 88.f, 107.f };
    }
    if (page == touch::Page::Skills && name == "treeskill") {
        const auto cls = std::size_t(std::max(character.character_class, 0));
        const auto found = std::ranges::find(scene->skills.class_ids[cls], index);
        const auto place = found - scene->skills.class_ids[cls].begin();
        if (found == scene->skills.class_ids[cls].end() || scene->rules.class_skills[cls][std::size_t(place)].page != tree_tab) return {};
        const auto tree = touch::page_layout(page).box(PagePart::Tree);
        const auto [left, bottom] = skill_icon_at(scene->rules.class_skills[cls][std::size_t(place)], int(tree.x) + 320, int(tree.y) + 480);
        return { float(left), float(bottom) - 48.f, 48.f, 48.f };
    }
    if (page != touch::Page::Bag && page != touch::Page::None) {
        struct Named { std::string_view name; PagePart part; };
        static constexpr std::array kParts{ Named{ "tab", PagePart::Tab }, Named{ "close", PagePart::Close }, Named{ "globe", PagePart::Globe }, Named{ "stat", PagePart::Row },
                                            Named{ "statplus", PagePart::RowPlus }, Named{ "statminus", PagePart::RowMinus }, Named{ "values", PagePart::Values }, Named{ "apply", PagePart::Apply },
                                            Named{ "reset", PagePart::Reset }, Named{ "tree", PagePart::Tree }, Named{ "words", PagePart::Words }, Named{ "minus", PagePart::Minus },
                                            Named{ "planned", PagePart::Planned }, Named{ "plus", PagePart::Plus }, Named{ "assign", PagePart::Assign },
                                            Named{ "more", PagePart::Entry }, Named{ "act", PagePart::Act }, Named{ "quest", PagePart::Quest },
                                            Named{ "back", PagePart::Back }, Named{ "told", PagePart::Told }, Named{ "again", PagePart::Again },
                                            Named{ "place", PagePart::Place }, Named{ "member", PagePart::Member }, Named{ "join", PagePart::Join }, Named{ "loot", PagePart::Loot },
                                            Named{ "hostile", PagePart::Hostile }, Named{ "say", PagePart::Say } };
        const auto layout = touch::page_layout(page);
        if (name == "tab") return std::size_t(index) < layout.frame.tabs.size() ? layout.frame.tabs[std::size_t(index)] : touch::Box{};   // as drawn
        if (name == "close") return layout.frame.close;
        const auto found = std::ranges::find(kParts, name, &Named::name);
        return found == kParts.end() ? touch::Box{} : layout.box(found->part, index);
    }
    if (page != touch::Page::Bag) return {};
    const auto bag = touch_bag_layout();
    const auto side = touch_side();
    const auto pick = [&](const auto& boxes) { return std::size_t(index) < std::size(boxes) ? boxes[std::size_t(index)] : touch::Box{}; };
    if (name == "tab") return pick(bag.tabs);
    if (name == "slot") return pick(bag.slots);
    if (name == "belt") return pick(bag.belt);
    if (name == "set") return pick(bag.sets);
    if (name == "fill") return bag.fill;
    if (name == "gold") return bag.gold;
    if (name == "globe") return bag.life;
    if (const auto barter = touch_barter(); barter.shown()) {   // an offer's square by its number, as barter_spot has it
        const auto square = [&](const touch::Box& offer) { return barter.cells(offer, index % touch::kBagColumns, index / touch::kBagColumns, 1, 1); };
        if (name == "offer") return square(barter.ours);
        if (name == "theiroffer") return square(barter.theirs);
        if (name == "tradeaccept") return barter.accept;
        if (name == "tradecancel") return barter.cancel;
    }
    if (name == "workslot") return touch_work().slot;
    if (name == "workdo") return touch_work().act;
    if (name == "workcancel") return touch_work().cancel;
    if (name == "close") return bag.close;
    if (name == "sideclose") return side.close;
    if (name == "stashgold") return side.gold;
    if (name == "transmute") return side.transmute;
    if (name == "stashall") return side.all;
    if (name == "healmerc") return bag.potion;
    if (name == "mercvalues") return bag.values;
    const auto shop = touch_shop();
    if (name == "shoptab") return pick(shop.tabs);
    if (name == "turn") return pick(shop.turn);
    if (name == "shopclose") return shop.close;
    if (name == "repair") return shop.repair;
    if (name == "repairall") return shop.repair_all;
    if (name == "gamble") return shop.gamble;
    if (name == "sellmany") return shop.several;
    if (name == "stock") {
        const auto& stock = store.tabs[std::size_t(std::clamp(store.tab, 0, 3))];
        if (!shop.shown() || std::size_t(index) >= stock.size()) return {};
        const auto& piece = stock[std::size_t(index)];
        const auto [width, height] = d2d::rules::item_size(scene->rules, piece.code);
        return shop.cells(piece.column, piece.row, width, height);
    }
    if (name == "pickup") return touch_bag_pick_up();
    if (name == "card") return touch_bag_card().box;
    if (name == "cell") return { bag.grid.x + float(index % touch::kBagColumns) * bag.cell, bag.grid.y + float(index / touch::kBagColumns) * bag.cell, bag.cell, bag.cell };
    if (name == "stashcell" || name == "cubecell") {
        if (!side.shown() || (name == "cubecell") != cube_open || index >= side.columns * side.rows) return {};
        return side.cells(index % side.columns, index / side.columns, 1, 1);
    }
    if (name == "choice") {
        for (const auto& choice : touch_bag_card().choices) if (choice.words == which) return choice.box;
        return {};
    }
    const auto* item = name == "item" ? touch_bag_find(index) : nullptr;
    return item ? touch_item_box(*item) : touch::Box{};
}

}  // namespace d2d::client
