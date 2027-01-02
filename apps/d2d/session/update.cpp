// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): the frame's update. The rest is in this directory.
#include "session.hpp"

#include "audio/audio.hpp"
#include "audio/speech_sound.hpp"
#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/hand_hold.hpp"
#include "input/keyconfig.hpp"
#include "input/spinner_step.hpp"
#include "input/touch/input.hpp"
#include "items/ctrl_click.hpp"
#include "items/cursor.hpp"
#include "items/item_use.hpp"
#include "panels/automap_reveal.hpp"
#include "panels/belt_popup.hpp"
#include "panels/controls.hpp"
#include "panels/mini_panel.hpp"
#include "panels/npc_menu_mouse.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "panels/storage_close.hpp"
#include "panels/store.hpp"
#include "panels/store_clicks.hpp"
#include "platform.hpp"
#include "render/canvas.hpp"
#include "render/ingame.hpp"
#include "render/overhead.hpp"
#include "render/perspective.hpp"
#include "render/tile_blit.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/pad.hpp"
#include "skills/tree.hpp"
#include "skills/tree_close.hpp"
#include "ui.hpp"

#include <ansi.hpp>
#include <chat_commands.hpp>
#include <colour_text.hpp>
#include <cues.hpp>
#include <d2gs/c2s.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <extras.hpp>
#include <help_button.hpp>
#include <hire_list.hpp>
#include <hud_globe.hpp>
#include <level_ids.hpp>
#include <light.hpp>
#include <log.hpp>
#include <palette.hpp>
#include <panel_view.hpp>
#include <points.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <screenshot.hpp>
#include <shake.hpp>
#include <shop_action.hpp>
#include <sound_ids.hpp>
#include <speech_box.hpp>
#include <stone_scroll.hpp>
#include <text_units.hpp>
#include <use_marks.hpp>
#include <userdir.hpp>
#include <voice_subtitle.hpp>
#include <wear.hpp>
#include <weather.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <format>
#include <initializer_list>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

/**
 * Process one client UI update, routing modal panels and item interactions before field actions.
 * Skill-tree close hits and controller Identify confirmation use the same geometry/state as their
 * displayed controls.
 */
auto ClientSession::update(const Canvas& framebuffer, const Mouse& frame_mouse, const std::vector<SDL_Keycode>& frame_keys,
                Screen& screen, Audio& audio, std::uint32_t frame_ms, std::uint32_t last_ms) -> void {
        wall_last_ms = last_ms;
        wall_ms = frame_ms;
        last_ms = clock.game_ms;
        // A local game stops under the game menu or the controls (FUN_0044efa0); a hosted or joined one goes on.
        frame_ms = clock.advance(frame_ms, !net_game && !lan_host && !lan_client && (game_menu.open || controls.open));
        if (last_ms == 0) last_ms = frame_ms;
        now_ms = frame_ms;
        preload_near(audio, frame_ms);
        pad_show_items = false;
        skillbar.coop = coop_partners();                    // Resurrect on the right-hand picker
        if (skillbar.right == kResurrectSkill && !skillbar.usable(kResurrectSkill, false)) skillbar.right = 0;   // co-op over: Attack
        skillbar.drop_gone();                                       // a charged entry used up or taken off
        report_storage_closes();                            // last frame's, before the screen can change hands
        watch_transmute_flash(frame_ms);
        // A partner's screen with nothing of theirs open goes back to the first player.
        if (focus_id() != hero.id && focus_keys.empty() && pad_field() && !game_menu.open && !automap.open && !waypoint.open) take_focus(hero.id);
        auto keys_this_frame = frame_keys;               // and a partner's that took the screen
        keys_this_frame.insert(keys_this_frame.end(), focus_keys.begin(), focus_keys.end());
        focus_keys.clear();
        Mouse mouse = frame_mouse;             // the menu / mini-panel take their clicks from the rest
        // The gold box takes the keys and clicks while it's up: digits and
        // Backspace edit the amount (at most the gold it's from), the spinner
        // steps it, OK or Enter does the box's mode (0x454080), Cancel closes.
        if (gold_box && !game_menu.open) {
            using namespace d2d::d2s;
            const std::int64_t most = std::max<std::int64_t>(character.stats.get(gold_box->mode == 4 ? kGoldBank : kGold), 0);
            const auto amount = [&] { return std::min<std::int64_t>(gold_box->amount.empty() ? 0 : std::stoll(gold_box->amount), most); };
            for (const char digit : typed) if (digit >= '0' && digit <= '9' && gold_box->amount.size() < 10) gold_box->amount.push_back(digit);
            bool ok = false, cancel = false;
            for (const auto key : keys_this_frame) {
                if (key == SDLK_BACKSPACE && !gold_box->amount.empty()) gold_box->amount.pop_back();
                if (key == SDLK_RETURN || key == SDLK_KP_ENTER) ok = true;
            }
            if (!gold_box->amount.empty()) gold_box->amount = std::to_string(amount());
            const auto part = gold_box_at(mouse.x, mouse.y);
            if (mouse.press_this_frame) {
                gold_box->spin = part == GoldBoxPart::kUp ? 1 : part == GoldBoxPart::kDown ? -1 : 0;   // 0x4bc0a0, 0x4bc160
                gold_box->spin_ms = frame_ms;
                if (gold_box->spin != 0) gold_box->amount = std::to_string(std::clamp<std::int64_t>(amount() + gold_box->spin, 0, most));   // a click: one step
                gold_box->next_ms = frame_ms;
                gold_box->ok_down = part == GoldBoxPart::kOk;
                gold_box->cancel_down = part == GoldBoxPart::kCancel;
            }
            if (!mouse.down) gold_box->spin = 0;
            // Held (FUN_004bbfb0 through the box's 0x453fe0): each frame drawn
            // counts one (FUN_004bbe70: +0x40, gone on release; update draws
            // the frame, once each); a step (spinner_step) at most every 70 ms.
            gold_box->draws = gold_box->spin != 0 ? gold_box->draws + 1 : 0;
            if (gold_box->spin != 0 && frame_ms - gold_box->next_ms >= 70) {
                const std::int64_t step = spinner_step(frame_ms - gold_box->spin_ms, gold_box->draws);
                gold_box->amount = std::to_string(std::clamp<std::int64_t>(amount() + gold_box->spin * step, 0, most));
                gold_box->next_ms = frame_ms;
            }
            if (mouse.release_this_frame) {
                ok = ok || (gold_box->ok_down && part == GoldBoxPart::kOk);
                cancel = gold_box->cancel_down && part == GoldBoxPart::kCancel;
                gold_box->ok_down = gold_box->cancel_down = false;
            }
            if (ok) {
                const std::int64_t gold = amount();
                const int mode = gold_box->mode;
                if (mode == 2) { if (net_game) net_game->trade_gold(std::uint32_t(gold)); }
                else if (gold > 0 && mode >= 3) {
                    if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::button(mode == 3 ? 0x14 : 0x13, std::uint16_t(gold >> 16), std::uint16_t(gold)) });
                    else send(cmd::StashGold{ int(gold), mode == 3 });
                } else if (gold > 0) {
                    if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::drop_gold(net_game->self_id, std::uint32_t(gold)) });
                    else send(cmd::DropGold{ int(gold) });
                }
            }
            if (ok || cancel) gold_box.reset();
            if (mouse.press_this_frame) press_on_ui = true;            // the box's: a held press walks no one
            mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = false;
            std::erase_if(keys_this_frame, [](const auto key) { return key != SDLK_ESCAPE; });   // the Enter it closed on hires nothing, opens no chat
        }
        // An NPC's item panel (UI 0xe) takes the clicks and Esc first (session/use_item.cpp).
        if (!gold_box && !game_menu.open) drive_use_item(mouse, keys_this_frame, audio);
        // The Party screen's clicks (FUN_0049bb60 / FUN_0049bdd0).
        const auto in_left_panel = [&] { return mouse.x >= panel_dx() && mouse.x < panel_dx() + 320 && mouse.y >= panel_dy() && mouse.y < panel_dy() + 432; };
        const auto in_party_window = [&] { return party.open && in_left_panel(); };
        if (party.open && (net_game || lan_game() || coop_hud_hidden() || pad_playing) && !help.open && !controls.open && !game_menu.open) {
            const auto click = party.input(mouse, party_rows(), party_own());
            if (lan_game()) lan_party_click(click);
            if (net_game && click.kind == PartyPanel::Click::kButton) net_game->party_button(click.player);
            if (net_game && click.kind == PartyPanel::Click::kFlag) net_game->relation(click.player, click.flag);
            if (net_game && click.kind == PartyPanel::Click::kLeave) net_game->leave_party();
            if (in_party_window()) {   // the window's: a held press walks no one
                if (mouse.press_this_frame) press_on_ui = true;
                mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = false;
            }
        }
        if (party.open && !net_game && !lan_game() && !coop_hud_hidden() && party_preview.empty() && !pad_playing) party.open = false;
        // The merc's portrait (FUN_00493760 / FUN_004936e0 / FUN_004938e0): 700 ms
        // on it (x .. x + 0x2e, y 0x18 .. 0x3c) with nothing in hand lights it
        // and shows its hint; a right-click opens the Hireling screen; a
        // potion let go on it goes to the merc (0x61 slot 0).
        {
            const bool over = merc_portrait_x >= 0 && mouse.x >= merc_portrait_x && mouse.x <= merc_portrait_x + 0x2e && mouse.y >= 0x18 && mouse.y <= 0x3c;
            if (!over) merc_hover_at = 0;
            else if (merc_hover_at == 0) merc_hover_at = std::max<std::uint32_t>(frame_ms, 1);
            merc_hovered = over && !held && frame_ms - merc_hover_at >= 700;
            if (over && mouse.rpress_this_frame && character.expansion && view.merc_sheet) {
                hireling.open = true;
                char_open = stash_open = cube_open = quest_log.open = false;
                mouse.rpress_this_frame = false;
            }
            if (over && mouse.press_this_frame && held) { send(cmd::MercItem{ 0 }); mouse.press_this_frame = mouse.release_this_frame = false; }
        }
        // The Hireling screen's clicks: its close button, an item on or off the merc (0x61).
        if (hireling.open && !help.open && !controls.open && !game_menu.open) {
            if (!view.merc_sheet) hireling.open = false;
            else if (const int asked = hireling.input(*scene, mouse, held.has_value()); asked >= 0) {
                send(cmd::MercItem{ asked });
                mouse.press_this_frame = mouse.release_this_frame = false;
            }
            if (in_left_panel()) mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = false;
        }
        // UI 0x10 shares the left side: another panel opened since shuts it.
        if (scroll.open && (char_open || waypoint.open || quest_log.open || party.open || hireling.open)) scroll.open = false;
        if (scroll.open && !help.open && !controls.open && !game_menu.open && scroll.input(mouse)) mouse.press_this_frame = mouse.release_this_frame = false;   // FUN_0049fea0
        if (std::exchange(scroll_sound, false)) audio.play_sfx(*scene, d2d::rules::kStoneSound, 1.f, 0);
        // The Help screen's close button; its other clicks go nowhere (FUN_00494f30).
        if (help.open && !controls.open && !game_menu.open) {
            if (help.input(mouse)) { help.open = true; toggle_help(); }
            mouse.down = mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = mouse.rdown = false;
        }
        // Configure Controls (UI 0xb) takes every key and click while it's up.
        if (controls.open) {
            std::vector<std::uint16_t> virtual_keys;
            for (const auto key : keys_this_frame) if (const auto code = virtual_key(key)) virtual_keys.push_back(code);
            const auto result = controls.input(*scene, virtual_keys, mouse, std::exchange(controls_pad_press, pad::Button::Count), wall_ms);
            if (result == ControlsUI::kAccept) accept_controls();
            if (result == ControlsUI::kCancel) open_game_menu();          // FUN_0047e090(0, 1): back to the menu
            keys_this_frame.clear();
            mouse.down = mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = mouse.rdown = false;
            mouse.wheel = mouse.wheel_up = mouse.wheel_down = 0;
        }
        // ESC handled globally in handle_sdl_events (returns to Title).
        // D2 movement: press or hold the left button on the ground
        // and the character walks toward that point (the target
        // tracks the cursor while held); the camera follows.
        // Chat: Enter opens a line, typing and Backspace edit it, Enter sends
        // it (0x15) and Esc drops it. The host's 0x26 comes back to everyone,
        // us too, as "name: message"; without a host (single player, local
        // co-op) game.exe's own server echoes it so, d2d's chat shows it.
        // "@name message" whispers (FUN_0047bad0: a name under 0x32, then
        // the message; else the whole line goes to all).
        // A move in the hire list's box (FUN_004beb70) selects the row under it, before
        // the frame's keys: game.exe takes its messages in order, and a move then Enter
        // hires the row moved to. Outside the box, or with no move (a wheel's step), the selection stays.
        if (npc_menu.list && (mouse.x != npc_menu.list->mouse_x || mouse.y != npc_menu.list->mouse_y)) {
            npc_menu.list->mouse_x = mouse.x;
            npc_menu.list->mouse_y = mouse.y;
            if (d2d::rules::list_contains(npc_menu.list->box, mouse.x, mouse.y))
                npc_menu.list->hover = d2d::rules::list_row_at(npc_menu.list->box, npc_menu.list_lines(), npc_menu.scroll, mouse.x, mouse.y);
        }
        // A move over the NPC menu's lines selects the line under it, none off them (FUN_004b7200); before that
        // the first choosable line stays lit (FUN_004b85f0, FUN_004b82f0).
        // The mouse follows game.exe's menu (npc_menu_mouse.hpp); a finger and a pad keep d2d's own rules.
        const bool by_mouse = last_device == touch::LastDevice::MouseKeyboard;
        const int menu_pad = touch_enabled ? touch::kNpcLinePad : 0;
        if (npc_menu.npc >= 0) {
            if (!npc_menu.opened_ms) npc_menu.opened_ms = frame_ms;
            if (!by_mouse) npc_menu.track_mouse(mouse.x, mouse.y, menu_pad);
            else if (npc_menu.mouse_moved(mouse.x, mouse.y) && npc_menu.mouse_event(MenuEvent::kMove, mouse.x, mouse.y, menu_pad, frame_ms).sounds)
                audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
        }
        if (!gold_box && !game_menu.open) {
            // At most 255 units (the edit box's wchar buffer), each a code-page byte: the window is ANSI, so WM_CHAR
            // hands the box bytes (tbl::box_units, FUN_0047ca70).
            if (chat_typing) chat_typing->append(d2d::tbl::first_units(d2d::tbl::box_units(typed), 255 - std::min<std::size_t>(d2d::tbl::unit_count(*chat_typing), 255)));
            if (chat_typing && mouse.press_this_frame && mouse.y > ui_height() - 0x31) chat_typing.reset();   // FUN_0047bc70
            bool box_took_enter = false;
            for (const auto key : keys_this_frame) {
                if (chat_typing && key == SDLK_BACKSPACE && !chat_typing->empty()) d2d::tbl::pop_unit(*chat_typing);
                // The hire list's box takes Enter (FUN_004bebc0, its break queued before
                // the draw count's test): the selected row is hired, as a release over it would.
                // It's the menu's WM_CHAR row (table 0x7273e4: FUN_004b7a90 asks each widget first), so
                // what it breaks are characters, not key-downs: those have their own rows.
                // Storm hands a character to every handler registered for it, newest first, handled
                // or not (FUN_00426f90): with the chat box open it gets Enter too (FUN_0047ca70).
                if (npc_menu.list && virtual_key(key) == 0x0d) {
                    auto& list = *npc_menu.list;
                    const auto takers = d2d::rules::enter_takers(chat_typing.has_value(), list.draws, list.hover);
                    if (takers.hire_row >= 0 && std::size_t(takers.hire_row) < list.rows.size() && list.rows[std::size_t(takers.hire_row)].arg >= 0) {
                        send(cmd::Hire{ list.rows[std::size_t(takers.hire_row)].arg });
                        npc_menu = {};
                    }
                    box_took_enter = true;
                    if (!takers.chat) continue;
                }
                if (!chat_typing) { if (keys::bound(key_table, keys::kChat, virtual_key(key))) chat_typing = std::string{}; continue; }   // the key config's Chat (Enter); 0x47bdc0
                if (mouse.any_key && (key == SDLK_UP || key == SDLK_DOWN)) *chat_typing = key == SDLK_UP ? chat_history.up() : chat_history.down();   // FUN_0047bca0: not a repeat
                if (key != SDLK_RETURN && key != SDLK_KP_ENTER) continue;
                if (const std::string_view line = *chat_typing; !line.empty()) {
                    chat_history.sent(*chat_typing);
                    std::string_view target, message = line;
                    // "/players N" (FUN_0047c420), past the leading blanks (FUN_0047ca70): in
                    // single player or as the host (game types 0, 6, 8; a joiner's goes to the
                    // Battle.net commands) the client sets the server's count itself
                    // (FUN_00535780), and the line goes out as "players set to N".
                    const auto past_blanks = line.find_first_not_of(" \t\n\v\f\r");
                    std::string players_said;
                    if (!net_game && !lan_client && past_blanks != std::string_view::npos)
                        if (const auto count = d2d::rules::players_command(line.substr(past_blanks))) {
                            world.fight.players_setting = *count;
                            players_said = "players set to " + std::to_string(*count);
                            message = players_said;
                        }
                    if (line.starts_with('@') && net_game)              // '@' needs a multiplayer game (its entry's flag)
                        if (const auto space = line.find(' '); space != std::string_view::npos && space > 1 && space - 1 < 0x32 && space + 1 < line.size()) {
                            target = line.substr(1, space - 1);
                            message = line.substr(space + 1);
                        }
                    // Without game.exe at the other end the line comes back as its 0x26 would: narrowed to send, widened
                    // by the install's language (FUN_0049f490), shown or not.
                    const auto echoed = d2d::tbl::chat_text(d2d::tbl::ansi_from_text(message, 255), scene->language, scene->language);
                    if (net_game) net_game->say(message, target);
                    else if (echoed && (lan_host || lan_client)) { send(cmd::Say{ *echoed }); d2d::log::info("lan: said {}", *echoed); }   // the LAN game's host hands it to everyone
                    else if (echoed) add_chat(character.name + string_id(*scene, 0xfd0) + *echoed, 0, character.name.size());
                }
                chat_typing.reset();
            }
            // The box's Enter goes no further: a key config with Enter on another function doesn't fire it too.
            if (box_took_enter) std::erase_if(keys_this_frame, [](const auto key) { return virtual_key(key) == 0x0d; });
        }
        if (net_game) {
            // FUN_0049f490: to all, the name gold (colour code 4) then
            // SysmsgPlayer1 ": " and the message in the packet's colour;
            // a whisper, "name whispers: message" all green (2).
            for (auto& line : std::exchange(net_game->chat, {})) {
                if (line.type == 2) add_chat(line.name + string_id(*scene, 0xe46) + line.message, 2);
                else if (line.type == 6) {                         // our own, sent (0x49f5b9): its string's colour codes out (FUN_00452300), all green
                    auto words = string_id(*scene, 0xe4a);
                    for (const auto& part : { line.name, line.message })
                        if (const auto spot = words.find("%s"); spot != std::string::npos) words.replace(spot, 2, part);
                    add_chat(d2d::tbl::plain_text(words), 2);
                } else add_chat(line.name + string_id(*scene, 0xfd0) + line.message, line.colour, line.name.size());
            }
            for (const auto& event : std::exchange(net_game->events, {})) {
                if (auto text = event_text(event); !text.empty()) add_chat(text, event.colour);
                // 0x12 also (0x49f319..0x49f360) turns the act's day to
                // phase 5, time 0, eclipse (FUN_0061c240, as S->C 0x53), quakes
                // 6 / 4000 / 10000 / 4000 (FUN_00476a80: power, rise, hold, fall)
                // and plays Sounds.txt 0x1220 (FUN_004b9a00, no unit).
                if (event.event == 0x12) {
                    world.day.set(5, 0, true);
                    shake.start(6, 4000, 10000, 4000, frame_ms);
                    audio.play_sfx(*scene, 0x1220, 1.f, 0);
                }
            }
        }
        std::erase_if(chat_lines, [&](const auto& line) { return frame_ms >= line.until; });
        for (const auto key : keys_this_frame) {
            if ((gold_box || chat_typing || coop_typing()) && key != SDLK_ESCAPE) continue;   // typing (a co-op roster's name too): no hotkeys
            if (game_menu.open && key != SDLK_ESCAPE) continue;   // the menu's input table (FUN_00467a70) has the keys
            // The key config's functions (docs/research/re/controls.md); Esc stays Esc.
            const auto fired = keys::actions_of(key_table, virtual_key(key));
            const auto fires = [&](int action) { return std::ranges::contains(fired, action); };
            // The panel keys and Esc's close-all move the cursor with the view
            // (their flag to FUN_00455f20 / FUN_00456300); not past a store, stash or cube.
            const int side_before = d2d::rules::panel_view_state(left_side_open(), inv_open || tree_open, false);
            const bool covered_before = view_covered();
            bool cursor_follows = std::ranges::any_of(std::array{ keys::kInventory, keys::kSkillTree, keys::kCharacter, keys::kQuestLog, keys::kParty, keys::kHireling },
                                                      [&](int action) { return fires(action); });
            if (fires(keys::kInventory)) toggle_inventory();
            if (fires(keys::kSkillTree)) toggle_skill_tree();   // both right-hand panels
            if (fires(keys::kToggleRun)) toggle_run();
            if (fires(keys::kSwapWeapons) && character.expansion) send(cmd::SwapWeapons{});   // 0x492770
            for (int slot = 0; slot < 16; ++slot)
                if (fires(slot < 8 ? keys::kSkill1 + slot : keys::kSkill9 + slot - 8)) skill_hotkey(slot, mouse.x, mouse.y);
            if (fires(keys::kShowBelt)) belt_open = !belt_open;
            if (fires(keys::kAutomap)) automap.open = !automap.open;
            if (fires(keys::kCharacter)) toggle_character();
            if (fires(keys::kQuestLog)) toggle_quest_log();
            if (key == SDLK_ESCAPE && view.dead && (!view.ghost || view.all_dead) && !game_menu.open) { send(cmd::Resurrect{}); continue; }
            for (int belt = 0; belt < 4; ++belt)
                if (fires(keys::kBelt1 + belt)) send(cmd::UseBelt{ belt, (SDL_GetModState() & SDL_KMOD_SHIFT) != 0 });
            for (int phrase = 0; phrase < 8; ++phrase)
                if (fires(phrase < 7 ? keys::kSay1 + phrase : int(keys::kSayRetreat))) say(phrase);
            if (fires(keys::kRun) && !run_toggled()) { send(cmd::Run{ true }); run_held = true; }   // 0x469000: run while held
            if (fires(keys::kClearScreen)) clear_screen();
            if (fires(keys::kClearMessages)) chat_lines.clear();   // FUN_004a01e0: every line's time out; 0x452090
            if (fires(keys::kPreviousSkill)) skillbar.cycle(-1);
            if (fires(keys::kNextSkill)) skillbar.cycle(1);
            if (fires(keys::kScreenShot)) screenshot_wanted = true;
            if (fires(keys::kShowPortraits)) portraits_hidden = !portraits_hidden;   // 0x493840
            if (fires(keys::kSkillSpeedBar)) skillbar.picking = skillbar.picking == 2 ? 0 : 2;   // 0x468b00: UI 3, the right hand's picker (0x7c07fc = 0)
            if (fires(keys::kMessageLog)) message_log = !message_log;
            if (fires(keys::kHelp)) toggle_help();
            // 0x468960: UI 0x16, in a multiplayer game only (FUN_0044db30), local co-op's too; a left-hand panel.
            if (fires(keys::kParty) && (net_game || lan_game() || coop_hud_hidden())) toggle_party();
            // 0x469170: UI 0x24, an expansion game with a merc; a left-hand panel.
            if (fires(keys::kHireling) && character.expansion && view.merc_sheet && (hireling.open || !npc_dialog_refuses(kUiHireling, npc_menu.npc >= 0 || speech.npc >= 0))) {
                hireling.open = !hireling.open;
                if (hireling.open) char_open = stash_open = cube_open = quest_log.open = party.open = false;
            }   // 0x468980: UI 0x18, which 1.14d never draws
            // The automap's (0x468a60..0x468ad0), the same values as Options -> Automap.
            auto& automap_values = game_menu.value[4];
            if (fires(keys::kFadeAutomap))     // the mini map's option itself: automap.mini is the last draw's
                automap_values[2] = Automap::fade_option.press(automap_values[2], character.expansion && automap_values[1] == 1);
            if (fires(keys::kPartyOnAutomap)) automap_values[4] = !automap_values[4];
            if (fires(keys::kNamesOnAutomap)) automap_values[5] = !automap_values[5];
            if (fires(keys::kToggleMiniMap)) automap.left = !automap.left;          // "AutoMap Left": the mini map's corner
            // Center Automap (0x468a60) puts the mini map's box back (FUN_00457520); d2d's never moves.
            if (key == SDLK_ESCAPE && skillbar.picking) { if (skillbar.picking == 3) close_assignment(); else skillbar.picking = 0; continue; }   // the picker first
            // Esc (0x4690b0): the NPC's windows first, then the game menu
            // closes, else every Esc-closable panel at once (FUN_00456300;
            // not the automap or the mini-panel), else the menu opens.
            // 0x488910, 0x488df0, 0x488e70, 0x4897a0, 0x489ce0, 0x48a3e0: Esc over a store, the stash, the Cube
            // or a trade.
            if (key == SDLK_ESCAPE) {
                if (touch_effect.modal) { touch_effect.cancel(); continue; }
                if (chat_typing) chat_typing.reset();                         // a chat line being typed first
                else if (touch_bind != TouchBindPhase::Off) { touch_close_bind(); touch_input.clear(); }
                else if (touch_assign != skillpad::kUnset) { touch_assign = skillpad::kUnset; tree_open = touch_assignment_from_tree; touch_assignment_from_tree = false; touch_input.clear(); }
                else if (identify_with >= 0) identify_with = -1;
                else if (gold_box) gold_box.reset();                          // then the gold box
                else if (net_game && net_game->trade.state != 0) { if (net_game->trade.state == 2) net_game->trade_answer(false); else net_game->trade_cancel(); }
                else if (waypoint.open) waypoint = {};
                else if (store.npc >= 0) { send(cmd::CloseTrade{}); inv_open = false; } // the store first
                else if (speech.npc >= 0 || quest_log.replaying()) continue;   // then speech: cut below, as by any typed key
                else if (npc_menu.npc >= 0) npc_menu = {};          // then the menu
                else if (game_menu.open) close_game_menu();
                else if (help.open) toggle_help();                    // then the Help screen
                // 0x4a2840: the quest log's Esc.
                else if (inv_open || char_open || stash_open || cube_open || tree_open || quest_log.open || hireling.open || party.open || scroll.open) {   // then panels
                    inv_open = char_open = stash_open = cube_open = tree_open = quest_log.open = hireling.open = party.open = scroll.open = false;
                    cursor_follows = true;
                } else open_game_menu();
            }
            if (const int side_after = d2d::rules::panel_view_state(left_side_open(), inv_open || tree_open, false);
                cursor_follows && side_after != side_before && !covered_before && !view_covered()) {
                const int spare = (g_view_width - ui_width()) / 2;   // widescreen: the cursor counts from the centre 800
                mouse.x = d2d::rules::panel_view_cursor_x(side_before, side_after, mouse.x + spare, g_view_width) - spare;
                cursor_move = std::pair{ mouse.x, mouse.y };
            }
            sync_panel_cam();   // this frame's clicks see the new view
        }
        const auto speech_key_typed = [&] {
            return !chat_typing && std::ranges::any_of(keys_this_frame, [&](SDL_Keycode key) {
                return d2d::rules::speech_skip_key(key, keys::key_of(key_table, keys::kAutomap, 1));
            });
        };
        // The quest log's replay ends (0x4a27b0) by itself or cut as any speech. Its handlers, registered after
        // the log's, run first and end the message there (FUN_004a1770, FUN_00420290): the press that cuts it
        // does nothing else, on the log's Close too.
        if (quest_log.replaying()) {
            const bool pressed = mouse.press_this_frame || mouse.rpress_this_frame;
            if (quest_log.replay.done(frame_ms)
                || ((pressed || speech_key_typed()) && d2d::rules::speech_skips(frame_ms - quest_log.replay.start_ms, false)))
                quest_log.replay = {};
            if (pressed) {
                press_on_ui = true;
                mouse.press_this_frame = mouse.rpress_this_frame = false;
            }
        }
        if (audio_say >= 0) {                              // on the hero: one line at a time
            audio.play_sfx(*scene, audio_say, 1.f, int(rng.next() & 1), 0.f, 0, d2d::game::unit_key(d2d::game::kSoundOnPlayer, hero.id));
            audio_say = -1;
        }
        if (net_game)                                      // the other players' Says, on their units (their subtitles)
            for (const auto& said : std::exchange(net_game->phrases, {}))
                audio.play_sfx(*scene, d2d::rules::sound_ids::phrase(said.cls, said.phrase), 1.f, int(rng.next() & 1), 0.f, 0, d2d::game::unit_key(d2d::game::kSoundOnPlayer, int(said.id)));
        // Run's key let go (0x4691c0): back to walking, unless the toggle runs.
        if (run_held && !function_held(keys::kRun)) { send(cmd::Run{ false }); run_held = false; pad.gait.run_ended(); }
        // The wheel's functions (Previous / Next Skill by default) when nothing else scrolls.
        if (pad_field_or_free())
            for (const auto& [steps, turned] : { std::pair{ mouse.wheel_up, keys::kWheelUp }, std::pair{ mouse.wheel_down, keys::kWheelDown } })
                for (int step = 0; step < steps; ++step) {
                    const auto fired = keys::actions_of(key_table, turned);
                    if (std::ranges::contains(fired, int(keys::kPreviousSkill))) skillbar.cycle(-1);
                    if (std::ranges::contains(fired, int(keys::kNextSkill))) skillbar.cycle(1);
                }
        // The game's save (FUN_0052e2a0: every player): Baal dead, the last portal.
        if (std::exchange(world.save_due, false)) save();
        // Classic Terror's End: the game closed under the player (FUN_00530590).
        if (world.game_closed) { world.game_closed = false; save(); screen = Screen::CharSelect; return; }
        // A dead hardcore character's Resurrect: out of the game, as Save and Exit (FUN_0054c0e0).
        for (std::size_t index = 0; index < world.players.size(); ++index) {
            auto& leaving = *world.players[index];
            if (!std::exchange(leaving.out, false)) continue;
            if (const auto lan_player = std::ranges::find(lan_players, leaving.id, &LanPlayer::id); lan_player != lan_players.end()) {
                lan_send_save(*lan_player);              // a joiner: its dead save home, then out with game.exe's deeds line
                lan_host->kick(lan_player->client, string_id(*scene, 0x13e8));
                lan_remove(*lan_player, "dead in hardcore", false);
                lan_players.erase(lan_player);
            } else if (index == 0 && !lan_players.empty()) {
                if (!game_menu.open) open_game_menu();   // a dead host keeps the game up; its Save and Exit ends it
            } else if (const auto seat = std::ranges::find(coop, leaving.id, &CoopPlayer::id); seat != coop.end()) {
                partner_left = seat->seat;
                coop_leave(partner_left);
            } else if (index == 0 && (handed_over = lead_leaves()) < 0) {
                save();
                screen = Screen::CharSelect;
                return;
            }
            break;                                        // the players changed: the rest next frame
        }
        // The game menu takes every click while it's up; Exit saves and goes
        // to the roster. Its volumes go to d2d.cfg.
        bool hud_click = false;
        mini.party = net_game != nullptr || lan_game();  // a multiplayer game (game type 9; a d2d LAN game's too): the wide mini-panel with Party (FUN_0047f0c0)
        if (game_menu.open) {
            const auto action = game_menu.input(*scene, audio, mouse, keys_this_frame, wall_ms);
            if (game_menu.volume_changed && !cfg_file.empty()
                && !d2d::userdir::save_cfg(cfg_file, { { "master_volume", std::to_string(audio.master_volume) },
                                                      { "music_volume", std::to_string(audio.music_volume) },
                                                      { "sound_mixer", std::to_string(audio.sound_mixer) },
                                                      { "positional_bias", std::to_string(audio.positional_bias) },
                                                      { "npc_speech", std::to_string(g_npc_speech) } }))
                d2d::log::warn("d2d.cfg: the volume not saved");
            game_menu.volume_changed = false;
            if (std::exchange(game_menu.gamma_changed, false) && !cfg_file.empty()
                && !d2d::userdir::save_cfg(cfg_file, { { "gamma", std::to_string(d2d::palette::Palette::gamma()) } }))
                d2d::log::warn("d2d.cfg: the gamma not saved");
            if (std::exchange(game_menu.contrast_changed, false) && !cfg_file.empty()   // on its own: look_3d has another default
                && !d2d::userdir::save_cfg(cfg_file, { { "contrast", std::to_string(d2d::palette::Palette::contrast()) } }))
                d2d::log::warn("d2d.cfg: the contrast not saved");
            if (std::exchange(game_menu.shadows_changed, false) && !cfg_file.empty()
                && !d2d::userdir::save_cfg(cfg_file, { { "blended_shadows", g_blended_shadows ? "1" : "0" } }))
                d2d::log::warn("d2d.cfg: Blended Shadows not saved");
            if (game_menu.resolution_changed && !cfg_file.empty()
                && !d2d::userdir::save_cfg(cfg_file, { { "resolution", std::to_string(g_resolution_setting) } }))
                d2d::log::warn("d2d.cfg: the resolution not saved");
            game_menu.resolution_changed = false;
            if (std::exchange(game_menu.perspective_changed, false) && !cfg_file.empty()
                && !d2d::userdir::save_cfg(cfg_file, { { "perspective", g_perspective ? "1" : "0" } }))
                d2d::log::warn("d2d.cfg: the perspective not saved");
            bool switched = false;
            for (std::size_t extra = 0; extra < d2d::extras::kCount; ++extra) {   // d2d's own: only those switched here, not what --toggle set
                if (!std::exchange(game_menu.extra_changed[extra], false)) continue;
                switched = game_menu.extra_unsaved[extra] = true;
                if (on_extra) on_extra(extra, game_menu.extra_on[extra]);
            }
            for (std::size_t choice = 0; choice < d2d::extras::kChoiceCount; ++choice) {
                if (!std::exchange(game_menu.choice_changed[choice], false)) continue;
                switched = game_menu.choice_unsaved[choice] = true;
                if (on_choice) on_choice(choice, game_menu.choice_now[choice]);
            }
            if (switched) save_extras();
            if (action != GameMenu::kNone) close_game_menu();
            if (action == GameMenu::kControls) {          // CfgOptions (0x47f400): UI 0xb
                controls.family = pad_family;
                controls.pad_extra = pad_controls_page;
                controls.click_rows = click_keys_on;
                controls.show(key_table, pad_config, character.expansion, click_keys);
                controls.pad_page = controls.pad_extra && pad_playing;   // a pad's own page first
            }
            // Save and Exit logs out whoever's pad has the menu. A partner leaves alone; the first
            // player alone ends the game, in local co-op the next player leads and it goes on.
            if (action == GameMenu::kExit) {
                if (const int seat = focus_seat(); seat > 0) { coop_leave(seat); partner_left = seat; }
                else if ((handed_over = lead_leaves()) < 0) { save(); screen = Screen::CharSelect; }
            }
            hud_click = true;
        } else {
            // The mini-panel's buttons (FUN_0047ec50) and the HUD's button for it.
            const bool left_open = mini_left();
            int action = -1;
            hud_click = mini_shown() && mini.input(*scene, audio, mouse, left_open, mini_right(), action, npc_menu.npc >= 0 || speech.npc >= 0);
            if (action == MiniPanel::kCharacter) toggle_character();
            if (action == MiniPanel::kInventory) toggle_inventory();
            if (action == MiniPanel::kSkills) toggle_skill_tree();
            if (action == MiniPanel::kParty) toggle_party();
            if (action == MiniPanel::kAutomap) automap.open = !automap.open;
            if (action == MiniPanel::kMessages) mini_panel::messages(belt_open, message_log);
            if (action == MiniPanel::kQuests) toggle_quest_log();
            if (action == MiniPanel::kMenu && !npc_dialog_refuses(kUiGameMenu, npc_menu.npc >= 0 || speech.npc >= 0)) open_game_menu();
        }
        if (hud_click) {
            if (mouse.press_this_frame) press_on_ui = true;
            mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = false;
        }
        // A trade with another player: its box or window takes its clicks;
        // the bags stay open beside it, the cursor's item goes into our
        // offer (0x18, buffer 2).
        if (net_game && net_game->trade.state != 0 && !game_menu.open) {
            auto& trade = net_game->trade;
            if (trade.state >= 3) { inv_open = true; char_open = stash_open = cube_open = quest_log.open = false; }
            if (trade.state < 3 && gold_box && gold_box->mode == 2) gold_box.reset();
            const auto click = trade_click(*scene, trade.state, mouse.x, mouse.y);
            const bool over_window = trade.state >= 3 && mouse.x >= panel_dx() && mouse.x < panel_dx() + 320 && mouse.y >= panel_dy() && mouse.y < panel_dy() + 432;
            if (mouse.press_this_frame && (click != TradeClick::kNone || over_window)) {
                if (click == TradeClick::kAccept) {
                    if (trade.state == 2) net_game->trade_answer(true);
                    else if (trade.state >= 3 && trade.state != 7) net_game->trade_accept();
                } else if (click == TradeClick::kGold) {
                    gold_box = GoldBox{ .mode = 2 };
                } else if (click == TradeClick::kDecline) {
                    if (trade.state == 2) net_game->trade_answer(false); else net_game->trade_cancel();
                } else if (click == TradeClick::kOurGrid && hero.held) {
                    const auto& grid = scene->layouts().trade_layout[1];
                    const auto [column, row] = held_grid_cell(*scene, grid, *hero.held, mouse.x, mouse.y);
                    if (const std::uint32_t held_id = net_cursor ? net_cursor : net_game->host_item(*hero.held)) {
                        net_game->send_items({ d2d::net::d2gs::c2s::cursor_to_grid(held_id, std::uint32_t(column), std::uint32_t(row), 2) });
                        auto offered = *hero.held;
                        offered.location = d2d::d2s::item_location::kStored;
                        offered.panel = 101;
                        offered.column = column;
                        offered.row = row;
                        offered.id = int(held_id);
                        trade.ours.push_back(std::move(offered));
                        hero.held.reset();
                        net_cursor = 0;
                    }
                }
                press_on_ui = true;
                mouse.press_this_frame = mouse.release_this_frame = mouse.rpress_this_frame = false;
            }
        }
        if (inv_open) tree_open = false;       // the stash / a store opened the inventory
        const Scene::InvLayout lay = touch_enabled ? touch_inv_layout() : scene->layouts().inv_layout[std::size_t(std::max(character.character_class, 0))];
        // The inventory's and the character panel's close buttons (buysellbtn
        // 10, 11 held): pressed, then let go over it, shuts the panel
        // (FUN_0048edf0 at W - 80 - 0x12e, H - 0x7c; FUN_004a7d00 at 80 + 0x80, H - 0x78).
        // The press stays the UI's: dragged off the panel, it walks nowhere.
        auto close_button = [&](bool& down, bool& open, int left, int bottom) {
            const bool over = mouse.x >= left && mouse.x < left + 0x20 && mouse.y > bottom - 0x20 && mouse.y <= bottom;
            if (mouse.press_this_frame && over) { down = true; press_on_ui = true; mouse.press_this_frame = false; }
            if (mouse.release_this_frame && down) { down = false; if (over) open = false; mouse.release_this_frame = false; }
        };
        if (inv_open && !held) {
            bool still_open = true;
            close_button(inv_close_down, still_open, lay.panel_x + 0x12, lay.panel_y + 416);
            // With the stash, the Cube or a store up, it shuts that one (storage_close.hpp).
            if (!still_open) {
                inv_open = false;
                switch (d2d::client::inventory_close_shuts(stash_open, cube_open, store.npc >= 0)) {
                    case d2d::client::InventoryCloseShuts::kStash: stash_open = false; break;
                    case d2d::client::InventoryCloseShuts::kCube: cube_open = false; break;
                    case d2d::client::InventoryCloseShuts::kStore: send(cmd::CloseTrade{}); break;
                    case d2d::client::InventoryCloseShuts::kInventory: break;
                }
            }
        }
        // The stash's own close button (storage_close.hpp): held by a press
        // over it, a release over it shuts the stash, an item in hand or not.
        if (!stash_open || cube_open) stash_close_down = false;
        else {
            const bool over = d2d::client::over_stash_close(character.expansion, mouse.x, mouse.y, panel_dx(), panel_foot());
            if (mouse.press_this_frame && over) { stash_close_down = true; press_on_ui = true; mouse.press_this_frame = false; }
            if (mouse.release_this_frame && stash_close_down) {
                stash_close_down = false;
                if (over) stash_open = inv_open = false;
                mouse.release_this_frame = false;
            }
        }
        // The Cube's, the same way (a joined game's host hears 0x4f 0x17: net.cpp).
        if (!cube_open) cube_close_down = false;
        else {
            const bool over = d2d::client::over_cube_close(mouse.x, mouse.y, panel_dx(), panel_foot());
            if (mouse.press_this_frame && over) { cube_close_down = true; press_on_ui = true; mouse.press_this_frame = false; }
            if (mouse.release_this_frame && cube_close_down) {
                cube_close_down = false;
                if (over) cube_open = inv_open = false;
                mouse.release_this_frame = false;
            }
        }
        if (!tree_open || held) tree_close_down = false;
        if (tree_open && !held) {
            const int tree_panel_right = tree_right();
            const auto close = skill_tree_close(character.character_class, tree_tab, tree_panel_right, tree_bottom());
            const bool over = close.contains(mouse.x, mouse.y);
            if (mouse.press_this_frame && over) { tree_close_down = true; press_on_ui = true; mouse.press_this_frame = false; }
            if (mouse.release_this_frame && tree_close_down) {
                tree_close_down = false;
                if (over) tree_open = false;
                mouse.release_this_frame = false;
            }
        }
        if (char_open && !held) close_button(char_close_down, char_open, panel_dx() + 0x80, panel_dy() + 420);
        const int tree_hit_right = tree_right();
        const bool over_panel =
            (tree_open && mouse.x >= tree_hit_right - 320 && mouse.x < tree_hit_right && mouse.y >= tree_bottom() - 480 && mouse.y < tree_bottom()) ||
            (inv_open && mouse.x >= lay.panel_x && mouse.x < lay.panel_x + 320
                      && mouse.y >= lay.panel_y && mouse.y < lay.panel_y + 432) ||
            ((char_open || stash_open || cube_open || store.npc >= 0 || waypoint.open || quest_log.open || hireling.open) && in_left_panel()) ||
            // 800x600's border round the inventory's and the character panel's half (FUN_00486e60, FUN_004a76c0).
            (large_screen() && g_view_width <= ui_width() && !touch_enabled && mouse.y <= ui_height() - 0x30 && ((inv_open && mouse.x >= ui_width() / 2) || (char_open && mouse.x <= ui_width() / 2)));
        // The belt popup: its key (UI 0x1f, belt_open) keeps it up, the
        // mouse onto the HUD's belt strip brings it up until it leaves the
        // popup (belt_popup.hpp: FUN_00499bb0, FUN_00499040). A click on the
        // strip uses or takes the box's item (FUN_004996a0), doesn't toggle it.
        // Strip and shown popup take the click instead of the world.
        const auto& belt = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))];
        const auto& first_box = belt.box[0];
        const auto& fourth_box = belt.box[3];
        const auto& top_box = belt.box[std::size_t(std::max(belt.boxes - 4, 0))];
        belt_popup::step(belt_up, belt_open, game_menu.open, !coop_hud_hidden(), !view.dead,
                         belt_popup::on_strip(mouse.x, mouse.y, ui_width(), ui_height()),
                         mouse.x >= top_box[0] && mouse.x <= fourth_box[1] && mouse.y >= top_box[2] && mouse.y <= fourth_box[3]);
        const bool over_belt = !coop_hud_hidden() &&
            mouse.x >= first_box[0] && mouse.x <= fourth_box[1]
            && ((mouse.y >= first_box[2] && mouse.y <= first_box[3])
                || (belt_up.shown && mouse.y >= top_box[2] && mouse.y <= first_box[3]));
        // The item cursor (not with a trade button toggled on, or a
        // menu or speech up). Held over the store's stock, a click
        // sells the item.
        bool item_click = false;
        drive_pad_hold(mouse, wall_ms >= wall_last_ms ? float(wall_ms - wall_last_ms) / 1000.f : 0.f);
        if (touch_enabled) drive_touch_hold(wall_ms >= wall_last_ms ? float(wall_ms - wall_last_ms) / 1000.f : 0.f);
        // With an identify scroll picked, a click names the item for it and ends the pick.
        if (identify_with >= 0 && (mouse.press_this_frame || (pad_playing && mouse.rpress_this_frame))) {
            if (touch_enabled && last_device == touch::LastDevice::Touch) {
                item_click = true;
            } else {
            if (pad_playing) mouse.rpress_this_frame = false;
            const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                { inv_open, stash_open, cube_open, belt_up.shown, character.expansion }, mouse.x, mouse.y);
            const bool direct_ui = pad_playing || touch_enabled;
            if (const auto* to_cursor = click.cmd ? std::get_if<cmd::ToCursor>(&*click.cmd) : nullptr) {
                const auto target = std::ranges::find(character.items, to_cursor->item, &d2d::d2s::Item::id);
                if (!direct_ui || (target != character.items.end() && target->id != identify_with && !target->identified)) {
                    send(cmd::IdentifyWith{ identify_with, to_cursor->item });
                    identify_with = -1;
                }
            }
            if (!direct_ui) identify_with = -1;
            item_click = true;
            }
        }
        // A keeps the ordinary inventory pickup/move action, including usable tomes.
        // Use starts Identify; the active Identify branch above accepts A to confirm.
        if (mouse.press_this_frame && !item_click && store.mode == 0 && npc_menu.npc < 0 && speech.npc < 0) {
            const auto shelf = store_grid(touch_store_panel_x());
            if (held && store.npc >= 0 && !pad_a_edge && mouse.x >= shelf.grid_x && mouse.x < shelf.grid_x + 10 * 29
                && mouse.y >= shelf.grid_y && mouse.y < shelf.grid_y + 10 * 29) {
                send(cmd::Sell{ held->id });               // ClientSession::send: a joined game's host makes the sale
                item_click = true;
            } else {
                const auto mods = SDL_GetModState();
                const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                    { inv_open, stash_open, cube_open, belt_up.shown, character.expansion, (mods & SDL_KMOD_SHIFT) != 0,
                                                      (mods & SDL_KMOD_CTRL) != 0, store.npc >= 0 },
                                                    mouse.x, mouse.y);
                if (click.cmd) {                              // a Ctrl sale through ClientSession::send, as above
                    send(*click.cmd);
                }
                if (click.refused)                           // a Ctrl sale no vendor takes (ctrl_click.hpp), a full cube (FUN_0048ffe0)
                    if (const auto found = scene->sound_index.find(std::string(ctrl_click::impossible_voice(int(character.header.cls)))); found != scene->sound_index.end()) audio_say = found->second;
                item_click = click.consumed;
            }
        }
        // A right-click on a carried item uses it: a potion in the inventory,
        // stash or belt is drunk. A store open doesn't stop it: the inventory's
        // right-click (FUN_004917c0) uses the item (FUN_00487740, C->S 0x20)
        // whatever panel is up.
        if (mouse.rpress_this_frame && !held && npc_menu.npc < 0 && speech.npc < 0) {
            const auto click = item_cursor_command(*scene, character.items, held, std::max(character.character_class, 0),
                                                { inv_open, stash_open, cube_open, belt_up.shown, character.expansion }, mouse.x, mouse.y);
            const auto* to_cursor = click.cmd ? std::get_if<cmd::ToCursor>(&*click.cmd) : nullptr;
            const auto used = to_cursor ? std::ranges::find(character.items, to_cursor->item, &d2d::d2s::Item::id) : character.items.end();
            if (identify_with >= 0) {                                    // a right-click drops the pick, and casts nothing:
                identify_with = -1;                                      // the right-hand skill could be the scroll's own
                mouse.rpress_this_frame = false;
            }
            else if (used != character.items.end() && (used->code == "bks" || used->code == "bkd")) {
                // FUN_00487740 -> FUN_0049ff90: no use (C->S 0x20); the scroll
                // opens (UI 0x10) and a bkd asks for the order (C->S 0x3e).
                if (quest_log.open) toggle_quest_log();
                char_open = party.open = hireling.open = false;
                waypoint = {};
                scroll.open = true;
                scroll.deciphered = used->code == "bkd";
                if (scroll.deciphered) { scroll.order.reset(); send(cmd::ReadScroll{ used->id }); }   // to a joined host too
            }
            else if (used != character.items.end() &&
                     ((pad_playing || touch_enabled) ? item_use(*used).kind == ItemUseKind::Identify : (used->code == "isc" || used->code == "ibk"))) {
                identify_with = used->id;
                audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorIdentifyReady, 1.f, 0);
            }
            else if (to_cursor && ((!pad_playing && !touch_enabled) || (used != character.items.end() && item_use(*used).kind != ItemUseKind::None))
                     && !d2d::rules::use_marked(use_marks, to_cursor->item)) {
                // FUN_00487740: asked once (FUN_004786d0, C->S 0x20), the item marked (FUN_004c21f0) for 12 frames:
                // refused again until then, and red in the grid.
                send(cmd::UseItem{ to_cursor->item });
                if (used == character.items.end() || used->code != "box") d2d::rules::use_mark(use_marks, to_cursor->item);   // the Cube's: its own branch below
            }
        }
        // Quest log (FUN_004a3e40 press, FUN_004a42a0 release): a tab switches
        // on the press; an icon with something to say, close and questlast
        // hold with a click (Sounds.txt 4); let go on the same icon picks it,
        // over close shuts the log, over questlast plays the picked quest's
        // message again (FUN_004a27d0: none for 0xe8c / 0xe8d).
        if (quest_log.open) {
            const int button = quest_button_at(mouse.x, mouse.y);
            const int slot = quest_slot_at(mouse.x, mouse.y);
            if (mouse.press_this_frame) {
                if (const int act = quest_tab_at(mouse.x, mouse.y, character.expansion); act >= 0) quest_log_tab(quest_log, quest_bits(), quest_state(), act, character.expansion);
                else if (slot >= 0) {
                    for (const auto& entry : kQuestLog)
                        if (entry.act == quest_log.act && entry.slot == slot && quest_text(quest_bits(), entry.quest, quest_state()).shown != 2) {
                            quest_log.pressed = slot;
                            audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0);
                        }
                } else if (button) {
                    (button == 1 ? quest_log.close_down : quest_log.last_down) = true;
                    audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0);
                }
            }
            if (mouse.release_this_frame) {
                if (quest_log.close_down) { if (button == 1) quest_log.open = false; }
                else if (quest_log.pressed >= 0) {
                    if (slot == quest_log.pressed) quest_log.remembered[std::size_t(quest_log.act)] = quest_log.slot = slot;
                } else if (quest_log.last_down && button == 2 && quest_log.slot >= 0) {
                    for (const auto& entry : kQuestLog)
                        if (entry.act == quest_log.act && entry.slot == quest_log.slot)
                            if (const auto text = quest_text(quest_bits(), entry.quest, quest_state()); text.speech && text.speech != 0xe8c && text.speech != 0xe8d)
                                quest_log.replay = start_speech(*scene, 0, std::uint16_t(text.speech), frame_ms);
                }
                quest_log.pressed = -1;
                quest_log.close_down = quest_log.last_down = false;
            }
        }
        // The Quest Log button (UI 0x11): pressed with a click (FUN_004a2a20),
        // let go over it it goes and the log opens on its quest (FUN_004a4110).
        if (const auto quest_button = quest_log_button_now(); quest_button.x0 >= 0) {
            const bool over = over_quest_log_button(quest_button, mouse.x, mouse.y);
            if (mouse.press_this_frame && over) { quest_log.button_down = true; audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0); }
            if (mouse.release_this_frame) {
                if (quest_log.button_down && over) { quest_log.button = false; toggle_quest_log(); }
                quest_log.button_down = false;
            }
        }
        // Skill tree: tabs switch on press; a skill icon pressed and
        // released spends a point (FUN_004ab7e0 / FUN_004abc30).
        if (tree_open) {
            const int cls = std::max(character.character_class, 0);
            const int tree_panel_right = tree_right();
            const int skill = skill_at(*scene, cls, tree_tab, mouse.x, mouse.y, tree_panel_right);
            if (mouse.press_this_frame) {
                if (const int tab = skill_tab_at(mouse.x, mouse.y, tree_panel_right); tab > 0) tree_tab = tab;
                skill_pressed = character.stats.get(d2d::d2s::kSkillPts) > 0
                    && d2d::rules::can_learn(scene->rules, cls, skill, character.stats.skills, int(character.stats.get(d2d::d2s::kLevel)),
                                             d2d::game::attribute_totals(character)) ? skill : -1;
            }
            if (mouse.release_this_frame) {
                if (skill_pressed >= 0 && skill == skill_pressed) send(cmd::SkillPoint{ skill });
                skill_pressed = -1;
            }
        }
        // Char panel stat buttons: press, then release on the same
        // button spends a point (Shift: all of them), FUN_004a78c0.
        if (char_open && character.stats.get(d2d::d2s::kStatPts) > 0) {
            const int stat_button = stat_button_at(mouse.x, mouse.y);
            if (mouse.press_this_frame && stat_button >= 0) stat_pressed = stat_button;
            if (mouse.release_this_frame) {
                if (stat_pressed >= 0 && stat_button == stat_pressed) {
                    const int count = (SDL_GetModState() & SDL_KMOD_SHIFT) ? int(character.stats.get(d2d::d2s::kStatPts)) : 1;
                    send(cmd::StatPoint{ kStatButtons[std::size_t(stat_button)].stat, count });
                }
                stat_pressed = -1;
            }
        } else {
            stat_pressed = -1;
        }
        // Right-clicking the Horadric Cube ("box") in the inventory
        // or the stash opens it in the left panel, as D2 does.
        if (mouse.rpress_this_frame)
            for (const auto& item : character.items) {
                if (item.code != "box" || item.location != d2d::d2s::item_location::kStored) continue;
                const bool in_inv = inv_open && item.panel == d2d::d2s::item_panel::kInventory, in_stash = stash_open && item.panel == d2d::d2s::item_panel::kStash;
                if (!in_inv && !in_stash) continue;
                const auto rect = grid_rect(*scene, in_inv ? lay : scene->layouts().stash_layout[character.expansion ? 1 : 0], item);
                if (mouse.x >= rect[0] && mouse.x < rect[0] + rect[2] && mouse.y >= rect[1] && mouse.y < rect[1] + rect[3]
                    && !d2d::rules::use_marked(use_marks, item.id)) {   // FUN_00487740's Transmogrify branch: once a mark
                    if (net_game) send(cmd::UseItem{ item.id });  // the host opens it (0x20 -> 0x77 0x15)
                    else {
                        report_storage_closes();                // a close earlier this frame first
                        cube_open = true; stash_open = char_open = false;
                    }
                    d2d::rules::use_mark(use_marks, item.id);    // FUN_00478680, then FUN_004c21f0 (0x487830)
                }
            }
        // The Cube's Transmute (FUN_0048a190): held on a press over it, sent
        // on letting go over it — the World's (cmd::Transmute), a joined
        // game's host's (C->S 0x4f 0x18).
        if (cube_open && mouse.press_this_frame && transmute_at(*scene, mouse.x, mouse.y)) {
            transmute_down = true;
            audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0);
        }
        if (transmute_down && !mouse.down) {
            if (cube_open && transmute_at(*scene, mouse.x, mouse.y)) {
                if (net_game) net_game->send_items({ d2d::net::d2gs::c2s::button(0x18) });
                else send(cmd::Transmute{});
            }
            transmute_down = false;
        }
        // The gold coins open the gold box (0x454150): the stash's to withdraw
        // (4), the inventory's to deposit (3) with the stash open, else to drop (1).
        const bool trading = net_game && net_game->trade.state != 0;
        if (!gold_box && !trading && store.npc < 0 && mouse.press_this_frame
            && ((stash_open && stash_coin_at(mouse.x, mouse.y, character.expansion)) || (inv_open && inventory_coin_at(mouse.x, mouse.y)))) {
            gold_box = GoldBox{ .mode = stash_open ? (stash_coin_at(mouse.x, mouse.y, character.expansion) ? 4 : 3) : 1 };
            // A deposit starts at all the gold carried (gold_box_starts_full): the amount box's slot +0x38
            // is FUN_004bbb40 -> the number setter FUN_004bb4d0 (ui-editbox.md).
            if (gold_box_starts_full(gold_box->mode)) gold_box->amount = std::to_string(std::max<std::int64_t>(character.stats.get(d2d::d2s::kGold), 0));
            audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0);
            mouse.press_this_frame = false;
            press_on_ui = true;                                        // held on, it walks no one behind the box
        }
        // An open NPC menu takes every click: an entry runs its action, a click outside the box closes it.
        bool menu_click = false;
        if (g_drawn.level == level) {                                 // drawn last frame, in this level: flag 0x20000
            automap_mark(automap_reveal, *level, g_drawn.cells);
            for (const auto& neighbour : level->nearby)               // what's in view across the edge
                if (neighbour.level->layer == level->layer) automap_mark(automap_reveal, *neighbour.level, g_drawn.cells, neighbour.dx, neighbour.dy);
        }
        if (view.level == level) {
            automap_whole(*scene, *world.game_data, *level, automap, automap_reveal);   // the Rogue Encampment, the Kurast Docks
            for (const auto& neighbour : level->nearby)
                if (neighbour.level->layer == level->layer) automap_whole(*scene, *world.game_data, *neighbour.level, automap, automap_reveal);
            automap_step(*scene, *world.game_data, *level, view.player.x, view.player.y, frame_ms, automap, automap_reveal);
            if (g_drawn.level == level) automap_icons(*world.game_data, *level, automap, view.player.x, view.player.y, view.npc_states, view.monsters, &world.fight.spawning);
        }
        // The NPC's voice (FUN_004a10e0 plays FUN_004e0650's sound for
        // the speech string) follows the speech box.
        if (speech.npc < 0 && !quest_log.replaying() && audio.voice.src) audio.stop_voice();
        // The level's SoundEnviron (Levels.txt SoundEnv -> Song, Day / Night
        // Ambience, Day / Night Event). Day is the day's phases 1..3
        // (FUN_004e42e0 via FUN_0061c220), 0° to 180°; else night.
        const bool day = view.day.phase >= 1 && view.day.phase <= 3;
        // 0x4817f0, 0x481800, 0x481810: the row's words read alone.
        const int amb = day ? level->ambience : level->night_ambience;   // 0x481780, 0x4817a0, 0x481920: the level's SoundEnviron row
        audio.quest_music_tick(*scene, frame_ms);
        if (audio.music.sound == 0 && audio.ambience.sound != amb) {
            audio.play(audio.ambience, *scene, amb);   // under a quest's hold too
            audio.ambience.sound = amb;           // tried: not again every frame
        }
        if (audio.music.sound == 0 && frame_ms >= audio.music_held_until) {
            audio.play_music(*scene, level->song);
            if (audio.music.sound == 0) audio.music.sound = -1;   // don't retry every frame
        }
        // Another level's song: game.exe (FUN_004dcaa0) switches 75 sound
        // ticks (3 s) into the new level, so skirting an edge doesn't flip
        // it, and cross-fades (Audio::crossfade_music). Its ambience then,
        // and at dusk and dawn.
        if (audio.music.sound > 0 && level->song > 0 && audio.music.sound != level->song && frame_ms - level_ms >= 75 * 40)
            audio.crossfade_music(*scene, level->song);
        if (audio.music.sound > 0 && audio.music.sound == level->song && audio.ambience.sound != amb) {
            const bool turn = (audio.ambience.sound == level->ambience && amb == level->night_ambience)
                           || (audio.ambience.sound == level->night_ambience && amb == level->ambience);
            if (turn) audio.crossfade_ambience(*scene, amb);   // dusk / dawn (FUN_004e42e0)
            else audio.play(audio.ambience, *scene, amb);
            audio.ambience.sound = amb;           // tried: not again every frame
        }
        // The weather, a client frame at a time where it rains (FUN_00473f50;
        // leaving, the drops go and the cycle waits), and its sound: Sounds.txt
        // 64 scene_rain at the density's volume, easing 6 a tick
        // (FUN_004e42e0).
        if (frame_ms - rain_ms > 1000) rain_ms = frame_ms;
        const bool rain_ticks = frame_ms - rain_ms >= 40;
        bool flashed = false;
        for (; frame_ms - rain_ms >= 40; rain_ms += 40) {
            den_tick(frame_ms);
            spark_trail.tick(view.missiles, rain_ms + 40, level);
            staff_show_tick(frame_ms);
            d2d::rules::use_marks_frame(use_marks);
            dip_tick();
            critter_tick(frame_ms);
            // The weather keeps to the unshifted view (0x7a520c); its draw moves it by the panel's quarter.
            const float dx = rain_cam_reset ? 0.f : cam_x - panel_cam_x - rain_cam_x;
            const float dy = rain_cam_reset ? 0.f : cam_y - panel_cam_y - rain_cam_y;
            if (!rain_cam_reset) { rain_cam_x = cam_x - panel_cam_x; rain_cam_y = cam_y - panel_cam_y; }
            ++rain.clock;                                 // the client frame (0x7a0498)
            if (level->mud) rain.tick_bubbles(int(std::lround((dx - dy) * (kIsoW / 2))), int(std::lround((dx + dy) * (kIsoH / 2))));
            else rain.bubbles.clear();
            if (!level->rain) { rain.drops.clear(); rain.splashes.clear(); }
            else rain.tick(rain.rng, g_view_width, ui_height(), int(std::lround((dx - dy) * (kIsoW / 2))), int(std::lround((dx + dy) * (kIsoH / 2))),
                           d2d::rules::kDay[std::size_t(view.day.phase)].type, level->id, d2d::rules::level_ids::act_of(level->id));
            const int want = level->rain && !rain.snow ? int(rain.volume() * 255.f) : 0;   // FUN_00473c40: no sound in the snow
            rain_vol = rain_vol < want ? std::min(want, rain_vol + 6) : std::max(want, rain_vol - 6);
            // The lightning's drawn frame (FUN_00473910), a client frame so a
            // fast display doesn't shorten the flash: and thunder queued that
            // many sound ticks on.
            const auto strike = rain.frame(rain.rng, audio.dev != nullptr);
            flashed = flashed || strike.flash;
            if (strike.thunder >= 0) {
                thunder_at = frame_ms + std::uint32_t(strike.thunder) * 40; thunder_x = strike.x; thunder_y = strike.y; thunder_due = true;
            }
        }
        // A flash in any of this frame's ticks is drawn, and one holds until the next tick.
        if (rain_ticks) rain.flashing = flashed;
        if (thunder_due && frame_ms >= thunder_at) { thunder_due = false; audio.play_placed(*scene, d2d::rules::sound_ids::kEventThunder, 0, float(thunder_x), float(thunder_y)); }
        if (rain_vol > 0 && audio.rain.sound != d2d::rules::sound_ids::kSceneRain) audio.play(audio.rain, *scene, d2d::rules::sound_ids::kSceneRain);
        if (rain_vol == 0 && audio.rain.sound) audio.stop(audio.rain);
        if (audio.rain.src && scene->sounds.size() > d2d::rules::sound_ids::kSceneRain)
            audio.set_gain(audio.rain, float(scene->sounds[d2d::rules::sound_ids::kSceneRain].volume) / 255.f * float(rain_vol) / 255.f);
        // Every Event Delay ticks, give or take a third, one of the event
        // sounds from the left or right (FUN_004e42e0: x +-450..750 and
        // 2 dy -100..100 client pixels, FUN_004b99a0; the first within one
        // gap of arriving), mixed by that distance like any placed sound.
        {
            const std::uint32_t tick = frame_ms / 40;
            const int event_sound = day ? level->day_event : level->night_event, delay = level->event_delay;
            auto spread = [&](int spread_range) { return sound_rng(2 * spread_range + 1) - spread_range; };
            if (event_sound != amb_event) {
                amb_event = event_sound;
                amb_next = std::uint32_t(std::max(1, delay + spread(delay / 3)));
                amb_last = tick - std::uint32_t(sound_rng(int(amb_next)));
            }
            if (event_sound > 0 && tick - amb_last >= amb_next && !audio.world_paused) {
                const int x = (sound_rng(2) ? 1 : -1) * (450 + sound_rng(301));
                const int y = sound_rng(201) - 100;
                audio.play_placed(*scene, event_sound, sound_rng(16), float(x), float(y));
                amb_last = tick;
                amb_next = std::uint32_t(std::max(1, delay + spread(delay / 3)));
            }
        }
        if (questdone_sound) { questdone_sound = false; audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorQuestDone, 1.f, 0); }
        for (Speech* const said : { &speech, &quest_log.replay }) {
            if (said->npc < 0 || said->voice != 0) continue;
            said->voice = -1;
            const auto found = std::ranges::find_if(kSpeechSound, [&](const auto& entry) { return entry.first == said->string; });
            if (found != kSpeechSound.end() && d2d::rules::speech_option(g_npc_speech).voice) { said->voice = found->second; audio.play_voice(*scene, found->second); }   // FUN_004e0650
        }
        if (npc_menu.list && npc_menu.list->draws < 2) ++npc_menu.list->draws;   // FUN_004bee90 counts its draws: one a frame here
        // An arrow held (FUN_004bee90, each draw, 25 a second here): a step each
        // draw it's still under the mouse, but every 10th (rules::list_held_step).
        if (npc_menu.list && (npc_menu.list->part == d2d::rules::ListPart::kUp || npc_menu.list->part == d2d::rules::ListPart::kDown))
            for (; frame_ms - npc_menu.list->held_ms >= 40; npc_menu.list->held_ms += 40) {
                auto& list = *npc_menu.list;
                if (d2d::rules::list_part_at(list.box, mouse.x, mouse.y) != list.part || !d2d::rules::list_held_step(list.held)) continue;
                auto moved = npc_menu.list_scroll();
                const auto lines = npc_menu.list_lines();
                d2d::rules::list_step(moved, d2d::rules::list_rows_whole(list.box, lines, moved.first), int(lines.size()), list.part == d2d::rules::ListPart::kDown);
                npc_menu.set_list_scroll(moved);
            }
        // The release (FUN_004bf530): on the arrow pressed, a step; on the
        // track, a page (rules::list_page); over the row pressed, that offer
        // is hired (the window's callback, 0x4b3660).
        const auto list_release = [&] {
            auto& list = *npc_menu.list;
            const auto lines = npc_menu.list_lines();
            const auto part = std::exchange(list.part, d2d::rules::ListPart::kNone);
            auto moved = npc_menu.list_scroll();
            const int whole = d2d::rules::list_rows_whole(list.box, lines, moved.first);
            if (part != d2d::rules::ListPart::kNone) {
                list.pressed = -1;
                if (d2d::rules::list_part_at(list.box, mouse.x, mouse.y) == part) {
                    if (part == d2d::rules::ListPart::kTrack)
                        (void)d2d::rules::list_page(moved, whole, int(lines.size()), d2d::rules::list_thumb(list.box, lines, moved.first), d2d::rules::list_scroll_y(list.box), mouse.y);
                    else
                        d2d::rules::list_step(moved, whole, int(lines.size()), part == d2d::rules::ListPart::kDown);
                    npc_menu.set_list_scroll(moved);
                }
            } else {
                const int row = d2d::rules::list_row_at(list.box, lines, npc_menu.scroll, mouse.x, mouse.y);
                const int pressed = std::exchange(list.pressed, -1);
                list.hover = row;
                if (row >= 0 && row == pressed && list.rows[std::size_t(row)].arg >= 0) {   // -1 both: a press and release in one frame over no row
                    send(cmd::Hire{ list.rows[std::size_t(row)].arg });
                    npc_menu = {};
                }
            }
        };
        // The menu's line this frame's click runs, -1 to shut it, nothing while it stays. The mouse runs the
        // line it's let go on, after a press in the box (FUN_004b73e0, FUN_004b72e0); a finger or a pad's A
        // runs the one under it on the press, and shuts the menu off every line.
        const auto menu_picked = [&]() -> std::optional<int> {
            if (npc_menu.npc < 0) return std::nullopt;
            if (mouse.press_this_frame) {
                menu_click = true;                        // the click is the menu's, not a walk
                menu_press = true;                        // ... and its release (a store button under it)
                if (!by_mouse) return npc_menu.line_at(mouse.x, mouse.y, menu_pad);
                if (npc_menu.mouse_event(MenuEvent::kPress, mouse.x, mouse.y, menu_pad, frame_ms).sounds) audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
                if (npc_menu.pressed && !npc_menu.takes_press(mouse.x, mouse.y)) return -1;
            }
            if (!mouse.release_this_frame || !npc_menu.pressed) return std::nullopt;
            menu_click = true;
            const int line = npc_menu.mouse_event(MenuEvent::kRelease, mouse.x, mouse.y, menu_pad, frame_ms).run;
            return line >= 0 ? std::optional(line) : std::nullopt;
        };
        // 0x4a0770: the speech over: its voice cut, then the menu.
        const bool speech_press = speech.npc >= 0 && (mouse.press_this_frame || mouse.rpress_this_frame);
        const bool on_talker = speech_press && !touch_enabled && !pad_playing && hovered_npc == speech.npc;
        const bool speech_key = speech.npc >= 0 && speech_key_typed();
        if (speech_press) menu_click = true;              // the box's, whether it cuts it or not
        if (speech.npc >= 0 && (speech.done(frame_ms) || ((speech_key || speech_press) && d2d::rules::speech_skips(frame_ms - speech.start_ms, on_talker && !speech_key)))) {
            speech = {};
            if (menu_after_speech >= 0 && std::size_t(menu_after_speech) < level->npcs.size()) open_menu(menu_after_speech);
            menu_after_speech = -1;
        } else if (npc_menu.list && mouse.wheel != 0) {   // a wheel notch (FUN_004be860): the selection steps, the list follows
            for (int notch = 0; notch < std::abs(mouse.wheel); ++notch) {
                auto moved = npc_menu.list_scroll();
                const auto lines = npc_menu.list_lines();
                d2d::rules::list_wheel(moved, d2d::rules::list_rows_whole(npc_menu.list->box, lines, moved.first), int(lines.size()), mouse.wheel < 0);
                npc_menu.set_list_scroll(moved);
            }
        } else if (npc_menu.list && mouse.press_this_frame && d2d::rules::list_contains(npc_menu.list->box, mouse.x, mouse.y)) {
            menu_click = true;                            // a press in the list box (FUN_004bf430): an arrow, the track or a row, kept; nothing yet
            menu_press = true;
            auto& list = *npc_menu.list;
            list.part = d2d::rules::list_part_at(list.box, mouse.x, mouse.y);
            list.held = 0;
            list.held_ms = frame_ms;
            if (list.part == d2d::rules::ListPart::kNone) list.pressed = list.hover = d2d::rules::list_row_at(list.box, npc_menu.list_lines(), npc_menu.scroll, mouse.x, mouse.y);
            if (mouse.release_this_frame) list_release();   // let go in the same frame: game.exe takes its messages in order
        } else if (npc_menu.list && mouse.release_this_frame && (npc_menu.list->pressed >= 0 || npc_menu.list->part != d2d::rules::ListPart::kNone)) {
            list_release();
        } else if (const auto picked = menu_picked()) {
            const int line_index = *picked;
            const auto action = line_index >= 0 ? npc_menu.lines[std::size_t(line_index)].action : NpcMenuState::kClose;
            const int npc_menu_arg = line_index >= 0 ? npc_menu.lines[std::size_t(line_index)].arg : -1;
            const int who = npc_menu.npc;
            const auto& npc = level->npcs[std::size_t(who)];
            const auto& state = view.npc_states[std::size_t(who)];
            const float dx = (npc.path.empty() ? npc.x : state.x) - view.player.x, dy = (npc.path.empty() ? npc.y : state.y) - view.player.y;
            const auto [screen_x, screen_y, size] = Perspective(ui_width()).at(dx, dy);
            npc_menu = {};
            if (action == NpcMenuState::kHire) {
                send(cmd::OpenHire{ who });             // Kashya's list: the World rolls it
            } else if (action == NpcMenuState::kIdentify) {
                send(cmd::Identify{});
            } else if (action == NpcMenuState::kGamble || action == NpcMenuState::kTrade) {
                send(cmd::OpenTrade{ who, action == NpcMenuState::kGamble });
            } else if (action == NpcMenuState::kTalk) {
                npc_menu = open_talk_menu(*scene, *level, who, screen_x, screen_y, npc_quest);
                npc_menu.track_mouse(mouse.x, mouse.y, menu_pad);   // seed the mouse baseline: the next move selects
                if (touch_enabled) layout_npc_menu_touch(*scene, npc_menu);
            } else if (action == NpcMenuState::kRespec) {
                npc_menu = open_respec_menu(*scene, who, screen_x, screen_y);
                npc_menu.track_mouse(mouse.x, mouse.y, menu_pad);   // seed the mouse baseline: the next move selects
                if (touch_enabled) layout_npc_menu_touch(*scene, npc_menu);
            } else if (action == NpcMenuState::kRespecOk) {
                send(cmd::Respec{ who });
            } else if (action == NpcMenuState::kCaravan) {
                send(cmd::Caravan{ who });                      // a joined game: the host's NPC (ClientSession::send)
            } else if (action == NpcMenuState::kResurrectMerc) {
                send(cmd::ResurrectMerc{ who });
            } else if (action == NpcMenuState::kImbue) {
                open_use_item(who);                             // 0x4b35b0: the menu shuts, the item panel opens (0x4c0620)
            } else if (action == NpcMenuState::kQuest) {
                speech = start_speech(*scene, who, std::uint16_t(npc_menu_arg), frame_ms);
                send(cmd::QuestMessage{ who, npc_menu_arg });
            } else if (action == NpcMenuState::kIntro || action == NpcMenuState::kGossip) {
                const auto found = std::ranges::find_if(kNpcTalk, [&](const NpcTalk& entry) { return entry.hc_idx == npc.hc_idx; });
                if (found != kNpcTalk.end() && !found->topics.empty()) {
                    const int cls = std::max(character.character_class, 0);
                    if (gossip_pick.size() != level->npcs.size()) gossip_pick.assign(level->npcs.size(), -1);
                    int topic;
                    auto done = [&](int quest) { return character.header.quest_flag(character.header.active_difficulty(), quest, 0); };
                    if (action == NpcMenuState::kIntro) {
                        topic = talk_topic(*found, true, cls, rng, done);
                    } else {
                        if (gossip_pick[std::size_t(who)] < 0)
                            gossip_pick[std::size_t(who)] = talk_topic(*found, false, cls, rng, done);   // 0x4b17a0
                        topic = gossip_pick[std::size_t(who)];
                    }
                    speech = start_speech(*scene, who, found->topics[std::size_t(topic)].string, frame_ms);   // 0x4b40d0, 0x4b5bc0
                }
            }
        }
        // Store: tabs (80 wide, the panel's top 30) switch, for the mouse one with stock only; the buttons press;
        // close (button 4 at non-repair vendors) closes.
        store.pressed.fill(false);
        if (!mouse.down && !mouse.release_this_frame) menu_press = false;
        // The refused buy's box (an npc_menu over the store) takes the click, press and release.
        if (store.npc >= 0 && npc_menu.npc < 0 && !menu_press) {
            for (int i = 0; i < 4; ++i) {
                const int store_x = touch_store_panel_x();
                const int button_x = store_x - 1 + kStoreButtonX[i], button_y = panel_at_y(416) - 32 + 1;
                const bool hovered = mouse.x >= button_x && mouse.x < button_x + 32 && mouse.y >= button_y && mouse.y < button_y + 32;
                if (hovered && mouse.down) store.pressed[std::size_t(i)] = true;
                if (hovered && by_mouse && mouse.press_this_frame && store_button_live(store_button_frames(store)[2] == 6, i))
                    audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
                if (hovered && mouse.release_this_frame && i < 2) store.mode = store.mode == i + 1 ? 0 : i + 1;
                // Repair vendors: repair (6) toggles like buy/sell,
                // repair all (18) fixes everything worn and carried.
                const bool repairer = store_button_frames(store)[2] == 6;
                if (hovered && mouse.release_this_frame && i == 2 && repairer) store.mode = store.mode == 3 ? 0 : 3;
                if (hovered && mouse.release_this_frame && i == 3 && repairer) send(cmd::Repair{ -1 });
                if (hovered && mouse.release_this_frame && i == 3 && store_button_frames(store)[3] == 10) {
                    send(cmd::CloseTrade{});
                    inv_open = false;
                    break;
                }
            }
            if (by_mouse && mouse.press_this_frame) {
                std::array<bool, 4> stocked{};
                for (std::size_t tab = 0; tab < stocked.size(); ++tab) stocked[tab] = !store.tabs[tab].empty();
                const int open = store_tab_press(store.tab, stocked, mouse.x - touch_store_panel_x(), mouse.y - panel_dy());
                if (std::exchange(store.tab, open) != open) audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorSwitch, 1.f, 0);
            } else if (mouse.press_this_frame && mouse.y >= panel_dy() && mouse.y <= panel_dy() + 30
                && mouse.x >= touch_store_panel_x() && mouse.x < touch_store_panel_x() + 320)
                store.tab = (mouse.x - touch_store_panel_x()) / 80;
            // Right-click on stock buys, but with Sell or Repair toggled on the mouse's turns that
            // off (store_right_press). With Buy or Sell toggled on, a left click buys the stock item / sells your item. Shift +
            // right click on a multibuy item fills (FUN_004b2650: mouse
            // flag 4, Items +0x1a5).
            const int store_index = store_item_at(*scene, store, mouse.x, mouse.y, touch_store_panel_x());
            bool right_buys = mouse.rpress_this_frame;
            if (by_mouse && mouse.rpress_this_frame && !over_belt) {
                const bool on_grid = mouse.x >= lay.grid_x && mouse.x < lay.grid_x + lay.cols * lay.box_w
                                  && mouse.y >= lay.grid_y && mouse.y < lay.grid_y + lay.rows * lay.box_h;
                const bool vendor_half = mouse.x <= lay.panel_x && mouse.y <= lay.panel_y + 441;   // invLeft 0x7bcaa0, invBottom 0x7bcaac
                const auto spot = on_grid ? StoreSpot::kBag : store_index >= 0 ? StoreSpot::kStock : vendor_half ? StoreSpot::kVendor : StoreSpot::kElsewhere;
                const auto right_press = store_right_press(store.mode, spot, bool(held));
                store.mode = right_press.mode;
                right_buys = right_press.buys;
            }
            // A buy with something on the cursor is never asked (FUN_004b3870 at 0x4b3a77: FUN_0063c1e0 on the
            // player's inventory, return 0); d2d's server would take it.
            d2d::rules::ShopClick buy_click;
            buy_click.npc_class = store.hc_idx;
            buy_click.sell = 0;
            buy_click.hand = bool(held);
            if (store_index >= 0 && (right_buys || (mouse.press_this_frame && store.mode == 1)) && d2d::rules::shop_click(buy_click).handled)
            {
                const auto& stock = store.tabs[std::size_t(store.tab)][std::size_t(store_index)];
                const auto base = scene->rules.item_base.find(stock.code);
                const bool fill = mouse.rpress_this_frame && (SDL_GetModState() & SDL_KMOD_SHIFT) != 0 && base != scene->rules.item_base.end() && base->second.multibuy;
                buy_stock(store_index, fill);
            }
            // Sell: an inventory item; repair: that or a worn one, the one its body box picks (FUN_00487230:
            // an empty hand's box its two-hander, arm_box_item).
            const auto worn_at = [&](int slot) -> const d2d::d2s::Item* {
                for (const auto& item : character.items)
                    if (item.location == d2d::d2s::item_location::kEquipped && item.slot == slot) return &item;
                return nullptr;
            };
            if (mouse.press_this_frame && (store.mode == 3 || (store.mode == 2 && !pad_a_edge)))
                for (std::size_t i = 0; i < character.items.size(); ++i) {
                    const auto& item = character.items[i];
                    if (!(item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kInventory)) continue;
                    const auto rect = grid_rect(*scene, lay, item);
                    if (mouse.x >= rect[0] && mouse.x < rect[0] + rect[2] && mouse.y >= rect[1] && mouse.y < rect[1] + rect[3]) {
                        if (store.mode == 2) send(cmd::Sell{ item.id });
                        else if (d2d::rules::repair_click_gate(scene->rules, item)) send(cmd::Repair{ item.id });   // FUN_004b1f80: nothing is asked for an item that wants no repair
                        break;
                    }
                }
            if (mouse.press_this_frame && store.mode == 3 && !held)
                for (int slot = d2d::d2s::body_location::kFirst; slot <= d2d::d2s::body_location::kLast; ++slot) {
                    auto rect = lay.slots[std::size_t(slot)];
                    const bool arm = slot == d2d::d2s::body_location::kRightArm || slot == d2d::d2s::body_location::kLeftArm;
                    if (character.header.weapon_set != 0 && arm) { rect[0] += 4; rect[1] -= 4; }   // set II's arm boxes, as draw_inventory's
                    if (mouse.x < rect[0] || mouse.x >= rect[0] + rect[2] || mouse.y < rect[1] || mouse.y >= rect[1] + rect[3]) continue;
                    const auto* picked = d2d::rules::arm_box_item(scene->rules, slot, worn_at(slot), worn_at(d2d::d2s::body_location::kRightArm),
                                                                  worn_at(d2d::d2s::body_location::kLeftArm), character.header.cls == d2d::d2s::kBarbarian, true);
                    if (picked && d2d::rules::repair_click_gate(scene->rules, *picked)) send(cmd::Repair{ picked->id });
                    break;
                }
        }
        // Waypoint panel: tabs switch acts, cancel (or the row of the
        // level you're in) closes it. A row goes through send(): a joined
        // game's host moves us by its C->S 0x49 (the local World doesn't).
        if (waypoint.open) {
            const int panel_x = touch_store_panel_x();
            const bool on_cancel = mouse.x >= panel_x + 0x111 && mouse.x < panel_x + 0x111 + 0x24
                                && mouse.y >= panel_at_y(0x183) && mouse.y < panel_at_y(0x183) + 0x22;
            waypoint.cancel_down = on_cancel && mouse.down;
            if (mouse.press_this_frame) {
                if (const int tab = waypoint_tab_at(character.header, character.expansion, mouse.x, mouse.y); tab >= 0) waypoint.tab = tab;
                else if (const int row = waypoint_row_at(*scene, waypoint, character.header, mouse.x, mouse.y); row >= 0) {
                    send(cmd::Waypoint{ waypoint.npc, scene->waypoint_levels[std::size_t(waypoint.tab)][std::size_t(row)].level });
                    waypoint = {};
                }
            }
            if (on_cancel && mouse.release_this_frame) waypoint = {};
        }
        // New Stats / New Skills: a press holds the button with a click
        // (Sounds.txt 4, FUN_004a66e0 / FUN_004a6790); let go over it and it
        // opens the character panel / tree (FUN_004a6840 / FUN_004a6920).
        const auto shown = level_buttons_now();
        const bool on_stats = shown.stats_lit && !game_menu.open && over_stats_button(shown, mouse.x, mouse.y);
        const bool on_skills = shown.skills_lit && !game_menu.open && over_skills_button(shown, mouse.x, mouse.y);
        if (shown.stats_x < 0) stats_down = false;          // hidden lets go (FUN_004a6b30)
        if (shown.skills_x < 0) skills_down = false;
        const bool level_click = mouse.press_this_frame && (on_stats || on_skills);
        if (level_click) { (on_stats ? stats_down : skills_down) = true; audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0); }
        if (mouse.release_this_frame) {
            if (stats_down && on_stats) { char_open = !(shown.on_panel && char_open); stash_open = cube_open = quest_log.open = false; }   // 0x4a68d6: at 800x600 a toggle
            if (skills_down && on_skills) { tree_open = !(shown.on_panel && tree_open); inv_open = false; }
            stats_down = skills_down = false;
        }
        // The Help button takes its press without a click and opens Help on the release over it (FUN_004952b0, FUN_00495320).
        const bool on_help = help_button_shown() && d2d::rules::over_help_button(mouse.x, mouse.y, ui_width(), ui_height());
        const bool help_click = mouse.press_this_frame && on_help;
        if (help_click) help_button_down = true;
        if (mouse.release_this_frame && std::exchange(help_button_down, false) && on_help) toggle_help();
        // The run button: the same press and click (FUN_00499500); let go
        // over it and run toggles, as R does (FUN_004996a0).
        const bool on_run = !coop_hud_hidden() && over_run_button(mouse.x, mouse.y);
        const bool run_click = mouse.press_this_frame && on_run;
        if (run_click) { run_down = true; audio.play_sfx(*scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0); }
        if (mouse.release_this_frame) {
            if (run_down && on_run) toggle_run();
            run_down = false;
        }
        // A press on a globe turns its text on or off for good (FUN_00499500).
        const int globe = !coop_hud_hidden() && !view.dead && mouse.press_this_frame ? d2d::rules::globe_clicked(mouse.x, mouse.y, ui_width(), ui_height()) : 0;
        if (globe != 0) {
            bool& globe_text = globe == 1 ? life_text : mana_text;
            globe_text = !globe_text;
            if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { globe == 1 ? "show_hp_text" : "show_mp_text", globe_text ? "1" : "0" } }))
                d2d::log::warn("d2d.cfg: the globe's text not saved");
        }
        // Holding an item, a click on the world drops it (C→S 0x17).
        const bool bar_click = (!coop_hud_hidden() || skillbar.picking) && skillbar.click(mouse);
        if (held && mouse.press_this_frame && !item_click && !over_panel && !over_belt && !menu_click && !bar_click && !level_click && !help_click && !run_click && globe == 0
            && npc_menu.npc < 0 && speech.npc < 0 && store.npc < 0 && have_world)
            send(cmd::Drop{ held->id });
        const bool over_ui = over_panel || over_belt || menu_click || npc_menu.npc >= 0 || item_click || held || bar_click || level_click || help_click || run_click || globe != 0
                          || hud_click || game_menu.open || in_party_window();
        // A press on the UI stays the UI's while the button is held: no walk
        // starts under a menu that just closed.
        if (mouse.press_this_frame) press_on_ui = over_ui;
        else if (!mouse.down) press_on_ui = false;
        // The right button's: only a press the field took goes on while held (FUN_0044c180 sets
        // 0x7a0654 from the click map's answer; FUN_0044c2c0 sends held frames only while it's set).
        right_hold = hand_hold::right_latch(right_hold, mouse.rpress_this_frame, mouse.rdown, over_ui || press_on_ui);
        if (have_world) {
            const int hovered = hovered_monster();
            const int hovered_live = hovered >= 0 && view.monsters[std::size_t(hovered)].alive() ? view.monsters[std::size_t(hovered)].id : -1;
            click_target = hand_hold::click_target(click_target, (mouse.press_this_frame && !press_on_ui) || (mouse.rpress_this_frame && right_hold), hovered_live);
        }
        if (touch_enabled && last_device == touch::LastDevice::Touch
            && (touch_item_drag || (pad_field() && !touch_pointer.active))) {
            mouse.down = false;
            mouse.press_this_frame = false;
        }
        if (have_world) walk(mouse, over_ui || press_on_ui, audio, frame_ms, last_ms);
        // Walked away from the NPC whose windows are open: they shut, as Esc.
        // game.exe's panels leave no world to walk in; widescreen does
        // (deviations.md). 2 cells is ours: game.exe talks within 6 subtiles.
        if (const int npc_open = store.npc >= 0 ? store.npc : npc_menu.npc >= 0 ? npc_menu.npc : speech.npc;
            have_world && level && npc_open >= 0 && std::size_t(npc_open) < level->npcs.size() && std::size_t(npc_open) < view.npc_states.size()) {
            const auto& npc = level->npcs[std::size_t(npc_open)];
            const auto& state = view.npc_states[std::size_t(npc_open)];
            const float dx = (npc.path.empty() ? npc.x : state.x) - view.player.x, dy = (npc.path.empty() ? npc.y : state.y) - view.player.y;
            const bool npc_dead = state.mode == "DT" || state.mode == "DD";     // not `hidden`: Jerhyn is moved while he still speaks
            if (dx * dx + dy * dy > 2.f * 2.f || view.dead || npc_dead) {   // FUN_004b4380
                if (store.npc >= 0) { send(cmd::CloseTrade{}); inv_open = false; }
                npc_menu = {}; speech = {}; menu_after_speech = -1;
            }
        }
        std::erase_if(quest_quakes, [&](d2d::rules::QuestQuake& control) {
            return control.step(frame_ms, shake, [&] {
                if (const auto found = scene->sound_index.find("monster_diablo_taunt_1"); found != scene->sound_index.end())
                    audio.play_sfx(*scene, found->second, 1.f, 0);
            });
        });
        audio.quake(*scene, shake.step(frame_ms, shake_rng));
        play_cues(cues, audio, view.player.x, view.player.y, rng, frame_ms);
        object_sounds(audio, frame_ms, view.player.x, view.player.y);
        take_heard_sounds(audio, frame_ms);
        audio.stop_owners([&](int owner) { return owner > 0 ? std::ranges::contains(view.missiles, owner, &d2d::game::View::Shot::sound) : std::ranges::contains(object_loops, owner) || std::ranges::contains(state_loops, owner); });
        audio.track(view.player.x, view.player.y, [&](int owner) -> std::optional<std::pair<float, float>> {
            if (const auto shot = std::ranges::find(view.missiles, owner, &d2d::game::View::Shot::sound); owner > 0 && shot != view.missiles.end()) return std::pair{ shot->x, shot->y };
            if (const auto object = std::size_t(-1 - owner); owner < 0 && object < view.npc_states.size()) return std::pair{ view.npc_states[object].x, view.npc_states[object].y };
            if (std::ranges::contains(state_loops, owner)) return std::pair{ view.player.x, view.player.y };   // a state's loop is on the player
            return std::nullopt;
        });
        audio.pause_world(false);                  // a cinematic's hold ends
        audio.menu_paused = !net_game && !lan_host && (game_menu.open || controls.open);   // the world's sounds fade out (Audio::step_ducks); a hosted game plays on
        draw(framebuffer, mouse, frame_ms);
        // Screen Shot (FUN_004fa7a0): at most one a second, Screenshot%03d,
        // the first number free. d2d writes PNG in its screenshots folder
        // (deviations.md), game.exe JPEG in the game's.
        // 0x4fa840: the Print Screen key's.
        if (std::exchange(screenshot_wanted, false) && !shot_dir.empty() && wall_ms - last_shot_ms >= 1000) {
            last_shot_ms = wall_ms;            // wall time: a paused game's clock would hold the next one back
            for (int number = 0; number < 1000; ++number) {   // 0x4f9fb0
                const auto path = shot_dir / std::format("Screenshot{:03}.png", number);
                if (std::filesystem::exists(path)) continue;
                try {
                    d2d::screenshot::save_png(path, framebuffer.painted(), std::uint32_t(fb_width(framebuffer)), std::uint32_t(ui_height()));
                    d2d::log::info("screenshot: {}", path.string());
                } catch (const std::exception& error) { d2d::log::warn("screenshot: {}", error.what()); }
                break;
            }
        }
    }

// FUN_004a0200 after a voice line on a unit: in languages 6, 7 and 9 its
// string id goes over the unit for min(length, 254) x 8 + 125 frames
// (FUN_0049f410 -> FUN_00661110), its text "\xff\xff%d" for a player,
// "%d" for a monster (rules::voice_subtitle).
auto ClientSession::take_heard_sounds(Audio& audio, std::uint32_t frame_ms) -> void {
    for (const auto& [unit, sound] : std::exchange(audio.heard, {})) {
        if (!scene) continue;
        const int type = int(unit >> 32) - 1;
        const auto id = std::uint32_t(unit);
        int cls = -1;
        if (type == d2d::game::kSoundOnPlayer) {
            if (id == std::uint32_t(hero.id)) cls = int(character.header.cls);
            else if (const auto other = std::ranges::find(view.others, id, &d2d::game::View::OtherPlayer::id); other != view.others.end()) cls = other->cls;
        }
        const auto string = d2d::rules::voice_subtitle(scene->language, type, cls, sound);
        if (!string) continue;
        const auto length = std::to_string(*string).size() + (type == d2d::game::kSoundOnPlayer ? 2 : 0);
        // The host's older message on it (FUN_0049f410): ours is under the host's id for us.
        const bool on_us = type == d2d::game::kSoundOnPlayer && id == std::uint32_t(hero.id);
        net_said.erase(on_us && net_game ? std::uint64_t(net_game->self_id) : std::uint64_t(type) << 32 | id);
        subtitles[unit] = { std::uint16_t(*string), frame_ms + std::uint32_t(overhead_frames(length)) * kTickMs, {} };
    }
}

}  // namespace d2d::client
