// SPDX-License-Identifier: GPL-3.0-or-later
// Opt-in touch prototype: separate per-character destinations, shared skill
// eligibility, targeting and gameplay commands. No platform code in the World.
#include "input/touch/feel.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/skill_list.hpp"
#include "input/touch/ui_sound.hpp"
#include "screen.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/hold_confirm.hpp"
#include "input/pad_hold.hpp"
#include "input/touch/binding.hpp"
#include "input/touch/feedback.hpp"
#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/trade.hpp"
#include "items/cursor.hpp"
#include "items/item_use.hpp"
#include "items/use_item.hpp"
#include "panels/panels.hpp"
#include "panels/store.hpp"
#include "scene.hpp"
#include "skills/direct.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <inventory.hpp>

#include <SDL3/SDL_keycode.h>

#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <log.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

auto ClientSession::touch_hides_classic_hud() const -> bool {
    return touch::touch_hud_visible(touch_enabled, last_device, touch::g_touch_classic_hud);
}

auto ClientSession::touch_shows_field_controls() const -> bool {
    return touch::touch_interface_visible(touch_enabled, last_device) && pad_field();
}

auto ClientSession::touch_compact_field() const -> bool {
    return touch_shows_field_controls();
}

auto ClientSession::touch_store_panel_x() const -> int {
    return panel_dx();
}

void ClientSession::touch_rebuild_bind_wheel() {
    touch_bind_ids.clear();
    if (scene)
        for (const auto& info : scene->skills.rows)
            if (skillpad::assignable_name(info.name) && skill_known(character.name, info.id))
                touch_bind_ids.push_back(info.id);
    touch_bind_ids.insert(touch_bind_ids.end(), skillpad::kActions.begin(), skillpad::kActions.end());
    touch_bind_wheel_page = 0; touch_bind_wheel_at = -1;
    touch_bind_finger = -1; touch_bind_hit = false;
}

void ClientSession::touch_open_bind() {
    const bool page = touch_input.alternate;
    touch_bind = TouchBindPhase::PickSlot;
    touch_bind_slot = -1;
    touch_bind_finger = -1; touch_bind_hit = false;
    touch_input.clear();
    touch_input.alternate = page;
    touch_feedback = "Tap a skill button";
    touch_rebuild_bind_wheel();
}

void ClientSession::touch_close_bind() {
    touch_bind = TouchBindPhase::Off;
    touch_bind_slot = -1;
    touch_bind_finger = -1; touch_bind_hit = false;
    touch_feedback.clear();
}

bool ClientSession::touch_apply_bind(int slot, int skill) {
    const auto key = sheet_key(character.name);
    const auto found = touch_sheets.find(key);
    skillpad::Sheet sheet = found == touch_sheets.end() ? skillpad::Sheet{} : found->second;
    if (!touch::assign_binding(sheet, slot, skill, touch_input.alternate,
            [&](const auto& candidate) { return save_touch_sheet(character.name, candidate); })) {
        touch_feedback = "Could not save assignment";
        touch_input.feedback.pulse(std::size_t(std::clamp(slot, 0, touch::kAttackBind)), touch::FeedbackKind::Rejected, wall_ms);
        return false;
    }
    touch_sheets.insert_or_assign(key, std::move(sheet));
    touch_input.feedback.pulse(std::size_t(slot), touch::FeedbackKind::Accepted, wall_ms);
    touch_play_ui_click(touch::UiClick::Assignment, slot + (touch_input.alternate ? touch::kAttackBind + 1 : 0));
    return true;
}

void ClientSession::touch_play_ui_click(touch::UiClick action, int destination) {
    if (last_device == touch::LastDevice::Touch && g_on_button_press
        && touch_clicks.accept(action, destination, wall_ms)) {
        g_on_button_press();
        touch_feel(action == touch::UiClick::Assignment || action == touch::UiClick::Stats ? touch::Feel::Click : touch::Feel::Tick);
    }
}

int ClientSession::touch_bound_skill(int slot, bool other) const {
    const bool alternate = touch_input.alternate != other;
    const auto found = touch_sheets.find(sheet_key(character.name));
    if (slot == touch::kAttackBind) {
        if (found == touch_sheets.end()) return skill_known(character.name, 0) ? 0 : std::max(0, int(character.header.left_skill));
        return touch::trigger_binding(found->second, alternate,
            skill_known(character.name, 0) ? 0 : std::max(0, int(character.header.left_skill)));
    }
    if (slot < 0 || slot >= touch::kSkillButtons || found == touch_sheets.end()) return skillpad::kEmpty;
    return found->second.slot(alternate, slot);
}

Scene::InvLayout ClientSession::touch_inv_layout() const {
    const int cls = std::max(character.character_class, 0);
    if (!scene) return {};
    return scene->layouts().inv_layout[std::size_t(cls)];
}

/**
 * Load the named character touch assignments independently of controller positions. Remove the
 * cached sheet if its sidecar cannot be opened.
 */
void ClientSession::load_touch_sheet(const std::string& name) {
    if (key_dir.empty() || name.empty()) return;
    std::ifstream file(key_dir / (name + ".touchskills"));
    if (file) touch_sheets[sheet_key(name)] = skillpad::read(std::string{ std::istreambuf_iterator<char>(file), {} });
    else touch_sheets.erase(sheet_key(name));
}

/**
 * Persist a cached touch sheet through a checked temporary file and rename. Leave the original
 * destination in place on a failed write and report the failure.
 */
bool ClientSession::save_touch_sheet(const std::string& name, const skillpad::Sheet& sheet) const {
    if (name.empty()) return false;
    if (key_dir.empty()) return true;
    const auto path = key_dir / (name + ".touchskills");
    auto temporary = path; temporary += ".tmp";
    std::ofstream file(temporary);
    if (!file) { d2d::log::warn("Touch assignments could not be written"); return false; }
    file << skillpad::write(sheet);
    file.close();
    std::error_code error;
    if (file) std::filesystem::rename(temporary, path, error);
    if (!file || error) {
        d2d::log::warn("Touch assignments could not be written");
        std::filesystem::remove(temporary, error);
        return false;
    }
    return true;
}

/**
 * Resolve a controller/touch skill preview for the selected owner without issuing a command. Manual
 * aim uses screen drag distance; self casts, eligible corpses and Teleport each apply their own
 * target policy.
 */

/**
 * Dispatch a committed skill preview after rechecking availability and player state. Panel
 * shortcuts open UI, portal bindings use a carried tome or loose scroll, and auras update the selected hand rather
 * than attacking a target.
 */
void ClientSession::cast_resolved(PadPlayer& player_pad, const touch::Target& target) {
    if (target.valid && skillpad::panel_index(target.skill) >= 0) {
        const std::array panels{ &char_open, &inv_open, &tree_open, &automap.open, &quest_log.open };
        const std::array clicks{ touch::UiClick::Stats, touch::UiClick::Inventory, touch::UiClick::Skills, touch::UiClick::Map, touch::UiClick::Quest };
        const auto index = std::size_t(skillpad::panel_index(target.skill));
        const bool was_open = *panels[index];
        open_assigned_panel(int(index));
        if (was_open != *panels[index]) touch_play_ui_click(clicks[index], *panels[index]);
        touch_input.clear_buttons();                         // the stick goes on
        return;
    }
    if (!target.valid || view.dead) return;
    if (target.skill == skillpad::kInteract) {
        const auto pick = pad_pick(player_pad, view.player, true, {}, false);
        if (pick.kind == PadPick::kItem) {
            send(cmd::Pickup{ pick.id });
        } else if (pick.kind == PadPick::kThing) send(cmd::Interact{ pick.id });
        else if (pick.kind == PadPick::kWarp) send(cmd::Move{ pick.x, pick.y, true });
        return;
    }
    if (!scene || !skill_known(character.name, target.skill)) return;
    const auto* info = scene->skills.get(target.skill);
    if (!info) return;
    if (skillpad::portal_name(info->name)) {
        if (const int item = portal_tome(character.name); item >= 0) send(cmd::UseItem{ item });
        return;
    }
    if (info->aura) {
        const auto* current = scene->skills.get(skillbar.right);
        const auto choice = skillpad::aura_choice(view.aura, target.skill, skillbar.right, current && current->aura, player_pad.aura_return);
        player_pad.aura_return = choice.remembered;
        skillbar.choose(false, { choice.next, -1 });
        if (net_game) net_game->hand(choice.next, false);
        send(cmd::SelectSkill{ choice.next, false });
    } else {
        const auto cast = touch_stationary(target.skill) ? touch::caster_target(target.skill, view.player.x, view.player.y) : target;
        auto command = skillpad::direct_cast(cast.skill, cast.x, cast.y, cast.unit, cast.left);
        // At an enemy it's as a controller's: the stick's walk isn't the attack's button held, and lets go of it.
        // At a spot it isn't: Charge and Leap Attack there wait for the host's option.
        command.pad = cast.unit >= 0;
        send(command);
    }
}

/** Whether an NPC's item panel or a trade takes a finger let go there: a drag, only onto a place for the item. */
bool ClientSession::touch_panel_takes(float x, float y) const {
    const int at_x = int(x), at_y = int(y), from_x = int(touch_from_x), from_y = int(touch_from_y);
    if (use_item.open()) {
        if (use_item::in_slot(at_x, at_y)) return !use_item.placed() || use_item::in_slot(from_x, from_y);
        const int button = use_item::button_at(at_x, at_y);
        return button >= 0 && button == use_item::button_at(from_x, from_y);
    }
    if (!net_game || net_game->trade.state == 0) return false;
    const auto click = trade_click(*scene, net_game->trade.state, at_x, at_y);
    return click == TradeClick::kOurGrid || (click != TradeClick::kNone && click == trade_click(*scene, net_game->trade.state, from_x, from_y));
}

/** The round buttons from panel to panel: beside the game's own ones alone, on a screen without room for the thumbs' pages. */
bool ClientSession::touch_chips_up() const {
    return touch_hides_classic_hud() && store.npc < 0 && npc_menu.npc < 0 && speech.npc < 0 && !game_menu.open && !use_item.open() && !(net_game && net_game->trade.state != 0) && (inv_open || tree_open || char_open || quest_log.open);
}

/**
 * Route a logical touch event to assignment, inventory/panel interaction or field gestures. Return
 * true for consumed events; field gestures retain separate movement and skill ownership.
 */
bool ClientSession::touch_death_shown() const {
    return have_world && view.pmode == d2d::game::kModeDD && (!view.ghost || view.all_dead) && !game_menu.open && !chat_typing;
}

bool ClientSession::touch_event(std::int64_t finger, touch::Phase phase, float x, float y) {
    if (!touch_enabled) return false;
    if (touch_input.event_ms != 0) wall_ms = touch_input.event_ms;   // the last frame's until now: a slow one made a tap look long, or a touch a hold
    if (loot_chooser.open) {
        if (!loot_chooser.touch || !pad_field() || view.dead) { loot_chooser.clear(); return true; }
        if (phase != touch::Phase::Down || touch::past_rim(loot_chooser.wheel.whole(), x, y) < 0.f) {
            const auto there = [&](std::size_t index) {      // on the ground, and not already on the hero's way
                if (index >= loot_chooser.choices.size()) return false;
                const int id = loot_chooser.choices[index].id;
                return id != touch_takes_now && !std::ranges::contains(touch_takes, id) && std::ranges::contains(view.ground, id, &Loot::GroundItem::id);
            };
            const bool slid = loot_chooser.wheel.sliding();
            touch_loot(loot_chooser.wheel.event(finger, phase, x, y, there), slid);
            return true;
        }
        loot_chooser.clear();                                // beside it: a control works at once, the ground only shuts it
        if (!touch::chrome_hit(x, y)) return true;
    }
    if (touch_cancelled_item_finger == finger) {
        if (phase == touch::Phase::Down) touch_cancelled_item_finger = -1;
        else {
            if (phase == touch::Phase::Up || phase == touch::Phase::Cancel) {
                touch_cancelled_item_finger = -1; touch_fingers = std::max(0, touch_fingers - 1);
            }
            return true;
        }
    }
    if (phase == touch::Phase::Down) ++touch_fingers;
    else if (phase == touch::Phase::Up || phase == touch::Phase::Cancel)
        touch_fingers = std::max(0, touch_fingers - 1);
    if ((touch_stock.tab >= 0 && touch_stock.index(store) < 0) || (touch_sell_vendor >= 0 && (touch_sell_vendor != store.npc || touch_sell_tab != store.tab || store.gamble))) {
        cancel_touch_item(); return true;
    }
    // A path that returns early still lets go of this finger.
    struct ReleaseAtEnd {
        touch::Input& input;
        std::int64_t finger;
        touch::Phase phase;
        ~ReleaseAtEnd() { if (phase == touch::Phase::Up || phase == touch::Phase::Cancel) input.release_finger(finger); }
    } release{ touch_input, finger, phase };
    if (touch_death_shown()) {                               // only Continue goes on; a finger from before it is only let go of
        if (touch_death.event(finger, phase, wall_ms, touch::death_button().contains(x, y))) {
            touch_feel(touch::Feel::Click);
            send(cmd::Resurrect{});
        }
        if (phase == touch::Phase::Down || phase == touch::Phase::Move) return true;
    }
    touch_update_layout();
    if (controls.open && scene && touch_controls_event(finger, phase, x, y)) return true;
    if (touch_helping()) return touch_help_event(finger, phase, x, y);
    if (touch_arranging) return touch_arrange_event(finger, phase, x, y);
    if (touch_quick_chat()) return touch_chat_event(finger, phase, x, y);
    if (touch_talks()) {                                     // over whatever page is up, as it's drawn: a shop's, a purchase refused
        touch_bag.press.clear();
        touch_bag.down = {};
        return touch_talk_event(finger, phase, x, y);
    }
    if (touch_trade_ask_event(finger, phase, x, y)) return true;
    if (touch_beside_event(finger, phase, x, y)) return true;
    if (touch_bag_up()) return touch_bag_event(finger, phase, x, y);
    if (touch_page() != touch::Page::None) return touch_page_event(finger, phase, x, y);
    if (touch_list.open) return touch_list_event(finger, phase, x, y);
    const touch::Layout chrome = touch::layout_boxes();
    // What a new touch lands on outside the fight: the chips, Back and Map.
    const bool down = phase == touch::Phase::Down, field = pad_field();
    int button = -1;
    if (down && !field && (touch_chips_up() || touch_bind != TouchBindPhase::Off || touch_assign != skillpad::kUnset)) button = touch::chip_at(chrome, x, y);
    if (down && button < 0)
        for (const int corner : { int(touch::kMenu), int(touch::kMap) })
            if (touch::past_rim(chrome[corner], x, y) < touch::kButtonReach) button = corner;
    if (button >= 0) {
        if (button != touch::kMap) cancel_touch_item();
        touch_input.feedback.pulse(std::size_t(button), touch::FeedbackKind::Accepted, wall_ms);
    }
    if (touch_hides_classic_hud() && touch_shows_field_controls() && !view.dead && !loot_chooser.open
        && touch_bind == TouchBindPhase::Off && touch_assign == skillpad::kUnset && touch_effect_event(finger, phase, x, y)) return true;
    if (field) touch_interact_pick = pad_pick(touch_player, view.player, true, {}, false);
    if (speech.npc >= 0 || npc_menu.npc >= 0) {
        if (button == touch::kMap && !touch_speaks()) { touch_toggle_map(); return true; }
        if (button == touch::kMenu) {
            touch_input.clear();
            touch_item_finger = -1;
            touch_play_ui_click(touch::UiClick::Back);
            focus_keys.push_back(SDLK_ESCAPE);
            return true;
        }
        return false;
    }
    if (button == touch::kChipBind) {
        if (touch_bind != TouchBindPhase::Off) {
            touch_input.clear(); touch_item_finger = -1; touch_ground_finger = -1;
            touch_close_bind();
        } else if (touch::skill_list().row.width > 3 * touch::skill_list().step) touch_open_list(skillpad::kUnset);
        else touch_open_bind();
        touch_play_ui_click(touch::UiClick::Bind, touch_bind != TouchBindPhase::Off);
        return true;
    }
    const bool on_quest_track = down && chrome.quest_track.contains(x, y) && touch_hides_classic_hud() && field && touch_quests_shown();
    if (touch_bind == TouchBindPhase::Off && touch_assign == skillpad::kUnset) {
        using touch::Page;
        const Page page = button == touch::kChipQuest || on_quest_track ? Page::Quests : button == touch::kChipBag ? Page::Bag : field && button == touch::kMenu ? touch_last_page
                        : button == touch::kChipSkills ? Page::Skills : button == touch::kChipStats ? Page::Stats : Page::None;
        if (page != Page::None) {
            touch_sheet = {};
            if (page == Page::Bag && inv_open) touch_shut_pages();   // the game's own inventory, on a screen without room for the thumbs'
            else touch_open_page(page);
            return true;
        }
    }
    if (button == touch::kMenu) {
        touch_input.clear(); touch_item_finger = -1; touch_ground_finger = -1;
        if (touch_bind != TouchBindPhase::Off) { touch_close_bind(); return true; }
        if (touch_assign != skillpad::kUnset) { touch_assign = skillpad::kUnset; tree_open = touch_assignment_from_tree; touch_assignment_from_tree = false; return true; }
        touch_play_ui_click(touch::UiClick::Back);
        focus_keys.push_back(SDLK_ESCAPE);
        return true;
    }
    if (touch_bind != TouchBindPhase::Off && down && touch::past_rim(chrome[touch::kPage], x, y) < 0) {
        touch_input.alternate = !touch_input.alternate;
        touch_input.alternate_once = false;
        touch_play_ui_click(touch::UiClick::BindSet, touch_input.alternate);
        return true;
    }
    if (touch_bind == TouchBindPhase::PickSkill) {
        touch::BindingPicker touch_binding{ touch_bind_wheel_page, touch_bind_wheel_at, touch_bind_finger,
            touch_bind_hit, std::hypot(touch_bind_origin_x, touch_bind_origin_y) <= skillpad::kBindWheelHub };
        struct SaveBinding {
            touch::BindingPicker& binding;
            int& page;
            int& selected;
            std::int64_t& finger;
            bool& hit;
            ~SaveBinding() { page = binding.page; selected = binding.selected; finger = binding.finger; hit = binding.hit; }
        } save_binding{ touch_binding, touch_bind_wheel_page, touch_bind_wheel_at, touch_bind_finger, touch_bind_hit };
        const float wheel_cx = touch::to_viewport_x(380.f), wheel_cy = 270.f;
        const int count = int(touch_bind_ids.size());
        const auto track_wheel = [&](float point_x, float point_y) {
            touch_binding.track(point_x - wheel_cx, point_y - wheel_cy, count);
        };
        if (phase == touch::Phase::Down && touch::BindingPicker::pages(count) > 1
            && (touch::translate_legacy_box(touch::kBindingPrevious).contains(x, y) || touch::translate_legacy_box(touch::kBindingNext).contains(x, y))) {
            touch_binding.turn(count, touch::translate_legacy_box(touch::kBindingPrevious).contains(x, y) ? -1 : 1);
            touch_play_ui_click(touch::UiClick::WheelPage, touch_binding.page);
            touch_feedback = "Tap or drag a skill; choose Prev/Next for more";
            return true;
        }
        if (phase == touch::Phase::Down) {
            const int slot = touch::bind_slot_at(chrome, x, y);
            if (slot >= 0) {
                if (slot != touch_bind_slot) touch_play_ui_click(touch::UiClick::Destination, slot);
                touch_bind_slot = slot;
                touch_binding = {};
                touch_rebuild_bind_wheel();
                touch_feedback = "Drag or tap a skill on the wheel";
                return true;
            }
            touch_bind_origin_x = x - wheel_cx; touch_bind_origin_y = y - wheel_cy;
            touch_binding.begin(finger, touch_bind_origin_x, touch_bind_origin_y);
            track_wheel(x, y);
            return true;
        }
        if (finger == touch_binding.finger) {
            if (phase == touch::Phase::Cancel) { touch_binding.clear_press(); return true; }
            if (phase == touch::Phase::Move) track_wheel(x, y);
            if (phase == touch::Phase::Up && touch_bind_slot >= 0) {
                track_wheel(x, y);
                if (touch_binding.hit && count > 0) {
                    const int index = std::clamp(touch_binding.selected, 0, count - 1);
                    if (!touch_apply_bind(touch_bind_slot, touch_bind_ids[std::size_t(index)])) { touch_binding.clear_press(); return true; }
                    touch_bind = TouchBindPhase::PickSlot;
                    touch_binding.clear_press();
                    touch_feedback = "Tap another button, I/II, or Done";
                }
                touch_binding.clear_press();
            }
            return true;
        }
        return true;
    }
    if (touch_bind == TouchBindPhase::PickSlot) {
        if (phase == touch::Phase::Down) {
            const int slot = touch::bind_slot_at(chrome, x, y);
            if (slot >= 0) {
                if (slot != touch_bind_slot) touch_play_ui_click(touch::UiClick::Destination, slot);
                touch_bind_slot = slot;
                touch_rebuild_bind_wheel();
                touch_bind = TouchBindPhase::PickSkill;
                touch_feedback = "Drag or tap a skill on the wheel";
                return true;
            }
        }
        return true;
    }
    if (touch_assign != skillpad::kUnset) {
        if (button == touch::kChipBag) { touch_assign = skillpad::kInventory; return true; }
        touch_input.event(finger, phase, x, y, {}, false, true);
        if (touch_input.destination >= 0) {
            if (!touch_apply_bind(touch_input.destination, touch_assign)) { touch_input.destination = -1; return true; }
            const auto* info = scene ? scene->skills.get(touch_assign) : nullptr;
            const std::string name = info ? info->name : std::string(skillpad::action_label(touch_assign, true));
            touch_feedback = (touch_input.destination == touch::kAttackBind ? std::string("Attack")
                               : std::to_string(touch_input.destination + 1)) + " . " + name;
            touch_input.destination = -1;
        }
        return true;
    }
    if (!pad_field()) {
        x = touch::to_legacy_x(x);
        touch_input.clear();
        const auto follow_pointer = [&](bool press, bool lifted) {
            if (touch_pointer.press && touch_pointer.release) return;   // a whole click the frame hasn't come to yet
            touch_pointer.active = !lifted;
            touch_pointer.press = press;
            touch_pointer.release = lifted;
            touch_pointer.x = x;
            touch_pointer.y = y;
        };
        const auto close_item_track = [&] {
            close_touch_item();
        };
        const auto place_held_at = [&](float point_x, float point_y) {
            if (!scene || !held) return;
            const auto [item_w, item_h] = d2d::rules::item_size(scene->rules, held->code);
            OpenPanels open{ inv_open, stash_open, cube_open, belt_open, character.expansion };
            auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                             open, int(point_x), int(point_y));
            if (!click.consumed) {
                float snapped_x = point_x, snapped_y = point_y;
                const auto try_grid = [&](const Scene::InvLayout& layout) {
                    touch::SnapGrid grid{ float(layout.grid_x), float(layout.grid_y), float(layout.box_w), float(layout.box_h),
                                          layout.cols, layout.rows, item_w, item_h };
                    int col = 0, row = 0;
                    if (!touch::snap_grid_cell(grid, point_x, point_y, col, row)) return false;
                    const auto snapped = touch::snap_grid_point(grid, col, row);
                    snapped_x = snapped.first; snapped_y = snapped.second;
                    return true;
                };
                bool snapped = false;
                if (inv_open) snapped = try_grid(touch_inv_layout());
                if (!snapped && cube_open) snapped = try_grid(scene->layouts().cube_layout);
                if (!snapped && stash_open) snapped = try_grid(scene->layouts().stash_layout[character.expansion ? 1 : 0]);
                if (!snapped && inv_open) {
                    const auto& inv = touch_inv_layout();
                    float best = 48.f;
                    int best_slot = -1;
                    for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
                        const auto& rect = inv.slots[std::size_t(slot)];
                        if (rect[2] <= 0) continue;
                        const float centre_x = float(rect[0]) + float(rect[2]) * .5f, centre_y = float(rect[1]) + float(rect[3]) * .5f;
                        const float dist = std::hypot(point_x - centre_x, point_y - centre_y);
                        if (dist < best) { best = dist; best_slot = slot; }
                    }
                    if (best_slot >= 0) {
                        const auto& rect = inv.slots[std::size_t(best_slot)];
                        snapped_x = float(rect[0]) + float(rect[2]) * .5f;
                        snapped_y = float(rect[1]) + float(rect[3]) * .5f;
                        snapped = true;
                    }
                }
                if (snapped)
                    click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                open, int(snapped_x), int(snapped_y));
            }
            if (click.cmd && !std::holds_alternative<cmd::ToCursor>(*click.cmd)) send(*click.cmd);
            else if (!click.consumed) {
                // Onto the ground only from over the game itself: what's let go on a panel stays in the hand.
                const auto& bag = touch_inv_layout();
                const bool on_bag = inv_open && point_x >= float(bag.panel_x) && point_x < float(bag.panel_x + 320) && point_y >= float(bag.panel_y) && point_y < float(bag.panel_y + 432);
                const bool on_left = (char_open || stash_open || cube_open || store.npc >= 0 || waypoint.open || quest_log.open || hireling.open)
                    && point_x >= float(panel_dx()) && point_x < float(panel_dx() + 320) && point_y >= float(panel_dy()) && point_y < float(panel_dy() + 432);
                if (!on_bag && !on_left && !use_item.open() && !(net_game && net_game->trade.state != 0)) send(cmd::Drop{ held->id });
            }
        };
        const auto run_sheet_action = [&](touch::ItemAction action) {
            if (action == touch::ItemAction::Use && touch_item >= 0) {
                const auto found = std::ranges::find(character.items, touch_item, &d2d::d2s::Item::id);
                if (found == character.items.end()) return;
                const auto used = item_use(*found);
                if (used.kind == ItemUseKind::Identify) identify_with = found->id;
                else if (used.kind != ItemUseKind::None) send(cmd::UseItem{ found->id });
            }
        };
        if (touch_sheet.open) {
            touch::ItemAction trade_action;
            if (touch_sheet.trade_event(finger, phase, x, y, trade_action)) {
                if (trade_action != touch::ItemAction::None) {
                    touch_trade(trade_action); touch_sheet = {}; close_item_track();
                }
                return true;
            }
            if (phase == touch::Phase::Down) {
                const auto hit = touch_sheet.hit(x, y);
                if (hit == touch::ItemAction::Cancel || hit == touch::ItemAction::None) {
                    if (hit == touch::ItemAction::Cancel || !touch_sheet.contains(x, y)) {
                        if (touch_sheet.identifying_target) touch_identify_target = -1;
                        else close_item_track();
                        touch_sheet = {};
                    }
                    return true;
                }
                if (hit == touch::ItemAction::Confirm) {
                    if (touch_sheet.identifying_target) {
                        if (identify_with >= 0 && touch_identify_target >= 0)
                            send(cmd::IdentifyWith{ identify_with, touch_identify_target });
                        identify_with = -1; touch_identify_target = -1;
                        touch_sheet = {};
                        return true;
                    }
                    if (touch_sheet.chosen != touch::ItemAction::None) {
                        run_sheet_action(touch_sheet.chosen);
                        touch_sheet = {};
                        close_item_track();
                    }
                    return true;
                }
                if (hit == touch_sheet.chosen && touch_sheet.confirming) {
                    run_sheet_action(hit);
                    touch_sheet = {};
                    close_item_track();
                    return true;
                }
                touch_sheet.chosen = hit;
                touch_sheet.confirming = true;
                touch_item_hint = "Tap Confirm";
                return true;
            }
            return phase != touch::Phase::Move;
        }
        if (touch_item_finger != -1 && finger != touch_item_finger) return true;
        if (touch_sold && finger == touch_item_finger) {
            if (phase == touch::Phase::Up || phase == touch::Phase::Cancel) close_item_track();
            return true;
        }
        if (phase == touch::Phase::Down) { touch_from_x = x; touch_from_y = y; }
        if (held) {
            if (touch_item_finger != -1 && finger != touch_item_finger && phase != touch::Phase::Cancel)
                return true;
            if (phase == touch::Phase::Cancel) {
                if (touch_item_finger != -1 && finger != touch_item_finger) return true;
                cancel_touch_item();
                touch_pointer = {};
                return true;
            }
            follow_pointer(false, false);
            if (phase == touch::Phase::Up && touch_panel_takes(x, y)) {
                close_item_track();
                use_item.press_ms = now_ms - use_item::kPressGapMs;   // a quick drag there isn't a double press
                follow_pointer(true, true);                  // its own click: the slot, the tick, an offer
                touch_pointer.active = false;
                return true;
            }
            if (phase == touch::Phase::Up && use_item.placed()) {
                // Dragged out of the slot: taken back, then put where it's let go. Else the slot keeps it.
                if (use_item::in_slot(int(touch_from_x), int(touch_from_y)) && use_item.state == use_item::State::kPlaced) {
                    use_item.state = use_item::State::kOpen;
                    use_item.item = -1;
                    place_held_at(x, y);
                }
                close_item_track();
                return true;
            }
            if (phase == touch::Phase::Up) {
                if (touch_item_drag && touch_sell_vendor >= 0) {
                    const auto drop = touch_bag_drop(x, y);
                    if (drop == touch::BagDrop::Sell) touch_trade(touch::ItemAction::Sell);
                    else if (drop == touch::BagDrop::Inventory) place_held_at(x, y);
                } else place_held_at(x, y);
                close_item_track();
                touch_pointer = {};
            }
            return true;
        }
        if (phase == touch::Phase::Cancel && finger == touch_item_finger) {
            cancel_touch_item();
            touch_pointer = {};
            return true;
        }
        if (finger == touch_item_finger && (phase == touch::Phase::Move || phase == touch::Phase::Up)) {
            if (!touch_item_drag && touch::item_dragged(touch_item_x, touch_item_y, x, y) && scene) {
                touch_item_drag = true;
                touch_hold.clear();
                const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                       { inv_open, stash_open, cube_open, belt_open, character.expansion },
                                                       int(touch_item_x), int(touch_item_y));
                if (touch_stock.tab < 0 && click.cmd) send(*click.cmd);
                follow_pointer(false, false);
            }
            if (touch_item_drag) {
                follow_pointer(false, false);
                if (phase == touch::Phase::Up) {
                    if (touch_stock.tab >= 0) {
                        if (touch_trade_drop().contains(x, y)) touch_trade(touch::ItemAction::Buy);
                    } else if (touch_sell_vendor >= 0) {
                        const auto drop = touch_bag_drop(x, y);
                        if (drop == touch::BagDrop::Sell) touch_trade(touch::ItemAction::Sell);
                        else if (drop == touch::BagDrop::Inventory) place_held_at(x, y);
                    } else place_held_at(x, y);
                    close_item_track();
                    touch_pointer = {};
                }
                return true;
            }
            if (phase == touch::Phase::Move) return true;
            const auto* bag_item = touch_bag_item();
            const auto action = bag_item ? item_use(*bag_item) : ItemUse{};
            const bool can_use = bag_item && !action.label.empty() && action.kind != ItemUseKind::None;
            const bool can_sell = touch_sell_vendor == store.npc && touch_can_sell(bag_item);
            const bool can_buy = touch_stock.index(store) >= 0;
            touch_item_finger = -1;
            touch_hold.clear();
            touch_sheet = touch::make_item_sheet(can_use, can_sell, can_buy);
            if (!touch_sheet.open) {
                close_item_track();
                return true;
            }
            touch_item_hint = can_use && can_sell ? "Use then Confirm, or release Sell"
                : can_sell || can_buy ? "Release on Buy / Sell" : "Tap an action, then Confirm";
            return true;
        }
        if (phase == touch::Phase::Down && scene && identify_with >= 0 && !held) {
            const auto* item = bag_at(int(x), int(y));
            if (item && item->id != identify_with && !item->identified) {
                touch_identify_target = item->id;
                touch_sheet = touch::make_confirm_sheet();
                touch_item_hint = "Confirm to identify";
            }
            return true;
        }
        if (phase == touch::Phase::Down && scene && identify_with < 0 && !held) {
            const int stock_index = store.npc >= 0 ? store_item_at(*scene, store, int(x), int(y), touch_store_panel_x()) : -1;
            const auto* item = stock_index < 0 ? bag_at(int(x), int(y)) : nullptr;
            const auto action = item ? item_use(*item) : ItemUse{};
            const bool can_sell = touch_can_sell(item);
            if (stock_index >= 0 || (item && (!action.label.empty() || can_sell))) {
                touch_stock = StoreSelection::capture(store, stock_index);
                touch_sell_vendor = can_sell ? store.npc : -1;
                touch_sell_tab = can_sell ? store.tab : -1;
                touch_item_finger = finger; touch_item = item ? item->id : -1;
                touch_item_start = wall_ms; touch_sold = false; touch_item_drag = false;
                touch_hold.clear();
                touch_hold_edge = true;
                touch_item_x = x; touch_item_y = y;
                touch_item_hint = touch_stock.tab >= 0 ? "Tap to buy, drag into inventory to buy" : std::string(action.label);
                if (can_sell) touch_item_hint = "Drag within inventory to move, into vendor grid to sell";
                return true;
            }
        }
        if (button == touch::kMap) { touch_toggle_map(); return true; }
        return false; // other panels use their ordinary pointer input
    }
    return touch_field_event(finger, phase, x, y);
}

void ClientSession::drive_touch_hold(float seconds) {
    touch_hold_fraction = 0.f;
    if (!touch_enabled || touch_item_finger == -1 || touch_sold || !scene || touch_sheet.open || touch_item_drag) {
        if (touch_item_finger == -1) { touch_hold.clear(); touch_hold_edge = false; }
        return;
    }
    const auto found = std::ranges::find(character.items, touch_item, &d2d::d2s::Item::id);
    const d2d::d2s::Item* item = found != character.items.end() ? &*found : nullptr;
    if (!item) return;
    PadHoldQuery query;
    query.shop = store.npc >= 0;
    query.gamble = store.gamble;
    query.identify = identify_with >= 0;
    query.imbue = use_item.open();
    query.hand_empty = !held;
    query.bag = true;
    query.store_mode = store.mode;
    if (world.game_data) {
        query.sellable = touch_sell_vendor == store.npc && touch_can_sell(item);
        query.potion = potion_code(item->code) || scene->rules.potions.contains(item->code);
        const int save_cls = std::max(character.character_class, 0);
        const int level_needed = d2d::game::required_level(*world.game_data, *item, save_cls);
        const auto worn_by = d2d::game::wearer(*world.game_data, save_cls, character.items, character.stats);
        query.equippable = d2d::rules::bag_equip_slot(scene->rules, character.items, held, item->id, worn_by, level_needed) >= 0;
    }
    query.equippable = pad_hold_can_equip(net_game != nullptr, query.equippable);
    const PadHoldKind kind = pad_hold_kind(query);
    if (kind == PadHoldKind::Sell) touch_hold.delay = pad::kHoldSellSeconds;
    else if (kind == PadHoldKind::Equip) touch_hold.delay = pad::kHoldEquipSeconds;
    else touch_hold.delay = pad::kHoldFillSeconds;
    const bool eligible = kind != PadHoldKind::None && inv_open;
    const bool edge = std::exchange(touch_hold_edge, false);
    const hold_confirm::Step step = touch_hold.step(edge, true, eligible, item->id, int(kind), seconds);
    if (touch_hold.armed && !touch_hold.cancelled) touch_hold_fraction = touch_hold.fraction();
    if (step != hold_confirm::Step::Act) return;
    if (kind == PadHoldKind::Sell) { touch_sold = touch_trade(touch::ItemAction::Sell); }
    else if (kind == PadHoldKind::Equip) send(cmd::EquipFromBag{ item->id });
    else if (kind == PadHoldKind::Fill || kind == PadHoldKind::FillOne) {
        auto trial = character.items;
        const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
        std::vector<int> moved;
        const auto try_item = [&](int carried_id) {
            if (d2d::rules::auto_belt(scene->rules, trial, carried_id, boxes)) moved.push_back(carried_id);
        };
        const auto is_potion = [&](std::string_view code) {
            return potion_code(code) || scene->rules.potions.contains(std::string(code));
        };
        try_item(item->id);
        if (kind == PadHoldKind::Fill)
            for (const auto& carried : character.items)
                if (carried.id != item->id && is_potion(carried.code)) try_item(carried.id);
        for (const int carried_id : moved) send(cmd::AutoBelt{ carried_id });
    }
    touch_sold = kind == PadHoldKind::Sell;
}

/**
 * Consume touch state into movement, attack, belt, item-sale and committed skill commands.
 * Invalidate gestures when field input loses ownership, and require a fresh attack press before
 * pickup.
 */
void ClientSession::drive_touch() {
    if (!touch_enabled) return;
    // Tracked whoever is last: a panel a key opened must not eat the next finger's gesture.
    const int panel_state = (store.npc >= 0 ? store.npc + 2 : 0) + (inv_open ? 1000 : 0) + (tree_open ? 2000 : 0) +
                            (char_open ? 4000 : 0) + (game_menu.open ? 8000 : 0) + (skillbar.picking ? 16000 : 0)
                            + (store.npc >= 0 ? store.tab * 32768 + int(store.gamble) * 131072 : 0);
    if (panel_state != touch_panel_state) {
        cancel_touch_item();
        if (!tree_open) touch_learn_skill = -1;
        touch_panel_state = panel_state;
    }
    const int effect_level = level ? level->id : -1;
    if (!touch_shows_field_controls() || view.dead || effect_level != touch_effect_level || loot_chooser.open) {
        touch_effect.cancel();
        touch_get_hold.clear();
    }
    if (touch_effect.modal) {
        const auto* selected = touch_effect.current(view.effects);
        if (!selected || !selected->dismissible) touch_effect.cancel();
    }
    touch_effect_level = effect_level;
    if (!pad_field() || last_device != touch::LastDevice::Touch || view.dead) touch_get_hold.clear();
    if (!touch_talks()) { touch_menu_finger = -1; touch_menu_down = -2; }
    if (!touch_talks() || !touch_offer(touch_hire)) touch_hire = -1;
    if (party.open) touch_rows = std::clamp(touch_rows, 0, std::max(0, int(party_rows().size()) - touch::kMembers));
    game_menu.by_touch = touch::touch_interface_visible(touch_enabled, last_device);
    if (touch_death.frame(touch_death_shown(), wall_ms)) {
        if (use_item.open()) close_use_item();               // its item is with the body
        touch_shut_pages();
    }
    if (last_device != touch::LastDevice::Touch) {
        cancel_touch_item();
        touch_bag = {};
        touch_arranging = touch_more = touch_list.open = false;
        touch_press = {};
        touch_game.clear();
        touch_page_ask = PageAsk::None;
        touch_cancel_skill_chase(); touch_stop_skill_chase(false);
        touch_skill_hold.clear(); touch_teleport.clear();
        touch_input.clear();
        if (std::exchange(touch_player.gait.eased, false)) send(cmd::Run{ true });   // a slight push no longer has the hero walk
        return;
    }
    drive_touch_upkeep();
    if (loot_chooser.open && loot_chooser.touch)             // those taken, or left behind, go from the wheel
        loot_chooser.keep([&](int id) {
            const auto found = std::ranges::find(view.ground, id, &Loot::GroundItem::id);
            return found != view.ground.end() && std::hypot(found->x - view.player.x, found->y - view.player.y) < 2 * 3.5f;
        });
    drive_touch_takes();
    if (!help.open) touch_help = {};
    drive_touch_trade();
    drive_touch_bag();
    if (game_menu.open || view.dead) touch_arranging = false;
    if (const auto page = touch_page(); page != touch::Page::None && page != touch::Page::Bag && left_panel_open() && store.npc < 0)
        tree_open = char_open = quest_log.open = touch_more = touch_list.open = false;                      // a waypoint, say, has the screen
    drive_touch_list();
    const auto page = touch_page();
    if (page == touch::Page::None) {
        touch_more = false;
        if (!touch_arranging && !touch_quick_chat() && !touch_prompt().window.window.shown()) touch_press = {};   // those two use it as well
        touch_game.clear();
        if (!touch_exit) touch_page_ask = PageAsk::None;
    } else {                                                 // one at a time: keys may have opened several
        const bool more = page == touch::Page::More;
        if (page != touch::Page::Skills) tree_open = false;
        if (page != touch::Page::Stats) char_open = false;
        if (page != touch::Page::Quests) quest_log.open = false;
        if (page != touch::Page::Bag || stash_open || cube_open || store.npc >= 0) hireling.open = false;
        if (page == touch::Page::Waypoint || page == touch::Page::Party) inv_open = stash_open = cube_open = false;
        touch_more = more;
    }
    const bool beside_page = page != touch::Page::None && (!left_panel_open() || touch_side().shown()) && store.npc < 0 && !touch_trading() && !loot_chooser.open && !touch_effect.modal;   // the stick works beside it
    if (pad_field() && !view.dead && !touch_effect.modal && touch_get_inside
        && touch_get_hold.finger != -1 && !touch_get_hold.activated && touch_get_hold.update(wall_ms))
        open_loot_chooser(touch_player, view.player, true);
    if ((!pad_field() && !beside_page) || view.dead || loot_chooser.open || touch_effect.modal) {
        touch_cancel_skill_chase();
        if (!view.dead) touch_stop_skill_chase(false);
        else touch_stop_chase = false;
        touch_skill_hold.clear(); touch_teleport.clear();
        const Send stop = [this](const Command& command) { send(command); };
        pad_walk(touch_player, view.player, view.running, view.dead, false, stop);
        touch::cancel_modal_gestures(touch_effect.modal, touch_input, touch_get_hold, touch_skill_hold, touch_ground_finger);
        if (touch_effect.modal) touch_get_inside = false;
        touch_input.clear();
        return;
    }
    const bool fan = touch_input.globe_press.fan_open();
    touch_input.globe_press.update(wall_ms);
    if (!fan && touch_input.globe_press.fan_open()) touch_feel(touch::Feel::Click);
    const Send out = [this](const Command& command) { send(command); };
    if (!touch_input.move_held()) touch_input.move_x = touch_input.move_y = 0;
    const float move_len = std::hypot(touch_input.move_x, touch_input.move_y);
    // The stick clearly over has the hero, whatever is held; a nudge of it doesn't stop a held attack.
    const bool pushed = touch_input.judge_push();
    touch_player.move = { touch_input.move_x, touch_input.move_y, touch_input.move_held() && move_len > 0.f && (pushed || !touch_hold_strikes()) };
    touch_player.move.tilt = touch_input.tilt;               // with running on, a slight push walks
    if (touch_player.move.active) {
        const auto face = pad::world_step(touch_input.move_x, touch_input.move_y, kIsoW, kIsoH, 1.f);
        touch_player.face_x = face.x; touch_player.face_y = face.y;
    }
    if (touch_input.run_toggle)
        if (const auto run = touch_player.gait.toggle(view.running)) send(cmd::Run{ *run });
    if (touch_input.aiming && touch_skill_hold.release_casts()) touch_refresh_skill_aim();
    if (!touch_input.owns_skill(touch_skill_hold.finger)) {
        touch_cancel_skill_chase(); touch_skill_hold.clear();
    }
    if (pushed && touch_blow_until == 0) touch_cancel_skill_chase();
    touch_stop_skill_chase(touch_player.move.active);
    touch_walk(out);
    if (beside_page) {
        touch_input.casts.clear();
        touch_interact_pick = touch_beside() ? pad_pick(touch_player, view.player, true, {}, false) : PadPick{};
        return;
    }
    drive_touch_skill_hold();
    touch_attack_pick = pad_pick(touch_player, view.player, false);
    touch_interact_pick = pad_pick(touch_player, view.player, true, {}, false);
    if (touch_input.aiming && touch_input.preview.skill == skillpad::kShowItems) pad_show_items = true;
    const auto casts = std::exchange(touch_input.casts, {});
    for (const auto& target : casts) {
        if (target.valid && target.skill == skillpad::kShowItems) pad_show_items = true;
        touch_strike(target);
        if (loot_chooser.open || !pad_field()) break;
    }
    touch_follow_through();

}

} // namespace d2d::client
