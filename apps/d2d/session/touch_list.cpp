// SPDX-License-Identifier: GPL-3.0-or-later
// Skills onto buttons, over the game: the row, a skill in the hand, and the last change taken back. docs/design/controller-touch.md "Skills on buttons".
#include "input/touch/binding.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/skill_list.hpp"
#include "input/touch/strip.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"

#include "scene.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

constexpr float kLifts = 12.f;                               // a skill comes off its button past this
using Drag = touch::StripDrag::State;

}  // namespace

/** The skills known and the actions, all but the empty one: a skill dragged off its button leaves that. */
auto ClientSession::touch_pick_ids() const -> std::vector<int> {
    std::vector<int> ids;
    if (!scene) return ids;
    for (const auto& info : scene->skills.rows)
        if (skillpad::assignable_name(info.name) && skill_known(character.name, info.id)) ids.push_back(info.id);
    std::ranges::copy_if(skillpad::kActions, std::back_inserter(ids), [](int id) { return id != skillpad::kEmpty; });
    return ids;
}

auto ClientSession::touch_skill_name(int skill) const -> std::string {
    const auto* info = scene->skills.get(skill);
    return !info ? std::string(skillpad::action_label(skill, true)) : skillpad::portal_name(info->name) ? "Town Portal" : info->name;
}

/** What a place is to the thumb: the buttons' "Tap" and "Flick", or "II" where that button is how the second set comes. */
auto ClientSession::touch_place_word(touch::SkillPlace place) const -> std::string {
    return place.slot == touch::kAttackBind ? "Attack" : !place.second ? "Tap" : touch_settings.lesson.way == touch::SecondSkills::Button ? "II" : "Flick";
}

int ClientSession::touch_skill_in(touch::SkillPlace place) const { return touch_bound_skill(place.slot, place.second != touch_input.alternate); }

/** Skills, or none, onto their places, in one save; false where it failed, and nothing changed. */
bool ClientSession::touch_put_skills(const std::vector<std::pair<touch::SkillPlace, int>>& changes) {
    const auto key = sheet_key(character.name);
    const auto found = touch_sheets.find(key);
    auto sheet = found == touch_sheets.end() ? skillpad::Sheet{} : found->second;
    const auto fine = [](const auto&) { return true; };
    const bool all = std::ranges::all_of(changes, [&](const auto& change) { return touch::assign_binding(sheet, change.first.slot, change.second, change.first.second, fine); });
    if (!all || !save_touch_sheet(character.name, sheet)) { touch_tell("Not saved"); return false; }
    touch_sheets.insert_or_assign(key, std::move(sheet));
    const auto place = changes.front().first;
    touch_play_ui_click(touch::UiClick::Assignment, place.slot + (place.second ? touch::kAttackBind + 1 : 0));
    return true;
}

/** Over the game, from a page or an empty button; `skill` is picked already where it's one. */
void ClientSession::touch_open_list(int skill) {
    if (npc_menu.npc >= 0 || speech.npc >= 0 || view.dead) return;
    touch_shut_pages();
    touch_input.clear_buttons();
    touch_get_hold.clear();                                  // another finger's, let go of later: they mean nothing now
    touch_merc_hold.clear();
    touch_ground_finger = -1;
    touch_list = {};
    touch_list.open = true;
    touch_list.life = touch_life_share();
    touch_play_ui_click(touch::UiClick::Bind, 1);
    const auto ids = touch_pick_ids();
    const auto found = std::ranges::find(ids, skill);
    if (found == ids.end()) return;
    const auto list = touch::skill_list();
    touch_list.picked = skill;
    touch_list.scroll = std::clamp(float(found - ids.begin() - 2) * list.step, 0.f, list.end(int(ids.size())));
}

void ClientSession::touch_close_list() {
    if (!touch_list.open) return;
    touch_list = {};
    touch_play_ui_click(touch::UiClick::Bind, 0);
}

/** Each frame: a rest lifts the skill under the finger, and a blow taken is told of; it takes nothing out of the hand. */
void ClientSession::drive_touch_list() {
    auto& list = touch_list;
    if (!list.open) return;
    const float life = touch_life_share();
    const bool hurt = life < std::exchange(list.life, life);
    if (view.dead || !pad_field()) { touch_close_list(); return; }
    if (hurt && (touch_enemy_near() || !view.poisoned)) list.hurt_until = wall_ms + TouchSkillList::kHurtMs;   // poison alone isn't an attack
    if (list.strip.state() == Drag::Pressed && list.skill != skillpad::kUnset && list.strip.move(list.x, list.y, wall_ms) == Drag::Carries) {
        list.carries = true;
        touch_feel(touch::Feel::Click);
    }
}

bool ClientSession::touch_list_undoes() const { return !touch_list.before.empty() && std::int32_t(touch_list.undo_until - wall_ms) > 0; }

/** Puts each skill in its place and remembers what was there. */
void ClientSession::touch_list_change(const std::vector<std::pair<touch::SkillPlace, int>>& changes, std::string told) {
    auto& list = touch_list;
    list.picked = skillpad::kUnset;
    std::vector<std::pair<touch::SkillPlace, int>> before;
    for (const auto& change : changes) before.emplace_back(change.first, touch_skill_in(change.first));
    if (!touch_put_skills(changes)) return;
    touch_feel(touch::Feel::Click);
    list.before = std::move(before);
    list.told = std::move(told);
    list.undo_until = wall_ms + TouchSkillList::kUndoMs;
}

/** A finger while the row is up: on it, on the buttons, on Done or Undo; just above the row the stick's. */
bool ClientSession::touch_list_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    auto& list = touch_list;
    using On = TouchSkillList::On;
    const auto places = touch::skill_list();
    const auto buttons = touch::skill_places();
    if (phase == touch::Phase::Down) {
        const auto over = touch::landing(buttons, x, y);
        const On under = places.done.contains(x, y) ? On::Done : touch_list_undoes() && places.undo.contains(x, y) ? On::Undo : places.reach.contains(x, y) ? On::Row : over.shown() ? On::Place : On::None;
        if (under == On::None) {
            if (places.walk.contains(x, y)) touch_input.take_stick(finger, x, y, wall_ms);
            return true;
        }
        if (list.finger != -1) return true;
        list.finger = finger;
        list.on = under;
        list.inside = true;
        list.start_x = list.x = x;
        list.start_y = list.y = y;
        if (under == On::Place) {
            list.from = list.over = over;
            list.skill = touch_skill_in(over);
        } else if (under == On::Row) {
            const auto ids = touch_pick_ids();
            for (int at = 0; at < int(ids.size()); ++at) if (places.square(at, list.scroll).contains(x, places.row.centre_y())) list.skill = ids[std::size_t(at)];
            list.strip.begin(x, y, places.reach.y, places.reach.y + places.reach.height, places.reach.x + places.reach.width, list.scroll, wall_ms);
        }
        return true;
    }
    if (finger != list.finger) {
        if (touch_input.moves(finger)) touch_input.event(finger, phase, x, y, {}, false, false, wall_ms);
        touch_input.field_tap = false;                       // a tap beside the row walks nowhere
        return true;
    }
    list.x = x;
    list.y = y;
    const bool carried = list.carries;
    if (list.on == On::Done || list.on == On::Undo) list.inside = (list.on == On::Done ? places.done : places.undo).contains(x, y);
    else if (list.on == On::Row) {
        list.carries = list.strip.move(x, y, wall_ms) == Drag::Carries && list.skill != skillpad::kUnset;
        list.scroll = std::clamp(list.strip.scroll(), 0.f, places.end(int(touch_pick_ids().size())));
    } else list.carries = list.carries || (std::hypot(x - list.start_x, y - list.start_y) > kLifts && list.skill != skillpad::kEmpty);
    if (list.carries) {
        const auto over = touch::landing(buttons, x, y);
        const auto before = std::exchange(list.over, over);
        if (!carried) touch_feel(touch::Feel::Click);        // as it comes along, and for each place it comes to
        else if (over.shown() && over != before) touch_feel(touch::Feel::Tick);
    }
    if (phase != touch::Phase::Move) {
        touch_list_let_go(phase, x, y);
        if (touch_list.open) touch_list.let_go();
    }
    return true;
}

void ClientSession::touch_list_let_go(touch::Phase phase, float x, float y) {
    auto& list = touch_list;
    using On = TouchSkillList::On;
    const bool lifted = phase == touch::Phase::Up;
    const auto places = touch::skill_list();
    if (list.on == On::Row && list.strip.state() == Drag::Scrolls) list.scroll = std::min(std::round(list.scroll / places.step) * places.step, places.end(int(touch_pick_ids().size())));   // it stops on a whole one
    if (!lifted) return;
    const auto put = [&](touch::SkillPlace place, int skill) { touch_list_change({ { place, skill } }, touch_place_word(place) + ": " + touch_skill_name(skill)); };
    switch (list.on) {
        case On::Done: if (list.inside) touch_close_list(); return;
        case On::Undo:
            if (list.inside && touch_list_undoes() && touch_put_skills(list.before)) list.before.clear();
            return;
        case On::Row:
            if (list.carries && list.over.shown()) put(list.over, list.skill);
            else if (list.strip.state() == Drag::Pressed && places.reach.contains(x, y)) {   // tapped: the next button takes it
                list.picked = list.picked == list.skill ? skillpad::kUnset : list.skill;
                touch_play_ui_click(touch::UiClick::Destination, 200 + list.picked);
            }
            return;
        case On::Place: break;
        case On::None: return;
    }
    const auto from = list.from, over = list.over;
    const int skill = list.skill, plain = from.slot == touch::kAttackBind ? 0 : skillpad::kEmpty;   // the large button always attacks
    if (!list.carries) {
        if (list.picked != skillpad::kUnset) put(from, list.picked);
        else touch_tell(skill == skillpad::kEmpty ? "Drag a skill here" : "Drag it off to remove it");
    } else if (over == from) return;
    else if (over.shown()) {
        const int other = touch_skill_in(over);
        touch_list_change({ { over, skill }, { from, other == skillpad::kEmpty ? plain : other } }, touch_place_word(over) + ": " + touch_skill_name(skill));
    } else if (skill != plain) touch_list_change({ { from, plain } }, touch_skill_name(skill) + " removed");
}

/** Its parts by name, for scripts. */
auto ClientSession::touch_list_named(std::string_view name, int index) const -> touch::Box {
    const auto list = touch::skill_list();
    const auto places = touch::skill_places();
    if (name == "list") return list.row;
    if (name == "listdone") return list.done;
    if (name == "listundo") return touch_list_undoes() ? list.undo : touch::Box{};
    if (name == "pick") return index < int(touch_pick_ids().size()) ? list.square(index, touch_list.scroll) : touch::Box{};
    if (name == "attackslot") return places.attack;
    if (index < 0 || index >= touch::kSkillButtons) return {};
    return name == "first" ? places.first[std::size_t(index)] : name == "alternate" ? places.second[std::size_t(index)] : touch::Box{};
}

}  // namespace d2d::client
