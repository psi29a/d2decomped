// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's own on/off options (docs/research/re/deviations.md): --toggle's names,
// d2d.cfg's keys (`name = 1` or `0`), the game menu's D2D Options and the
// launcher's Game options all read this list.
#pragma once

#include <cstddef>
#include <iterator>
#include <string>
#include <string_view>
#include <unordered_map>

namespace d2d::extras {

enum class Group { Play, Display, Effects, Controls };
inline constexpr std::string_view kGroupNames[] = { "Gameplay", "Display", "Effects", "Controls" };

// When a change made in a game counts.
enum class When { Now, NextGame };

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
    { "trans_roof", Group::Display, "See through roofs", "Roofs over your character turn see-through round them.", true },
    { "unit_slide", Group::Display, "Smooth movement", "Characters and monsters move at your display's frame rate. Off: 25 steps a second, as in the original.", true },
    { "hwcursor", Group::Display, "Fast mouse cursor", "The hand follows the mouse with no lag, even when frames drop.", true },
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
