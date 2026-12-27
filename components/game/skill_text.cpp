// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for skill_text.hpp.
#include "skill_text.hpp"

#include "gamedata.hpp"
#include "item_text.hpp"

#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <string>
#include <vector>

namespace d2d::game {

std::vector<TextLine> skill_tree_tip(const GameData& game_data, const d2d::rules::CalcEnv& env, int skill_id, int lvl, bool maxed,
                                     bool item_granted, bool learned, bool show_requirements) {
    using namespace skill_text;
    const auto* skill = game_data.skills.get(skill_id);
    if (!skill) return {};
    Builder out{ game_data, {}, {} };
    const auto line_env = with_missiles(game_data, env);
    const auto block = [&](int from, int end, int step, int at_level) {
        bool any = false;
        for (int index = from; index != end; index += step)
            any = desc_line(out, game_data.skills, *skill, line_env, at_level, skill->desc_lines[std::size_t(index)],
                            show_requirements ? kTextRed : kTextWhite) || any;
        return any;
    };
    const auto current_or_first = [&] {
        if (lvl > 0) {
            out.id(0x109e); out.add(std::to_string(lvl));
            if (item_granted) out.id(0x1112);
        } else {
            out.id(0x10ad);
        }
        out.newline(); out.newline();
    };
    if (block(16, 9, -1, lvl + 1)) out.newline();
    if (show_requirements) {
        // FUN_004ef410 shows a single level block, then the requirement
        // above it. The synergy lines still use the next level.
        const int shown = std::max(lvl, 1);
        if (block(0, 6, 1, shown)) current_or_first();
        if (block(6, 10, 1, shown)) out.newline();
        if (maxed) {
            out.id(0x1111);
            out.newline();
        } else if (const int required = skill->reqlevel + lvl; required != 0) {
            out.id(0x105b); out.add(std::to_string(required));
            out.newline();
        }
    } else {
        if (!maxed && block(0, 6, 1, lvl + 1)) { out.id(lvl > 0 ? 0x109d : 0x10ad); out.newline(); out.newline(); }
        if (lvl > 0 && block(0, 6, 1, lvl)) current_or_first();
        if (block(6, 10, 1, lvl + 1)) out.newline();
    }
    out.add(key_text(game_data, skill->str_long)); out.newline();
    out.colour(2); out.add(key_text(game_data, skill->str_name));
    if (item_granted) { out.newline(); out.newline(); out.id(0x1113); }
    if (!learned) { out.newline(); out.newline(); out.id(0x1114); }
    return to_lines(out.text);
}

std::vector<TextLine> skill_button_tip(const GameData& game_data, const d2d::rules::CalcEnv& env, int skill_id, int lvl,
                                              std::vector<TextLine>* corner, int unit_class) {
    using namespace skill_text;
    const auto* skill = game_data.skills.get(skill_id);
    if (!skill) return {};
    Builder out{ game_data, {}, {} };
    const auto line_env = with_missiles(game_data, env);
    bool any = false;
    for (std::size_t index = 0; index < 10; ++index) any = desc_line(out, game_data.skills, *skill, line_env, lvl, skill->desc_lines[index], 0) || any;
    if (any) { out.id(0x109e); out.add(std::to_string(lvl)); out.newline(); out.newline(); }
    // FUN_004ef990 (0x4efaec..0x4efb11): skill 0 on a player of class 6, the
    // Assassin, puts 0x5722 before the short description, on its line.
    constexpr int kAssassin = 6;
    if (skill_id == 0 && unit_class == kAssassin) out.id(0x5722);
    out.add(key_text(game_data, skill->str_short)); out.newline();
    out.add(key_text(game_data, skill->str_name));
    if (corner) *corner = out.corner.empty() ? std::vector<TextLine>{} : to_lines(out.corner);
    return to_lines(out.text);
}

}  // namespace d2d::game
