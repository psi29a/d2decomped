// SPDX-License-Identifier: GPL-3.0-or-later
// The game menu Esc opens (UI 9) and the HUD's mini-panel (UI 0x15) with
// its button (docs/research/re/menu.md).
#pragma once

#include "audio/audio.hpp"
#include "scene.hpp"
#include "ui.hpp"

#include <extras.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

// The text images the menus name (UI\ENG\<name>.dc6), for the loader.
std::vector<std::string_view> game_menu_images();

// The menus (FUN_0047e3d0 draws, the input table at 0x6d6034 drives):
// 0 main, 1 options, 2 sound, 3 video, 4 automap; d2d's own (deviations.md): 5 D2D Options,
// 6.. a page for each extras::Group. Opening one selects its
// last item (FUN_0047e090).
// The automap options drive ClientSession::automap_frame; Gamma and Contrast the
// DirectDraw ramp; Light Quality ClientSession::light_quality; Resolution the in-game screen
// (screen.hpp). 3D Sound and 3D Bias drive Audio::sound_mixer and
// positional_bias (OpenAL the 3D provider); EAX is off as on a machine
// without it, Perspective on the CPU renderer as under DirectDraw.
// Blended Shadows shows only where the world blends as the 3D drivers' (blends_as_3d): the software ones never read it.
struct GameMenu {
    enum Action { kNone, kClose, kExit, kControls };
    bool open = false;
    bool by_touch = false;                 // lines as high as a finger, across the screen, a slider's drag begun anywhere on its own
    bool expansion = true;                 // the video / automap menus' LoD rows (FUN_00408f20)
    int menu = 0, sel = 0;                 // 0x7bc93c's menu, 0x7bc938
    bool held = false, drag = false;       // the left button / a slider (0x7bc948 / 0x7bc94c)
    int last_x = -1, last_y = -1;          // where the mouse was (0x7bc980 / 0x7bc984)
    int pent = 0;                          // pentspin's frame (0x7bc944)
    std::uint32_t pent_ms = 0;
    std::array<std::array<int, 8>, 12> value{};   // each row's value, by its LoD row
    bool restore_automap = false, restore_mini = false;   // reopened after it (0x713058 b = 1)
    bool volume_changed = false;           // the sound sliders moved: the caller keeps them
    bool three_d = false;                  // a 3D mixer on: the 3D Bias row takes input (0x47ce50: FUN_004df980)
    bool gamma_changed = false, contrast_changed = false;   // moved: the caller keeps each in d2d.cfg
    bool shadows_changed = false;          // Blended Shadows picked: the caller keeps it in d2d.cfg
    bool perspective_changed = false;      // Perspective picked: the caller keeps it in d2d.cfg
    bool resolution_changed = false;       // Resolution picked: the caller keeps it in d2d.cfg

    std::array<bool, d2d::extras::kCount> extra_on{};   // d2d's on/off options as they are now, by extras::kExtras
    std::array<bool, d2d::extras::kCount> extra_changed{};   // those switched this frame: the caller applies and keeps them
    std::array<bool, d2d::extras::kCount> extra_unsaved{};   // those d2d.cfg doesn't have yet: the tip says so, the caller tries again
    std::array<std::string, d2d::extras::kChoiceCount> choice_now;       // extras::kChoices' values as d2d.cfg would have them
    std::array<unsigned, d2d::extras::kChoiceCount> choice_offered{};    // the values this machine can take, a bit each; one or none: greyed
    std::array<bool, d2d::extras::kChoiceCount> choice_changed{}, choice_unsaved{};   // as extra_changed and extra_unsaved
    bool perspective_picked = false, contrast_picked = false;   // the player's own: look_3d leaves them

    GameMenu();
    void show(int which);
    // One frame's keys (not Esc) and mouse; what the menu asks for.
    Action input(const Scene& scene, Audio& audio, const Mouse& mouse, const std::vector<SDL_Keycode>& keys, std::uint32_t now_ms);
    void draw(const Canvas& framebuffer, const Scene& scene) const;

    // The rows on screen (classic skips the LoD ones) and their tops.
    [[nodiscard]] std::vector<int> rows() const;
    [[nodiscard]] int top() const;
    [[nodiscard]] int step() const;
    /** By touch, a line's top and how high it is; `line` counts what's shown. */
    struct Line { int top = 0, high = 0; };
    [[nodiscard]] Line line(int index) const;
    [[nodiscard]] int hit(int mouse_y) const;      // FUN_0047d520
    [[nodiscard]] bool enabled(int row) const;
    [[nodiscard]] bool in_extras() const { return menu >= 5; }   // D2D Options or one of its pages
private:
    Action activate(const Scene& scene, Audio& audio);                  // FUN_0047d5c0
    void slide(const Scene& scene, Audio& audio, int mouse_x, int mouse_y);   // FUN_0047d670
    [[nodiscard]] int row_top(int index) const;       // where its pictures' own row begins
    [[nodiscard]] int spread() const { return by_touch ? 160 : 0; }   // how much further out a line's words go
    int slide_x = 0, slide_from = 0;               // by touch: where a drag beside the bar began, and the value then
    bool beside_bar = false;
    void changed(Audio& audio, int row);           // a row's select function
    bool choose(int row, int steps);               // a kChoices row a value on or back; false: it has no other
};

// The mini-panel and the HUD's menu button (FUN_0047f710 / FUN_004977c0).
// Its buttons' actions, as FUN_0047ec50 numbers them.
// Messages (5, 0x47ed08) shuts the belt (UI 0x1f) and toggles the Message
// Log (UI 0x18), a flag 1.14d never draws (controls.md).
struct MiniPanel {
    enum Button { kCharacter = 0, kInventory = 1, kSkills = 2, kParty = 3, kAutomap = 4, kMessages = 5, kQuests = 6, kMenu = 7 };
    bool open = true;                      // FUN_004567f0 opens it with the game
    bool party = false;                    // the wide bar with Party (mini_panel.hpp, FUN_0047f0c0): a joined game
    std::array<bool, 8> down{};            // a button held
    bool button_down = false;              // the HUD's menu button held (0x7befd0)
    // A press / release on it (left / right: panels open on that side);
    // true if it took the click; `action` the button let go on, else -1.
    // `npc_dialog_up`: the HUD button can shut it but not open it (npc_dialog_refuses).
    bool input(const Scene& scene, Audio& audio, const Mouse& mouse, bool left, bool right, int& action, bool npc_dialog_up = false);
    void draw(const Canvas& framebuffer, const Scene& scene, bool left, bool right, int mouse_x, int mouse_y, bool show_strip = true) const;
    // The button under the mouse for its tooltip (0x47f650): its action,
    // else -1; `button_x` its left edge.
    [[nodiscard]] int hovered(bool left, bool right, int mouse_x, int mouse_y, int& button_x) const;
};

}  // namespace d2d::client
