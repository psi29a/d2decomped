// SPDX-License-Identifier: GPL-3.0-or-later
// The devctl verbs that drive and read the game for scripted tests
// (docs/control_channel.md): input (click, key, move, wheel), debug
// set-ups, and reads of the game's state (state, items, npcs, monsters,
// ground, menu). The frame-level ones (info, screenshot, quit) stay in
// main.cpp; `debug`'s sub-verbs are in debug_*.cpp beside this.
#pragma once

#include "audio/audio.hpp"
#include "common.hpp"
#include "debug.hpp"
#include "frontend/frontend.hpp"
#include "input/pad_glyph.hpp"
#include "panels/panels.hpp"
#include "platform.hpp"
#include "render/hit_flash.hpp"
#include "render/perspective.hpp"
#include "render/tile_blit.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "session.hpp"
#include "ui.hpp"
#include "window.hpp"

#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <devctl.hpp>
#include <hire_list.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace d2d::client {

// A screen's name in `state` replies.
const char* screen_name(Screen screen) {
    switch (screen) {
        case Screen::Title:      return "title";
        case Screen::Trademark:  return "trademark";
        case Screen::Credits:    return "credits";
        case Screen::CharSelect: return "charselect";
        case Screen::CharCreate: return "charcreate";
        case Screen::InGame:     return "ingame";
        case Screen::Video:      return "video";
        case Screen::Cinematics: return "cinematics";
        case Screen::Endgame:    return "endgame";
        case Screen::OtherMultiplayer: return "othermultiplayer";
        case Screen::TcpIp:      return "tcpip";
    }
    return "?";
}

// Registers them on `ch`. They capture main()'s loop locals by reference;
// the channel is only pumped inside that loop, so the captures never
// outlive it.
/**
 * Register game-loop debug commands for synthetic input and state inspection. Callbacks capture
 * loop-owned state by reference and must only be pumped while that state is alive.
 */
void register_game_verbs(d2d::devctl::Channel& channel, Window& win, Screen& screen, CharSelectUI& csu, CharCreateUI& character,
                         ClientSession& session, std::optional<Scene>& scene, Audio& audio) {
    auto click_verb = [&window = win](const std::vector<std::string>& args, std::uint8_t button) {
        if (args.size() < 3) return std::string("err click <x> <y> [down|up]\n");
        if (args.size() > 4 || (args.size() > 3 && args[3] != "down" && args[3] != "up")) return std::string("err click <x> <y> [down|up]\n");
        // Args are game pixels; queued events carry window coords and get
        // converted back by SDL_ConvertEventToRenderCoordinates on poll.
        float x = 0, y = 0;
        SDL_RenderCoordinatesToWindow(window.renderer, std::stof(args[1]), std::stof(args[2]), &x, &y);
        // Motion + down land in the next frame's poll, the up a frame later
        // (a press ends the frame's poll: pointer_events.cpp).
        // `down` or `up` pushes only that one, so a press can be held for
        // frames (a player's click lasts several).
        SDL_Event event{};
        event.motion = { .type = SDL_EVENT_MOUSE_MOTION, .windowID = SDL_GetWindowID(window.window), .x = x, .y = y };
        SDL_PushEvent(&event);
        for (auto type : { SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_BUTTON_UP }) {
            if (args.size() > 3 && (args[3] == "down") != (type == SDL_EVENT_MOUSE_BUTTON_DOWN)) continue;
            event = {};
            event.button = { .type = type, .windowID = SDL_GetWindowID(window.window),
                          .button = button,
                          .down = type == SDL_EVENT_MOUSE_BUTTON_DOWN,
                          .clicks = 1, .x = x, .y = y };
            SDL_PushEvent(&event);
        }
        return std::string("ok\n");
    };
    // By value: click_verb is this function's local (a [&] would dangle).
    channel.on("click", [click_verb](const std::vector<std::string>& verb_args) { return click_verb(verb_args, SDL_BUTTON_LEFT); });
    channel.on("rclick", [click_verb](const std::vector<std::string>& verb_args) { return click_verb(verb_args, SDL_BUTTON_RIGHT); });
    // Save the character now (character_store.hpp), as leaving the game does.
    channel.on("save", [&](const std::vector<std::string>&) -> std::string {
        if (screen != Screen::InGame) return "err not in a game\n";
        const std::string err = session.save();
        if (err.empty()) return "ok\n";
        return "err " + err + "\n";
    });
    // A command straight to the World, as a client sends one (protocol.hpp);
    // applied at its next tick.
    channel.on("cmd", [&](const std::vector<std::string>& verb_args) {
        auto float_arg = [&](std::size_t index) { return index < verb_args.size() ? std::stof(verb_args[index]) : 0.f; };
        auto int_arg = [&](std::size_t index, int fallback = -1) { return index < verb_args.size() ? std::atoi(verb_args[index].c_str()) : fallback; };
        const std::string verb = verb_args.size() > 1 ? verb_args[1] : "";
        if (verb == "move" && verb_args.size() >= 4) session.send(cmd::Move{ float_arg(2), float_arg(3), true });
        else if (verb == "skill" && verb_args.size() >= 5) session.send(cmd::UseSkill{ int_arg(2, 0), float_arg(3), float_arg(4), int_arg(5), int_arg(6, 0) != 0, int_arg(7) });
        else if (verb == "interact" && verb_args.size() >= 3) session.send(cmd::Interact{ int_arg(2) });
        else if (verb == "pickup" && verb_args.size() >= 3) session.send(cmd::Pickup{ int_arg(2) });
        else if (verb == "resurrect") session.send(cmd::Resurrect{});
        else if (verb == "stat" && verb_args.size() >= 3) session.send(cmd::StatPoint{ int_arg(2, 0), int_arg(3, 1) });
        else if (verb == "skillpt" && verb_args.size() >= 3) session.send(cmd::SkillPoint{ int_arg(2, 0) });
        else if (verb == "select" && verb_args.size() >= 4) session.send(cmd::SelectSkill{ int_arg(2, 0), int_arg(3, 0) != 0 });
        else if (verb == "belt" && verb_args.size() >= 3) session.send(cmd::UseBelt{ int_arg(2, 0), verb_args.size() >= 4 && verb_args[3] == "merc" });
        else if (verb == "waypoint" && verb_args.size() >= 4) session.send(cmd::Waypoint{ int_arg(2), int_arg(3, 0) });
        else if (verb == "caravan" && verb_args.size() >= 3) session.send(cmd::Caravan{ int_arg(2) });
        else if (verb == "imbue" && verb_args.size() >= 3) session.send(cmd::Imbue{ int_arg(2), int_arg(3, session.held ? session.held->id : -1) });   // [item]: the held one
        else if (verb == "place" && verb_args.size() >= 3) session.send(cmd::ObjectItem{ int_arg(2), int_arg(3, session.held ? session.held->id : -1), true });   // into an object's panel (the orifice)
        else if (verb == "hand" && verb_args.size() >= 3) session.send(cmd::ToCursor{ int_arg(2) });
        else if (verb == "use" && verb_args.size() >= 3) session.send(cmd::UseItem{ int_arg(2) });
        else if (verb == "grid" && verb_args.size() >= 4)    // the held item into the inventory (or "cube") at col, row
            session.send(cmd::ToGrid{ verb_args.size() >= 5 && verb_args[4] == "cube" ? d2d::d2s::item_panel::kCube : d2d::d2s::item_panel::kInventory, int_arg(2), int_arg(3) });
        else if (verb == "transmute") session.send(cmd::Transmute{});
        else if (verb == "said" && verb_args.size() >= 4) session.send(cmd::QuestMessage{ int_arg(2), int_arg(3, 0) });
        else if (verb == "chat" && verb_args.size() >= 3) session.send(cmd::Chat{ int_arg(2) });
        else if (verb == "trade" && verb_args.size() >= 3) session.send(cmd::OpenTrade{ int_arg(2), int_arg(3, 0) != 0 });
        else if (verb == "buy" && verb_args.size() >= 3) session.buy_stock(int_arg(2));
        else if (verb == "sell" && verb_args.size() >= 3) session.send(cmd::Sell{ int_arg(2) });
        else if (verb == "close") session.send(cmd::CloseTrade{});
        else return std::string("err cmd move <x> <y> | skill <id> <x> <y> [unit] [left] | interact <npc> | pickup <unit> | resurrect"
                                " | stat <stat> [n] | skillpt <index> | select <skill> <left> | belt <slot> | waypoint <npc> <level>"
                                " | caravan <npc> | imbue <npc> [item] | place <object> [item] | hand <item> | grid <col> <row> | use <item> | said <npc> <string> | chat <npc|-1>"
                                " | trade <npc> [gamble] | buy <stock> | sell <item> | close\n");
        return std::string("ok\n");
    });
    channel.on("key", [&](const std::vector<std::string>& args) {
        if (args.size() < 2) return std::string("err key <name>\n");
        SDL_Keycode key = SDL_GetKeyFromName(args[1].c_str());
        // A name with a space as underscores (`key AC_Back`, Android's Back).
        if (key == SDLK_UNKNOWN) { std::string spaced = args[1]; std::ranges::replace(spaced, '_', ' '); key = SDL_GetKeyFromName(spaced.c_str()); }
        if (key == SDLK_UNKNOWN) return std::string("err unknown key\n");
        for (auto type : { SDL_EVENT_KEY_DOWN, SDL_EVENT_KEY_UP }) {
            SDL_Event event{};
            event.key.type = type;
            event.key.windowID = SDL_GetWindowID(win.window);
            event.key.key = key;
            event.key.down = type == SDL_EVENT_KEY_DOWN;
            SDL_PushEvent(&event);
        }
        return std::string("ok\n");
    });
    // A virtual pad (SDL's, plugged in on first use) holds a button (or a
    // trigger, all the way) down or lets it go; the next frame's sample
    // reads it, as a real pad's.
    channel.on("pad", [](const std::vector<std::string>& args) {
        // Virtual SDL pads 0..3, each plugged in at its first use: `pad [n] <button> down|up`,
        // `pad [n] axis <leftx|lefty|rightx|righty> <-1..1>`, `pad <n> plug [deck]` (deck: the
        // Steam Deck's own controls' ids), `pad <n> unplug`.
        static std::array<SDL_Joystick*, 4> virtual_pads{};
        std::size_t first = 1, which = 0;
        if (args.size() > 1 && args[1].size() == 1 && args[1][0] >= '0' && args[1][0] <= '3') { which = std::size_t(args[1][0] - '0'); first = 2; }
        const auto word = [&](std::size_t nth) { return first + nth < args.size() ? args[first + nth] : std::string(); };
        auto& handle = virtual_pads[which];
        const auto plug = [&](bool deck) -> std::string {
            if (handle) return {};
            SDL_VirtualJoystickDesc desc;
            SDL_INIT_INTERFACE(&desc);
            desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
            desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
            desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
            desc.vendor_id = deck ? 0x28de : 0x0d2d;
            desc.product_id = deck ? 0x1205 : Uint16(0x0100 + which);   // one key per index: a replug is the same pad
            desc.name = deck ? "devctl Steam Deck pad" : "devctl pad";
            const SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
            handle = id ? SDL_OpenJoystick(id) : nullptr;
            return handle ? std::string() : "err " + std::string(SDL_GetError()) + "\n";
        };
        if (word(0) == "plug") { const auto err = plug(word(1) == "deck"); return err.empty() ? std::string("ok\n") : err; }
        if (word(0) == "unplug") {
            if (handle) { const SDL_JoystickID id = SDL_GetJoystickID(handle); SDL_CloseJoystick(handle); SDL_DetachVirtualJoystick(id); handle = nullptr; }
            return std::string("ok\n");
        }
        if (word(0) == "axis") {
            const SDL_GamepadAxis stick = SDL_GetGamepadAxisFromString(word(1).c_str());
            if (stick == SDL_GAMEPAD_AXIS_INVALID || word(2).empty()) return std::string("err pad [n] axis <leftx|lefty|rightx|righty> <-1..1>\n");
            if (const auto err = plug(false); !err.empty()) return err;
            SDL_SetJoystickVirtualAxis(handle, stick, Sint16(std::clamp(std::stof(word(2)), -1.f, 1.f) * SDL_JOYSTICK_AXIS_MAX));
            return std::string("ok\n");
        }
        if (word(1) != "down" && word(1) != "up") return std::string("err pad [n] <button> down|up\n");
        const SDL_GamepadButton button = SDL_GetGamepadButtonFromString(word(0).c_str());
        const SDL_GamepadAxis trigger = SDL_GetGamepadAxisFromString(word(0).c_str());
        const bool is_trigger = trigger == SDL_GAMEPAD_AXIS_LEFT_TRIGGER || trigger == SDL_GAMEPAD_AXIS_RIGHT_TRIGGER;
        if (button == SDL_GAMEPAD_BUTTON_INVALID && !is_trigger) return std::string("err unknown button (a, b, x, y, dpleft, leftshoulder, lefttrigger, ...)\n");
        if (const auto err = plug(false); !err.empty()) return err;
        // Raw joystick triggers rest at -32768; SDL maps that to gamepad zero.
        if (is_trigger) SDL_SetJoystickVirtualAxis(handle, trigger, word(1) == "down" ? SDL_JOYSTICK_AXIS_MAX : SDL_JOYSTICK_AXIS_MIN);
        else SDL_SetJoystickVirtualButton(handle, button, word(1) == "down");
        return std::string("ok\n");
    });
    channel.on("text", [&](const std::vector<std::string>& args) {
        if (args.size() < 2) return std::string("err text <words>\n");
        static std::string typed;   // SDL keeps the pointer until the event is read
        typed.clear();
        for (std::size_t index = 1; index < args.size(); ++index) typed += (index > 1 ? " " : "") + args[index];
        SDL_Event event{};
        event.text = { .type = SDL_EVENT_TEXT_INPUT, .windowID = SDL_GetWindowID(win.window), .text = typed.c_str() };
        SDL_PushEvent(&event);
        return std::string("ok\n");
    });
    channel.on("move", [&](const std::vector<std::string>& args) {
        if (args.size() < 3) return std::string("err move <x> <y>\n");
        float x = 0, y = 0;
        SDL_RenderCoordinatesToWindow(win.renderer, std::stof(args[1]), std::stof(args[2]), &x, &y);
        SDL_Event event{};
        event.motion = { .type = SDL_EVENT_MOUSE_MOTION, .windowID = SDL_GetWindowID(win.window), .x = x, .y = y };
        SDL_PushEvent(&event);
        return std::string("ok\n");
    });
    channel.on("touch", [&window = win](const std::vector<std::string>& args) {
        if (args.size() != 5) return std::string("err touch <finger> down|move|up|cancel <x> <y>\n");
        SDL_Event event{};
        event.type = args[2] == "down" ? SDL_EVENT_FINGER_DOWN : args[2] == "move" ? SDL_EVENT_FINGER_MOTION
                   : args[2] == "up" ? SDL_EVENT_FINGER_UP : args[2] == "cancel" ? SDL_EVENT_FINGER_CANCELED : SDL_EVENT_FIRST;
        if (event.type == SDL_EVENT_FIRST) return std::string("err touch phase\n");
        event.tfinger.touchID = 1;
        event.tfinger.fingerID = std::strtoull(args[1].c_str(), nullptr, 10);
        event.tfinger.windowID = SDL_GetWindowID(window.window);
        // As a share of the window, its black bars with it, as SDL gives a finger.
        float window_x = 0, window_y = 0;
        int window_wide = 1, window_high = 1;
        SDL_RenderCoordinatesToWindow(window.renderer, std::stof(args[3]), std::stof(args[4]), &window_x, &window_y);
        SDL_GetWindowSize(window.window, &window_wide, &window_high);
        event.tfinger.x = window_x / float(std::max(1, window_wide));
        event.tfinger.y = window_y / float(std::max(1, window_high));
        SDL_PushEvent(&event);
        return std::string("ok\n");
    });
    // `touchat <control> [which]`: a touch control's middle as it stands, for `touch`, and its box; what isn't up is an err.
    channel.on("touchat", [&](const std::vector<std::string>& args) {
        if (args.size() < 2) return std::string("err touchat <control> [which]\n");
        std::string which;
        for (std::size_t word = 2; word < args.size(); ++word) which += (word > 2 ? " " : "") + args[word];
        const auto box = session.touch_named(args[1], which);
        if (!box.shown()) return std::string("err touchat: not there\n");
        return std::format("ok {} {} {} {} {} {}\n", int(box.centre_x()), int(box.centre_y()), int(box.x), int(box.y), int(box.width), int(box.height));
    });
    channel.on("wheel", [&](const std::vector<std::string>& args) {
        if (args.size() < 2) return std::string("err wheel <dy>\n");
        SDL_Event event{};
        event.wheel = { .type = SDL_EVENT_MOUSE_WHEEL, .windowID = SDL_GetWindowID(win.window),
                     .y = float(std::stoi(args[1])) };
        SDL_PushEvent(&event);
        return std::string("ok\n");
    });
    // `debug <sub-verb>`: debug_*.cpp, one handler each.
    channel.on("debug", [debug = std::make_shared<DebugVerbs>(character, session, scene)](const std::vector<std::string>& args) {
        return debug->run(args);
    });
    // Every item of the in-game character with its hover text, one item
    // per paragraph (headless check for the tooltips).
    // The d-pad's boxes on the open panels: x y width height side item name, the cursor's with a *.
    channel.on("snaps", [&](const std::vector<std::string>&) {
        std::string out;
        const auto boxes = session.pad_boxes();
        const int under = pad::box_at(boxes, session.pad_items.cursor.first, session.pad_items.cursor.second);
        for (int index = 0; index < int(boxes.size()); ++index) {
            const auto& box = boxes[std::size_t(index)];
            out += std::format("{}{} {} {} {} {} {} {}\n", index == under ? "*" : "", box.x, box.y, box.width, box.height, int(box.side), box.item, box.name);
        }
        return out + "ok\n";
    });
    channel.on("items", [&](const std::vector<std::string>&) {
        if (!scene) return std::string("err no scene\n");
        std::string out;
        const auto hover_wearer = d2d::game::wearer(*scene, character.character_class, character.items, character.stats);
        for (const auto& item : character.items) {
            out += "[" + item.code + " loc=" + std::to_string(item.location) + " slot=" + std::to_string(item.slot)
                 + " q=" + std::to_string(item.quality) + " panel=" + std::to_string(item.panel) + " id=" + std::to_string(item.id)
                 + std::format(" size={}x{}", d2d::rules::item_size(scene->rules, item.code).first, d2d::rules::item_size(scene->rules, item.code).second)
                 + " at=" + std::to_string(item.column) + "," + std::to_string(item.row) + "]\n";
            for (const auto& line : item_lines(*scene, item, hover_wearer.lvl, &hover_wearer))
                out += "  " + d2d::tbl::plain_text(line.text) + "\n";
        }
        return out + "ok\n";
    });
    // Named NPCs/objects with their feet on screen (game pixels) and
    // whether they have an NPC menu: "<name>\t<x>\t<y>\t<menu 0/1>".
    channel.on("npcs", [&](const std::vector<std::string>&) {
        if (!scene) return std::string("err no scene\n");
        std::string out;
        for (std::size_t i = 0; i < session.level->npcs.size(); ++i) {
            const auto& npc = session.level->npcs[i];
            const auto& states = session.view.npc_states;            // as drawn (a LAN joiner's are the host's)
            if (npc.name.empty() || (i < states.size() && states[i].hidden)) continue;
            const bool live = i < states.size() && !npc.path.empty();
            const float dx = (live ? states[i].x : npc.x) - session.player.x, dy = (live ? states[i].y : npc.y) - session.player.y;
            const auto [screen_x, screen_y, size] = Perspective(ui_width()).at(dx, dy);
            const bool menu = std::ranges::any_of(kNpcMenus, [&](const NpcMenu& menu_entry) { return menu_entry.hc_idx == npc.hc_idx; });
            out += std::format("{}\t{}\t{}\t{}\t{}\t{:.1f}\t{:.1f}\n", npc.name, screen_x, screen_y, menu ? 1 : 0, i, dx + session.player.x, dy + session.player.y);
        }
        return out + "ok\n";
    });
    // The Blood Moor's monsters (kept while in town too):
    // "<id>\t<x>\t<y>\t<sx>\t<sy>\t<hp>/<max>\t<mode>" — cells in the moor,
    // feet on screen (game pixels, meaningful while in the moor).
    channel.on("monsters", [&](const std::vector<std::string>&) {
        if (!scene) return std::string("err no scene\n");
        std::string out;
        for (const auto& monster : session.net_game ? session.view.monsters : session.fight.monsters) {   // a joined game: the host's
            if (monster.gone) continue;                                                        // left the game
            const float dx = monster.unit.x - session.player.x, dy = monster.unit.y - session.player.y;
            const auto [screen_x, screen_y, size] = Perspective(ui_width()).at(dx, dy);
            static constexpr std::array<const char*, 5> kBoss = { "-", "champion", "unique", "superunique", "minion" };
            std::string mods;
            for (const int mod : monster.mods) mods += (mods.empty() ? "" : ",") + std::to_string(mod);
            const std::string row = monster.seq_frame >= 0 ? std::format("{}:{}", monster.seq_mode, monster.seq_frame) : "-";   // a sequence's row as drawn
            out += std::format("{}\t{:.2f}\t{:.2f}\t{}\t{}\t{}/{}\t{}\t{}\t{}\tlvl{}\t{}\t#{}\t{}\n", scene->monsters.types[std::size_t(monster.type)].id,
                               monster.unit.x, monster.unit.y, screen_x, screen_y, monster.hit_points, monster.stats.hit_points, monster.mode, kBoss[std::size_t(monster.boss)], mods.empty() ? "-" : mods,
                               monster.stats.level, monster.npc.name, monster.id, row);
        }
        return out + "ok\n";
    });
    // Loot on the ground: "<code>\t<label>\t<sx>\t<sy>" (feet on screen, game pixels).
    channel.on("ground", [&](const std::vector<std::string>&) {
        std::string out;
        for (const auto& ground_item : session.net_game ? session.view.ground : session.loot.ground) {   // a joined game: the host's
            const auto feet = Perspective(ui_width()).at(ground_item.x - session.player.x, ground_item.y - session.player.y);
            out += std::format("{}\t{}\t{}\t{}\t#{}\t{:.1f}\t{:.1f}\n", ground_item.item.code, d2d::tbl::plain_text(ground_item.label),
                               feet.x, feet.y, ground_item.id, ground_item.x, ground_item.y);
        }
        return out + "ok\n";
    });
    // The open NPC menu's lines: "<text>\t<x>\t<y>" with a point inside
    // each (game pixels), header first; then its list box's rows shown.
    channel.on("menu", [&](const std::vector<std::string>&) {
        std::string out;
        int base = session.npc_menu.y;
        for (const auto& line : session.npc_menu.lines) {
            base += line.height;
            out += line.text + "\t" + std::to_string(session.npc_menu.x + session.npc_menu.box_width / 2) + "\t"
                 + std::to_string(base - 4) + "\n";
        }
        if (const auto& list = session.npc_menu.list) {   // the list box's rows shown, after the lines: each row's first line
            const auto counts = session.npc_menu.list_lines();
            const int first = session.npc_menu.scroll;
            int top = 0;
            const int shown = d2d::rules::list_rows_shown(list->box, counts, first);   // all fitting: the whole count, not the count from `first`
            for (int row = first; row < first + shown && row < int(list->rows.size()); ++row) {
                const int tall = counts[std::size_t(row)] * list->box.line_height;
                out += list->rows[std::size_t(row)].lines[0] + "\t" + std::to_string(list->box.x + 0x20) + "\t" + std::to_string(list->box.y + 0xc + top + tall / 2) + "\n";
                top += tall + list->box.row_gap;
            }
        }
        return out + "ok\n";
    });
    channel.on("state", [&](const std::vector<std::string>&) {
        return std::string("screen=") + screen_name(screen)
             + " clock=" + std::to_string(session.now_ms)
             + " save=" + std::to_string(csu.selected)
             + " scroll=" + std::to_string(csu.scroll)
             + " class=" + std::to_string(character.selected)
             + " name=" + (screen == Screen::CharSelect && scene && csu.selected >= 0 && std::size_t(csu.selected) < scene->saves.size()
                           ? std::string(scene->saves[std::size_t(csu.selected)].name) : character.name)
             + " hardcore=" + (character.hardcore ? "1" : "0")
             + " difficulty=" + std::to_string((screen == Screen::CharSelect && scene && csu.selected >= 0 && std::size_t(csu.selected) < scene->saves.size()
                                                ? scene->saves[std::size_t(csu.selected)] : character.header).active_difficulty())
             + (csu.pick_difficulty ? "?" : "")
             + " cam=" + std::format("{:.2f},{:.2f}", session.player.x, session.player.y)
             + " walking=" + (session.player.walking ? "1" : "0") + " dir=" + std::to_string(session.player.dir)
             + " saves=" + std::to_string(scene ? scene->saves.size() : 0)
             + " aura=" + std::to_string(session.view.aura)
             + " hotkeys=" + [&] {
                 std::string out;
                 for (const auto binding : session.character.header.hotkeys) {
                     if (!out.empty()) out += ",";
                     out += std::to_string(binding);
                 }
                 return out;
             }()
             + " character_panel=" + std::to_string(session.char_open)
             + " quests=" + std::to_string(session.quest_log.open)
             + " quest_replay=" + std::to_string(session.quest_log.replaying())
             + " touch_page=" + std::to_string(session.touch_input.alternate)
             + " touch_last=" + (session.last_device == touch::LastDevice::Touch ? "1" : "0")
             + " touch_aiming=" + std::to_string(session.touch_input.aiming)
             + " touch_bag=" + std::to_string(session.touch_bag_up()) + " touch_card=" + std::to_string(session.touch_bag.chosen)
             + " touch_panel=" + std::to_string(int(session.touch_page())) + " touch_asks=" + std::to_string(int(session.touch_page_ask))   // touch::Page, PageAsk
             + " touch_planned=" + std::to_string(session.touch_plan.total())
             + " touch_item_finger=" + std::to_string(session.touch_item_finger)
             + " touch_skill=" + std::to_string(session.touch_input.preview.skill)
             + " touch_target=" + std::to_string(session.touch_input.preview.unit)
             + " touch_point=" + std::to_string(session.touch_input.preview.x) + "," + std::to_string(session.touch_input.preview.y)
             + " touch_move=" + std::to_string(session.touch_input.move_x) + "," + std::to_string(session.touch_input.move_y)
             + " pad_south=" + [&] {
                   const auto found = session.skill_sheets.find(session.sheet_key(character.name));
                   return std::to_string(found == session.skill_sheets.end() ? 0 : found->second.slot(false, 0));
               }()
             + " panel_tab=" + std::to_string(session.pad_panel())
             + " radial_skill=" + std::to_string(session.wheel_at >= 0 && session.wheel_at < int(session.wheel_ids.size()) ? session.wheel_ids[std::size_t(session.wheel_at)] : -1)
             + " loot_at=" + std::to_string(session.looting() ? session.loot_chooser.radial.selected_id() : -1)
             + " loot_left=" + std::to_string(session.looting() ? session.loot_chooser.radial.left() : 0)
             + " radial_at=" + std::to_string(session.wheel_at)
             + " assignment=" + pad::plain(session.pad_family, session.assignment_feedback)
             + " prompt=" + pad::plain(session.pad_family, session.pad_items.bar.empty() ? session.skillbar.mode_hint : session.pad_bar_text())
             + " pad_note=" + (session.now_ms < session.pad_items.note_until ? session.pad_items.note : std::string())
             + " inventory=" + (session.inv_open ? "1" : "0")
             + " identify=" + std::to_string(session.identify_with)
             + " pad_field=" + (session.pad_field() ? "1" : "0")
             + " gold_box=" + (session.gold_box ? (session.gold_box->amount.empty() ? "0" : session.gold_box->amount) : "-")
             + " stash=" + (session.stash_open ? "1" : "0")
             + " cube=" + (session.cube_open ? "1" : "0")
             + " store=" + std::to_string(session.store.npc >= 0 ? session.store.vendor : -1) + " store_tab=" + std::to_string(session.store.tab)
             + " store_mode=" + std::to_string(session.store.mode)
             + " gold=" + std::to_string(character.stats.get(d2d::d2s::kGold))
             + " statpts=" + std::to_string(character.stats.get(d2d::d2s::kStatPts))
             + " str=" + std::to_string(character.stats.get(d2d::d2s::kStr))
             + " life=" + std::to_string(character.stats.fixed(d2d::d2s::kLife)) + "/" + std::to_string(character.stats.fixed(d2d::d2s::kMaxLife))
             + " mana=" + std::to_string(character.stats.fixed(d2d::d2s::kMana)) + "/" + std::to_string(character.stats.fixed(d2d::d2s::kMaxMana))
             + " stamina=" + std::to_string(character.stats.values[d2d::d2s::kStamina]) + "/" + std::to_string(character.stats.values[d2d::d2s::kMaxStamina])
             + " level=" + std::to_string(character.stats.get(d2d::d2s::kLevel)) + " exp=" + std::to_string(character.stats.get(d2d::d2s::kExp))
             + " pmode=" + (session.hero.pmode >= 0 ? kModeCode[session.hero.pmode] : "-")
             + " missiles=" + std::to_string(session.fight.missiles.size())
             + " pets=" + [&]() -> std::string { std::string list; for (const auto& pet : session.hero.pets) list += (list.empty() ? "" : ",") + std::to_string(pet.monster.hit_points) + "/" + std::to_string(pet.monster.stats.hit_points) + ":" + std::string(pet.monster.mode); if (list.empty()) return "-"; return list; }()
             + " lskill=" + std::to_string(session.skillbar.left) + " rskill=" + std::to_string(session.skillbar.right)
             + " picker=" + std::to_string(session.skillbar.picking) + " hover=" + std::to_string(session.hovered_npc) + " hireling=" + std::to_string(int(session.hireling.open)) + " help=" + std::to_string(int(session.help.open)) + " wset=" + std::to_string(character.header.weapon_set)
             + " extras=" + std::to_string(int(session.wasd_move)) + "," + std::to_string(int(session.world.autoloot_gold))   // some of D2D Options, as they run
             + "," + std::to_string(int(g_coloured_light)) + "," + std::to_string(int(g_hit_flash)) + "," + std::to_string(int(g_smooth_floors))
             + " ladder=" + std::to_string(int(session.world.ladder_runewords))
             + " choices=" + [&]() -> std::string {        // D2D Options' values, in extras::kChoices' order
                   std::string list;
                   for (const auto& now : session.game_menu.choice_now) list += (list.empty() ? "" : ",") + now;
                   return list;
               }()
             + " view=" + std::to_string(g_view_width) + "x" + std::to_string(g_fb_height)
             + " gamemenu=" + std::to_string(session.game_menu.open ? session.game_menu.menu + 1 : 0) + ":" + std::to_string(session.game_menu.sel)
             + " mini=" + (session.mini.open ? "1" : "0") + " volume=" + std::to_string(audio.master_volume) + "," + std::to_string(audio.music_volume)
             + " charges=" + [&]() -> std::string {
                   std::string charges;
                   for (const auto& charge : session.hero.charges) charges += std::format("{}{}:{}", charges.empty() ? "" : ",", charge.skill, charge.count);
                   if (charges.empty()) return "-";
                   return charges;
               }()
             + " skillpts=" + std::to_string(character.stats.get(d2d::d2s::kSkillPts))
             + " tree=" + (session.tree_open ? std::to_string(session.tree_tab) : "0")
             + " waypoint=" + std::to_string(session.waypoint.open ? int(scene->waypoint_levels[std::size_t(session.waypoint.tab)].size()) : 0)
             + " items=" + std::to_string(character.items.size())
             + " held=" + (session.held ? session.held->code : "-")
             + " pad_foe=" + std::to_string(scene && session.have_world ? session.pad_attack_pick().id : -1) + " pad_lock=" + std::to_string(session.pad.locked)
             + " pad_target=" + std::to_string(session.pad.target)   // Attack's pick, the locked one, the last cast's: monsters' ids, -1 none
             + " useitem=" + std::to_string(int(session.use_item.state))
             + " unid=" + std::to_string(d2d::rules::unidentified(character.items))
             + " merc=" + (session.merc ? std::format("{:.1f},{:.1f}", session.merc->unit.x, session.merc->unit.y) + ":" + session.hero.merc_npc->code : std::string("-"))
             + " menu=" + std::to_string(session.npc_menu.npc >= 0 ? int(session.npc_menu.lines.size()) : 0)
             + " talking=" + std::to_string(session.hero.talking[0])
             + " automap=" + std::to_string(session.automap.open ? int(session.automap.cells.size()) : 0)
             + " speech=" + std::to_string(session.speech.npc >= 0 ? int(session.speech.lines.size()) : 0)
             + " voice=" + std::to_string(audio.voice_sound())
             + " music=" + std::to_string(audio.music.sound)
             + " music_old=" + std::to_string(audio.music_old.sound)
             + " quake=" + std::format("{},{},{},{},{}", session.shake.envelope(session.now_ms), session.shake.offset.first, session.shake.offset.second,
                                         audio.quake_loop.sound, audio.quake_level)
             + " sfx=" + [&]() -> std::string {   // world sounds on: Sounds.txt index:owner:gain (left/right when split), p = paused
                   std::string playing;
                   for (const auto& sfx_channel : audio.sfx) {
                       ALint source_state = AL_STOPPED;
                       ALfloat gain = 0.f, right_gain = 0.f;
                       if (sfx_channel.src) { alGetSourcei(sfx_channel.src, AL_SOURCE_STATE, &source_state); alGetSourcef(sfx_channel.src, AL_GAIN, &gain); }
                       if (sfx_channel.right_src) alGetSourcef(sfx_channel.right_src, AL_GAIN, &right_gain);
                       if (source_state == AL_PLAYING || source_state == AL_PAUSED)
                           playing += std::format("{}{}:{}:{:.2f}{}{}", playing.empty() ? "" : ",", sfx_channel.sound, sfx_channel.owner, gain,
                                                  sfx_channel.right_src ? std::format("/{:.2f}", right_gain) : std::string(), source_state == AL_PAUSED ? "p" : "");
                   }
                   if (playing.empty()) return "-";
                   return playing;
               }()
             + "\nok\n";
    });
}

}  // namespace d2d::client
