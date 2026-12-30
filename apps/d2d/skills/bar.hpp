// SPDX-License-Identifier: GPL-3.0-or-later
// The skill bar: the left and right skill buttons on the control panel
// and the picker a click on one opens, plus the skill hotkeys (F1-F8).
// The chosen skills and hotkeys start from the save (header
// +0x38..0x87); a character's level in a skill is its points plus item
// bonuses (components/rules/combat/skills.hpp). The picker's fan anchors and
// per-row iteration follow spellsel.cpp FUN_004aa7e0 (kLeftX = 0x50,
// kRightX = screen_width - 0x80, up to five rows keyed by SkillDesc
// ListRow 0..4). docs/research/re/skills.md "Skill HUD" has the trace.
// Each picker icon bound to a hotkey shows its key's name (FUN_004a8ed0 /
// FUN_004a9300 over the 16 slots, then FUN_004a8df0): colour 4 (gold),
// cut to 40 px, left edge at x + 0x22, or right-aligned at x + 47 when
// wider than 13 px, baseline at the icon's bottom - 0x23, in font16
// (scene.font): game.exe's picker sets no font, and just before it in its
// draw order (FUN_00456ee0) the belt key labels set font16 (FUN_00499040,
// SetFont(1) at 0x499053).
// The name is keys::label_key's (slot 1's only, FUN_004a8df0). ClientSession sets `hotkey_names` from the key config.
// Charged items (SpellSel's skill grid, FUN_004aa7e0's top row): one entry
// per item and skill (game::charged_skills), its charges left drawn on the
// icon and the button (SPELLSEL_DrawSkillLevel: at x + 4, the icon's bottom
// - 1, colour 3, nothing at 0). Throw's and Left Hand Throw's buttons show
// their stack's count there (game::throw_count). A hand or hotkey keeps the entry's item; a
// hand whose entry is gone goes back to Attack / skill 0
// (SKILLS_AddOrRemoveItemSkill's remove).
// A hotkey bound to an entry that's gone stays bound, a no-op till the item's
// back, as game.exe's: its press (FUN_004aa030) asks FUN_004a9fc0, which finds
// no entry for the bound item (or 0 charges); nothing clears 0x7c06c8 then.
#pragma once

#include <algorithm>
#include <array>
#include <functional>
#include <optional>
#include <ranges>
#include <string>

#include "common.hpp"
#include "input/pad_glyph.hpp"
#include "items/items.hpp"
#include "panels/pad_prompt.hpp"
#include "render/canvas.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/list.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <character.hpp>
#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <hotkey.hpp>
#include <item_text.hpp>
#include <rules.hpp>
#include <skill_button.hpp>
#include <skill_text.hpp>
#include <skills.hpp>
#include <wear.hpp>

#include <SDL3/SDL_keycode.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {

struct SkillBar {
    const Scene* scene;
    CharCreateUI& character;
    std::vector<d2d::d2s::ItemProp> extra;   // stats on top of the gear (the skill shrine's +all skills)
    int left = 0, right = 0;               // Skills.txt ids (0: Attack)
    int left_item = -1, right_item = -1;   // a charged entry's item (Item::id), -1 the character's own skill
    int picking = 0;                       // the picker open: 1 left, 2 right, 0 none
    bool coop = false;                     // local co-op: Resurrect (kResurrectSkill) on the right, its icon Prayer's
    std::vector<std::pair<int, int>> tome_counts;   // the scroll and tome skills' counts (View::tome_counts)
    std::array<int, 2> hand_status{};      // the World's status of the hands' skills (View::hand_status)
    bool in_town = false;                  // the level on show is a town
    // The client's status of `skill` from the charged entry (item -1: the character's own), game::client_status on the
    // screen's player (FUN_004aa3a0 asks FUN_004d9fc0 an icon at a time). Unset: the weapon gate and auras alone.
    // ponytail: unset in a d2d LAN joiner, whose World doesn't move: its picker and charged button miss game.exe's red
    // for mana, the cast delay and a state (the View would need each icon's status).
    std::function<int(int skill, const d2d::game::ChargedSkill& entry)> status;

    // Buttons: panel.cpp draws the left / right skill icons on the HUD bar
    // (game.exe positions not fully traced; d2d's guess). Picker: spellsel.cpp
    // FUN_004aa7e0 fans out from EDX = 0x50 / [screen width] - 0x80.
    static constexpr int kButtonLeftX = 117, kPickerLeftX = 80;
    [[nodiscard]] static int button_right_x() { return ui_width() - 165; }
    [[nodiscard]] static int picker_right_x() { return ui_width() - 128; }
    static constexpr int kIcon = kWheelIcon;
    static constexpr std::size_t kRows = 5;    // SkillDesc ListRow 0..4

    [[nodiscard]] int cls() const { return std::max(character.character_class, 0); }
    // The skill's level, as the World works it out (fight.hpp skill_level).
    [[nodiscard]] int base_level(int id) const { return skill_base_level(*scene, character, id); }
    [[nodiscard]] int level(int id) const { return skill_level(*scene, character, id, extra); }
    // Can go on the button: known (a level), not passive, and on the left
    // only when Skills.txt's leftskill allows it.
    [[nodiscard]] bool usable(int id, bool on_left) const {
        if (id == kResurrectSkill) return coop && !on_left;
        const auto* skill = scene->skills.get(id);
        return skill && !skill->passive && (!on_left || skill->leftskill) && level(id) > 0 && listed(*skill);
    }
    // FUN_004aa3a0's membership test (skills/list.hpp). usable() adds the
    // level and the left list's leftskill bit.
    [[nodiscard]] bool listed(const d2d::rules::Skill& skill) const { return picker_lists(skill, tome_counts); }
    // A picker icon, a hand's or a hotkey's skill: its Skills.txt id and,
    // for a charged entry, the item's unit id (-1 none).
    struct Pick {
        int skill = -1, item = -1;
        friend bool operator==(const Pick&, const Pick&) = default;
    };
    // The charged entry `pick` names, while it's there.
    [[nodiscard]] std::optional<d2d::game::ChargedSkill> entry(Pick pick) const {
        if (pick.item < 0) return std::nullopt;
        for (const auto& charged : d2d::game::charged_skills(character.items))
            if (charged.item == pick.item && charged.skill == pick.skill) return charged;
        return std::nullopt;
    }
    [[nodiscard]] bool usable(Pick pick, bool on_left) const {
        if (pick.item < 0) return usable(pick.skill, on_left);
        const auto* skill = scene->skills.get(pick.skill);
        return skill && !skill->passive && (!on_left || skill->leftskill) && entry(pick);
    }
    [[nodiscard]] Pick hand(bool on_left) const { return on_left ? Pick{ left, left_item } : Pick{ right, right_item }; }
    void choose(bool on_left, Pick pick) { (on_left ? left : right) = pick.skill; (on_left ? left_item : right_item) = pick.item; }
    // A skill's level as cast from `pick`: a charged entry's own (no +skills).
    [[nodiscard]] int level(Pick pick) const {
        if (const auto charged = entry(pick)) return charged->level;
        return level(pick.skill);
    }
    using IconColour = d2d::game::IconColour;
    // A skill's colour by the client's status of it: the picker's and the pad tray's icons.
    [[nodiscard]] IconColour icon_colour(Pick pick, bool barred = false) const {
        const auto* skill = scene->skills.get(pick.skill);
        if (skill && status) return d2d::game::skill_button_colour(status(pick.skill, entry(pick).value_or(d2d::game::ChargedSkill{})), barred);
        return d2d::game::skill_button_colour(skill && skill->aura ? 6 : skill_refused(*scene, character, pick.skill) ? 2 : 0, barred);
    }
    // The hand's button's colour (skill_button.hpp). The View's status is of the character's own skill in the World's
    // hand: a charged entry, or a pick the World hasn't taken yet, goes by icon_colour.
    [[nodiscard]] IconColour hand_colour(bool on_left) const {
        const Pick pick = hand(on_left);
        const auto* skill = scene->skills.get(pick.skill);
        if (!skill) return IconColour::kPlain;              // co-op's Resurrect
        const bool barred = in_town && !skill->in_town;
        const bool settled = pick.item < 0 && std::uint32_t(pick.skill) == (on_left ? character.header.left_skill : character.header.right_skill);
        return settled ? d2d::game::skill_button_colour(hand_status[on_left ? 0 : 1], barred) : icon_colour(pick, barred);
    }
    // Each frame: a hand whose charged entry is gone (used up, unequipped,
    // swapped out), or whose own skill is at level 0 now (the gear that gave it
    // is off: FUN_00496cf0), goes back to Attack, skill 0. An own skill only once
    // it was seen at a level: a joined game's items come after its hands.
    void drop_gone() {
        for (const bool on_left : { true, false }) {
            const Pick pick = hand(on_left);
            auto& known = held[on_left ? 0 : 1];
            if (pick.skill == 0 || pick.skill == kResurrectSkill) known = pick;
            else if (pick.item >= 0 ? entry(pick).has_value() : level(pick.skill) > 0) known = pick;
            else if (pick.item >= 0 || known == pick) choose(on_left, { 0, -1 });
        }
    }
    std::array<Pick, 2> held{};            // the left / right hand's pick when last seen there (drop_gone)

    // Which items the hotkeys' and the hands' charged skills come from (World's Hero::charged).
    void take_items(const d2d::d2s::SkillPlaces& charged) {
        std::ranges::transform(charged.hotkeys, hotkey_items.begin(), [](int item) { return item > 0 ? item : -1; });
        const auto hand_item = [&](bool on_left, std::uint32_t skill, int item) {
            if (const Pick pick{ int(skill), item }; item > 0 && usable(pick, on_left)) choose(on_left, pick);
            else (on_left ? left_item : right_item) = -1;
        };
        hand_item(true, character.header.left_skill, charged.left);
        hand_item(false, character.header.right_skill, charged.right);
    }
    [[nodiscard]] d2d::d2s::SkillPlaces items() const { return { hotkey_items, left_item, right_item }; }

    // A new game: the save's left and right skills (Attack when they're no
    // longer usable, like panel.cpp's reset when the level drops below 1).
    void new_game() {
        left = int(character.header.left_skill);
        right = int(character.header.right_skill);
        if (!usable(left, true)) left = 0;
        if (!usable(right, false)) right = 0;
        take_items({ .hotkeys = kNoItems, .left = -1, .right = -1 });
        picking = 0;
    }

    // The picker's rows, bottom up, keyed on SkillDesc ListRow (0..4):
    // a known skill it can't use now too (FUN_004aa3a0 doesn't filter on the
    // status: it draws it in colour 1, and FUN_004a9bd0 picks it).
    // row 0 the general skills (Attack, Throw, Unsummon, Town Portal),
    // 1..3 the class's own, 4 the scrolls and tomes. Rows that have nothing
    // to offer collapse; the remainder stack immediately above the button.
    // spellsel.cpp FUN_004aa7e0's fan. The charged entries join row 4.
    [[nodiscard]] std::vector<std::vector<Pick>> rows(bool on_left) const {
        std::vector<std::vector<Pick>> out(kRows);
        for (const auto& skill : scene->skills.rows)
            if (skill.id >= 0 && usable(skill.id, on_left))
                out[std::size_t(std::clamp(skill.list_row, 0, int(kRows) - 1))].push_back({ skill.id, -1 });
        if (usable(kResurrectSkill, on_left)) out[0].push_back({ kResurrectSkill, -1 });   // with the general skills
        for (const auto& charged : d2d::game::charged_skills(character.items))
            if (const Pick pick{ charged.skill, charged.item }; usable(pick, on_left)) out[kRows - 1].push_back(pick);
        std::erase_if(out, [](const auto& row) { return row.empty(); });
        return out;
    }
    // Where a picker icon's bottom-left corner is (row 0 sits on the
    // buttons' top edge), or {-1, -1}.
    [[nodiscard]] std::pair<int, int> picker_at(const std::vector<std::vector<Pick>>& rows, bool on_left, int row, int col) const {
        if (row < 0 || std::size_t(row) >= rows.size()) return { -1, -1 };
        const int x = on_left ? kPickerLeftX + col * kIcon : picker_right_x() - col * kIcon;
        return { x, ui_height() - kIcon * (row + 1) };
    }
    // The skill under (mx, my) in the open picker, or skill -1.
    // 0x4a9a00: an icon kept with its skill and item, the next 0x30 on.
    [[nodiscard]] Pick picked(int mouse_x, int mouse_y) const {
        if (!picking) return {};
        const bool on_left = picking == 1;
        const auto row_list = rows(on_left);
        for (std::size_t row = 0; row < row_list.size(); ++row)
            for (std::size_t column = 0; column < row_list[row].size(); ++column) {
                const auto [icon_x, icon_y] = picker_at(row_list, on_left, int(row), int(column));
                if (mouse_x >= icon_x && mouse_x < icon_x + kIcon && mouse_y > icon_y - kIcon && mouse_y <= icon_y) return row_list[row][column];
            }
        return {};
    }
    // The controller tray's lower edge: above the bar and the buttons' names, and the mini-panel when it's out.
    [[nodiscard]] int tray_bottom() const { return ui_height() - 60 - prompt_height() / 2 - (panel_shortcuts_open ? 24 : 0); }
    [[nodiscard]] static bool on_button(int mouse_x, int mouse_y, int x) { return mouse_x >= x && mouse_x < x + kIcon && mouse_y > ui_height() - kIcon; }

    // A click: on a button, open (or close) its picker; in an open picker,
    // choose; elsewhere, close it. True when the bar took the click.
    bool click(const Mouse& mouse) {
        if (picking == 3) { if (mouse.press_this_frame) picking = 0; return true; }   // the wheel: a click closes it
        if (!mouse.press_this_frame) return picking != 0;
        if (const auto pick = picked(mouse.x, mouse.y); pick.skill >= 0) {
            choose(picking == 1, pick);
            picking = 0;
            return true;
        }
        const int was = picking;
        picking = 0;
        if (on_button(mouse.x, mouse.y, kButtonLeftX)) { picking = was == 1 ? 0 : 1; return true; }
        if (on_button(mouse.x, mouse.y, button_right_x())) { picking = was == 2 ? 0 : 2; return true; }
        return was != 0;
    }
    // Skill hotkey `slot` (0..15, the key config's Skill 1..16): with a
    // picker open, give the hovered skill that slot (the left picker marks
    // it for the left button, 0x8000); otherwise choose the skill it holds.
    void hotkey(int slot_index, int mouse_x, int mouse_y) {
        if (slot_index < 0 || slot_index >= 16) return;
        const auto slot = std::size_t(slot_index);
        auto& hotkeys = character.header.hotkeys;
        if (const auto pick = picked(mouse_x, mouse_y); pick.skill >= 0) {
            for (std::size_t other = 0; other < hotkeys.size(); ++other)
                if (bound(other) == pick && ((hotkeys[other] & 0x8000) != 0) == (picking == 1)) { hotkeys[other] = 0xffff; hotkey_items[other] = -1; }
            hotkeys[slot] = std::uint32_t(pick.skill) | (picking == 1 ? 0x8000u : 0u);
            hotkey_items[slot] = pick.item;
            return;
        }
        const auto hotkey = hotkeys[slot];
        if ((hotkey & 0xffff) == 0xffff) return;
        const bool on_left = hotkey & 0x8000;
        if (usable(bound(slot), on_left)) { choose(on_left, bound(slot)); last_slot = slot_index; }
    }
    // What hotkey `slot` holds (skill -1 none). The save keeps its skill id;
    // the charged entry's item lives for the game (the save has no unit ids).
    [[nodiscard]] Pick bound(std::size_t slot) const {
        const auto hotkey = character.header.hotkeys[slot];
        return (hotkey & 0xffff) == 0xffff ? Pick{} : Pick{ int(hotkey & 0x7fff), hotkey_items[slot] };
    }
    // Previous / Next Skill (FUN_004aa740, -1 / 1): from the hotkey last
    // used, the next slot round holding a right-hand skill that can be
    // used becomes the right hand's.
    void cycle(int step) {
        int slot = last_slot;
        for (int tries = 0; tries < 16; ++tries) {
            slot = (slot + (step > 0 ? 1 : 15)) % 16;
            const auto hotkey = character.header.hotkeys[std::size_t(slot)];
            if ((hotkey & 0xffff) == 0xffff || (hotkey & 0x8000)) continue;
            if (!usable(bound(std::size_t(slot)), false)) continue;
            choose(false, bound(std::size_t(slot)));
            last_slot = slot;
            return;
        }
    }
    int last_slot = 0;                             // 0x7c0708: the hotkey last used
    static constexpr std::array<int, 16> kNoItems = [] { std::array<int, 16> none{}; none.fill(-1); return none; }();
    std::array<int, 16> hotkey_items = kNoItems;   // each slot's charged entry item, -1 none
    std::array<std::string, 16> hotkey_names{ "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8" };
    // The pad's skill buttons, filled by ClientSession::present_skill_pad. The
    // mouse fan (picking 1 and 2) does not use these.
    bool panel_shortcuts_open = false;
    bool mode_on = false, mode_modifier = false, wheel_on = false, legend_on = false;
    int mode_main = -1, mode_aura = 0, wheel_at = 0, wheel_page = 0;
    std::array<int, 6> mode_slots{};
    std::array<int, 7> mode_other{};                 // the bank not in hand, its trigger last
    std::array<std::string, 6> mode_labels{};
    std::string mode_main_label, mode_set, mode_hint, mode_note, wheel_close, wheel_prompt, wheel_controls, assignment_feedback;
    std::array<std::string_view, 2> mode_corner_words{};   // what the corners' buttons do
    std::array<int, 2> mode_corner_icons{ skillpad::kUnset, skillpad::kUnset };   // and its picture; kUnset none
    bool pad_corners = false;                        // a pad plays: the corners are its, whatever is open
    std::array<std::string, 2> mode_corners{};       // the menu's and the wheel's buttons, where the mouse's skills are
    bool portal_available = false;
    std::vector<int> wheel_ids;

    // The buttons, the open picker (hotkey labels on its icons) and the
    // hovered skill's name.
    /**
     * Draw hand skill pickers and the optional controller tray, radial and assignment feedback.
     * Display unavailable portal entries with a disabled palette and use the current remapped
     * destination labels.
     */
    void draw(const Canvas& framebuffer, int mouse_x, int mouse_y, const d2d::rules::CalcEnv& env) const {
        // A hovered button's or picker icon's tooltip (FUN_004a8d50 -> FUN_004ef990).
        const auto tip = [&](Pick pick, int x, int y) {
            const int id = pick.skill;
            if (id < 0 || id == kResurrectSkill) return;
            std::vector<TextLine> corner;   // a scroll's or tome's count, its own box first (FUN_004ed3f0)
            const int lvl = pick.item >= 0 ? level(pick) : env.level ? env.level(id) : 1;
            const auto lines = d2d::game::skill_button_tip(*scene, env, id, lvl, &corner, cls());
            if (!corner.empty()) draw_hover_text(framebuffer, *scene, corner, ui_width() - 0x80, ui_width() - 0x80, ui_height() - 0x34, ui_height() - 0x34);
            draw_hover_text(framebuffer, *scene, lines, x, x + kIcon, y, y - kIcon);
        };
        const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
        // A skill it can't use now draws in text colour 1 (hand_colour, icon_colour).
        std::array<d2d::palette::Rgba, 256> grey_entries{};
        for (std::size_t index = 0; index < grey_entries.size(); ++index) {
            auto colour = pal[std::uint8_t(index)];
            const auto luminance = std::uint8_t((int(colour.r) + int(colour.g) + int(colour.b)) / 6);
            colour.r = colour.g = colour.b = luminance;
            grey_entries[index] = colour;
        }
        const d2d::palette::Palette disabled_pal{ grey_entries };
        const auto& refused_pal = scene->act_text_red.entries().empty() ? pal : scene->act_text_red;
        // ... and an aura in text colour 4.
        const auto& gold_shift = scene->act_colours[std::size_t(int(IconColour::kGold) - d2d::tbl::kLowestColour)];
        const auto& aura_pal = gold_shift.entries().empty() ? pal : gold_shift;
        auto icon = [&](Pick pick, int x, int y, IconColour colour, bool button = false) {
            const int id = pick.skill;
            const auto prayer = scene->skills.by_name.find("Prayer");   // Resurrect wears Prayer's gold
            const auto* skill = scene->skills.get(id == kResurrectSkill && prayer != scene->skills.by_name.end() ? prayer->second : id);
            if (!skill) return;
            int column = -1;
            for (int i = 0; i < 7; ++i) if (skill->cls == d2d::rules::kClassCode[std::size_t(i)]) column = i;
            const auto& spr = column >= 0 ? scene->skill_icons[std::size_t(column)] : scene->generic_skill_icons;
            if (skill->icon < 0 || spr.frames_per_direction() <= std::uint32_t(skill->icon)) return;
            const auto& frame = spr.frame(0, std::uint32_t(skill->icon));
            const bool portal_disabled = mode_on && !portal_available && skillpad::portal_name(skill->name);
            blit_sprite(framebuffer, frame, portal_disabled ? disabled_pal : colour == IconColour::kRed ? refused_pal : colour == IconColour::kGold ? aura_pal : pal, x, y - int(frame.height) + 1);
            const auto charged = entry(pick);
            const int thrown = button ? d2d::game::throw_count(*scene, character.items, id) : 0;   // the buttons' own (FUN_004a9690), not the picker's
            if (const int left_over = thrown > 0 ? thrown : charged ? charged->left : 0; left_over > 0) {   // SPELLSEL_DrawSkillLevel (FUN_004a9260)
                std::string count = std::to_string(left_over);
                while (scene->font_small.measure(count) > 0x28) count.pop_back();
                scene->font_small.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x + 4, y - 1 - scene->font_small.line_height(), count,
                                              d2d::game::kTxtBlue[0], d2d::game::kTxtBlue[1], d2d::game::kTxtBlue[2]);
            }
        };
        const bool tray = mode_on && skillpad::tray_visible(legend_on, wheel_on, picking);
        if (!tray && !pad_corners) {                     // the tray shows both already
            icon(hand(true), kButtonLeftX, ui_height(), hand_colour(true), true);
            icon(hand(false), button_right_x(), ui_height(), hand_colour(false), true);
        }
        if (tray || pad_corners)
            for (const auto& [left_x, corner] : { std::pair{ kButtonLeftX, 0 }, std::pair{ button_right_x(), 1 } }) {
                // The picture fills the place, as the mouse's skill did: its button across the top, its name along the foot.
                const auto& button = mode_corners[std::size_t(corner)];
                const int top = ui_height() - kIcon, picture = button.empty() ? skillpad::kBare : mode_corner_icons[std::size_t(corner)];
                if (!draw_action_icon(framebuffer, *scene, picture, left_x, top, kIcon, 4, !button.empty())) darken_box(framebuffer, left_x, top, kIcon, kIcon, 1);
                if (button.empty()) continue;
                constexpr int kNameRow = 13, kReach = 7;             // the button reaches this far into the picture at any text size
                darken_box(framebuffer, left_x, ui_height() - kNameRow, kIcon, kNameRow, 1);
                draw_prompt_within(framebuffer, *scene, { left_x, ui_height() - 16, kIcon, 16 }, mode_corner_words[std::size_t(corner)]);
                draw_prompt_within(framebuffer, *scene, { left_x, top + kReach - prompt_height(), kIcon, prompt_height() }, button);
            }
        if (mode_on) {
            // The other bank's: a quarter of the size, and dim until its trigger brings it up.
            const auto small_icon = [&](int id, int x, int y) {
                const auto* skill = scene->skills.get(id);
                if (!skill || skill->icon < 0) return;
                int column = -1;
                for (int i = 0; i < 7; ++i) if (skill->cls == d2d::rules::kClassCode[std::size_t(i)]) column = i;
                const auto& spr = column >= 0 ? scene->skill_icons[std::size_t(column)] : scene->generic_skill_icons;
                if (spr.frames_per_direction() <= std::uint32_t(skill->icon)) return;
                const auto& frame = spr.frame(0, std::uint32_t(skill->icon));
                const int width = int(frame.width) / 2, height = int(frame.height) / 2;
                framebuffer.box(x, y, x + width, y + height, {});         // an icon's clear pixels are black
                draw_fitted(framebuffer, frame, pal, { x, y, width, height }, 2);
            };
            if (tray) {
                // On the flat stone fill (panels.cpp): the real bar is the bottom
                // 55px, the fill is 74 above that. Icons sit in the fill with
                // the glyph row under them, centered on the screen: seven slots.
                constexpr int kPitch = 48;
                const int kTrayLeft = (ui_width() - 7 * kPitch) / 2;
                const int kTrayBottom = tray_bottom();
                Pen pen(framebuffer, { 199, 179, 119, 0xFF });
                const auto plot = [&](int pixel_x, int pixel_y) { pen.dot(pixel_x, pixel_y); };
                // Active aura: a closed box. The wheel's highlighted skill, when it
                // is not that aura: corners. An empty slot: a short dash. A skill
                // the character cannot use now (skill_refused): a slash across the icon.
                const int focused = wheel_on && !wheel_ids.empty() ? wheel_ids[std::size_t(std::clamp(wheel_at, 0, int(wheel_ids.size()) - 1))] : -1;
                const auto box = [&](int column_x) {
                    const int top = kTrayBottom - kIcon - 2, edge = column_x + kIcon + 1;
                    framebuffer.outline(column_x - 2, top, edge + 1, kTrayBottom + 2, { 199, 179, 119, 0xFF });
                };
                const auto corners = [&](int column_x) {
                    const int top = kTrayBottom - kIcon, edge = column_x + kIcon - 1;
                    constexpr int arm = 6;
                    for (int step = 0; step < arm; ++step) {
                        plot(column_x + step, top); plot(column_x, top + step);
                        plot(edge - step, top); plot(edge, top + step);
                        plot(column_x + step, kTrayBottom - 1); plot(column_x, kTrayBottom - 1 - step);
                        plot(edge - step, kTrayBottom - 1); plot(edge, kTrayBottom - 1 - step);
                    }
                    pen.lift();
                };
                const auto column = [&](int index, int skill, const std::string& button) {
                    const int column_x = kTrayLeft + index * kPitch;
                    const bool aura = mode_aura > 0 && skill == mode_aura;
                    if (skillpad::binds_action(skill)) {
                        if (!draw_action_icon(framebuffer, *scene, skill, column_x, kTrayBottom - kIcon, kIcon))
                            draw_prompt_within(framebuffer, *scene, { column_x + 1, kTrayBottom - kIcon, kIcon - 2, kIcon }, std::string(skillpad::action_label(skill, false)));
                    } else if (skill >= 0) icon({ skill, -1 }, column_x, kTrayBottom, icon_colour({ skill, -1 }));
                    if (skill >= 0 && skill_refused(*scene, character, skill))
                        for (int step = 4; step < kIcon - 4; ++step) plot(column_x + step, kTrayBottom - kIcon + step);
                    pen.lift();
                    if (aura) box(column_x);
                    else if (focused >= 0 && skill == focused) corners(column_x);
                    draw_prompt_within(framebuffer, *scene, { column_x, kTrayBottom - prompt_height() / 2, kIcon, prompt_height() }, button);   // across the icon's foot
                };
                constexpr d2d::palette::Rgba kPlaceEdge{ 74, 64, 42, 0xFF };
                // Each place's edge. An empty one shows only while the wheel has something to put there.
                const bool empties = wheel_on;
                const auto shows = [&](int skill) { return empties || skill != skillpad::kEmpty; };
                const auto slot_at = [&](int index) { return index < 6 ? mode_slots[std::size_t(index)] : mode_main; };
                for (int index = 0; index < 7; ++index) {
                    if (!shows(slot_at(index))) continue;
                    darken_box(framebuffer, kTrayLeft + index * kPitch, kTrayBottom - kIcon, kIcon, kIcon, 2);
                    const int column_x = kTrayLeft + index * kPitch;
                    framebuffer.outline(column_x, kTrayBottom - kIcon, column_x + kIcon, kTrayBottom, kPlaceEdge);
                }
                for (int index = 0; index < 7; ++index)
                    if (shows(slot_at(index))) column(index, slot_at(index), index < 6 ? mode_labels[std::size_t(index)] : mode_main_label);
                // The bank LT brings up, above its buttons, once something's on it, LT held or not.
                const auto other_shows = [&](std::size_t index) { return shows(mode_other[index]); };
                const bool other_bank = !wheel_on && std::ranges::any_of(std::views::iota(std::size_t{ 0 }, mode_other.size()), other_shows);
                const int other_top = kTrayBottom - kIcon - 6 - kIcon / 2;
                if (other_bank)
                    for (std::size_t index = 0; index < mode_other.size(); ++index) {
                        const int column_x = kTrayLeft + int(index) * kPitch;
                        if (!other_shows(index)) continue;
                        if (mode_other[index] == skillpad::kEmpty) {
                            const int place_x = column_x + kIcon / 4, side = kIcon / 2;
                            darken_box(framebuffer, place_x, other_top, side, side, 2);
                            framebuffer.outline(place_x, other_top, place_x + side, other_top + side, kPlaceEdge);
                        } else if (skillpad::binds_action(mode_other[index])) {
                            if (!draw_action_icon(framebuffer, *scene, mode_other[index], column_x + kIcon / 4, other_top, kIcon / 2, 2))
                                draw_prompt_within(framebuffer, *scene, { column_x, other_top, kIcon, kIcon / 2 }, std::string(skillpad::action_label(mode_other[index], false)), { 120, 108, 74 });
                        } else small_icon(mode_other[index], column_x + kIcon / 4, other_top);
                    }
                if (mode_modifier) {
                    const int rule = kTrayBottom - kIcon - 2;
                    const int rule_right = kTrayLeft + 6 * kPitch + kIcon;
                    for (int pixel_x = kTrayLeft - 2; pixel_x <= rule_right + 1; ++pixel_x) plot(pixel_x, rule);
                    pen.lift();
                }
                if (!mode_set.empty() && (other_bank || mode_modifier))
                    pad::draw_button(framebuffer, prompt_look(*scene), pad::Button::LeftTrigger,
                                     kTrayLeft - prompt_width(*scene, mode_set) - 10, other_top + (kIcon / 2 - prompt_height()) / 2, mode_modifier);
                if (!wheel_on && mode_aura > 0) {
                    const auto* aura = scene->skills.get(mode_aura);
                    if (aura) draw_prompt_plate(framebuffer, *scene, kTrayLeft + 7 * kPitch + 70, kTrayBottom - prompt_height(), "Aura: " + aura->name);
                }
                const int hint_top = (other_bank ? other_top : kTrayBottom - kIcon) - prompt_height() - 12;
                if (!wheel_on) {
                    draw_prompt_plate(framebuffer, *scene, ui_width() / 2, hint_top, mode_hint);
                    if (!mode_note.empty()) draw_prompt_plate(framebuffer, *scene, ui_width() / 2, hint_top - prompt_height() - 10, mode_note, kPromptRed);
                }
            }
            if (wheel_on && !wheel_ids.empty()) {
                const int count = int(wheel_ids.size());
                const int highlight = std::clamp(wheel_at, 0, count - 1);
                const skillpad::WheelPage page{ wheel_page, std::min(skillpad::kWheelShown, count - wheel_page) };
                const auto place = wheel_place(ui_width());
                const auto [centre_x, centre_y, ring, inner, outer] = place;
                draw_wheel_ring(framebuffer, *scene, centre_x, centre_y, inner, outer, page.shown, highlight - page.start);
                for (int slot = 0; slot < page.shown; ++slot) {
                    const int shown = wheel_ids[std::size_t(page.start + slot)];
                    const float angle = skillpad::wedge_center(slot, page.shown);
                    const int x = centre_x + int(std::lround(std::cos(angle) * float(ring))) - kIcon / 2, y = centre_y + int(std::lround(std::sin(angle) * float(ring))) - kIcon / 2;
                    if (skillpad::binds_action(shown) || shown == skillpad::kEmpty) draw_action_icon(framebuffer, *scene, shown, x, y, kIcon);
                    else icon({ shown, -1 }, x, y + kIcon - 1, icon_colour({ shown, -1 }));
                    if (page.start + slot == highlight) draw_frame(framebuffer, x - 2, y - 2, kIcon + 4, kIcon + 4, kPromptFrame);
                }
                const int chosen = wheel_ids[std::size_t(highlight)];
                const auto* info = chosen >= 0 ? scene->skills.get(chosen) : nullptr;
                const std::string name = chosen == kResurrectSkill ? "Resurrect" : info ? info->name : chosen == skillpad::kEmpty ? "Clear" : std::string(skillpad::action_label(chosen, true));
                draw_prompt_plate(framebuffer, *scene, centre_x, centre_y + inner - prompt_height() / 2 - 10, name, kPromptFrame);
                const bool under = draw_wheel_prompts(framebuffer, *scene, place, tray_bottom() - kIcon, { wheel_prompt, wheel_controls });
                if (!assignment_feedback.empty()) draw_prompt_plate(framebuffer, *scene, centre_x, under ? centre_y - outer - prompt_height() - 12 : centre_y + outer + 4, assignment_feedback, kPromptFrame);
            }
        }
        if (picking == 3) return;
        if (!picking) {
            if (on_button(mouse_x, mouse_y, kButtonLeftX)) tip(hand(true), kButtonLeftX, ui_height());
            if (on_button(mouse_x, mouse_y, button_right_x())) tip(hand(false), button_right_x(), ui_height());
            return;
        }
        const bool on_left = picking == 1;
        const auto row_list = rows(on_left);
        for (std::size_t row = 0; row < row_list.size(); ++row)
            for (std::size_t column = 0; column < row_list[row].size(); ++column) {
                const auto [icon_x, icon_y] = picker_at(row_list, on_left, int(row), int(column));
                icon(row_list[row][column], icon_x, icon_y, icon_colour(row_list[row][column]));
                for (std::size_t k = 0; k < 16; ++k) {
                    const auto hotkey = character.header.hotkeys[k];
                    if (bound(k) == row_list[row][column] && ((hotkey & 0x8000) != 0) == on_left) {
                        const auto& label = hotkey_names[k];
                        const int width = scene->font.measure(label);
                        scene->font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, icon_x + 0x22 + std::min(0, 13 - width),
                                                icon_y - 0x23 - scene->font.line_height(), label, 199, 179, 119);
                    }
                }
            }
        if (const auto pick = picked(mouse_x, mouse_y); pick.skill == kResurrectSkill)
            scene->font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, std::clamp(mouse_x - scene->font.measure("Resurrect") / 2, 0, ui_width() - scene->font.measure("Resurrect")),
                             mouse_y - 30, "Resurrect");
        else if (pick.skill >= 0) tip(pick, mouse_x - kIcon / 2, mouse_y);
    }
};

}  // namespace d2d::client
