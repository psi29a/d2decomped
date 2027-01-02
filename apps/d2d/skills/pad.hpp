// SPDX-License-Identifier: GPL-3.0-or-later
// Per-character skill buttons on the pad: which skill is on each
// slot, which casts as a left-hand swing, and the wheel's stick angle.
// The pad's buttons stay in gamepad_map.hpp. This file does not write a
// .d2s or a .key.
#pragma once

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <span>
#include <string>
#include <string_view>
#include <system_error>

namespace d2d::client::skillpad {

/**
 * Recognize the Town Portal skill names that dispatch through a carried portal tome.
 */
[[nodiscard]] inline bool portal_name(std::string_view name) {
    return name == "Book of Townportal" || name == "Town Portal" || name == "Scroll of Townportal";
}

// Modern assignment excludes inventory Identify actions and generic Kick.
/**
 * Exclude inventory Identify entries and generic Kick from modern skill assignment. Comparisons
 * ignore ASCII case; named class kick skills remain eligible.
 */
[[nodiscard]] inline bool assignable_name(std::string_view name) {
    const auto matches = [&](std::string_view excluded) {
        return name.size() == excluded.size() && std::equal(name.begin(), name.end(), excluded.begin(), [](char left, char right) {
            const auto lower = [](char value) { return value >= 'A' && value <= 'Z' ? char(value + ('a' - 'A')) : value; };
            return lower(left) == lower(right);
        });
    };
    return !matches("Kick") && !matches("Identify") && !matches("Scroll of Identify") && !matches("Book of Identify");
}

inline constexpr int kMoreSlots = 2;      // a touch screen's seventh and eighth
inline constexpr int kSlots = 6;          // A B X Y LB RB, each with a second set
inline constexpr std::size_t kFaceButtons = 4;   // the first of them: A B X Y
inline constexpr int kEmpty = -1;         // the slot casts nothing
inline constexpr int kUnset = -2;         // the main skill has never been saved: seed it
inline constexpr int kInteract = -3;      // the slot talks, uses, or picks up, as the right stick does
inline constexpr int kShowItems = -4;     // the slot holds Show Items, as Alt does

inline constexpr int kInventory = -5;
inline constexpr int kCharacter = -6;
inline constexpr int kSkillTree = -7;
inline constexpr int kAutomap = -8;
inline constexpr int kQuests = -9;
inline constexpr int kMenus = -10;        // an icon alone, the bottom corner's: no slot holds it
inline constexpr int kBare = -11;         // the stone with nothing on it: a corner whose button does nothing now
inline constexpr std::array<int, 8> kActions = {
    kEmpty, kInteract, kShowItems, kInventory, kCharacter, kSkillTree, kAutomap, kQuests };

// ClientSession::open_assigned_panel's numbers.
/**
 * Translate a panel action ID to its index in the controller panel-shortcut list, or -1 when it is
 * not a panel action.
 */
[[nodiscard]] inline int panel_index(int id) {
    switch (id) {
        case kCharacter: return 0;
        case kInventory: return 1;
        case kSkillTree: return 2;
        case kAutomap: return 3;
        case kQuests: return 4;
        default: return -1;
    }
}
/**
 * Report whether an assignment ID names an interaction, item-label hold or panel shortcut rather
 * than a spell.
 */
[[nodiscard]] inline bool binds_action(int id) { return id == kInteract || id == kShowItems || panel_index(id) >= 0; }
// `full` is the wheel's highlighted name. The tray uses the short one.
/**
 * Return the full editor label or compact tray label for an action assignment. Unknown IDs have no
 * label.
 */
[[nodiscard]] inline std::string_view action_label(int id, bool full) {
    if (id == kEmpty) return "Clear";
    if (id == kInteract) return full ? "Interact" : "Use";
    if (id == kShowItems) return full ? "Show Items" : "Items";
    if (id == kInventory) return full ? "Inventory" : "Inv";
    if (id == kCharacter) return full ? "Character" : "Char";
    if (id == kSkillTree) return full ? "Skill Tree" : "Skills";
    if (id == kAutomap) return "Map";
    if (id == kQuests) return "Quests";
    return {};
}

// The weapon a skill asks for (Skills.txt itypea1, an ItemTypes code), as a
// refused press says it.
[[nodiscard]] inline std::string_view weapon_words(std::string_view type) {
    constexpr std::array<std::array<std::string_view, 2>, 14> kWords{ {
        { "bow", "a bow and arrows" }, { "xbow", "a crossbow and bolts" }, { "miss", "a bow or crossbow, and its ammunition" },
        { "abow", "a bow and arrows" }, { "thro", "a throwing weapon" }, { "tjav", "javelins" }, { "jave", "javelins" },
        { "spea", "a spear or javelin" }, { "shie", "a shield" }, { "shld", "a shield" }, { "h2h", "claws" },
        { "knif", "a dagger" }, { "mele", "a melee weapon" }, { "swor", "a sword" } } };
    for (const auto& [code, words] : kWords) if (code == type) return words;
    return "a different weapon";
}

// A skill casts as the left button (a swing that wants a foe) when Skills.txt
// allows it on the left, it fires no missile, and its range is hand to hand.
// Everything else casts as the right button, which fires even with nothing
// in reach (buffs, teleport, missiles).
struct Hand { bool leftskill = false; bool missile = false; std::string_view range; };
[[nodiscard]] inline bool swings(Hand hand) {
    return hand.leftskill && !hand.missile && hand.range == "h2h";
}

struct Sheet {
    int main = kUnset;                              // RT, not part of either set
    int alt_main = kUnset;                          // LT+RT. Unset: use main (an older file). Empty is a saved clear.
    std::array<int, kSlots * 2> slots{};            // set 0, then set 1
    std::array<int, kMoreSlots * 2> more{};
    Sheet() { slots.fill(kEmpty); more.fill(kEmpty); }
    [[nodiscard]] int slot(bool alternate, int index) const {
        return index < kSlots ? slots[std::size_t(index + (alternate ? kSlots : 0))] : more[std::size_t(index - kSlots + (alternate ? kMoreSlots : 0))];
    }
    void set_slot(bool alternate, int index, int skill) {
        (index < kSlots ? slots[std::size_t(index + (alternate ? kSlots : 0))] : more[std::size_t(index - kSlots + (alternate ? kMoreSlots : 0))]) = skill;
    }
    // The skill id on RT, or on LT+RT when `alternate`. An unset alternate is main.
    [[nodiscard]] int trigger(bool alternate) const { return alternate && alt_main != kUnset ? alt_main : main; }
    bool operator==(const Sheet&) const = default;
};

// First activation only: Interact on the first face button, the current hands,
// then the player's saved hotkeys. Callers filter eligibility and charged
// entries before passing these IDs.
/**
 * Build a first-use layout from eligible current hand skills and ordered saved hotkeys. Fill only
 * enabled destinations, skip duplicates, and leave unused positions explicitly empty; callers must
 * not apply this to an existing sheet.
 */
[[nodiscard]] inline Sheet initial_sheet(int left, int right, std::span<const int> hotkeys, const std::array<bool, 7>& enabled) {
    Sheet sheet;
    sheet.slots.fill(kEmpty);
    sheet.main = enabled[6] ? left : kEmpty;
    sheet.set_slot(false, 5, enabled[5] ? right : kEmpty);
    std::array<int, 11> destinations{ 0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 11 };
    std::size_t next = 0;
    while (next < kFaceButtons && !enabled[next]) ++next;
    if (next < kFaceButtons) sheet.slots[next++] = kInteract;
    else next = 0;
    for (const int skill : hotkeys) {
        if (skill < 0 || skill == sheet.main || std::ranges::contains(sheet.slots, skill)) continue;
        while (next < destinations.size() && !enabled[std::size_t(destinations[next] % kSlots)]) ++next;
        if (next == destinations.size()) break;
        sheet.slots[std::size_t(destinations[next++])] = skill;
    }
    return sheet;
}

// Screen axes: +x right, +y down. Wedge 0 is centred half a step clockwise
// from straight up, then clockwise. The same centre is what the wheel draws.
inline constexpr float kTau = 6.2831853f;
inline constexpr float kHalfPi = 1.5707963f;
inline constexpr int kWheelShown = 8;       // icons on the ring at once; the rest follow the highlight

[[nodiscard]] inline float wedge_center(int index, int count) {
    return (float(index) + 0.5f) / float(count) * kTau - kHalfPi;
}

// -1 when the stick is inside `deadzone` or there is nothing to pick.
// A stick aimed at a wedge's centre returns that wedge.
[[nodiscard]] inline int wedge(float x, float y, int count, float deadzone) {
    if (count <= 0 || std::hypot(x, y) <= deadzone) return -1;
    float scaled = (std::atan2(y, x) + kHalfPi) / kTau * float(count) - 0.5f;
    scaled = std::fmod(scaled, float(count));
    if (scaled < 0.f) scaled += float(count);
    int index = int(std::floor(scaled + 1e-4f));
    if (index >= count) index = 0;
    if (index < 0) index = 0;
    return index;
}

// Modern radial selection: centre hold and a small angular boundary margin.
/**
 * Resolve radial selection while retaining the current wedge near the stick centre and wedge
 * boundaries. The angular margin prevents small movements from repeatedly changing the highlight.
 */
[[nodiscard]] inline int stable_wedge(float x, float y, int count, int current) {
    if (count <= 0 || std::hypot(x, y) <= .30f) return current;
    const float angle = std::atan2(y, x);
    if (current >= 0 && current < count) {
        const float delta = std::remainder(angle - wedge_center(current, count), kTau);
        if (std::abs(delta) <= kTau / float(count) / 2 + .08f) return current;
    }
    float turn = std::fmod(angle + kHalfPi + kTau, kTau);
    return std::min(count - 1, int(turn / kTau * float(count)));
}
/**
 * Move the radial highlight to the adjacent wrapping page, preserving its position where possible.
 * Clamp that position on a short final page; an empty list resolves to zero.
 */
[[nodiscard]] inline int next_page(int highlight, int count, int step) {
    if (count <= 0) return 0;
    const int pages = (count + kWheelShown - 1) / kWheelShown;
    const int page = (highlight / kWheelShown + (step > 0 ? 1 : pages - 1)) % pages;
    return std::min(count - 1, page * kWheelShown + highlight % kWheelShown);
}

/** Page the 8-icon bind wheel when the highlight wraps last→first or first→last. */
inline void wrap_bind_page(int& page, int& highlight, int local, int prev_local, int total) {
    if (total <= 0) { page = 0; highlight = 0; return; }
    page = std::clamp(page, 0, (total - 1) / kWheelShown * kWheelShown);
    const int shown = std::min(kWheelShown, total - page);
    if (shown <= 0) { page = 0; highlight = 0; return; }
    local = std::clamp(local, 0, shown - 1);
    if (total > shown && prev_local == shown - 1 && local == 0) {
        page = std::min(page + kWheelShown, (total - 1) / kWheelShown * kWheelShown);
        highlight = page;
        return;
    }
    if (page > 0 && prev_local == 0 && local == shown - 1) {
        page = std::max(0, page - kWheelShown);
        highlight = page + std::min(kWheelShown, total - page) - 1;
        return;
    }
    highlight = page + local;
}

// The icons actually drawn. `start` is the previous window. The highlight
// stays inside it; a highlight that walks off the end pulls the window along.
struct WheelPage { int start = 0, shown = 0; };
[[nodiscard]] inline WheelPage wheel_page(int count, int highlight, int limit, int start) {
    WheelPage page;
    if (count <= 0 || limit <= 0) return page;
    page.shown = std::min(count, limit);
    if (highlight < 0) highlight = 0;
    if (highlight >= count) highlight = count - 1;
    if (start < 0) start = 0;
    if (start > count - page.shown) start = std::max(0, count - page.shown);
    if (highlight < start) start = highlight;
    if (highlight >= start + page.shown) start = highlight - page.shown + 1;
    page.start = start;
    return page;
}

// Touch bind wheel: pick the nearest drawn icon, else the wedge of a drag
// from the hub. `hit` is false on an empty list or a tap in the hub, so a
// lift does not write skill 0 (Attack) from a stale highlight.
struct WheelPick { int index = -1; int page_start = 0; bool hit = false; };
inline constexpr float kBindWheelRx = 110.f, kBindWheelRy = 90.f, kBindWheelIconR = 28.f, kBindWheelHub = 24.f;

[[nodiscard]] inline WheelPick bind_wheel_pick(float dx, float dy, int count, int highlight, int page_start) {
    const WheelPage page = wheel_page(count, highlight, kWheelShown, page_start);
    WheelPick pick;
    pick.page_start = page.start;
    if (count <= 0 || page.shown <= 0) return pick;
    int best = -1;
    float best_d = kBindWheelIconR;
    for (int slot = 0; slot < page.shown; ++slot) {
        const float angle = wedge_center(slot, page.shown);
        const float dist = std::hypot(dx - std::cos(angle) * kBindWheelRx, dy - std::sin(angle) * kBindWheelRy);
        if (dist < best_d) { best_d = dist; best = slot; }
    }
    if (best < 0) best = wedge(dx, dy, page.shown, kBindWheelHub);
    if (best < 0) return pick;
    pick.hit = true;
    pick.index = std::clamp(page.start + best, 0, count - 1);
    return pick;
}

[[nodiscard]] inline int bind_wheel_skill(std::span<const int> ids, const WheelPick& pick) {
    if (!pick.hit || pick.index < 0 || pick.index >= int(ids.size())) return kEmpty;
    return ids[std::size_t(pick.index)];
}

// The set latched when a slot was pressed. Holding the modifier afterwards
// does not retarget that hold. -1 when the button is up.
struct HoldSet {
    std::array<int, kSlots> latched{};
    HoldSet() { latched.fill(-1); }
    int set_for(int index, bool press, bool held, bool alternate) {
        if (index < 0 || index >= kSlots) return -1;
        auto& kept = latched[std::size_t(index)];
        if (press) kept = alternate ? 1 : 0;
        else if (!held) kept = -1;
        return kept;
    }
};

// RT's set, latched the same way as a slot: the set at the press, until RT is up.
struct TriggerHold {
    int latched = -1;
    int set_for(bool press, bool held, bool alternate) {
        if (press) latched = alternate ? 1 : 0;
        else if (!held) latched = -1;
        return latched;
    }
};

// The assigned-slot bar. It stays up in the field and while the wheel is open.
[[nodiscard]] inline bool tray_visible(bool legend, bool wheel, int picking) {
    return legend && (picking == 0 || wheel);
}

// Escape respawns once the death screen is up. The pad uses Start for
// the panels, so that press respawns instead. A ghost with a partner
// still alive keeps the panels.
[[nodiscard]] inline bool start_respawns(bool start_pressed, bool dead, bool ghost, bool all_dead) {
    return start_pressed && dead && (!ghost || all_dead);
}

// What the right-hand skill becomes when an aura button is pressed.
// `active` is the aura the world is running (0 none). `pressed` is an aura.
// The same aura toggles off, back to the non-aura skill remembered earlier.
// A different aura switches. The remembered skill is never itself an aura.
struct AuraChoice { int next = 0; int remembered = 0; };
[[nodiscard]] inline AuraChoice aura_choice(int active, int pressed, int current, bool current_is_aura, int remembered) {
    const int memory = current_is_aura ? remembered : current;
    if (active == pressed) return { memory, memory };
    return { pressed, memory };
}

// South opened a panel (one bound to it). Drop pad clicks while that button is down,
// and on the frame it goes up, so the release does not activate the screen
// just opened. The next press, after it has been up, is a real click.
struct MenuHandoff {
    bool armed = false;
    bool drop(bool south_down) {
        if (!armed) return false;
        if (!south_down) armed = false;
        return true;
    }
};

// One line each: "main <id>", "amain <id>" when LT+RT was saved, "s0".."s5"
// the first set, "a0".."a5" the second. A missing main stays unset. A missing
// amain means "use main". A missing slot stays empty. -1 is an explicit clear.
/**
 * Serialize a skill sheet with its initialization marker, explicit slot clears and saved trigger
 * overrides. Omit unset trigger fields so legacy alternate-trigger fallback remains distinguishable
 * from a clear.
 */
[[nodiscard]] inline std::string write(const Sheet& sheet) {
    std::string out = "initialized 1\n";
    if (sheet.main != kUnset) out += "main " + std::to_string(sheet.main) + "\n";
    if (sheet.alt_main != kUnset) out += "amain " + std::to_string(sheet.alt_main) + "\n";
    for (int index = 0; index < kSlots + kMoreSlots; ++index) {
        if (index >= kSlots && sheet.slot(false, index) == kEmpty && sheet.slot(true, index) == kEmpty) continue;
        out += "s" + std::to_string(index) + " " + std::to_string(sheet.slot(false, index)) + "\n";
        out += "a" + std::to_string(index) + " " + std::to_string(sheet.slot(true, index)) + "\n";
    }
    return out;
}

/**
 * Parse recognized skill-sheet fields, ignoring malformed or unknown lines. Missing slots remain
 * empty and an absent alternate trigger retains the legacy main-trigger fallback.
 */
[[nodiscard]] inline Sheet read(std::string_view text) {
    Sheet sheet;
    sheet.slots.fill(kEmpty);  // existing files keep missing and deliberately empty slots empty
    while (!text.empty()) {
        const auto split = text.find('\n');
        const auto line = text.substr(0, split);
        text.remove_prefix(split == std::string_view::npos ? text.size() : split + 1);
        if (line.empty()) continue;
        const auto space = line.find(' ');
        if (space == std::string_view::npos || space + 1 >= line.size()) continue;
        const auto key = line.substr(0, space);
        const auto value = line.substr(space + 1);
        int skill = 0;
        const auto parsed = std::from_chars(value.data(), value.data() + value.size(), skill);
        if (parsed.ec != std::errc{} || parsed.ptr != value.data() + value.size()) continue;
        if (key == "main") sheet.main = skill;
        else if (key == "amain") sheet.alt_main = skill;
        else if (key.size() == 2 && key[0] == 's' && key[1] >= '0' && key[1] < '0' + kSlots + kMoreSlots) sheet.set_slot(false, key[1] - '0', skill);
        else if (key.size() == 2 && key[0] == 'a' && key[1] >= '0' && key[1] < '0' + kSlots + kMoreSlots) sheet.set_slot(true, key[1] - '0', skill);
    }
    return sheet;
}

}  // namespace d2d::client::skillpad
