// SPDX-License-Identifier: GPL-3.0-or-later
// The fight's touch controls: which are there, what a thumb on one does, and what the game asks about the II button.
#include "input/touch/bag.hpp"
#include "input/touch/fade.hpp"
#include "input/touch/feedback.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/potions.hpp"
#include "input/touch/settings.hpp"
#include "input/touch/ui_sound.hpp"
#include "session.hpp"
#include "session/touch_hold.hpp"

#include "common.hpp"
#include "scene.hpp"
#include "skills/pad.hpp"

#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <protocol.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <string>
#include <system_error>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {
constexpr float kNearFoe = 11.f;                             // tiles: about a screen's half
constexpr std::uint32_t kFightOverMs = 3000;
constexpr const char* kSettingsFile = "touch.settings";
}  // namespace

auto ClientSession::touch_potions() const -> std::vector<touch::PotionEntry> {
    std::vector<touch::PotionEntry> entries;
    entries.reserve(character.items.size());
    for (const auto& item : character.items) {
        const bool belt = item.location == d2d::d2s::item_location::kBelt;
        const bool bag = item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory;
        entries.push_back({ item.code, belt ? touch::PotionPlace::Belt : bag ? touch::PotionPlace::Inventory : touch::PotionPlace::Other, item.column, item.id });
    }
    return entries;
}

/** The weapon in hand, the right one before the left; none with bare hands. */
auto ClientSession::touch_hand_weapon() const -> const d2d::d2s::Item* {
    const d2d::d2s::Item* shown = nullptr;
    for (const auto& item : character.items) {
        const auto base = scene->rules.item_base.find(item.code);
        if (item.location != d2d::d2s::item_location::kEquipped || base == scene->rules.item_base.end() || base->second.wclass.empty()) continue;   // a shield has no class of swing
        if (item.slot == d2d::d2s::body_location::kRightArm) return &item;
        if (item.slot == d2d::d2s::body_location::kLeftArm) shown = &item;
    }
    return shown;
}

auto ClientSession::touch_spare_weapon() const -> const d2d::d2s::Item* {
    if (!character.expansion) return nullptr;
    const d2d::d2s::Item* shown = nullptr;
    for (const auto& item : character.items) {
        if (item.location != d2d::d2s::item_location::kEquipped) continue;
        if (item.slot == d2d::d2s::body_location::kRightArmSwitch) return &item;
        if (item.slot == d2d::d2s::body_location::kLeftArmSwitch) shown = &item;
    }
    return shown;
}

auto ClientSession::touch_life_share() const -> float {
    const auto& values = character.stats.values;
    return values[d2d::d2s::kMaxLife] > 0 ? std::clamp(float(values[d2d::d2s::kLife]) / float(values[d2d::d2s::kMaxLife]), 0.f, 1.f) : 1.f;
}

auto ClientSession::touch_enemy_near() const -> bool {
    return std::ranges::any_of(view.monsters, [&](const auto& monster) {
        return monster.targetable() && monster.align != 2 && scene && !monster.ally_not_interact(*scene, level ? level->id : 0)
            && std::hypot(monster.unit.x - view.player.x, monster.unit.y - view.player.y) < kNearFoe;
    });
}

/** Tells the layout which controls there are now, and where the player has put them. */
void ClientSession::touch_update_layout() {
    auto& state = touch::layout_state;
    const bool assigning = touch_bind != TouchBindPhase::Off || touch_assign != skillpad::kUnset;
    const auto pick = touch_interact_pick.kind;
    state.second_button = assigning || touch_settings.lesson.way != touch::SecondSkills::Flick;
    state.weapon = !assigning && (touch_arranging || touch_spare_weapon() != nullptr);
    state.rejuvenation = !assigning && (touch_arranging || touch::summarize_touch_potions(touch_potions()).rejuvenation > 0);
    state.interact = touch_arranging || touch_helping() || (!assigning && pad_field() && !view.dead && (pick == PadPick::kItem || pick == PadPick::kThing || pick == PadPick::kWarp));
    state.hurt = view.dead || touch_arranging || touch_helping() ? 0.f : touch::hurt_growth(touch_life_share());
    // Mana's grows for the potion it can give: with none in the belt it stays as it is.
    const auto& values = character.stats.values;
    const auto most_mana = values[d2d::d2s::kMaxMana];
    const bool thirsty = !view.dead && !touch_arranging && !touch_helping() && most_mana > 0 && touch::summarize_touch_potions(touch_potions()).mana > 0;
    state.drained = thirsty ? touch::hurt_growth(float(values[d2d::d2s::kMana]) / float(most_mana)) : 0.f;
    state.extra = touch_settings.extra;
    state.moved = touch_settings.moved;
    state.stick_moved = touch_settings.stick_moved;
    state.sized = touch_settings.sized;
}

void ClientSession::load_touch_settings() {
    touch_settings = {};
    if (key_dir.empty()) return;
    if (std::ifstream file(key_dir / kSettingsFile); file) touch_settings = touch::read_settings(std::string{ std::istreambuf_iterator<char>(file), {} });
}

void ClientSession::save_touch_settings() const {
    if (key_dir.empty()) return;
    const auto path = key_dir / kSettingsFile;
    auto temporary = path;
    temporary += ".tmp";
    std::ofstream file(temporary);
    file << touch::write_settings(touch_settings);
    file.close();
    std::error_code error;
    if (file) std::filesystem::rename(temporary, path, error);
    if (!file || error) d2d::log::warn("Touch settings could not be written");
}

/** Drinks a belt column's potion; the belt then fills up again from the bag. */
void ClientSession::touch_drink(int column) {
    if (touch_settings.refill) touch_refill.drunk(touch_potions(), column, wall_ms);
    send(cmd::UseBelt{ column });
    touch_feel(touch::Feel::Click);
}

void ClientSession::touch_globe_tap(const touch::GlobePress::Tap& tap) {
    if (tap.button < 0 || view.dead) return;
    const auto answer = [&](bool accepted) {
        touch_input.feedback.pulse(std::size_t(tap.button), accepted ? touch::FeedbackKind::Accepted : touch::FeedbackKind::Rejected, wall_ms);
    };
    if (tap.button == touch::kWeapon) { send(cmd::SwapWeapons{}); answer(true); return; }
    const auto entries = touch_potions();
    if (tap.column >= 0) {
        const bool there = std::ranges::any_of(entries, [&](const auto& entry) { return entry.place == touch::PotionPlace::Belt && entry.box == tap.column; });
        if (there) touch_drink(tap.column);
        answer(there);
        return;
    }
    const auto summary = touch::summarize_touch_potions(entries);
    const auto slot = tap.button == touch::kLife ? summary.strongest_healing_slot : tap.button == touch::kMana ? summary.strongest_mana_slot : summary.strongest_rejuvenation_slot;
    if (slot) touch_drink(*slot);
    else touch_tell(tap.button == touch::kLife ? "No healing potion in the belt" : tap.button == touch::kMana ? "No mana potion in the belt" : "No rejuvenation potion in the belt");
    answer(slot.has_value());
}

/** The question low between the thumbs, or the Undo after its Yes: that one has no second button. */
auto ClientSession::touch_prompt() const -> TouchPrompt {
    TouchPrompt prompt;
    if (touch_list.open || touch_helping() || touch_trade_ask().window.shown()) return prompt;
    const auto& lesson = touch_settings.lesson;
    const bool planned = !touch_plan.empty() && !touch_enemy_near();   // asked in peace: it covers no fight
    if (planned) {
        const int points = touch_plan.total();
        prompt.words = "Apply " + std::to_string(points) + (points == 1 ? " point?" : " points?");
        prompt.yes_words = "Apply";
        prompt.no_words = "Undo";
    } else if (touch_ask != touch::FlickLesson::Ask::None) {
        const bool remove = touch_ask == touch::FlickLesson::Ask::RemoveButton;
        prompt.words = remove ? "Hide the II button?" : "Show the II button?";
        prompt.yes_words = "Yes";
        prompt.no_words = "No";
    } else if (lesson.undo_fights > 0 && lesson.way == touch::SecondSkills::Flick) {
        prompt.words = "II is hidden";
        prompt.yes_words = "Undo";
        const float left = std::round(touch::viewport_width * .5f - 150.f), top = std::round(touch::viewport_height - touch::safe_inset.bottom - 90.f);
        prompt.window = { { left, top, 300.f, 78.f }, { left + 14.f, top + 14.f, 134.f, 50.f }, { left + 154.f, top + 14.f, 132.f, 50.f }, {} };   // it stays for some fights: smaller
        return prompt;
    } else return prompt;
    prompt.window = touch::ask_window(false);
    return prompt;
}

/** Its two buttons answer as they're let go; the rest of the window keeps the finger. */
bool ClientSession::touch_prompt_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    using touch::PagePart;
    const auto window = touch_prompt().window;
    const auto spot = window.yes.contains(x, y) ? PagePart::Yes : window.no.contains(x, y) ? PagePart::No : window.window.contains(x, y) ? PagePart::Panel : PagePart::None;
    if (phase == touch::Phase::Down) {
        if (spot == PagePart::None) return false;
        if (touch_press.finger == -1) touch_press = { finger, { spot }, true };
        return true;
    }
    if (!touch_press.owns(finger)) return false;
    touch_press.inside = spot == touch_press.spot.part;
    if (phase == touch::Phase::Move) return true;
    const auto press = std::exchange(touch_press, {});
    if (phase == touch::Phase::Up && press.inside && press.spot.part != PagePart::Panel) touch_answer(press.spot.part == PagePart::Yes);
    return true;
}

/** A thumb on the field: its controls, else the world under it. */
bool ClientSession::touch_field_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    const auto chrome = touch::layout_boxes();
    const bool down = phase == touch::Phase::Down, lifted = phase == touch::Phase::Up, cancel = phase == touch::Phase::Cancel;
    const int button = down ? touch::button_at(chrome, x, y) : -1;
    if (touch_prompt_event(finger, phase, x, y) || touch_portrait_event(finger, phase, x, y)) return true;
    auto& globe = touch_input.globe_press;
    if (globe.owns(finger) || (down && globe.button() < 0 && touch::GlobePress::takes(button))) {
        if (down) touch_input.feedback.press(std::size_t(button), wall_ms);
        else if (lifted || cancel) touch_input.feedback.release(std::size_t(globe.button()));
        touch_globe_tap(globe.event(finger, phase, x, y, chrome, wall_ms));
        return true;
    }
    if (button == touch::kMap) { touch_toggle_map(); return true; }
    if (button == touch::kNames) {
        touch_settings.names = !touch_settings.names;
        save_touch_settings();
        touch_tell(touch_settings.names ? "Item names on" : "Item names off", touch::Feel::Tick);
        touch_play_ui_click(touch::UiClick::Map, 10 + int(touch_settings.names));
        return true;
    }
    if (button == touch::kChat) {
        touch_input.clear();
        chat_typing = std::string{};                         // a line at the top; the Party page has its own
        touch_play_ui_click(touch::UiClick::Back, 5);
        return true;
    }
    if (touch_get_hold.finger == finger) {
        touch_get_inside = touch_get_inside && chrome[touch::kInteract].shown() && touch::past_rim(chrome[touch::kInteract], x, y) < touch::kButtonReach;
        if (lifted || cancel) {
            const bool activate = lifted && touch_get_inside && !touch_get_hold.activated;
            touch_get_hold.clear();
            if (activate && touch_interact_pick.kind == PadPick::kItem) touch_use(touch_interact_pick);
        }
        return true;
    }
    if (button == touch::kInteract) {
        touch_takes.clear();
        touch_takes_now = -1;
        if (touch_interact_pick.kind == PadPick::kItem) { touch_get_hold.begin(finger, wall_ms); touch_get_inside = true; }
        else touch_use(touch_interact_pick);
        touch_input.feedback.pulse(touch::kInteract, touch::FeedbackKind::Accepted, wall_ms);
        return true;
    }
    if (down && !touch::chrome_hit(x, y)) {
        touch_ground_finger = finger;
        touch_ground_x = x;
        touch_ground_y = y;
    } else if (finger == touch_ground_finger) {
        if (phase == touch::Phase::Move && std::hypot(x - touch_ground_x, y - touch_ground_y) > touch::kItemDragSlop) touch_ground_finger = -1;
        if (lifted && touch_ground_finger == finger) touch_tap_world(x, y);
        if (lifted || cancel) touch_ground_finger = -1;
    }
    touch_skill_event(finger, phase, x, y, button);
    return true;
}

/** The rest of a field touch: the stick, the skills and the II button. */
void ClientSession::touch_skill_event(std::int64_t finger, touch::Phase phase, float x, float y, int button) {
    const bool lifted = phase == touch::Phase::Up;
    touch::SkillChoice first, second;
    const auto choose = [&](int slot, bool other) -> touch::SkillChoice {
        const int skill = touch_bound_skill(slot, other);
        return { resolve_skill(touch_player, skill), touch_stationary(skill) };
    };
    const auto teleports = [&](int skill) {
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        return info && info->srvdofunc == d2d::rules::ServerDoFunction::kTeleport;
    };
    const auto begin_anew = [&] {                            // another skill in the same thumb
        touch_cancel_skill_chase();
        touch_skill_hold.clear();
        touch_teleport.clear();
        touch_begin_skill_hold(finger);
        touch_still_x = x;
        touch_still_y = y;
    };
    if (phase == touch::Phase::Down && button >= 0 && button <= touch::kAttackBind) {
        first = choose(button, false);
        if (button != touch::kAttackBind && touch_settings.lesson.way != touch::SecondSkills::Button) second = choose(button, true);
        if (first.target.skill >= 0 && teleports(first.target.skill)) touch_teleport.clear();
    }
    if (phase == touch::Phase::Move || lifted) {
        if (const int slot = touch_input.slide(finger, x, y, wall_ms); slot >= 0) {
            const auto slid = choose(slot, true);
            touch_input.preview = slid.target;
            touch_input.stationary = slid.still;
            begin_anew();
        }
        if (touch_input.track_skill(finger, x, y, wall_ms, lifted)) {
            touch_feel(touch::Feel::Click);
            begin_anew();
        }
        if (touch_input.owns_skill(finger)) {
            if (touch_skill_hold.chases) touch_input.point_aim(wall_ms);
            if (std::hypot(x - touch_still_x, y - touch_still_y) > touch::kAimSlop) {   // still again from here: a hold is a thumb at rest
                touch_still_x = x;
                touch_still_y = y;
                touch_skill_hold.restart(wall_ms);
            }
            touch_skill_hold.cancelled = touch_input.cancelling() && !touch_skill_hold.activated;
            if (touch_skill_hold.release_casts()) touch_refresh_skill_aim();
        }
    }
    if (lifted && touch_input.owns_skill(finger) && teleports(touch_input.preview.skill)) {
        const auto current = resolve_skill(touch_player, touch_input.preview.skill, touch_input.aim_x - touch_input.origin_x, touch_input.aim_y - touch_input.origin_y, touch_input.dragged);
        if ((touch_input.dragged || touch_teleport.shown) && !touch_teleport.matches(current)) touch_input.preview.valid = false;
        else touch_input.preview = current;
        touch_teleport.clear();
    }
    if (phase == touch::Phase::Cancel && touch_input.owns_skill(finger)) touch_teleport.clear();
    const bool went = touch_skill_hold.finger == finger && touch_skill_hold.struck;
    if ((lifted || phase == touch::Phase::Cancel) && touch_skill_hold.finger == finger) {
        if (touch_skill_hold.activated) touch_input.consume_release();   // it has been casting; the lift adds none
        touch_cancel_skill_chase();
        touch_skill_hold.clear();
    }
    const bool was_alternate = touch_input.alternate;
    // A quick tap on a button with nothing on it: what could be.
    const int slot = touch_input.owns_skill(finger) && lifted ? touch_input.pressed_button() : -1;
    const bool wants_skill = slot >= 0 && slot < touch::kSkillButtons && !touch_input.dragged && !touch_input.second_in_hand() && touch_bound_skill(slot) == skillpad::kEmpty
        && wall_ms - touch_skill_down_ms <= touch::BagPress::kQuickMs;
    if (lifted && touch_input.owns_skill(finger)) touch_why = went ? std::string{} : touch_refusal(touch_input.preview.skill);   // before its cost is paid
    touch_input.event(finger, phase, x, y, first.target, first.still, false, wall_ms, second);
    if (phase == touch::Phase::Down && touch_input.owns_skill(finger)) touch_skill_down_ms = wall_ms;
    if (wants_skill) { touch_open_list(skillpad::kUnset); return; }
    if (std::exchange(touch_input.field_tap, false)) touch_tap_world(touch_input.field_tap_x, touch_input.field_tap_y);
    if (was_alternate != touch_input.alternate && !lifted) touch_play_ui_click(touch::UiClick::BindSet, touch_input.alternate);
    if (const auto end = std::exchange(touch_input.flick_end, touch::Input::FlickEnd::None); end != touch::Input::FlickEnd::None) {
        if (end == touch::Input::FlickEnd::Cast) touch_settings.lesson.cast();
        else touch_settings.lesson.miss();
        save_touch_settings();
    }
    if (phase == touch::Phase::Down && touch_input.owns_skill(finger)) {
        touch_still_x = x;
        touch_still_y = y;
        touch_begin_skill_hold(finger);
    }
}

void ClientSession::touch_toggle_map() {
    automap.open = !automap.open;
    touch_play_ui_click(touch::UiClick::Map, automap.open);
    if (!automap.open) return;
    automap.mini = 0;
    automap.fade = 2;
    automap.panel_side = 0;
    automap.covered = false;
}

/** Each frame, whatever is open: the belt's refill, the fades, the lesson. */
void ClientSession::drive_touch_upkeep() {
    touch_update_layout();
    if (npc_menu.npc >= 0 && store.npc < 0) touch_gambler = std::ranges::contains(npc_menu.lines, NpcMenuState::kGamble, [](const auto& line) { return line.action; }) ? npc_menu.npc : -1;
    if (!pad_field() || view.dead) touch_merc_hold.clear();
    else if (touch_merc_hold.finger != -1 && !touch_merc_hold.activated && touch_merc_hold.update(wall_ms, kPortraitMs)) touch_heal_merc();
    if (!touch_settings.refill || view.dead) touch_refill.clear();
    else if (!held) {
        const auto entries = touch_potions();
        if (const int potion = touch_refill.next(entries, wall_ms); potion >= 0) send(cmd::AutoBelt{ potion });
    }
    const bool enemy = touch_enemy_near();
    const auto& values = character.stats.values;
    const auto most_mana = values[d2d::d2s::kMaxMana];
    touch::Moment moment;
    moment.town = level && d2d::rules::level_ids::is_town(level->id);
    moment.enemy_near = enemy;
    moment.life = touch_life_share();
    moment.mana = most_mana > 0 ? float(values[d2d::d2s::kMana]) / float(most_mana) : 1.f;
    moment.notice = values[d2d::d2s::kStatPts] > 0 || values[d2d::d2s::kSkillPts] > 0 || quest_log.touch_notice.active();
    touch_fades.update(moment, wall_ms);
    // The stash or the cube over the hero, on a narrow screen: gone with the first hit.
    const bool hurt = moment.life < std::exchange(touch_life_was, moment.life);
    if (enemy && hurt && touch_side().shown() && touch_side().panel.x < 100.f) stash_open = cube_open = false;
    if (touch_input.pressed_button() >= 0) touch_fades.wake(touch::Fading::Skills, wall_ms);
    if (touch_input.move_held()) touch_fades.wake(touch::Fading::Stick, wall_ms);
    if (const int button = touch_input.globe_press.button(); button >= 0)
        touch_fades.wake(button == touch::kLife ? touch::Fading::Life : button == touch::kMana ? touch::Fading::Mana : touch::Fading::Skills, wall_ms);

    if (touch_arranging || touch_helping())                  // what's being placed or told of is seen whole
        for (int group = 0; group < int(touch::Fading::Count); ++group) touch_fades.wake(touch::Fading(group), wall_ms);

    // A fight: an enemy near and a skill cast; over once none has been near for a while.
    if (enemy) { touch_enemy_seen = wall_ms; touch_fighting = touch_fighting || touch_input.pressed_button() >= 0; }
    else if (touch_fighting && wall_ms - touch_enemy_seen >= kFightOverMs) {
        touch_fighting = false;
        if (touch_settings.lesson.undo_fights > 0) { touch_settings.lesson.fight_over(); save_touch_settings(); }
    }
    const bool calm = !enemy && wall_ms - touch_enemy_seen >= kFightOverMs && pad_field() && !view.dead && touch_input.pressed_button() < 0;
    if (enemy) touch_ask = touch::FlickLesson::Ask::None;    // asked again later: nothing covers a fight
    else if (touch_ask == touch::FlickLesson::Ask::None) touch_ask = touch_settings.lesson.ask(calm);
}

}  // namespace d2d::client
