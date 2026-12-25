// SPDX-License-Identifier: GPL-3.0-or-later
// Gamepad -> named actions, with no SDL in it (gamepad.hpp feeds it): the
// sticks, triggers and buttons of one frame in, what the game does out. The
// layout uses SDL's positional buttons (south/east/west/north), so an Xbox,
// PlayStation, Switch or Deck pad lands the same. In the field the face
// buttons and shoulders cast skills (docs/design/controller-touch.md).
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client::pad {

// The triggers count as buttons past a press point (Mapper's hysteresis); a
// Sample's own `held` has them off.
enum class Button { South, East, West, North, Back, Start, LeftShoulder, RightShoulder, LeftStick, RightStick,
                    DpadUp, DpadDown, DpadLeft, DpadRight, LeftTrigger, RightTrigger, Count };

// What the screen the pad plays is: the title (B is not Esc there: that quits),
// the other menus (the d-pad hops the cursor between buttons), or the game:
// the field, a panel open (the d-pad hops the cursor between items), a store
// (X trades, the shoulders switch tabs, B leaves), or a dialog: an NPC's menu
// or speech, the game menu, a waypoint (B leaves, the d-pad steps the choices).
enum class Context { Title, Menu, Game, Panel, Shop, Dialog };

// Keys the pad presses on the game's behalf: the adapter turns them into SDL
// key events, so every screen's own key handling runs as for the keyboard.
enum class Key { Escape, Return, Up, Down, Left, Right, Inventory, Character, SkillTree, QuestLog, Automap, ToggleRun,
                 Belt1, Belt2, Belt3, Belt4, SwapWeapons };

struct Sample {                       // one frame of a pad: sticks -1..1, triggers 0..1
    float lx = 0, ly = 0, rx = 0, ry = 0, left_trigger = 0, right_trigger = 0;
    std::array<bool, std::size_t(Button::Count)> held{};
    [[nodiscard]] bool operator[](Button which) const { return held[std::size_t(which)]; }
};

// What a button does in the game, rebindable (Bindings). Each one works in
// some of the game's contexts (kWhere): two actions may share a button only
// where they never both work. The menus outside the game keep a fixed
// layout: the confirm button clicks, the other one backs out, the d-pad steps.
enum class Action { Primary, Back, GameMenu, Inventory, Character, SkillTree, QuestLog, Automap, ToggleRun,
                    SwapWeapons, SkillPicker, Recentre, Belt1, Belt2, Belt3, Belt4, Trade, TabPrev, TabNext,
                    SkillSouth, SkillEast, SkillWest, SkillNorth, SkillLeft, SkillRight, MainSkill, Interact, DropItem, UseItem, ShowItems, FieldAutomap, FieldSwap, Count };
// The assignable skill slots, in Sheet::slots' order.
inline constexpr std::array<Action, 6> kSkillSlots = { Action::SkillSouth, Action::SkillEast, Action::SkillWest,
                                                       Action::SkillNorth, Action::SkillLeft, Action::SkillRight };

// Start and the map's button do one thing let go sooner than this, and another held as long.
inline constexpr float kHoldMenuSeconds = 0.45f;
// A held d-pad outside the field: the first step is immediate, the next
// waits this long, and later steps are this far apart. The field's belt
// does not use it.
inline constexpr float kDpadRepeatDelay = 0.35f;
inline constexpr float kDpadRepeatEvery = 0.12f;
inline constexpr float kStickStepSpeed = 650.f;     // Config::cursor_speed at which a held stick steps as often
inline constexpr float kHoldFillSeconds = 0.35f;
inline constexpr float kHoldEquipSeconds = 0.40f;
inline constexpr float kHoldRepairSeconds = 0.8f;   // all of it, a short cast
inline constexpr float kHoldSellSeconds = 0.55f;

namespace where {
inline constexpr unsigned kField = 1, kPanel = 2, kShop = 4, kDialog = 8, kAll = 15;
}
// The contexts each Action works in, by Action. The field belongs to the
// skill slots: Attack / Use and the panel keys work only on the other
// screens, so a face button can be a skill in the field and a click in a panel.
inline constexpr std::array<unsigned, std::size_t(Action::Count)> kWhere = {
    where::kPanel | where::kShop | where::kDialog, // Primary: the left click
    where::kPanel | where::kShop | where::kDialog, // Back: Esc out of a panel, a store or a dialog
    where::kAll,                                   // GameMenu (Esc)
    where::kPanel | where::kShop | where::kDialog, where::kPanel | where::kDialog, where::kPanel | where::kDialog,   // Inventory, Character, SkillTree
    where::kPanel | where::kShop | where::kDialog, where::kPanel | where::kDialog,   // QuestLog, Automap
    where::kAll, where::kPanel | where::kShop | where::kDialog,   // ToggleRun, SwapWeapons (the field's is FieldSwap, or swap_chord)
    where::kField,                                 // SkillPicker: the wheel (a panel's too, where its button does nothing else)
    where::kDialog,                                // Recentre: back to the dialog's first choice
    where::kField, where::kField, where::kField, where::kField,   // Belt1..4
    where::kShop,                                  // Trade
    where::kPanel | where::kShop | where::kDialog, where::kPanel | where::kShop | where::kDialog,   // TabPrev, TabNext
    where::kField, where::kField, where::kField, where::kField, where::kField, where::kField,   // the six skill slots
    where::kField,                                 // MainSkill (RT)
    where::kField,                                 // Interact
    where::kPanel,                                 // DropItem: the inventory, not a shop
    where::kPanel | where::kShop,                  // UseItem: the item under the cursor
    where::kField,                                 // ShowItems: every drop's name, while held
    where::kField, where::kField,                  // FieldAutomap, FieldSwap: those two in the field
};
// Where the d-pad is the cursor's hops, so no action can have it.
inline constexpr unsigned kDpadHops = where::kPanel | where::kShop | where::kDialog;

inline constexpr std::array<std::string_view, std::size_t(Button::Count)> kButtonNames = {
    "south", "east", "west", "north", "back", "start", "left_shoulder", "right_shoulder", "left_stick", "right_stick",
    "dpad_up", "dpad_down", "dpad_left", "dpad_right", "left_trigger", "right_trigger" };
inline constexpr std::array<std::string_view, std::size_t(Action::Count)> kActionNames = {
    "primary", "back", "game_menu", "inventory", "character", "skill_tree", "quest_log", "automap", "toggle_run",
    "swap_weapons", "skill_picker", "recentre", "belt_1", "belt_2", "belt_3", "belt_4", "trade", "tab_prev", "tab_next",
    "skill_south", "skill_east", "skill_west", "skill_north", "skill_left", "skill_right", "main_skill", "interact",
    "drop_item", "use_item", "show_items",
    "field_automap", "field_swap" };

// The pad's family, for the labels printed on its buttons.
enum class Family { Xbox, PlayStation, Nintendo, Deck };
// What `button` is called on a `family` pad. Nintendo's face letters sit
// mirrored (A east, B south); PlayStation's are shapes, spelled out (the
// game's fonts have none).
[[nodiscard]] inline std::string_view label(Family family, Button button) {
    static constexpr std::array<std::array<std::string_view, std::size_t(Button::Count)>, 4> kLabels = { {
        { "A", "B", "X", "Y", "View", "Menu", "LB", "RB", "LS", "RS", "Up", "Down", "Left", "Right", "LT", "RT" },
        { "Cross", "Circle", "Square", "Triangle", "Share", "Options", "L1", "R1", "L3", "R3", "Up", "Down", "Left", "Right", "L2", "R2" },
        { "B", "A", "Y", "X", "-", "+", "L", "R", "LS", "RS", "Up", "Down", "Left", "Right", "ZL", "ZR" },
        { "A", "B", "X", "Y", "View", "Menu", "L1", "R1", "L3", "R3", "Up", "Down", "Left", "Right", "L2", "R2" },
    } };
    return button < Button::Count ? kLabels[std::size_t(family)][std::size_t(button)] : std::string_view("-");
}

// Each action's buttons: up to two (Button::Count: none).
struct Bindings {
    static constexpr Button kNone = Button::Count;
    using Pair = std::array<Button, 2>;
    std::array<Pair, std::size_t(Action::Count)> buttons{};
    Bindings() {                                   // the default layout (apps/d2d/README.md)
        using enum Button;
        const auto put = [&](Action action, Button first, Button second = kNone) { buttons[std::size_t(action)] = { first, second }; };
        buttons.fill({ kNone, kNone });
        put(Action::Primary, South);                put(Action::Back, East);            put(Action::GameMenu, Start);
        put(Action::ToggleRun, LeftStick);          put(Action::SkillPicker, Back);     put(Action::Recentre, RightStick);
        put(Action::Belt1, DpadUp);                 put(Action::Belt2, DpadDown);       put(Action::Belt3, DpadLeft);
        put(Action::Belt4, DpadRight);              put(Action::Trade, West);
        put(Action::TabPrev, LeftShoulder);         put(Action::TabNext, RightShoulder);
        put(Action::SkillSouth, South);             put(Action::SkillEast, East);       put(Action::SkillWest, West);
        put(Action::SkillNorth, North);             put(Action::SkillLeft, LeftShoulder);   put(Action::SkillRight, RightShoulder);
        put(Action::MainSkill, RightTrigger);       put(Action::Interact, RightStick);  put(Action::DropItem, West);
        put(Action::UseItem, RightStick);           put(Action::FieldAutomap, Back);
    }
    [[nodiscard]] const Pair& operator[](Action action) const { return buttons[std::size_t(action)]; }
    Pair& operator[](Action action) { return buttons[std::size_t(action)]; }
    bool operator==(const Bindings&) const = default;
};

[[nodiscard]] inline bool is_dpad(Button button) { return button >= Button::DpadUp && button <= Button::DpadRight; }

// Whether `slot` has one of Interact's buttons: there the first set's press is Interact, and the second set's its skill.
[[nodiscard]] inline bool shares_interact(const Bindings& bindings, int slot) {
    if (slot < 0 || slot >= int(kSkillSlots.size())) return false;
    return std::ranges::any_of(bindings[kSkillSlots[std::size_t(slot)]], [&](Button button) {
        return button != Bindings::kNone && std::ranges::contains(bindings[Action::Interact], button);
    });
}
// Whether another action has `button` where a panel or shop has a use of its own for it (its compare, side and stick
// buttons): that action keeps it. The run toggle isn't one: it's on the left stick's click everywhere.
[[nodiscard]] inline bool claimed(const Bindings& bindings, Button button, unsigned here) {
    for (std::size_t action = 0; action < std::size_t(Action::Count); ++action)
        if (Action(action) != Action::ToggleRun && (kWhere[action] & here) != 0 && std::ranges::contains(bindings.buttons[action], button)) return true;
    return false;
}
// Two actions that can't have the same button: both work somewhere, and they aren't Interact and a slot, or the map
// (that button let go) and the skill wheel (held).
[[nodiscard]] inline bool exclusive(Action first, Action second) {
    const auto are = [&](Action one, Action other) { return (first == one && second == other) || (first == other && second == one); };
    if (are(Action::SkillPicker, Action::FieldAutomap)) return false;
    if ((first == Action::Interact && std::ranges::contains(kSkillSlots, second)) || (second == Action::Interact && std::ranges::contains(kSkillSlots, first))) return false;
    return (kWhere[std::size_t(first)] & kWhere[std::size_t(second)]) != 0;
}

// The right stick's click with LT held swaps weapons, unless a swap or a skill of the second set has that click already.
[[nodiscard]] inline bool swap_chord(const Bindings& bindings) {
    const auto on_click = [&](Action action) { return std::ranges::contains(bindings[action], Button::RightStick); };
    return !on_click(Action::FieldSwap) && !on_click(Action::MainSkill) && std::ranges::none_of(kSkillSlots, on_click);
}

// The left stick's click with LT held opens the chat line, unless a skill of the second set has that click.
[[nodiscard]] inline bool chat_chord(const Bindings& bindings) {
    const auto on_click = [&](Action action) { return std::ranges::contains(bindings[action], Button::LeftStick); };
    return !on_click(Action::MainSkill) && std::ranges::none_of(kSkillSlots, on_click);
}

// Diablo II: Resurrected's buttons in the field: A interacts, LB shows items, View is the map, the right stick's
// click swaps weapons. LB's two slots go; the skill panel's Y assigns skills.
[[nodiscard]] inline Bindings resurrected_bindings() {
    constexpr auto kNone = Bindings::kNone;
    Bindings bindings;
    bindings[Action::Interact] = { Button::South, kNone };
    bindings[Action::ShowItems] = { Button::LeftShoulder, kNone };
    bindings[Action::SkillLeft] = { kNone, kNone };
    bindings[Action::SkillPicker] = { kNone, kNone };
    bindings[Action::FieldAutomap] = { Button::Back, kNone };
    bindings[Action::FieldSwap] = { Button::RightStick, kNone };
    return bindings;
}

// The actions that clash: a button two actions share where both work, or a
// d-pad direction where it hops. Each clash once, as (action, other); other is
// Action::Count for the d-pad's hops.
[[nodiscard]] inline std::vector<std::pair<Action, Action>> clashes(const Bindings& bindings) {
    std::vector<std::pair<Action, Action>> out;
    for (std::size_t first = 0; first < std::size_t(Action::Count); ++first)
        for (const Button button : bindings.buttons[first]) {
            if (button == Bindings::kNone) continue;
            if (is_dpad(button) && (kWhere[first] & kDpadHops) != 0) out.emplace_back(Action(first), Action::Count);
            for (std::size_t second = first + 1; second < std::size_t(Action::Count); ++second)
                if (exclusive(Action(first), Action(second)) && std::ranges::contains(bindings.buttons[second], button))
                    out.emplace_back(Action(first), Action(second));
        }
    return out;
}

// `button` does nothing on a panel, so the skill wheel's may leave one for the wheel.
[[nodiscard]] inline bool panel_free(const Bindings& bindings, Button button) {
    for (std::size_t action = 0; action < std::size_t(Action::Count); ++action)
        if ((kWhere[action] & where::kPanel) != 0 && std::ranges::contains(bindings.buttons[action], button)) return false;
    return true;
}

// A dialog's own buttons for its lines, by their place in the list: the ones Attack / Use and Back leave free.
[[nodiscard]] inline std::vector<Button> choice_buttons(const Bindings& bindings) {
    std::vector<Button> out;
    for (const Button button : { Button::West, Button::North, Button::RightShoulder, Button::LeftShoulder, Button::RightTrigger, Button::LeftTrigger })
        if (!std::ranges::contains(bindings[Action::Primary], button) && !std::ranges::contains(bindings[Action::Back], button)) out.push_back(button);
    return out;
}

struct Config {
    float deadzone = 0.15f;           // radial, both sticks
    float cursor_speed = 650.f;       // a stick held in a panel: 650 steps as often as the d-pad, 1300 twice as often
    float trigger_press = 0.5f, trigger_release = 0.3f;
    float walk_reach = 6.f;           // tiles ahead a held stick walks towards
    bool  swap_sticks = false;        // left-handed: the right stick walks, the left one aims and moves the cursor
    bool  swap_confirm = false;       // the menus' confirm on east, back on south (a Nintendo pad's A / B)
    int   icons = 0;                  // the prompts' buttons: 0 the pad's own family's, else Family + 1
    int   text_size = 0;              // prompts, drops' names and descriptions: 0 standard, 1 a handheld's, 2 a TV's
    int   input_mode = 0;             // 0 whichever was used last, 1 always the pad, 2 never the pad
    int   holds = 0;                  // a hold in a panel: 0 held, 1 pressed twice
    int   held_skills = 0;            // an attack: 0 while its button is held, 1 from one press to the next
    int   second_set = 0;             // LT: 0 held, 1 pressed for the other set and again for the first
    int   ground_spells = 0;          // a ground spell's button held: 0 places it, 1 repeats it as other skills
    int   aim_assist = 0;             // 0 standard, 1 strong, 2 light
    int   rumble = 1;                 // 0 off, 1 standard, 2 light, 3 strong (pad_rumble.hpp)
    int   hints = 0;                  // first-use hints: 0 on, 1 off, 2 all of them again (then 0)
    int   hints_seen = 0;             // the ones shown, a bit each (pad_hints.hpp)
    Bindings bindings;
    bool operator==(const Config&) const = default;
};

// The settings that are one of a few names: d2d.cfg's key, the pad page's row and what each value is called.
struct Choice {
    std::string_view key, name;
    int Config::* field = nullptr;
    std::array<std::string_view, 5> values{};
    [[nodiscard]] constexpr int count() const { return int(values.size() - std::size_t(std::ranges::count(values, std::string_view{}))); }
};
inline constexpr Choice kChoices[] = {
    { "pad_button_icons", "Button icons", &Config::icons, { "Automatic", "Xbox", "PlayStation", "Nintendo", "Steam Deck" } },
    { "pad_text_size", "Text size", &Config::text_size, { "Standard", "Handheld", "TV" } },
    { "pad_input_mode", "Play with", &Config::input_mode, { "Automatic", "Controller", "Mouse" } },
    { "pad_holds", "Holds in panels", &Config::holds, { "Hold", "Press twice" } },
    { "pad_held_skills", "Attack buttons", &Config::held_skills, { "Hold", "Press to start, stop" } },
    { "pad_second_set", "Second skill set", &Config::second_set, { "Hold", "Press to switch" } },
    { "pad_ground_spells", "Ground spells", &Config::ground_spells, { "Hold to place", "Hold to repeat" } },
    { "pad_aim_assist", "Aim assist", &Config::aim_assist, { "Standard", "Strong", "Light" } },
    { "pad_hints", "First-use hints", &Config::hints, { "On", "Off", "Show again" } },
    { "pad_rumble", "Rumble", &Config::rumble, { "Off", "Standard", "Light", "Strong" } },
};

// d2d.cfg's `pad_*` keys. Names it doesn't know, or bindings that clash, are
// put in `problems` and left at their defaults.
[[nodiscard]] inline std::string button_list(const Bindings::Pair& pair) {
    std::string out;
    for (const Button button : pair)
        if (button != Bindings::kNone) out += (out.empty() ? "" : ",") + std::string(kButtonNames[std::size_t(button)]);
    if (out.empty()) return "none";
    return out;
}
[[nodiscard]] inline std::vector<std::pair<std::string, std::string>> save_config(const Config& config) {
    std::vector<std::pair<std::string, std::string>> out = {
        { "pad_deadzone", std::to_string(int(std::lround(config.deadzone * 100))) },
        { "pad_cursor_speed", std::to_string(int(std::lround(config.cursor_speed))) },
        { "pad_swap_sticks", config.swap_sticks ? "1" : "0" },
        { "pad_swap_confirm", config.swap_confirm ? "1" : "0" },
        { "pad_skill_buttons", "1" } };   // the bindings below are this layout's
    out.emplace_back("pad_hints_seen", std::to_string(config.hints_seen));
    for (const auto& choice : kChoices) out.emplace_back(choice.key, std::to_string(config.*choice.field));
    for (std::size_t action = 0; action < std::size_t(Action::Count); ++action)
        out.emplace_back("pad_" + std::string(kActionNames[action]), button_list(config.bindings.buttons[action]));
    return out;
}
// `lookup(key)`: the cfg's value or nullptr.
template <class Lookup>
[[nodiscard]] Config load_config(const Lookup& lookup, std::vector<std::string>& problems) {
    Config config;
    const auto number = [&](const char* key, int low, int high, auto apply) {
        const std::string* value = lookup(key);
        if (!value) return;
        char* end = nullptr;
        const long parsed = std::strtol(value->c_str(), &end, 10);
        if (value->empty() || *end != 0 || parsed < low || parsed > high) problems.push_back(std::string(key) + " = " + *value + ": not " + std::to_string(low) + ".." + std::to_string(high));
        else apply(int(parsed));
    };
    number("pad_deadzone", 0, 90, [&](int value) { config.deadzone = float(value) / 100; });
    number("pad_cursor_speed", 50, 3000, [&](int value) { config.cursor_speed = float(value); });
    number("pad_swap_sticks", 0, 1, [&](int value) { config.swap_sticks = value != 0; });
    number("pad_swap_confirm", 0, 1, [&](int value) { config.swap_confirm = value != 0; });
    number("pad_hints_seen", 0, 0xffff, [&](int value) { config.hints_seen = value; });
    for (const auto& choice : kChoices) number(std::string(choice.key).c_str(), 0, choice.count() - 1, [&](int value) { config.*choice.field = value; });
    // A cfg without pad_skill_buttons = 1 saved the old layout's bindings,
    // whose face buttons were Attack / Use and the panels: start from the
    // defaults instead. A missing key keeps its default.
    const std::string* layout = lookup("pad_skill_buttons");
    const bool own_layout = layout && *layout == "1";
    const bool any_binding = std::ranges::any_of(kActionNames, [&](std::string_view name) { return lookup(("pad_" + std::string(name)).c_str()) != nullptr; });
    if (!own_layout && (any_binding || lookup("pad_secondary"))) problems.push_back("pad bindings from the old layout: the default layout instead");
    const Bindings defaults;
    for (std::size_t action = 0; own_layout && action < std::size_t(Action::Count); ++action) {
        const std::string key = "pad_" + std::string(kActionNames[action]);
        const std::string* value = lookup(key.c_str());
        if (!value) continue;
        Bindings::Pair pair = { Bindings::kNone, Bindings::kNone };
        std::size_t count = 0;
        bool bad = false;
        for (std::size_t start = 0; *value != "none" && start <= value->size();) {
            const std::size_t comma = std::min(value->find(',', start), value->size());
            const auto found = std::ranges::find(kButtonNames, std::string_view(*value).substr(start, comma - start));
            if (found == kButtonNames.end() || count == pair.size()) { bad = true; break; }
            pair[count++] = Button(found - kButtonNames.begin());
            start = comma + 1;
        }
        if (bad) problems.push_back(key + " = " + *value + ": not up to two of " + button_list({ Button::South, Button::East }) + ", ...");
        else config.bindings.buttons[action] = pair;
    }
    const auto clashing_with = [&](Action action) {
        return std::ranges::any_of(clashes(config.bindings), [&](const auto& pair) { return pair.first == action || pair.second == action; });
    };
    // Interact used the panels' items too before UseItem was its own: it goes along unless a panel has that button.
    if (own_layout && !lookup("pad_use_item") && lookup("pad_interact")) {
        config.bindings[Action::UseItem] = config.bindings[Action::Interact];
        if (clashing_with(Action::UseItem)) config.bindings[Action::UseItem] = defaults[Action::UseItem];
    }
    // A file from before the map had a field button: its own use of that button stays.
    if (!lookup("pad_field_automap") && clashing_with(Action::FieldAutomap)) config.bindings[Action::FieldAutomap] = { Bindings::kNone, Bindings::kNone };
    if (const auto clashing = clashes(config.bindings); !clashing.empty()) {
        problems.push_back(std::string("pad bindings clash (") + std::string(kActionNames[std::size_t(clashing.front().first)]) + "): the default layout instead");
        config.bindings = defaults;
    }
    return config;
}

// Whether the mouse and keyboard take the screen from the pad. Moving the mouse doesn't in the game: a bumped desk
// would close nothing but lose the item the cursor is on. With no pad in, "Controller" is Automatic.
[[nodiscard]] constexpr bool mouse_takes_over(int input_mode, bool moved_only, bool in_game, bool pad_connected) {
    if (input_mode == 1 && pad_connected) return false;
    return !(moved_only && in_game && pad_connected);
}

// A hit's shake: 0..1 for the share of life lost since the last frame, 0 under a twentieth.
struct HitShake {
    int last = -1, most = 0;
    [[nodiscard]] float step(int life, int max_life) {
        const bool same = max_life == most && last >= 0;
        const int lost = same ? last - life : 0;
        last = life;
        most = max_life;
        if (max_life <= 0 || lost * 20 < max_life) return 0.f;
        return std::min(1.f, .3f + 2.f * float(lost) / float(max_life));
    }
};

struct Actions {
    bool  click_down = false, click_press = false, click_release = false;   // the left button
    bool  rclick_press = false;
    bool  recentre_cursor = false;                 // a dialog: back to its first choice
    int   choice = -1;                             // a dialog's button for its first line, second... (choice_buttons)
    Button menu_button = Button::Count;            // the menus' X, Y or View, just pressed
    bool  skill_picker = false;                    // the field's View: open the wheel
    bool  aim_active = false;                      // the field's aiming stick turns the facing...
    float aim_magnitude = 0;                       // deadzone-normalized aiming stick throw
    float aim_x = 0, aim_y = 0;                    // ...to this screen direction (unit length)
    bool  move_active = false;                     // the left stick walks the hero...
    float move_tilt = 0;                           // how far, 0..1 past the dead zone
    float move_x = 0, move_y = 0;                  // ...towards this screen direction (unit length); walk or run is the run toggle's
    int   snap_x = 0, snap_y = 0;                  // a panel's d-pad press or stick push: the next choice this way (-1..1 each)
    bool  snap_held = false;                       // ... from holding it, not the press
    bool  trade_press = false;                     // a store's X: buy the stock under the cursor
    bool  stick_press = false, stick_down = false;     // the left stick's click on an item screen: repair, held for all; the stash's hold
    bool  drop_press = false;                      // X drops the inventory item under the cursor
    bool  side_down = false;                       // either of those two's button held
    bool  side_jump = false, compare_press = false;   // an item screen's LT and Y
    bool  south_down = false, south_press = false;
    bool  right_trigger_down = false, right_trigger_press = false;
    bool  loot_cancel = false;
    bool  loot_take = false, loot_all = false;     // the loot wheel's confirm (or Interact again), and its X
    int   loot_page = 0, loot_step = 0;            // its d-pad: down / up, right / left
    int   tab_step = 0;                            // a store's shoulders: the tab before (-1) or after (1)
    int   focus_step = 0;                          // the menus' shoulders: the screen's button before (-1) or after (1)
    bool  modifier_held = false;                   // LT held: the second set
    bool  main_skill = false, main_skill_down = false;   // RT, just pressed / held
    bool  interact_press = false;                  // use what is aimed at, no skill
    bool  interact_down = false;                   // its button is down: held near a foe it locks on (ClientSession::drive_pad_lock)
    bool  show_items = false;                      // every drop's name, while held
    int   merc_belt = -1;                          // LT and a belt button: that column's potion to the mercenary
    bool  chat_press = false;                      // LT held and the left stick clicked (chat_chord)
    bool  swap_press = false;                      // LT held and the right stick clicked (swap_chord)
    bool  menus = false;                           // the field's Start, let go: the panel last open
    bool  game_menu = false;                       // Start held, in the field or a panel
    bool  skill_busy = false;                      // a skill button, the modifier or Start is down
    int   skill_slot = -1;                         // 0..5 just pressed, or -1
    bool  assign_skill = false;
    int   wheel_tab = 0;
    int   wheel_step = 0;                          // the wheel's d-pad, -1 or 1
    bool  cancel = false;                          // the wheel's Start
    std::array<bool, 6> slot_down{};               // those slots held
    std::vector<Key> keys;
};

// What the pad is doing with the skill screens, on top of Context. None is
// every other screen.
enum class SkillUi { None, Wheel };

// A screen direction as a world one: the inverse of the isometric projection
// the cursor's click uses (ClientSession::input), normalised, times `reach` tiles.
struct WorldStep { float x = 0, y = 0; };
[[nodiscard]] inline WorldStep world_step(float screen_x, float screen_y, int iso_w, int iso_h, float reach) {
    const float iso_u = screen_x / (float(iso_w) / 2), iso_v = screen_y / (float(iso_h) / 2);
    const float x = (iso_u + iso_v) / 2, y = (iso_v - iso_u) / 2;
    const float length = std::hypot(x, y);
    return length > 0 ? WorldStep{ x / length * reach, y / length * reach } : WorldStep{};
}

// Soft targeting in the field, where the pad shows no cursor: the thing to hit
// is the nearest one inside `reach` tiles and a cone round the facing, the
// target already held (`sticky`) staying while it is in `sticky_reach`.
struct Candidate { int id = -1; float x = 0, y = 0, bonus = 0; };   // `bonus`: tiles it counts as nearer (target_rules.hpp)
struct Aim {
    float reach = 2.5f;               // tiles from the hero
    float sticky_reach = 4.f;         // a held target is let go beyond this
    float cone_cos = 0.35f;           // cos of the half angle (~70 degrees) either side of the facing
    // The pad's fields. With a stick pointed (`steering`) a held target is let go past `sticky_cos` of it,
    // and one closer to the stick's line can take over; `angle_weight` counts that angle as extra distance.
    bool  steering = false;
    float sticky_cos = 0.25f;         // a little wider than cone_cos, so the edge doesn't flicker
    float angle_weight = 0.f;         // how many times its distance a target square to the line adds
};
inline constexpr float kSteerAngleWeight = 3.f;   // 20 degrees off: about a fifth further away
// Config::aim_assist on a steered aim: strong takes and keeps foes further off the stick's line, light only those near it.
[[nodiscard]] constexpr Aim assisted(Aim aim, int assist) {
    if (!aim.steering || assist == 0) return aim;
    aim.cone_cos = assist == 1 ? 0.1f : 0.75f;
    aim.sticky_cos = assist == 1 ? 0.f : 0.65f;
    aim.angle_weight *= assist == 1 ? 0.5f : 2.f;
    return aim;
}
// How near a placed spell's spot, in tiles, a foe takes it.
[[nodiscard]] constexpr float place_pull(int assist) { return assist == 1 ? 1.2f : assist == 2 ? 0.f : 0.6f; }
inline constexpr float kStickyPull = 0.7f;        // steering, the held target's distance counts as this much of itself
// What Interact takes: anything in reach, a thing behind counting three times as far as one ahead.
[[nodiscard]] constexpr Aim use_aim(float reach) { return { .reach = reach, .sticky_reach = reach, .cone_cos = -2.f, .angle_weight = 1.f }; }
// Index into `candidates` or -1. `face` is a world direction (need not be unit; zero = any way).
[[nodiscard]] inline int pick_target(float from_x, float from_y, float face_x, float face_y, std::span<const Candidate> candidates,
                                     int sticky, const Aim& aim = {}) {
    const float face_length = std::hypot(face_x, face_y);
    int best = -1;
    float best_score = 0;
    for (std::size_t i = 0; i < candidates.size(); ++i) {
        const float dx = candidates[i].x - from_x, dy = candidates[i].y - from_y;
        const float distance = std::hypot(dx, dy);
        const float along = face_length > 0 && distance > 0.3f ? (dx * face_x + dy * face_y) / (distance * face_length) : 1.f;
        const bool kept = candidates[i].id == sticky && distance <= aim.sticky_reach;
        if (kept && !aim.steering) return int(i);
        if (kept ? along < aim.sticky_cos : distance > aim.reach || along < aim.cone_cos) continue;
        const float score = distance * (1.f + aim.angle_weight * (1.f - along)) * (kept ? kStickyPull : 1.f) - candidates[i].bonus;
        if (best < 0 || score < best_score) { best = int(i); best_score = score; }
    }
    return best;
}

// The cursor's hop in a panel: the spot `points` nearest in the d-pad's
// direction, a spot off to the side counting double, so a press goes along
// a grid's row or column before it leaves it. Index or -1.
struct Point { int x = 0, y = 0; };
// The middle of a box: its left, top, width and height.
[[nodiscard]] constexpr Point middle(const std::array<int, 4>& box) { return { box[0] + box[2] / 2, box[1] + box[3] / 2 }; }
// A d-pad's key in a menu.
[[nodiscard]] constexpr bool steps(Key key) { return key == Key::Up || key == Key::Down || key == Key::Left || key == Key::Right; }
// Character create: left and right go along the classes or stay on the tick boxes under them, up and down go between.
[[nodiscard]] constexpr bool create_step(bool from_ticks, bool to_ticks, bool sideways) { return sideways ? from_ticks == to_ticks : from_ticks || to_ticks; }
[[nodiscard]] inline int snap_pick(int from_x, int from_y, int dir_x, int dir_y, std::span<const Point> points) {
    int best = -1, best_score = 0;
    for (std::size_t i = 0; i < points.size(); ++i) {
        const int dx = points[i].x - from_x, dy = points[i].y - from_y;
        const int along = dx * dir_x + dy * dir_y, across = std::abs(dx * dir_y - dy * dir_x);
        if (along < 4) continue;                   // behind, or the spot the cursor's on
        if (const int score = along + 2 * across; best < 0 || score < best_score) { best = int(i); best_score = score; }
    }
    return best;
}

// Skill-tree arrows follow the current column across gaps before moving sideways.
/**
 * Choose a skill-tree focus destination in the requested direction. Vertical navigation prefers a
 * skill in the same column across gaps, then falls back to geometric cursor snapping.
 */
[[nodiscard]] inline int tree_pick(int from_x, int from_y, int dir_x, int dir_y, std::span<const Point> points) {
    if (dir_x == 0 && dir_y != 0) {
        int best = -1, distance = 0;
        for (std::size_t index = 0; index < points.size(); ++index) {
            const int along = (points[index].y - from_y) * dir_y;
            if (along >= 4 && std::abs(points[index].x - from_x) <= 24 && (best < 0 || along < distance)) {
                best = int(index); distance = along;
            }
        }
        if (best >= 0) return best;
    }
    return snap_pick(from_x, from_y, dir_x, dir_y, points);
}

class Mapper {
public:
    explicit Mapper(const Config& config = {}) : config_(config) {}

    // `seconds` since the last frame. A pad that went away is a default
    // Sample: every button lets go, so nothing stays held. `skill_ui` is
    // the wheel; None is every other screen.
    /**
     * Translate one controller sample into context-specific actions and update edge/hold state.
     * Skill UI consumes destination presses.
     */
    Actions step(const Sample& sample, Context context, float seconds, SkillUi skill_ui = SkillUi::None) {
        Actions out;
        left_trigger_ = hysteresis(sample.left_trigger, left_trigger_);
        const bool right_was = right_trigger_;
        right_trigger_ = hysteresis(sample.right_trigger, right_trigger_);
        auto held = sample.held;
        held[std::size_t(Button::LeftTrigger)] = left_trigger_;
        held[std::size_t(Button::RightTrigger)] = right_trigger_;
        const auto pressed = [&](Button which) { return held[std::size_t(which)] && !prev_[std::size_t(which)]; };
        std::array<bool, 4> dpad_on{};             // up, down, left, right: edge, then the hold repeat
        bool stepped = false;                      // one of them is new this frame
        const auto snap = [&] {
            out.snap_x = int(dpad_on[3]) - int(dpad_on[2]);
            out.snap_y = int(dpad_on[1]) - int(dpad_on[0]);
            out.snap_held = !stepped;
        };
        const auto dpad_keys = [&] {
            if (dpad_on[0]) out.keys.push_back(Key::Up);
            if (dpad_on[1]) out.keys.push_back(Key::Down);
            if (dpad_on[2]) out.keys.push_back(Key::Left);
            if (dpad_on[3]) out.keys.push_back(Key::Right);
        };
        const unsigned here = context == Context::Game ? where::kField : context == Context::Panel ? where::kPanel
                            : context == Context::Shop ? where::kShop : context == Context::Dialog ? where::kDialog : 0;
        const auto& bindings = config_.bindings;
        const bool wheel = skill_ui == SkillUi::Wheel;
        // An action is on here, and held / just pressed on one of its buttons.
        // The wheel reads the skill buttons even though the field is closed.
        const auto works_here = [&](Action action) {
            if (wheel && (action == Action::SkillPicker || action == Action::MainSkill ||
                          (action >= Action::SkillSouth && action <= Action::SkillRight))) return true;
            return (kWhere[std::size_t(action)] & here) != 0;
        };
        const auto down = [&](Action action) {
            return works_here(action) && std::ranges::any_of(bindings[action], [&](Button button) { return button != Bindings::kNone && held[std::size_t(button)]; });
        };
        const auto hit = [&](Action action) {
            return works_here(action) && std::ranges::any_of(bindings[action], [&](Button button) { return button != Bindings::kNone && pressed(button); });
        };
        const auto key = [&](Action action, Key press) { if (hit(action)) out.keys.push_back(press); };
        out.south_down = held[std::size_t(Button::South)];
        out.south_press = pressed(Button::South);
        out.loot_page = int(pressed(Button::DpadDown)) - int(pressed(Button::DpadUp));
        out.loot_step = int(pressed(Button::DpadRight)) - int(pressed(Button::DpadLeft));
        out.right_trigger_down = right_trigger_;
        out.right_trigger_press = right_trigger_ && !right_was;
        const bool game = here != 0;
        const float walk_x = config_.swap_sticks ? sample.rx : sample.lx, walk_y = config_.swap_sticks ? sample.ry : sample.ly;
        const float aim_x = config_.swap_sticks ? sample.lx : sample.rx, aim_y = config_.swap_sticks ? sample.ly : sample.ry;
        // A pad has no cursor: its aiming stick steps the choices as the d-pad does, and where no one walks the other one too.
        if (std::exchange(context_, context) != context) for (auto& lean : leans_) lean.armed = false;
        std::array<bool, 4> leaned{}, newly{};
        const auto lean = [&](Lean& stick, float x, float y, bool chooses) {
            const int before = stick.way, way = stick.step(x, y, config_.deadzone);
            if (!chooses || way < 0) return;
            leaned[std::size_t(way)] = true;
            if (way != before) newly[std::size_t(way)] = true;
        };
        const bool chooses = !wheel && context != Context::Game;
        lean(leans_[0], walk_x, walk_y, chooses && (!game || context == Context::Dialog));
        lean(leans_[1], aim_x, aim_y, chooses);
        const bool repeat_pad = wheel || !game || (here & kDpadHops) != 0;
        if (!repeat_pad) dpad_hold_.fill(0.f);
        else {
            const std::array<Button, 4> directions = { Button::DpadUp, Button::DpadDown, Button::DpadLeft, Button::DpadRight };
            for (int index = 0; index < 4; ++index) {
                const Button direction = directions[std::size_t(index)];
                float& time = dpad_hold_[std::size_t(index)];
                const bool by_pad = held[std::size_t(direction)];
                if (!by_pad && !leaned[std::size_t(index)]) { time = 0.f; continue; }
                const float every = by_pad ? kDpadRepeatEvery : kDpadRepeatEvery * kStickStepSpeed / std::max(config_.cursor_speed, 1.f);
                const auto slot_of = [every](float held_for) { return held_for < kDpadRepeatDelay ? 0 : 1 + int((held_for - kDpadRepeatDelay) / every); };
                const float before = time;
                if (seconds > 0.f) time += seconds;
                const bool edge = (by_pad && !prev_[std::size_t(direction)]) || newly[std::size_t(index)];
                if (edge) { time = std::max(seconds, 0.f); stepped = true; }
                if (edge || (before > 0.f && slot_of(time) > slot_of(before))) dpad_on[std::size_t(index)] = true;
            }
        }
        const Button confirm = config_.swap_confirm ? Button::East : Button::South, cancel = config_.swap_confirm ? Button::South : Button::East;
        out.loot_cancel = pressed(cancel) || pressed(Button::Start);
        out.loot_take = pressed(confirm) || (pressed(Button::RightStick) && std::ranges::contains(bindings[Action::Interact], Button::RightStick));
        out.loot_all = pressed(Button::West);

        // The left button: Primary in the game; the confirm button or the right trigger in the menus.
        out.click_down = game ? down(Action::Primary) : held[std::size_t(confirm)] || right_trigger_;
        out.click_press = out.click_down && !click_prev_ && (!game || hit(Action::Primary));
        out.click_release = !out.click_down && click_prev_;
        click_prev_ = out.click_down;
        out.rclick_press = (context == Context::Panel || context == Context::Shop) && hit(Action::UseItem);

        const bool open_field = context == Context::Game && skill_ui == SkillUi::None;
        // The map's button is the wheel's too: let go early it's the map, held the wheel.
        const auto shared = [&](Button button) {
            return open_field && button != Bindings::kNone && std::ranges::contains(bindings[Action::FieldAutomap], button) && std::ranges::contains(bindings[Action::SkillPicker], button);
        };
        const auto hit_alone = [&](Action action) {        // on a button that is only its own
            return works_here(action) && std::ranges::any_of(bindings[action], [&](Button button) { return button != Bindings::kNone && !shared(button) && pressed(button); });
        };
        const auto& map_buttons = bindings[Action::FieldAutomap];
        const Press map_press = map_hold_.step(std::ranges::any_of(map_buttons, shared), std::ranges::any_of(map_buttons, [&](Button button) { return shared(button) && pressed(button); }),
                                               std::ranges::any_of(map_buttons, [&](Button button) { return shared(button) && held[std::size_t(button)]; }), seconds);
        out.skill_picker = map_press == Press::Held || hit_alone(Action::SkillPicker)
            || (context == Context::Panel && skill_ui == SkillUi::None && std::ranges::any_of(bindings[Action::SkillPicker], [&](Button button) {
                    return button != Bindings::kNone && pressed(button) && panel_free(bindings, button);
                }));
        out.recentre_cursor = hit(Action::Recentre);
        if (context == Context::Dialog) {
            const auto buttons = choice_buttons(bindings);
            for (std::size_t index = 0; index < buttons.size(); ++index)
                if (pressed(buttons[index])) out.choice = int(index);
        }

        // Config::second_set 1: LT's press changes the set, before anything reads it.
        const bool watching = open_field || wheel;
        if (config_.second_set == 1 && watching && left_trigger_ && !trigger_was_) set_on_ = !set_on_;
        trigger_was_ = left_trigger_;

        if (game) {
            // The walking stick walks; in the field, where no cursor shows, the aiming one turns the facing.
            const auto [dir_x, dir_y, tilt_move] = dead(walk_x, walk_y);
            out.move_active = tilt_move > 0 && context != Context::Dialog;
            out.move_x = dir_x; out.move_y = dir_y;
            out.move_tilt = tilt_move;
            const auto [face_x, face_y, tilt_aim] = dead(aim_x, aim_y);
            out.aim_active = context == Context::Game && tilt_aim > 0;
            out.aim_x = face_x; out.aim_y = face_y;
            out.aim_magnitude = tilt_aim;

            const bool start_holds = open_field || (context == Context::Panel && skill_ui == SkillUi::None);
            const Press start = start_hold_.step(start_holds, hit(Action::GameMenu), down(Action::GameMenu), seconds);
            if (!start_holds) key(Action::GameMenu, Key::Escape);
            out.game_menu = start == Press::Held;
            if (start == Press::Tapped && open_field) out.menus = true;
            else if (start == Press::Tapped) out.keys.push_back(Key::Escape);
            key(Action::Back, Key::Escape);
            key(Action::Inventory, Key::Inventory);
            key(Action::QuestLog, Key::QuestLog);
            key(Action::ToggleRun, Key::ToggleRun);
            key(Action::SwapWeapons, Key::SwapWeapons);
            key(Action::Character, Key::Character);
            key(Action::SkillTree, Key::SkillTree);
            key(Action::Automap, Key::Automap);
            if (map_press == Press::Tapped || hit_alone(Action::FieldAutomap)) out.keys.push_back(Key::Automap);
            key(Action::FieldSwap, Key::SwapWeapons);
            // With the second set in hand the belt is the mercenary's (game.exe's Shift + 1..4).
            const bool to_merc = context == Context::Game && (config_.second_set == 1 ? set_on_ : left_trigger_);
            static constexpr std::array<Key, 4> kBeltKeys = { Key::Belt1, Key::Belt2, Key::Belt3, Key::Belt4 };
            for (int column = 0; column < 4; ++column) {
                if (!hit(Action(int(Action::Belt1) + column))) continue;
                if (to_merc) out.merc_belt = column;
                else out.keys.push_back(kBeltKeys[std::size_t(column)]);
            }
            const auto spare = [&](Button button) { return !claimed(bindings, button, here); };
            out.assign_skill = context == Context::Panel && pressed(Button::North) && spare(Button::North);
            out.trade_press = hit(Action::Trade);
            out.drop_press = hit(Action::DropItem);
            out.side_down = down(Action::Trade) || down(Action::DropItem);
            const bool items = context == Context::Panel || context == Context::Shop;
            out.stick_press = items && pressed(Button::LeftStick) && spare(Button::LeftStick);
            out.stick_down = items && held[std::size_t(Button::LeftStick)] && spare(Button::LeftStick);
            out.side_jump = items && pressed(Button::LeftTrigger) && spare(Button::LeftTrigger);
            out.compare_press = items && pressed(Button::North) && spare(Button::North);
            out.tab_step = int(hit(Action::TabNext)) - int(hit(Action::TabPrev));
            if (context == Context::Game || wheel) {
                for (int index = 0; index < 6; ++index) {
                    out.slot_down[std::size_t(index)] = down(kSkillSlots[std::size_t(index)]);
                    if (hit(kSkillSlots[std::size_t(index)])) out.skill_slot = index;
                }
                out.main_skill_down = down(Action::MainSkill);
                out.main_skill = hit(Action::MainSkill);
                // On a slot's button the slot's own press is it (ClientSession::played_sheet).
                if (!wheel)
                    for (const Button button : bindings[Action::Interact]) {
                        if (button == Bindings::kNone || std::ranges::any_of(kSkillSlots, [&](Action slot) { return std::ranges::contains(bindings[slot], button); })) continue;
                        out.interact_press = out.interact_press || pressed(button);
                        out.interact_down = out.interact_down || held[std::size_t(button)];
                    }
                if (!wheel) out.show_items = down(Action::ShowItems);
                if (open_field && left_trigger_ && pressed(Button::RightStick) && swap_chord(bindings)) {
                    out.swap_press = true;
                    out.interact_press = false;
                }
                if (open_field && left_trigger_ && pressed(Button::LeftStick) && chat_chord(bindings)) {
                    out.chat_press = true;
                    std::erase(out.keys, Key::ToggleRun);
                }
            }
            if (here & kDpadHops) {
                snap();
                if (context == Context::Dialog) dpad_keys();   // the game menu steps its rows and sliders by key
            }
        } else {
            if (pressed(Button::Start)) out.keys.push_back(Key::Return);
            for (const Button button : { Button::West, Button::North, Button::Back })
                if (pressed(button)) out.menu_button = button;
            out.focus_step = int(pressed(Button::RightShoulder)) - int(pressed(Button::LeftShoulder));
            if (context == Context::Menu && pressed(cancel)) out.keys.push_back(Key::Escape);
            snap();
            dpad_keys();                             // char select steps its roster by key
        }
        if (wheel) {
            const auto [face_x, face_y, tilt_aim] = dead(aim_x, aim_y);
            out.aim_active = std::hypot(aim_x, aim_y) > std::max(.30f, config_.deadzone);
            out.aim_x = face_x; out.aim_y = face_y;
            out.aim_magnitude = tilt_aim;
            out.wheel_step = int(dpad_on[1]) - int(dpad_on[0]);
            out.wheel_tab = int(dpad_on[3]) - int(dpad_on[2]);
            out.click_down = false;
            out.click_press = false;
            out.click_release = false;
            out.rclick_press = false;
            out.keys.clear();
            out.snap_x = 0;
            out.snap_y = 0;
            out.trade_press = false;
            out.tab_step = 0;
            if (pressed(Button::Start)) out.cancel = true;
        }
        out.modifier_held = watching && left_trigger_;
        if (config_.second_set == 1 && watching) {     // a press that swapped weapons or opened the chat changes the set back
            if (out.swap_press || out.chat_press) set_on_ = !set_on_;
            out.modifier_held = set_on_;
        }
        out.skill_busy = out.modifier_held || out.main_skill_down || out.skill_slot >= 0 || out.interact_press || out.show_items || out.merc_belt >= 0 || out.menus || out.game_menu || out.swap_press || out.chat_press
                         || std::ranges::any_of(out.slot_down, [](bool held_slot) { return held_slot; });
        if (skill_ui != SkillUi::None) skill_handoff_ = true;
        else if (skill_handoff_) {
            // Leaving an editor consumes every destination until all buttons
            // are up. In particular, Done must never cast on the next screen.
            if (!std::ranges::any_of(held, [](bool pressed_button) { return pressed_button; })) skill_handoff_ = false;
            out.skill_slot = -1; out.slot_down.fill(false);
            out.merc_belt = -1;
            out.main_skill = out.main_skill_down = out.interact_press = out.interact_down = out.show_items = out.chat_press = out.swap_press = out.menus = out.game_menu = false;
            out.keys.clear();
        }
        prev_ = held;
        if (modal_handoff_) {
            const bool buttons = std::ranges::any_of(held, [](bool pressed_button) { return pressed_button; });
            if (!buttons && std::hypot(walk_x, walk_y) <= config_.deadzone && std::hypot(aim_x, aim_y) <= config_.deadzone)
                modal_handoff_ = false;
            return {};
        }
        return out;
    }

    // Closing a modal consumes held controls until all buttons and sticks return to neutral.
    void consume_until_neutral() { modal_handoff_ = true; }

    [[nodiscard]] const Config& config() const { return config_; }

private:
    struct Tilt { float x, y, magnitude; };
    // The stick past the radial dead zone: its direction and a 0..1 magnitude.
    Tilt dead(float x, float y) const {
        const float length = std::hypot(x, y);
        if (length <= config_.deadzone) return {};
        const float scaled = std::min((length - config_.deadzone) / (1.f - config_.deadzone), 1.f);
        return { x / length, y / length, scaled };
    }
    // A stick as a d-pad: the way it leans most past half its throw, 0..3 up, down, left, right, till it's nearly back; else -1.
    // `armed`: it has been let go since the screen changed, so a stick that walked up to someone picks nothing.
    struct Lean {
        int way = -1;
        bool armed = false;
        int step(float x, float y, float deadzone) {
            const float tilt = std::hypot(x, y), start = std::clamp(deadzone + 0.1f, 0.5f, 0.95f);
            if (tilt <= std::max(deadzone, std::min(0.35f, start - 0.05f))) { armed = true; return way = -1; }
            if (!armed) return way = -1;
            if (way < 0 && tilt < start) return -1;
            constexpr float kTurns = 1.4f;         // how much further along the other axis changes its way
            const float across = std::abs(x), along = std::abs(y);
            const bool sideways = way < 0 ? across > along : way >= 2 ? across * kTurns >= along : across > along * kTurns;
            return way = sideways ? (x < 0 ? 2 : 3) : (y < 0 ? 0 : 1);
        }
    };
    bool hysteresis(float value, bool down) const { return down ? value > config_.trigger_release : value >= config_.trigger_press; }

    Config config_;
    std::array<bool, std::size_t(Button::Count)> prev_{};
    bool click_prev_ = false, left_trigger_ = false, right_trigger_ = false;
    std::array<float, 4> dpad_hold_{};             // up, down, left, right, while a menu d-pad is repeating
    std::array<Lean, 2> leans_{};                  // the walking stick, the aiming one
    Context context_ = Context::Title;
    // A button that does one thing let go early and another held: neither until one of the two is so.
    enum class Press { None, Tapped, Held };
    struct TapOrHold {
        float held_for = -1.f;                     // seconds, or -1 with no press of its own to follow
        Press step(bool works, bool edge, bool down, float seconds) {
            if (!works) held_for = -1.f;
            else if (edge) held_for = 0.f;
            else if (held_for >= 0.f && !down) { held_for = -1.f; return Press::Tapped; }
            else if (held_for >= 0.f && (held_for += std::max(seconds, 0.f)) >= kHoldMenuSeconds) { held_for = -1.f; return Press::Held; }
            return Press::None;
        }
    };
    TapOrHold start_hold_, map_hold_;
    bool modal_handoff_ = false;
    bool skill_handoff_ = false;
    bool set_on_ = false;                          // Config::second_set's: the second set is in hand
    bool trigger_was_ = false;                     // the trigger was down last frame, whatever was open
};

// Local co-op's seats (docs/design/local-coop.md): pads take seats 0..3 in
// the order they come (seat 0 is the first player), each by its id while
// it's there. A pad that goes keeps its seat for kHoldMs: a pad of the same
// key (model and serial: the same pad, or one just like it) coming back
// takes it again; after that the seat is free and its player leaves.
class Seats {
public:
    static constexpr std::uint32_t kHoldMs = 60'000;
    static constexpr int kMost = 4;
    // Pad `pad` came: its seat (a held one of its key first), or -1 when all are taken.
    int connect(const std::string& key, int pad) {
        for (std::size_t seat = 0; seat < seats_.size(); ++seat)
            if (seats_[seat].used && seats_[seat].pad < 0 && seats_[seat].key == key) { seats_[seat].pad = pad; seats_[seat].gone_at = 0; return int(seat); }
        for (std::size_t seat = 0; seat < seats_.size(); ++seat)
            if (!seats_[seat].used) { seats_[seat] = { key, pad, true, 0, int(seat) }; return int(seat); }
        return -1;
    }
    // Pad `pad` went: its seat, held from now (-1: it had none).
    int disconnect(int pad, std::uint32_t now_ms) {
        const int seat = seat_of(pad);
        if (seat >= 0) { seats_[std::size_t(seat)].pad = -1; seats_[std::size_t(seat)].gone_at = std::max<std::uint32_t>(now_ms, 1); }
        return seat;
    }
    // The seats held too long, freed now (their players leave).
    std::vector<int> expire(std::uint32_t now_ms) {
        std::vector<int> freed;
        for (std::size_t seat = 0; seat < seats_.size(); ++seat)
            if (seats_[seat].used && seats_[seat].pad < 0 && now_ms - seats_[seat].gone_at >= kHoldMs) { seats_[seat] = {}; freed.push_back(int(seat)); }
        return freed;
    }
    [[nodiscard]] int seat_of(int pad) const {
        for (std::size_t seat = 0; seat < seats_.size(); ++seat) if (seats_[seat].used && seats_[seat].pad == pad) return int(seat);
        return -1;
    }
    [[nodiscard]] int pad(int seat) const { return seat >= 0 && seat < kMost && seats_[std::size_t(seat)].used ? seats_[std::size_t(seat)].pad : -1; }
    [[nodiscard]] bool present(int seat) const { return pad(seat) >= 0; }
    // The pad whose button labels the screen shows: in co-op the UI seat's
    // while it's there, else -1 (the primary pad's).
    [[nodiscard]] int label_pad(bool coop, int ui_seat) const { return coop && present(ui_seat) ? pad(ui_seat) : -1; }
    [[nodiscard]] bool used(int seat) const { return seat >= 0 && seat < kMost && seats_[std::size_t(seat)].used; }
    // The seat's colour (0..3: red, green, blue, magenta): its first seat's,
    // kept as the pad moves seat.
    [[nodiscard]] int colour(int seat) const { return seat >= 0 && seat < kMost && seats_[std::size_t(seat)].used ? seats_[std::size_t(seat)].colour : std::clamp(seat, 0, kMost - 1); }
    // Seats `first` and `second` change pads (a lead's hand-over: the next
    // player's pad to seat 0).
    void swap(int first, int second) { std::swap(seats_[std::size_t(first)], seats_[std::size_t(second)]); }
    void release(int seat) { if (seat >= 0 && seat < kMost) seats_[std::size_t(seat)] = {}; }
    void clear() { seats_ = {}; }

private:
    struct Seat { std::string key; int pad = -1; bool used = false; std::uint32_t gone_at = 0; int colour = 0; };
    std::array<Seat, kMost> seats_{};
};

// D-pad roster navigation owns confirmation until a real pointer moves.
/**
 * Resolve the selected character without letting a stale pointer override D-pad navigation. Outside
 * navigation mode, a valid hovered save replaces the prior selection.
 */
[[nodiscard]] inline int roster_target(bool navigating, int under, int selected) {
    return navigating ? selected : under >= 0 ? under : selected;
}

// Controller A starts the character under the cursor, or the one the d-pad
// highlighted when the cursor is on neither a slot nor a button. A on
// Create, Delete, Exit, OK or the scrollbar stays a click.
[[nodiscard]] inline bool starts_character(bool pad_a, bool on_control, int save_under_cursor, int selected, int count) {
    if (!pad_a || on_control || count <= 0) return false;
    if (save_under_cursor >= 0) return true;
    return selected >= 0 && selected < count;
}

}  // namespace d2d::client::pad
