// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's own options (docs/research/re/deviations.md): the on/off ones (kExtras), which are --toggle's names and
// d2d.cfg's keys (`name = 1` or `0`), and those with a value each (kChoices, `name = value`). The game menu's
// D2D Options and the launcher's Game options read these lists.
#pragma once

#include <cstddef>
#include <iterator>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>

namespace d2d::extras {

enum class Group { Play, Display, Effects, Controls, Window, Picture };
inline constexpr std::string_view kGroupNames[] = { "Gameplay", "Display", "Effects", "Controls", "Window", "Picture" };

// When a change made in a game counts.
enum class When { Now, NextGame, NextStart };

struct Extra {
    std::string_view name;    // --toggle's and d2d.cfg's
    Group group;
    std::string_view label;   // a menu row: at most kMaxLabel characters
    std::string_view tip;     // what it does, for a player
    bool fallback;            // with nothing in d2d.cfg
    When when = When::Now;
};
inline constexpr std::size_t kMaxLabel = 26;

inline constexpr Extra kExtras[] = {
    { "autoloot", Group::Play, "Pick up gold by walking", "Walking over gold picks it up. Off: click it, as in the original.", true },
    { "autoparty", Group::Play, "Join parties by itself", "In a network game, invites the other players and accepts their invites.", true, When::NextGame },
    { "coop_lobby", Group::Play, "Local co-op lobby", "With two or more gamepads, each player picks a character before the game starts.", true, When::NextGame },
    { "direct_casts", Group::Play, "Cast without a target", "Touch and gamepad can aim Charge, Leap Attack and melee skills at the ground. Counts only in games you host.", false },
    { "dismiss_effects", Group::Play, "Dismiss your own effects", "On touch, double tap one of your own buffs or a shrine's to end it. Counts only in games you host.", false },
    { "ladder_runewords", Group::Play, "Ladder runewords", "The runewords the original kept for ladder games can be made. Counts only in games you host.", true },
    { "trans_roof", Group::Display, "See through roofs", "Roofs over your character turn see-through round them.", true },
    { "unit_slide", Group::Display, "Smooth movement", "Characters and monsters move at your display's frame rate. Off: 25 steps a second, as in the original.", true },
    { "hwcursor", Group::Display, "Fast mouse cursor", "The hand follows the mouse with no lag, even when frames drop.", true },
    { "lit_waypoints", Group::Display, "Keep waypoints lit", "Waypoints you already have look lit in a new game and, in games you host, open at the first click. Off: dark until touched.", false },
    { "look_3d", Group::Display, "3D graphics card look", "The original's look with a 3D card, in one switch: colored lights, outlined monsters, smooth floors, Perspective and brighter nights.", false },
    { "light_grid", Group::Effects, "Light the whole screen", "Torches and other lights glow right up to the screen's edges. Off: only near you, as in the original.", true },
    { "coloured_light", Group::Effects, "Colored lights", "Torches glow warm and nights turn blue, as in the original with a 3D graphics card.", false },
    { "hit_flash", Group::Effects, "Outline struck monsters", "A monster you hit flashes in the color of the life it has left, as in the original with a 3D graphics card.", false },
    { "item_glow", Group::Effects, "Glow on magic items", "Magic items, quest items and runes on the ground glow in their label's color, the best under a beam of light.", true },
    { "smooth_floors", Group::Effects, "Smooth floors", "Blends the ground between its pixels where the original does with a 3D graphics card.", false },
    { "splash_centre", Group::Effects, "Center rain splashes", "Rain splashes stay on the water. Off: some land beside it, as in the original.", true },
    { "wasd_move", Group::Controls, "Walk with W A S D", "W, A, S and D walk. They stop doing what Configure Controls gives them: Swap Weapons (W), Character (A), Skill Speed Bar (S).", false },
    { "click_keys", Group::Controls, "Extra attack keys", "Configure Controls gets Attack / Use and Right-hand Skill rows, for a mouse's side buttons or any key.", true },
    { "pad_controls", Group::Controls, "Gamepad page", "Configure Controls gets a page for the gamepad's buttons and sticks.", true },
    { "touch_classic_hud", Group::Controls, "Classic bar with touch", "Keeps the original bottom bar on screen while you play by touch.", false },
};
inline constexpr std::size_t kCount = std::size(kExtras);

// One value of a Choice: what d2d.cfg keeps and what a player reads.
struct Value {
    std::string_view saved, label;
};
inline constexpr Value kOffOn[] = { { "0", "Off" }, { "1", "On" } };
inline constexpr Value kScales[] = { { "1", "1x" }, { "2", "2x" }, { "3", "3x" }, { "4", "4x" }, { "5", "5x" }, { "6", "6x" }, { "7", "7x" }, { "8", "8x" } };
inline constexpr int kWideWindow = 1066;        // a widescreen window's width at scale 1: 16:9
inline constexpr Value kViewWidths[] = { { "0", "Fit window" }, { "960", "960" }, { "1066", "1066" }, { "1200", "1200" }, { "1400", "1400" } };
inline constexpr Value kScaleModes[] = { { "pixelart", "Pixel art" }, { "nearest", "Nearest" }, { "linear", "Smooth" } };
inline constexpr Value kFrameCaps[] = { { "0", "Display" }, { "30", "30" }, { "60", "60" }, { "90", "90" }, { "120", "120" }, { "144", "144" }, { "165", "165" }, { "240", "240" } };
inline constexpr Value kRenderers[] = { { "software", "Software" }, { "vulkan", "Vulkan" }, { "direct3d12", "Direct3D 12" }, { "metal", "Metal" } };

// An option with more to it than on or off, or whose switch isn't --toggle's: d2d.cfg's `name = value`.
struct Choice {
    std::string_view name;    // d2d.cfg's
    Group group;
    std::string_view label;   // a menu row: at most kMaxLabel characters
    std::string_view tip;
    std::span<const Value> values;   // the first is what counts with nothing in d2d.cfg, unless `fallback` says another
    std::size_t fallback = 0;
    When when = When::Now;
};
inline constexpr Choice kChoices[] = {
    { "touch_controls", Group::Controls, "Touch controls", "Sticks and buttons on a touch screen.", kOffOn, 0, When::NextStart },
    { "fullscreen", Group::Window, "Fullscreen", "Fills the screen. Alt and Enter switch it too.", kOffOn },
    { "scale", Group::Window, "Window size", "How many times 800x600 the window is, up to what your screen holds. Not used in fullscreen.", kScales },
    { "widescreen", Group::Window, "Widescreen", "Shows more of the world on both sides, to fill a wide window or screen. The menus and panels stay as they are.", kOffOn },
    { "view_width", Group::Window, "Widescreen width", "How many pixels wide the widescreen world is. Fit window follows the window's shape.", kViewWidths },
    { "scalemode", Group::Picture, "Scaling", "How the picture is enlarged. Pixel art is sharp and even, Nearest is hard blocks, Smooth is blurred.", kScaleModes },
    { "fps_cap", Group::Picture, "Frames a second", "The most frames drawn a second. Display follows your screen's refresh rate.", kFrameCaps },
    { "renderer", Group::Picture, "Renderer", "What paints the game: the processor (Software) or the graphics card.", kRenderers, 0, When::NextStart },
    { "video", Group::Picture, "Intro movies", "Plays the movies when D2D starts.", kOffOn, 1, When::NextStart },
};
inline constexpr std::size_t kChoiceCount = std::size(kChoices);

// kChoices' index of `name`, kChoiceCount for none.
constexpr std::size_t choice_index(std::string_view name) {
    std::size_t index = 0;
    while (index < kChoiceCount && kChoices[index].name != name) ++index;
    return index;
}

// Where `saved` is among a choice's values, their count for one that isn't listed (`fps_cap = 75`).
constexpr std::size_t value_index(const Choice& choice, std::string_view saved) {
    std::size_t index = 0;
    while (index < choice.values.size() && choice.values[index].saved != saved) ++index;
    return index;
}

// The value a step of `way` (1 or -1) past `saved` among those `offered` has a bit for, round the ends; from one that isn't
// listed or offered, the first that way. `saved` itself when no other is offered.
constexpr std::string_view step(const Choice& choice, std::string_view saved, int way, unsigned offered) {
    const std::size_t count = choice.values.size();
    std::size_t index = value_index(choice, saved);
    if (index == count) index = way > 0 ? count - 1 : 0;
    for (std::size_t tried = 0; tried < count; ++tried) {
        index = way > 0 ? (index + 1) % count : (index + count - 1) % count;
        if ((offered >> index & 1U) != 0) return choice.values[index].saved;
    }
    return saved;
}

// The list's index of `name`, kCount for none.
constexpr std::size_t index_of(std::string_view name) {
    std::size_t index = 0;
    while (index < kCount && kExtras[index].name != name) ++index;
    return index;
}

// The option that switches several others with it (deviations.md improvement 33), and whether `name` is one of those.
inline constexpr std::string_view kLook = "look_3d";
constexpr bool in_look(std::string_view name) { return name == "coloured_light" || name == "hit_flash" || name == "smooth_floors"; }

// What d2d.cfg (a userdir::Config) says of it; nothing there, or neither 1 nor 0: its fallback, or look_3d's for one of its parts.
// No userdir.hpp here: its shlobj.h #defines `small` for every file that sees the game menu.
inline bool value(const std::unordered_map<std::string, std::string>& cfg, const Extra& extra) {
    const auto found = cfg.find(std::string(extra.name));
    if (found == cfg.end() || (found->second != "1" && found->second != "0"))
        return in_look(extra.name) ? value(cfg, kExtras[index_of(kLook)]) : extra.fallback;
    return found->second == "1";
}

// What d2d.cfg says of a choice; nothing there: its fallback.
inline std::string value(const std::unordered_map<std::string, std::string>& cfg, const Choice& choice) {
    const auto found = cfg.find(std::string(choice.name));
    return found == cfg.end() || found->second.empty() ? std::string(choice.values[choice.fallback].saved) : found->second;
}

// Every name, for --toggle's warning.
inline std::string known_names() {
    std::string names;
    for (const auto& extra : kExtras) {
        if (!names.empty()) names += ", ";
        names += extra.name;
    }
    return names;
}

}  // namespace d2d::extras
