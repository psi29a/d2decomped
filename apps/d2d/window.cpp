// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for window.hpp: SDL events.
#include "window.hpp"

#include "panels/controls.hpp"

#include "d2d_icon.hpp"
#include "frontend/edit_input.hpp"
#include "platform.hpp"
#include "ui.hpp"

#include <edit_box.hpp>
#include <log.hpp>
#include <text_units.hpp>
#include <userdir.hpp>
#include <wheel.hpp>

#include <atomic>
#include <cstddef>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

void set_icon(SDL_Window* window) {
    SDL_Surface* icon = SDL_LoadBMP_IO(SDL_IOFromConstMem(kIconBmp, sizeof kIconBmp), true);
    if (!icon) { d2d::log::warn("icon: {}", SDL_GetError()); return; }
    SDL_SetWindowIcon(window, icon);
    SDL_DestroySurface(icon);
}

void Window::close() {
    if (cursor) SDL_DestroyCursor(std::exchange(cursor, nullptr));
    if (texture) SDL_DestroyTexture(std::exchange(texture, nullptr));
    if (renderer && !gpu) SDL_DestroyRenderer(renderer);
    renderer = nullptr;
    gpu.reset();
    if (window) SDL_DestroyWindow(std::exchange(window, nullptr));
}

bool Window::make_texture() {
    // VSync avoids tearing AND caps our frame rate at the monitor refresh, the primary yield
    // mechanism. Failure is not fatal; pace_frame() delays anyway as a floor.
    SDL_SetRenderVSync(renderer, vsync ? 1 : 0);
    SDL_SetRenderLogicalPresentation(renderer, view_w, view_h, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    // RGBA32 is defined as ABGR8888 on LE / RGBA8888 on BE: memory order is always (r, g, b, a), matching our framebuffer.
    texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STREAMING, view_w, view_h);
    if (!texture) { d2d::log::error("SDL_CreateTexture: {}", SDL_GetError()); return false; }
    SDL_SetTextureScaleMode(texture, scale_mode);
    return true;
}

bool Window::use_software() {
    if (texture) SDL_DestroyTexture(std::exchange(texture, nullptr));
    if (gpu) d2d::log::warn("renderer {}: given up, software paints from here on", renderer_name);
    gpu.reset();
    renderer = SDL_CreateRenderer(window, nullptr);
    if (!renderer) { d2d::log::error("SDL_CreateRenderer: {}", SDL_GetError()); return false; }
    return make_texture();
}

// A key for a menu's edit box, in its place among the letters. Ctrl or Cmd with A, C, V or X brings no letter.
static void edit_key(const SDL_KeyboardEvent& key, std::vector<EditInput>& edits) {
    using d2d::rules::EditCommand;
    using d2d::rules::EditKey;
    const bool shift = (key.mod & SDL_KMOD_SHIFT) != 0;
    const auto pressed = [&](EditKey which) { edits.push_back({ .kind = EditInput::Kind::key, .key = which, .shift = shift }); };
    const auto told = [&](EditCommand what) { edits.push_back({ .kind = EditInput::Kind::command, .command = what }); };
    if ((key.mod & (SDL_KMOD_CTRL | SDL_KMOD_GUI)) != 0) {
        if (key.key == SDLK_A) told(EditCommand::all);
        else if (key.key == SDLK_C) told(EditCommand::copy);
        else if (key.key == SDLK_V) told(EditCommand::paste);
        else if (key.key == SDLK_X) told(EditCommand::cut);
        return;
    }
    switch (key.key) {
        case SDLK_BACKSPACE: pressed(EditKey::back); break;
        case SDLK_DELETE: pressed(EditKey::del); break;
        case SDLK_HOME: pressed(EditKey::home); break;
        case SDLK_END: pressed(EditKey::end); break;
        case SDLK_LEFT: pressed(EditKey::left); break;
        case SDLK_RIGHT: pressed(EditKey::right); break;
        case SDLK_UP: pressed(EditKey::up); break;
        case SDLK_DOWN: pressed(EditKey::down); break;
        case SDLK_RETURN: case SDLK_KP_ENTER: edits.push_back({ .kind = EditInput::Kind::enter }); break;
        default: break;
    }
}

void handle_sdl_events(SDL_Event& event, Mouse& mouse, Screen& current_screen,
                       std::string& text_input, bool& text_backspace,
                       std::vector<SDL_Keycode>& keys, std::vector<EditInput>& edits, std::atomic<bool>& quit) {
    // SDL_EVENT_QUIT fires on app-level termination (Cmd-Q, all windows
    // closed). WINDOW_CLOSE_REQUESTED fires when a specific window's ✕
    // is clicked — SDL3 does NOT auto-promote it to QUIT. Both mean
    // "user wants out" for us since we're single-window.
    if (event.type == SDL_EVENT_QUIT ||
        event.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
        quit = true; return;
    }
    // Cmd-Q backup — some window managers eat the SDL_EVENT_QUIT.
    if (event.type == SDL_EVENT_KEY_DOWN &&
        event.key.key == SDLK_Q && (event.key.mod & SDL_KMOD_GUI)) {
        quit = true; return;
    }
    // Alt+Enter: borderless fullscreen <-> window, kept in d2d.cfg once the
    // window manager has made the switch (the request is asynchronous and
    // can be denied). Only a switch asked for here is kept: one the system
    // makes (Gamescope) leaves the setting alone. A phone or tablet stays
    // fullscreen (Window::open): no toggle there.
    static bool toggled = false;
#if !defined(SDL_PLATFORM_ANDROID) && !defined(SDL_PLATFORM_IOS)
    if (event.type == SDL_EVENT_KEY_DOWN && !event.key.repeat &&
        (event.key.key == SDLK_RETURN || event.key.key == SDLK_KP_ENTER) && (event.key.mod & SDL_KMOD_ALT)) {
        if (SDL_Window* window = SDL_GetWindowFromEvent(&event)) {
            const bool fullscreen = (SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) == 0;
            if (!SDL_SetWindowFullscreen(window, fullscreen)) { d2d::log::warn("fullscreen: {}", SDL_GetError()); return; }
            toggled = true;
        }
        return;
    }
#endif
    if (toggled && (event.type == SDL_EVENT_WINDOW_ENTER_FULLSCREEN || event.type == SDL_EVENT_WINDOW_LEAVE_FULLSCREEN)) {
        toggled = false;
        if (!d2d::userdir::save_cfg(d2d::userdir::user_dir("d2d") / "d2d.cfg", { { "fullscreen", event.type == SDL_EVENT_WINDOW_ENTER_FULLSCREEN ? "1" : "0" } }))
            d2d::log::warn("fullscreen: d2d.cfg not saved");
        return;
    }
    if (event.type == SDL_EVENT_KEY_DOWN) {
        mouse.any_key = mouse.any_key || !event.key.repeat;
        edit_key(event.key, edits);
        if (event.key.key == SDLK_ESCAPE) {
            // Esc pops one layer up:
            //   Title       -> quit
            //   CharCreate  -> its EXIT, a box's button first — handled there
            //   InGame      -> closes an open panel, else CharSelect (the
            //                  roster; matches D2) — handled in-game
            //   TcpIp       -> its CANCEL, the join box's first — handled there
            //   CharSelect  -> a join error's OK, else Title — handled there
            //   everything else -> Title
            switch (current_screen) {
                case Screen::Title:      quit = true; break;
                case Screen::CharCreate:
                case Screen::InGame:
                case Screen::TcpIp:
                case Screen::CharSelect: keys.push_back(event.key.key); break;
                default:                 current_screen = Screen::Title; break;
            }
        } else if (event.key.key == SDLK_BACKSPACE) {
            text_backspace = true;
            if (current_screen == Screen::InGame || current_screen == Screen::Trademark) keys.push_back(event.key.key);   // typing chat or a trade's gold
        } else {
            keys.push_back(event.key.key);   // per-screen key handling
        }
    } else if (event.type == SDL_EVENT_TEXT_INPUT) {
        // ev.text.text is UTF-8, as d2d's text (tbl text_units.hpp): keep each printable 16-bit unit; a
        // character past 0xffff (4 bytes) has none, game.exe's text being wchar.
        const std::string_view typed = event.text.text;
        for (std::size_t at = 0; at < typed.size();) {
            const auto [unit, length] = d2d::tbl::unit_at(typed, at);
            if (unit < 0x20 || unit == 0x7f || (length == 1 && unit >= 0x80)) { at += length; continue; }
            text_input.append(typed.substr(at, length));
            edits.push_back({ .kind = EditInput::Kind::letter, .unit = unit });
            at += length;
        }
    } else if (event.type == SDL_EVENT_MOUSE_MOTION) {
        mouse.x = int(event.motion.x);
        mouse.y = int(event.motion.y);
    } else if (event.type == SDL_EVENT_MOUSE_BUTTON_DOWN) {
        mouse.x = int(event.button.x);
        mouse.y = int(event.button.y);
        if (event.button.button == SDL_BUTTON_LEFT) {
            mouse.down = true;
            mouse.press_this_frame = true;
        } else if (event.button.button == SDL_BUTTON_RIGHT) {
            mouse.rpress_this_frame = true;
            mouse.rdown = true;   // let go: main's loop, once no source holds it
        // 0x44c470, 0x44c4d0: middle, X1 / X2.
        } else if (current_screen == Screen::InGame && (event.button.button == SDL_BUTTON_MIDDLE || event.button.button == SDL_BUTTON_X1 || event.button.button == SDL_BUTTON_X2)) {
            // The key config's Mouse 3..5 (SDL's right button, 3, sits between middle and X1).
            keys.push_back(kMouseKey + SDL_Keycode(event.button.button == SDL_BUTTON_MIDDLE ? 0 : event.button.button == SDL_BUTTON_X1 ? 1 : 2));
        }
    } else if (event.type == SDL_EVENT_MOUSE_WHEEL) {
        // Whole ticks from y: integer_y is SDL 3.2.12+ (Debian 13 has 3.2.10, #58).
        static float wheel_rest = 0.f;
        wheel_rest += event.wheel.y;
        const int ticks = int(wheel_rest);
        wheel_rest -= float(ticks);
        mouse.wheel += ticks;
        static float turn = 0.f;
        const int step = d2d::rules::wheel_step(turn, event.wheel.y);
        mouse.wheel_up += step > 0;
        mouse.wheel_down += step < 0;
    } else if (event.type == SDL_EVENT_MOUSE_BUTTON_UP) {
        mouse.x = int(event.button.x);
        mouse.y = int(event.button.y);
        if (event.button.button == SDL_BUTTON_LEFT) {
            mouse.down = false;
            mouse.release_this_frame = true;
        } else if (event.button.button == SDL_BUTTON_RIGHT) {
            mouse.rrelease_this_frame = true;
        }
    }
}

}  // namespace d2d::client
