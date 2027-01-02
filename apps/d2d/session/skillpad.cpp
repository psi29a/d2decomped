// SPDX-License-Identifier: GPL-3.0-or-later
// The pad's skill buttons: casts, the wheel, the panel strip and the
// per-character .padskills file.
#include "session.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_items.hpp"
#include "input/teleport_aim.hpp"
#include "input/touch/input.hpp"
#include "skills/direct.hpp"
#include "skills/dispatch.hpp"
#include "skills/pad.hpp"
#include "skills/portal.hpp"
#include "skills/tree.hpp"

#include <client/ask.hpp>
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <protocol.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

std::filesystem::path sheet_path(const std::filesystem::path& directory, const std::string& name) {
    return directory / (name + ".padskills");
}

}  // namespace

// A character's skill buttons as they play: Interact on a slot's button is that slot's first set.
auto ClientSession::played_sheet(const std::string& name) const -> skillpad::Sheet {
    const auto found = skill_sheets.find(sheet_key(name));
    skillpad::Sheet sheet = found == skill_sheets.end() ? skillpad::Sheet{} : found->second;
    for (int slot = 0; slot < skillpad::kSlots; ++slot)
        if (pad::shares_interact(pad_config.bindings, slot)) sheet.set_slot(false, slot, skillpad::kInteract);
    return sheet;
}

auto ClientSession::sheet_key(const std::string& name) const -> std::string {
    // The folder is part of the key, so two saves with one name do not share
    // a sheet. --no-save has no folder and never touches a file.
    if (key_dir.empty()) return "nosave/" + name;
    return key_dir.generic_string() + "/" + name;
}

auto ClientSession::load_skill_sheet(const std::string& name) -> void {
    if (key_dir.empty() || name.empty()) return;
    const auto key = sheet_key(name);
    std::ifstream file(sheet_path(key_dir, name));
    if (!file) { skill_sheets.erase(key); return; }   // a removed file does not keep the old sheet
    const std::string text{ std::istreambuf_iterator<char>(file), {} };
    skill_sheets[key] = skillpad::read(text);
}

/**
 * Seed eligible hand skills and saved hotkeys the first time a pad plays the character, so a
 * mouse-only player gets no sidecar. Existing, cleared or unreadable sidecars are preserved;
 * persist a new sheet when saving is enabled.
 */
auto ClientSession::ensure_skill_sheet(std::string_view name) -> void {
    if (!scene || name.empty() || skill_sheets.contains(sheet_key(std::string(name)))) return;
    if (name == focused().character.name && !pad_playing) return;   // a co-op seat's own pad plays every other name
    if (!key_dir.empty()) {
        std::error_code error;
        const bool existing = std::filesystem::exists(sheet_path(key_dir, std::string(name)), error);
        if (existing || error) return;  // unreadable is not the same as never initialized
    }
    const Character* owner = name == character.name ? &character : nullptr;
    if (!owner)
        for (const auto& candidate : world.players)
            if (candidate && candidate->character.name == name) { owner = &candidate->character; break; }
    if (!owner) return;
    const bool own = name == skillbar.character.name;
    const auto eligible = [&](int skill) { return skill_known(name, skill) ? skill : skillpad::kEmpty; };
    const int left = own ? (skillbar.left_item < 0 ? eligible(skillbar.left) : skillpad::kEmpty) : eligible(int(owner->header.left_skill));
    const int right = own ? (skillbar.right_item < 0 ? eligible(skillbar.right) : skillpad::kEmpty) : eligible(int(owner->header.right_skill));
    std::vector<int> hotkeys;
    for (std::size_t index = 0; index < owner->header.hotkeys.size(); ++index) {
        const auto hotkey = owner->header.hotkeys[index];
        if ((hotkey & 0xffff) == 0xffff || (own && skillbar.hotkey_items[index] >= 0)) continue;
        const int skill = eligible(int(hotkey & 0x7fff));
        if (skill >= 0) hotkeys.push_back(skill);
    }
    static constexpr std::array<pad::Action, 7> actions{ pad::Action::SkillSouth, pad::Action::SkillEast, pad::Action::SkillWest,
        pad::Action::SkillNorth, pad::Action::SkillLeft, pad::Action::SkillRight, pad::Action::MainSkill };
    std::array<bool, 7> enabled{};
    for (std::size_t index = 0; index < actions.size(); ++index) {
        const auto& binding = pad_config.bindings[actions[index]];
        enabled[index] = binding[0] != pad::Bindings::kNone || binding[1] != pad::Bindings::kNone;
    }
    skill_sheets.emplace(sheet_key(std::string(name)), skillpad::initial_sheet(left, right, hotkeys, enabled));
    save_skill_sheet(std::string(name));
}

auto ClientSession::save_skill_sheet(const std::string& name) const -> void {
    if (key_dir.empty() || name.empty()) return;
    const auto found = skill_sheets.find(sheet_key(name));
    if (found == skill_sheets.end()) return;
    const auto path = sheet_path(key_dir, name);
    auto temp = path;
    temp += ".tmp";
    {
        std::ofstream file(temp);
        if (!file) { d2d::log::warn("{}: not written", path.string()); return; }
        file << skillpad::write(found->second);
        file.close();
        if (!file) { d2d::log::warn("{}: not written", path.string()); std::error_code drop; std::filesystem::remove(temp, drop); return; }
    }
    std::error_code error;
    std::filesystem::rename(temp, path, error);   // replaces the sheet; the .d2s and .key are not touched
    if (error) { d2d::log::warn("{}: not written ({})", path.string(), error.message()); std::filesystem::remove(temp, error); }
}

/**
 * Rebuild radial entries from eligible learned skills or action shortcuts. Keep the highlight in
 * range after the available entries change.
 */
auto ClientSession::rebuild_wheel() -> void {
    wheel_ids.clear();
    if (wheel_actions) wheel_ids.assign(skillpad::kActions.begin(), skillpad::kActions.end());
    else if (scene)
        for (const auto& info : scene->skills.rows)
            if (skillpad::assignable_name(info.name) && skill_known(focused().character.name, info.id)) wheel_ids.push_back(info.id);
    if (wheel_at < 0 || wheel_at >= int(wheel_ids.size())) wheel_at = 0;
}

/**
 * Prepare the controller tray, radial labels, bank preview and contextual action hint. Resolve
 * shown skills against the current character and configured button destinations.
 */
auto ClientSession::present_skill_pad() -> void {
    ensure_skill_sheet(focused().character.name);
    skillbar.panel_shortcuts_open = mini.open && !(left_panel_open() && mini_right());
    skillbar.hand_status = view.hand_status;
    // Each icon's status, asked on the screen's player as game.exe's client does: a joined game.exe game's as its
    // click is (net.cpp), our own World's and a co-op partner's with that player acting.
    if (lan_client) skillbar.status = {};
    else skillbar.status = [this](int skill, const d2d::game::ChargedSkill& entry) {
        constexpr int kSkillDelayState = 121;
        if (net_game)
            return d2d::game::client_status(world.fight, skill, entry, std::ranges::contains(net_game->self_states, kSkillDelayState), net_skill_guard, world_ms);
        auto& before = *world.actor;
        auto& owner = focused();
        world.act_as(owner);
        const int asked = d2d::game::client_status(world.fight, skill, entry, owner.skill_delay > world_ms, 0, world_ms);
        world.act_as(before);
        return asked;
    };
    skillbar.in_town = level && d2d::rules::level_ids::is_town(level->id);
    skillbar.portal_available = portal_tome(focused().character.name) >= 0 && level && !skillbar.in_town;
    skillbar.mode_on = !game_menu.open && !controls.open
        && (!touch_hides_classic_hud() || skillbar.picking == 3);
    skillbar.wheel_on = false;
    skillbar.legend_on = false;
    skillbar.mode_hint.clear();
    skillbar.mode_note.clear();
    if (now_ms < skill_note_until) skillbar.mode_note = skill_note;
    const auto& who = focused().character;
    const skillpad::Sheet sheet = played_sheet(who.name);
    const bool alternate = skill_actions.modifier_held;
    skillbar.mode_modifier = alternate;
    const auto label_of = [&](pad::Action action) { return pad::glyph(pad_config.bindings, action); };
    const auto bound = [&](pad::Action action) { return pad::button_of(pad_config.bindings, action) != pad::Bindings::kNone; };
    const auto shown_id = [&](int skill) {
        if (skillpad::binds_action(skill)) return skill;
        if (skill == kResurrectSkill) return skillbar.coop ? skill : skillpad::kEmpty;
        if (skill == skillpad::kUnset) skill = int(who.header.right_skill);
        return skill_known(who.name, skill) ? skill : skillpad::kEmpty;
    };
    for (int index = 0; index < skillpad::kSlots; ++index) {
        const int skill = shown_id(sheet.slot(alternate, index));
        skillbar.mode_slots[std::size_t(index)] = skill;
        skillbar.mode_other[std::size_t(index)] = shown_id(sheet.slot(!alternate, index));
        skillbar.mode_labels[std::size_t(index)] = label_of(pad::kSkillSlots[std::size_t(index)]);
    }
    skillbar.mode_main = shown_id(sheet.trigger(alternate));
    skillbar.mode_other[skillpad::kSlots] = shown_id(sheet.trigger(!alternate));
    skillbar.mode_main_label = label_of(pad::Action::MainSkill);
    skillbar.mode_set = pad::glyph(pad::Button::LeftTrigger);
    // Show Items on a button of its own takes the place of the slot it left without one.
    if (bound(pad::Action::ShowItems))
        for (std::size_t index = 0; index < pad::kSkillSlots.size(); ++index)
            if (!bound(pad::kSkillSlots[index])) {
                skillbar.mode_slots[index] = skillpad::kShowItems;
                skillbar.mode_other[index] = skillpad::kEmpty;         // the same in both sets
                skillbar.mode_labels[index] = label_of(pad::Action::ShowItems);
                break;
            }
    const bool picker = bound(pad::Action::SkillPicker);
    const bool map = bound(pad::Action::FieldAutomap);
    skillbar.mode_corners = { pad::glyph(pad::Button::Start), map ? label_of(pad::Action::FieldAutomap) : picker ? label_of(pad::Action::SkillPicker) : "" };
    skillbar.mode_corner_words = { "Menus", map ? "Map" : picker ? "Skills" : "" };
    skillbar.mode_corner_icons = { skillpad::kMenus, map ? skillpad::kAutomap : skillpad::kSkillTree };
    skillbar.pad_corners = pad_playing;
    if (pad_playing && !pad_field() && skillbar.picking != 3) {      // on a panel Start closes it, and the skills' button goes on to them
        skillbar.mode_corner_words[0] = "Close";
        skillbar.mode_corner_icons = { skillpad::kEmpty, skillpad::kSkillTree };
        if (!picker || !pad_leaves_panel() || !pad::panel_free(pad_config.bindings, pad::button_of(pad_config.bindings, pad::Action::SkillPicker))) skillbar.mode_corners[1] = {}, skillbar.mode_corner_words[1] = {};
        else skillbar.mode_corners[1] = label_of(pad::Action::SkillPicker), skillbar.mode_corner_words[1] = "Skills";
    }
    skillbar.mode_aura = view.aura;
    rebuild_wheel();
    skillbar.wheel_ids = wheel_ids;
    skillbar.wheel_at = wheel_at;
    skillbar.wheel_page = wheel_page;
    skillbar.wheel_on = skillbar.picking == 3;
    skillbar.wheel_close = pad::glyph(pad::Button::Start);
    if (picker) skillbar.wheel_close.insert(0, label_of(pad::Action::SkillPicker) + " / ");
    skillbar.wheel_prompt.clear();
    if (skillbar.wheel_on) {
        const int pages = (int(wheel_ids.size()) + skillpad::kWheelShown - 1) / skillpad::kWheelShown;
        skillbar.wheel_prompt = pad::glyph(pad::Button::DpadLeft) + " " + pad::glyph(pad::Button::DpadRight) + (wheel_actions ? " Skills    " : " Actions    ")
            + (pages > 1 ? pad::glyph(pad::Button::DpadUp) + " " + pad::glyph(pad::Button::DpadDown) + " Page " + std::to_string(wheel_page / skillpad::kWheelShown + 1) + " of " + std::to_string(pages) + "    " : "") + pad::tilt_glyph(pad_config.swap_sticks ? pad::Button::LeftStick : pad::Button::RightStick) + " Aim";
        skillbar.wheel_controls = "Press a button to put it there    " + pad::glyph(pad::Button::LeftTrigger) + (alternate ? " Second set    " : " For the second set    ") + skillbar.wheel_close + " Done";
        skillbar.assignment_feedback = assignment_feedback;
    }
    if (looting()) {                                                 // the loot wheel has the buttons
        skillbar.mode_corner_words = { "Close", "" };
        skillbar.mode_corner_icons = { skillpad::kEmpty, skillpad::kUnset };
        skillbar.mode_corners[1].clear();
    }
    skillbar.legend_on = pad_playing && !looting() && (pad_field() || skillbar.picking == 3);
    if (!scene || !pad_field() || loot_chooser.open) return;
    contextual_pick = pad_pick(pad, focused().player, true, pad_aim(0, pad_steering(pad), focused().character.name));
    // The button on `skill` in the bank in hand, or `otherwise`.
    const auto button_for = [&](int skill, const std::string& otherwise) -> std::string {
        for (int index = 0; index < skillpad::kSlots; ++index)
            if (sheet.slot(alternate, index) == skill) return skillbar.mode_labels[std::size_t(index)];
        return sheet.trigger(alternate) == skill ? skillbar.mode_main_label : otherwise;
    };
    // Interact's own button, and the slot it is on too: either will do.
    const bool swaps = alternate && focused().character.expansion && pad_config.second_set == 0 && pad::swap_chord(pad_config.bindings);
    const auto interact_buttons = [&]() -> std::string {
        auto own = pad::button_of(pad_config.bindings, pad::Action::Interact);
        if (swaps && own == pad::Button::RightStick) own = pad::Bindings::kNone;   // with LT held its click swaps weapons
        std::string slot = button_for(skillpad::kInteract, {});
        if (own == pad::Bindings::kNone || slot == pad::glyph(own)) return slot;
        return slot.empty() ? pad::glyph(own) : slot + " / " + pad::glyph(own);
    };
    if (pad.going.button >= 0 && skillbar.mode_note.empty())
        skillbar.mode_note = (pad.going.button == skillpad::kSlots ? skillbar.mode_main_label : skillbar.mode_labels[std::size_t(pad.going.button)]) + " Stop";
    if (pad.teleport.ground && pad.teleport.placing(now_ms)) {
        const auto& button = pad.teleport.button == skillpad::kSlots ? skillbar.mode_main_label : skillbar.mode_labels[std::size_t(pad.teleport.button)];
        skillbar.mode_hint = pad::tilt_glyph(pad_config.swap_sticks ? pad::Button::LeftStick : pad::Button::RightStick) + " Move    " + button + " Let go to cast";
        return;
    }
    // What Interact would take. A foe has its outline, and no words.
    if (const PadPick use = pad_action_pick(); use.kind != PadPick::kNone)
        if (const std::string buttons = interact_buttons(); !buttons.empty()) {
            const auto drops = use.kind == PadPick::kItem ? loot_choices(pad, focused().player, false).size() : 0;
            skillbar.mode_hint = buttons + " " + (drops > 1 ? "Loot " + std::to_string(drops) + " items" : pick_label(use));
        }
    if (swaps) skillbar.mode_hint += (skillbar.mode_hint.empty() ? "" : "    ") + pad::glyph(pad::Button::RightStick) + " Swap weapons";
    if (alternate && pad_config.second_set == 0 && pad::chat_chord(pad_config.bindings))
        skillbar.mode_hint += (skillbar.mode_hint.empty() ? "" : "    ") + pad::glyph(pad::Button::LeftStick) + " Chat";
    // With the second set in hand the belt's buttons are the mercenary's.
    if (alternate && view.merc && view.merc_sheet)
        if (const auto drink = std::ranges::find_if(character.items, [](const auto& item) { return item.location == d2d::d2s::item_location::kBelt; }); drink != character.items.end())
            skillbar.mode_hint += (skillbar.mode_hint.empty() ? "" : "    ") + label_of(pad::Action(int(pad::Action::Belt1) + drink->column % 4)) + " Potion to " + merc_label;
}

/**
 * Describe a resolved field target for the shared Attack / Use prompt. Use the available monster,
 * loot, NPC or object name, with a generic fallback when no target is resolved.
 */
auto ClientSession::pick_label(const PadPick& pick) const -> std::string {
    if (pick.kind == PadPick::kMonster) {
        const auto found = std::ranges::find(view.monsters, pick.id, &Monster::id);
        if (scene && found != view.monsters.end() && found->type >= 0 && std::size_t(found->type) < scene->monsters.types.size()) {
            const auto& key = scene->monsters.types[std::size_t(found->type)].name_key;
            const auto text = lookup_string(*scene, key);
            return "Attack " + (text ? u16_to_utf8(*text) : key);
        }
        return "Attack";
    }
    if (pick.kind == PadPick::kItem) {
        const auto found = std::ranges::find(view.ground, pick.id, &Loot::GroundItem::id);
        return "Pick up " + (found != view.ground.end() ? found->label : std::string("item"));
    }
    if (pick.kind == PadPick::kThing) {
        if (pick.id <= -3000) return "Pick up corpse";
        if (pick.id < 0) return "Use portal";
        if (level && std::size_t(pick.id) < level->npcs.size()) {
            const auto& npc = level->npcs[std::size_t(pick.id)];
            const auto by_state = object_name(std::size_t(pick.id));
            return std::string(npc.root == "objects" ? "Use " : "Talk to ") + (by_state.empty() ? npc.name : by_state);
        }
    }
    if (pick.kind == PadPick::kWarp) {
        const auto label = warp_label_of(pick.id, view.player.x, view.player.y);
        return label.text.empty() ? std::string("Enter") : "Enter " + label.text;
    }
    return "Attack / Use";
}

/**
 * Open the controller assignment editor with the requested skill or action selected. Remember
 * whether Done should return to the skill tree and start on the selected entry page.
 */
auto ClientSession::open_assignment(int skill) -> void {
    assignment_from_tree = tree_open;
    tree_open = false;
    wheel_actions = skill < 0;
    rebuild_wheel();
    const auto found = std::ranges::find(wheel_ids, skill);
    wheel_at = found == wheel_ids.end() ? 0 : int(found - wheel_ids.begin());
    wheel_page = wheel_at / skillpad::kWheelShown * skillpad::kWheelShown;
    skillbar.picking = 3;
    assignment_feedback.clear();
}

/**
 * Close the controller editor and restore the skill tree only when that panel launched assignment.
 */
auto ClientSession::close_assignment() -> void {
    skillbar.picking = 0;
    if (assignment_from_tree) tree_open = true;
    assignment_from_tree = false;
}

/**
 * Consume controller assignment, panel-menu or respawn actions before field input. Return true when
 * this UI path handled the sample.
 */
auto ClientSession::drive_skill_ui(const pad::Actions& actions, int mouse_x, int mouse_y) -> bool {
    if (actions.assign_skill && tree_open && scene) {
        const int cls = std::max(character.character_class, 0);
        const int index = skill_at(*scene, cls, tree_tab, mouse_x, mouse_y);
        const auto& ids = scene->skills.class_ids[std::size_t(cls)];
        if (index >= 0 && std::size_t(index) < ids.size() && skill_known(character.name, ids[std::size_t(index)])) {
            open_assignment(ids[std::size_t(index)]);
            return true;
        }
    }
    if (const int panel = pad_panel(); panel >= 0 && panel != kPadGameMenu) pad_last_panel = panel;
    if (skillpad::start_respawns(actions.menus, view.dead, view.ghost, view.all_dead)) {
        skillbar.picking = 0;
        send(cmd::Resurrect{});
        return true;
    }
    if (skillbar.picking == 3) { drive_wheel(actions); return true; }
    if (actions.chat_press && pad_field()) { chat_typing = std::string{}; return true; }   // the pad's keyboard opens on it (main.cpp)
    if (actions.menus && pad_field()) { open_pad_panel(pad_last_panel); return true; }
    if (actions.game_menu && (pad_field() || pad_leaves_panel())) { open_game_menu(); return true; }
    return false;
}

/**
 * Handle radial paging, stick selection, destination assignment and Done. Save changed bindings and
 * retain the editor for repeated assignments.
 */
auto ClientSession::drive_wheel(const pad::Actions& actions) -> void {
    if (actions.wheel_tab != 0) { wheel_actions = !wheel_actions; wheel_at = wheel_page = 0; }
    rebuild_wheel();
    const int count = int(wheel_ids.size());
    if (count <= 0) { skillbar.picking = 0; return; }
    if (actions.cancel || actions.skill_picker) { close_assignment(); return; }
    if (actions.wheel_step != 0) wheel_at = skillpad::next_page(wheel_at, count, actions.wheel_step);
    wheel_page = wheel_at / skillpad::kWheelShown * skillpad::kWheelShown;
    if (actions.wheel_step == 0 && actions.aim_active) {
        const skillpad::WheelPage page{ wheel_page, std::min(skillpad::kWheelShown, count - wheel_page) };
        const int picked = skillpad::stable_wedge(actions.aim_x, actions.aim_y, page.shown, wheel_at - page.start);
        if (picked >= 0) wheel_at = page.start + picked;
    }
    const auto& who = focused().character;
    auto& sheet = skill_sheets[sheet_key(who.name)];
    const int chosen = wheel_ids[std::size_t(std::clamp(wheel_at, 0, count - 1))];
    bool changed = false;
    if (actions.skill_slot >= 0 && actions.skill_slot < skillpad::kSlots) {
        assignment_feedback = pad::glyph(pad_config.bindings, pad::kSkillSlots[std::size_t(actions.skill_slot)]);
        if (!actions.modifier_held && pad::shares_interact(pad_config.bindings, actions.skill_slot)) {
            assignment_feedback += " is Interact in this layout. " + pad::hold_glyph(pad::Button::LeftTrigger) + " has its other skill";
            return;
        }
        sheet.set_slot(actions.modifier_held, actions.skill_slot, chosen);
        changed = true;
    }
    if (actions.main_skill) {
        if (actions.modifier_held) sheet.alt_main = chosen;
        else sheet.main = chosen;
        assignment_feedback = pad::glyph(pad_config.bindings, pad::Action::MainSkill);
        changed = true;
    }
    if (!changed) return;
    const auto* assigned = chosen >= 0 && scene ? scene->skills.get(chosen) : nullptr;
    assignment_feedback += " " + (assigned ? assigned->name : std::string(skillpad::action_label(chosen, true)));
    if (sheet.main == skillpad::kUnset) sheet.main = int(who.header.right_skill);
    save_skill_sheet(who.name);
}

auto ClientSession::open_assigned_panel(int index) -> void {
    menu_handoff.armed = true;                         // this South press must not click the screen it opens
    switch (index) {
        case 0: toggle_character(); break;
        case 1: toggle_inventory(); break;
        case 2: toggle_skill_tree(); break;
        case 3: automap.open = !automap.open; break;
        case 4: toggle_quest_log(); break;
        default: break;
    }
}

/**
 * Dispatch held or newly pressed controller skill destinations using their latched bank. Share
 * targeting with touch, toggle auras through skill selection, and keep pickup restricted to a fresh
 * press.
 */
auto ClientSession::apply_skill_pad(PadPlayer& player_pad, const UnitState& unit, bool dead, bool field, std::string_view name, int right_skill,
                           bool expansion, const pad::Actions& pressed, const Send& out) -> void {
    ensure_skill_sheet(name);
    if (!field || dead || (&player_pad == &pad && loot_chooser.open)) {
        player_pad.teleport.clear();
        player_pad.going = {};
        player_pad.lock_held = false;
        player_pad.early.reset();
        return;
    }
    const skillpad::Sheet sheet = played_sheet(std::string(name));
    pad::Actions actions = pressed;
    const bool names_were = std::exchange(player_pad.names_down, pressed.show_items), names_press = pressed.show_items && !names_were;
    if (pad_config.held_skills == 1) {
        player_pad.going.step(actions, [&](int button, bool alternate) {
            const int id = button == skillpad::kSlots ? sheet.trigger(alternate) : sheet.slot(alternate, button);
            const auto* info = scene ? scene->skills.get(id == skillpad::kUnset ? right_skill : id) : nullptr;
            return id == skillpad::kShowItems || (info && !info->passive && !info->aura && !skillpad::portal_name(info->name)
                                                  && (pad_config.ground_spells == 1 || !placed_skill(*info)) && (info->leftskill || !info->srvmissile.empty()));
        });
        if (names_press) player_pad.names_on = !player_pad.names_on;
        actions.show_items = player_pad.names_on;
    }
    if (actions.merc_belt >= 0) out(cmd::UseBelt{ actions.merc_belt, true });
    const auto& move = player_pad.move;
    if (move.aim || move.active) {
        const auto face = move.aim ? pad::world_step(move.aim_x, move.aim_y, kIsoW, kIsoH, 1.f) : pad::world_step(move.x, move.y, kIsoW, kIsoH, 1.f);
        player_pad.face_x = face.x;
        player_pad.face_y = face.y;
    }
    // A spell let go while the hero is still casting or reeling would be refused: it waits a moment for its turn. A button
    // still down sends its own again. World queues a swing itself.
    const bool busy = [&] {
        if (&player_pad == &pad) return view.pmode >= 0;
        const auto other = std::ranges::find_if(world.players, [&](const auto& each) { return each && each->character.name == name; });
        return other != world.players.end() && (*other)->pmode >= 0;
    }();
    constexpr std::uint32_t kEarlyMs = 500;
    if (const bool late = now_ms - player_pad.early_ms > kEarlyMs; player_pad.early && (late || !busy)) {
        const bool down = actions.main_skill_down || std::ranges::contains(actions.slot_down, true);
        if (!late && !down) out(*player_pad.early);
        player_pad.early.reset();
    }
    const auto tapped = [&](const Command& command) {
        if (!busy) { out(command); return; }
        player_pad.early = command;                            // sent once: at the end, never now as well
        player_pad.early_ms = now_ms;
    };
    auto& teleport = player_pad.teleport;
    if (&player_pad == &pad && last_device != touch::LastDevice::Gamepad) teleport.clear();
    if (teleport.button >= 0) {
        const bool down = teleport.button == skillpad::kSlots ? actions.main_skill_down
            : actions.slot_down[std::size_t(teleport.button)];
        if (teleport.ground) {
            // Started where the spell would aim itself, then the stick's.
            if (!teleport.manual) {
                teleport.preview = placed_target(player_pad, unit, name);
                const float east = teleport.preview.x - unit.x, south = teleport.preview.y - unit.y;
                teleport.dx = (east - south) * kIsoW / 4;
                teleport.dy = (east + south) * kIsoH / 4;
            }
            const auto step = teleport.place(down, now_ms, move.aim ? move.aim_x * move.aim_magnitude : 0, move.aim ? move.aim_y * move.aim_magnitude : 0);
            teleport.preview = placed_target(player_pad, unit, name);
            if (teleport.preview.unit >= 0) { player_pad.mark_skill = teleport.preview.skill; player_pad.target = teleport.preview.unit; }
            if (step == Placing::Tapped || step == Placing::Cast) {
                const auto& spot = teleport.preview;
                if (spot.valid) tapped(skillpad::direct_cast(spot.skill, spot.x, spot.y, spot.unit, spot.left));
                teleport.clear();
            }
        } else if (down) {
            teleport.manual = move.aim;
            const auto [dx, dy] = teleport_stick_drag(move.aim_x, move.aim_y, move.aim_magnitude);
            teleport.dx = dx; teleport.dy = dy;
            teleport.preview = resolve_skill(player_pad, teleport.preview.skill, teleport.dx, teleport.dy, teleport.manual, &unit, name);
        } else {
            // Where the ring stood: a thumb coming off the stick with the button moves neither.
            const auto& spot = teleport.preview;
            if (spot.valid) tapped(skillpad::direct_cast(spot.skill, spot.x, spot.y, spot.unit, spot.left));
            teleport.clear();
        }
    }
    // The held target outlives a tap, not a walk elsewhere.
    constexpr std::uint32_t kTargetKeptMs = 1500;
    if (actions.main_skill_down || std::ranges::contains(actions.slot_down, true)) player_pad.target_ms = now_ms;
    else if (now_ms - player_pad.target_ms > kTargetKeptMs) player_pad.target = -1;
    if (actions.swap_press && expansion) out(cmd::SwapWeapons{});
    const auto interact = [&]() {
        const PadPick pick = pad_pick(player_pad, unit, true, {}, false);
        if (pick.kind == PadPick::kItem) {
            if (&player_pad != &pad || !open_loot_chooser(player_pad, unit, false)) out(cmd::Pickup{ pick.id });
        }
        else if (pick.kind == PadPick::kThing) out(cmd::Interact{ pick.id });
        else if (pick.kind == PadPick::kWarp) out(cmd::Move{ pick.x, pick.y, true });
    };
    if (drive_pad_lock(player_pad, unit, actions)) interact();
    if (&player_pad == &pad && loot_chooser.open) return;
    if (actions.show_items) pad_show_items = true;
    const auto fire = [&](int skill, bool press, bool button_down, bool& used) {
        // Holding the button keeps sending the skill. The world continues the
        // attack only while a skill command is still arriving.
        if (skill < 0 || !scene || (!press && !button_down) || !skill_known(name, skill)) return;
        const auto* info = scene->skills.get(skill);
        if (!info || info->passive) return;
        if (skillpad::portal_name(info->name)) {
            if (press && level && !d2d::rules::level_ids::is_town(level->id))
                if (const int item = portal_tome(name); item >= 0) out(cmd::UseItem{ item });
            return;
        }
        // A hold in town would repeat the "not in town" line every tick.
        if (!press && level && d2d::rules::level_ids::is_town(level->id)) return;
        if (skill != 0) {
            const auto target = resolve_skill(player_pad, skill, 0, 0, false, &unit, name);
            if (target.unit >= 0) player_pad.mark_skill = skill;
            if (target.unit >= 0 && !info->target_corpse) player_pad.target = target.unit;
            if (!target.valid) return;
            const auto command = skillpad::direct_cast(skill, target.x, target.y, target.unit, target.left);
            if (press && !target.left) tapped(command);
            else out(command);
            return;
        }
        player_pad.mark_skill = 0;
        const bool swing = skillpad::swings({ info->leftskill, !info->srvmissile.empty(), info->range });
        // Attack is also Use, as the left mouse button (FUN_004625b0).
        // A fresh press may interact; its held frames must leave that use queued.
        const PadPick pick = skill == 0 && press && &player_pad == &pad ? contextual_pick
            : pad_pick(player_pad, unit, skill == 0 && press, pad_aim(skill, pad_steering(player_pad), name));
        if (pick.kind == PadPick::kMonster) {
            player_pad.target = pick.id;
            out(skillpad::direct_cast(skill, pick.x, pick.y, pick.id, swing));
            return;
        }
        player_pad.target = -1;
        if (pick.kind == PadPick::kItem) { used = true; out(cmd::Pickup{ pick.id }); return; }
        if (pick.kind == PadPick::kThing) { used = true; out(cmd::Interact{ pick.id }); return; }
        if (pick.kind == PadPick::kWarp) { used = true; out(cmd::Move{ pick.x, pick.y, true }); return; }
        out(skillpad::direct_cast(skill, unit.x + player_pad.face_x * 3.f, unit.y + player_pad.face_y * 3.f, -1, swing));
    };
    const auto cast = [&](int skill, bool press, bool button_down, bool& used) {
        if (press && scene && skill_known(name, skill)) {
            const auto* info = scene->skills.get(skill);
            if (info && info->aura) {
                const bool mine = name == skillbar.character.name;
                const int current = mine ? skillbar.right : right_skill;
                const auto* current_info = scene->skills.get(current);
                const bool current_aura = current_info && current_info->aura;
                const int active = mine ? view.aura : (current_aura ? current : 0);
                const skillpad::AuraChoice choice = skillpad::aura_choice(active, skill, current, current_aura, player_pad.aura_return);
                player_pad.aura_return = choice.remembered;
                if (mine) {
                    skillbar.choose(false, { choice.next, -1 });
                    if (net_game) net_game->hand(choice.next, false);
                }
                out(cmd::SelectSkill{ choice.next, false });
                return;
            }
        }
        // Aura selection is press-only: a hold must never fall into targeting.
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        if (info && info->aura) return;
        if (info && skillpad::portal_name(info->name)) { fire(skill, press, button_down, used); return; }
        if (info && self_cast(*info)) {
            if (press) out(cmd::UseSkill{ skill, unit.x, unit.y, -1, false, -1 });
            return;
        }
        fire(skill, press, button_down, used);
    };
    const auto perform = [&](int id, bool press, bool button_down, int button) {
        auto& used = player_pad.used_hold[std::size_t(button)];
        if (press || !button_down) used = false;
        if (used) return;   // FUN_00462930: a held frame leaves the queued interact alone
        if (const int panel = skillpad::panel_index(id); panel >= 0) {
            if (press) player_pad.wants_panel = panel;
            return;
        }
        if (id == skillpad::kInteract) { if (press) interact(); return; }
        if (id == skillpad::kShowItems) { if (press || button_down) pad_show_items = true; return; }
        // Co-op only. Same reach as a corpse in pad_pick. Not SelectSkill: 0x7ffe stays out of the save's right-hand skill.
        if (id == kResurrectSkill) {
            if (press && skillbar.coop)
                if (const auto* body = body_near(unit.x, unit.y, 4.f)) out(cmd::UseSkill{ kResurrectSkill, body->x, body->y, body->id });
            return;
        }
        const auto* info = scene ? scene->skills.get(id) : nullptr;
        if (press && &player_pad == &pad && name == focused().character.name)
            if (auto why = refusal(id); !why.empty()) {
                constexpr std::uint32_t kNoteMs = 1800;
                skill_note = std::move(why);
                skill_note_until = now_ms + kNoteMs;
            }
        if (&player_pad == &pad && info && pad_config.ground_spells == 0 && placed_skill(*info)) {
            if (press && last_device == touch::LastDevice::Gamepad && teleport.button < 0 && skill_known(name, id) && refusal(id).empty()) {
                teleport.button = button;
                teleport.ground = true;
                teleport.pressed_ms = teleport.moved_ms = now_ms;
                teleport.preview.skill = id;
            }
            return;
        }
        if (&player_pad == &pad && info && info->srvdofunc == d2d::rules::ServerDoFunction::kTeleport) {
            if (press && last_device == touch::LastDevice::Gamepad && teleport.button < 0 && skill_known(name, id)) {
                teleport.button = button;
                teleport.manual = move.aim;
                const auto [dx, dy] = teleport_stick_drag(move.aim_x, move.aim_y, move.aim_magnitude);
                teleport.dx = dx; teleport.dy = dy;
                teleport.preview = resolve_skill(player_pad, id, teleport.dx, teleport.dy, teleport.manual, &unit, name);
            }
            return;
        }
        cast(id, press, button_down, used);
    };
    skillpad::dispatch_buttons(actions, sheet, player_pad.slot_hold, player_pad.trigger_hold, right_skill,
        [&](int skill) { return skillpad::binds_action(skill) || skill == kResurrectSkill || skill_known(name, skill); },
        [&] { return &player_pad == &pad && loot_chooser.open; }, perform);
}

// Fight::skill_status's reasons a player can act on, asked of the character shown: a joined
// game's fight is the host's. Its other answers (a delay, a shifted shape) aren't named.
auto ClientSession::refusal(int skill) const -> std::string {
    const auto* info = scene ? scene->skills.get(skill) : nullptr;
    if (!info || info->passive || info->aura || skillpad::portal_name(info->name)) return {};
    if (skill != 0 && !info->in_town && level && d2d::rules::level_ids::is_town(level->id)) return info->name + ": not in town";
    if (d2d::game::skill_refused(*scene, character, skill)) return info->name + " needs " + std::string(skillpad::weapon_words(info->itype_a[0]));
    if (character.stats.get(d2d::d2s::kMana) < d2d::rules::mana_formula(*info, std::max(skillbar.level(skill), 1)) / 256)
        return info->name + ": not enough mana";
    return {};
}

/**
 * Find a carried portal tome for the named player, returning its item ID or -1. Require charges
 * only when charged is true; field restrictions are checked by the caller.
 */
auto ClientSession::portal_tome(std::string_view name, bool charged) const -> int {
    const Character* owner = name == character.name ? &character : nullptr;
    if (!owner)
        for (const auto& candidate : world.players)
            if (candidate && candidate->character.name == name) { owner = &candidate->character; break; }
    if (!owner) return -1;
    return skillpad::portal_item_id(owner->items, charged);
}

/**
 * Check whether the named character can bind a skill in the modern controller/touch editor. Filter
 * unavailable, passive and excluded inventory-action entries. Portal entries require a carried tome or loose scroll,
 * while ordinary skills require a learned or granted skill level.
 */
auto ClientSession::skill_known(std::string_view name, int skill) const -> bool {
    if (!scene || skill < 0 || name.empty()) return false;
    const Character* who = name == character.name ? &character : nullptr;
    if (!who)
        for (const auto& other : world.players)
            if (other && other->character.name == name) { who = &other->character; break; }
    if (!who) return false;
    const auto* info = scene->skills.get(skill);
    if (!info || info->passive || !skillpad::assignable_name(info->name)) return false;
    if (skillpad::portal_name(info->name)) return portal_tome(name, false) >= 0;
    return skill_base_level(*scene, *who, skill) > 0 || skill_level(*scene, *who, skill, {}) > 0;
}

}  // namespace d2d::client
