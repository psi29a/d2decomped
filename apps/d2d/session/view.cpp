// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): the view to units: life bars, overlays, the frame's light, the automap's
// frame. The rest is in this directory.
#include "render/draw_list.hpp"
#include "render/perspective.hpp"
#include "session.hpp"

#include "common.hpp"
#include "internal.hpp"
#include "panels/panels.hpp"
#include "platform.hpp"
#include "render/bar_pick.hpp"
#include "render/canvas.hpp"
#include "render/hit_flash.hpp"
#include "render/ingame.hpp"
#include "render/item_glow.hpp"
#include "render/object_frames.hpp"
#include "render/tile_blit.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <automap_marks.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <door_swing.hpp>
#include <hand_pick.hpp>
#include <hover_box.hpp>
#include <language.hpp>
#include <layer_effect.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <light.hpp>
#include <light_colour.hpp>
#include <log.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <object_label.hpp>
#include <overlays.hpp>
#include <panel_view.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <spawning.hpp>
#include <uniques.hpp>
#include <userdir.hpp>
#include <warp_label.hpp>
#include <weather.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <initializer_list>
#include <memory>
#include <numbers>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// The hovered monster's bar and label (FUN_00454ad0); `unique_label` is FUN_00452580's gate
// (rules::unique_label_made), false: the label is the plain Demon / Undead + DescStr one.
void draw_monster_bar(const Canvas& framebuffer, const Scene& scene, const Monster& monster, std::array<int, 2> span, bool unique_label) {
    const auto& name = monster.npc.name;
    if (name.empty() || !monster.alive() || span[0] >= span[1]) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    // Its text (FUN_00454ad0, 0x454b78..0x454ca9): two spaces (0xf9b), the name, two more, measured in font 1
    // (0x454ae2, Font16) for where it's kept. The frame draws it in Font16 too: the belt (FUN_00499040, every
    // frame from FUN_00499450) sets font 1 at 0x49904b and leaves it.
    const auto bar_text = d2d::rules::monster_bar_text(name, string_id(scene, d2d::rules::kMinionSpace));
    // The hover box with a life bar (FUN_00503000): the text's width + 8 by its height (FUN_005019c0); the life share
    // (FUN_004525f0: life << 7 / max life, 0x80 for none, held to 2..0x80) of it in the palette's nearest to
    // (0x50, 0, 0) (FUN_004fb180) at half (draw mode 1), the rest black at a quarter (mode 2).
    const auto scales = d2d::game::language_font_scales(scene.language);
    const auto box = d2d::rules::monster_bar_box(span, scene.font.measure(bar_text), d2d::rules::hover_text_height(scene.font.tbl_height(), scales.line),
                                                 ui_width(), ui_height());
    const int width = box[2] - box[0], height = box[3] - box[1];
    const int left = box[0], top = box[1];
    const int middle = (span[0] + span[1]) >> 1;
    const int filled = d2d::rules::bar_life_share(monster.hit_points, monster.stats.hit_points) * width >> 7;
    std::array<std::uint8_t, 3> red{ 0x50, 0, 0 };
    int best = 1 << 30;
    for (const auto& entry : pal.entries())
        if (const int distance = (entry.r - 0x50) * (entry.r - 0x50) + entry.g * entry.g + entry.b * entry.b; distance < best) { best = distance; red = { entry.r, entry.g, entry.b }; }
    framebuffer.box(left, top, left + filled, top + height, { red[0], red[1], red[2], 0xFF }, kHalf);
    framebuffer.darken(left + std::max(filled, 0), top, left + width, top + height, 1, 4);
    // Its name's colour (FUN_00454ad0): gold for uniques, blue for champions.
    const int colour = d2d::rules::bar_name_colour(monster.boss, scene.monsters.types[std::size_t(monster.type)].id);
    const std::array<std::uint8_t, 3> tint = colour == d2d::rules::kNameGold ? std::array<std::uint8_t, 3>{ 199, 179, 119 }
                                             : colour == d2d::rules::kNameBlue ? std::array<std::uint8_t, 3>{ 105, 105, 255 } : std::array<std::uint8_t, 3>{ 255, 255, 255 };
    // Centred in the box (FUN_00501a80's last argument 1), so 4 px in, on the baseline the .tbl height x the
    // language's lift / 10 over the box's bottom (rules::hover_text_baseline), as the ground names draw.
    const int name_baseline = d2d::rules::hover_text_baseline(box[3], scene.font.tbl_height(), scales.lift);
    scene.font.draw_tinted_baseline(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, left + 4, name_baseline, bar_text, tint[0], tint[1], tint[2]);
    // The label under it (FUN_00454ad0, 0x454da5..0x454e8b): FUN_00452580 -> FUN_004adea0 builds one
    // (d2d::rules::kUModLabel) for flag 8 or 0x10 (FUN_004ae360 / FUN_004ae380): Demon / Undead, then
    // its mods; a minion's "Minion". A champion (1 | 4 | 8) walks its mods too, but its one (16, 36..39)
    // has no string at 0x725188: its lead alone. When that made none, or for any other monster: Demon
    // (0x275e) / Undead (0x275d), a space (0xf9b) and its MonStats DescStr (+8) unless that's 0x1506
    // ("an evil force", what "Dummy" reads); with neither, the DescStr alone. That line is in the
    // name's colour (0x454e54 hands [EBP-4] to FUN_00452520).
    // FUN_00452580 returns 0 (no unique label, so the plain one below) when the side-panel state
    // (FUN_0045ae90) is 3 or FUN_004b3230 (an NPC talk open) is set: `unique_label` false.
    std::string label;
    bool plain_label = false;
    using d2d::rules::Boss;
    const auto& type_info = scene.monsters.types[std::size_t(monster.type)];
    const std::uint16_t lead = type_info.demon ? d2d::rules::kDemonLabel : type_info.undead ? d2d::rules::kUndeadLabel : 0;
    if (lead) label = string_id(scene, lead);
    // FUN_00452580 made none (`unique_label` false): the lead stays, the plain branch below adds the DescStr.
    if (!unique_label) {
        // no minion or mod words
    } else if (monster.boss == Boss::minion)
        label = (lead ? label + string_id(scene, d2d::rules::kMinionSpace) : "") + string_id(scene, d2d::rules::kMinionLabel);
    else if (monster.boss == Boss::unique || monster.boss == Boss::superunique || monster.boss == Boss::champion)
        for (const int id : monster.mods) {
            if (id < 0 || std::size_t(id) >= d2d::rules::kUModLabel.size() || !d2d::rules::kUModLabel[std::size_t(id)]) continue;
            const auto next = label + (label.empty() ? "" : " ") + string_id(scene, d2d::rules::kUModLabel[std::size_t(id)]);
            if (scene.font.measure(next) > 480) break;
            label = next;
        }
    if (!unique_label || monster.boss == Boss::none || label.empty()) {
        std::string desc;
        if (const auto found = lookup_string(scene, type_info.desc_key)) desc = u16_to_utf8(*found);
        if (desc == string_id(scene, 0x1506)) desc.clear();
        label = lead ? label + string_id(scene, d2d::rules::kMinionSpace) + desc : desc;
        plain_label = true;
    }
    // The label and the immunities are in Font6 (font_tiny): FUN_00454a70 draws each (0x7a2d30, then
    // 0x7a2a78) with FUN_004549f0, whose first argument (6, 0x454a91 / 0x454ac0) goes to SetFont
    // (0x454a1e). The 480 px cut above is FUN_004adea0's, in FUN_00454ad0's font 1 (0x454ae2).
    // Where (FUN_00454a70): the label's baseline the frame's font's height (FUN_00501a40, .tbl byte 10)
    // + 0x27, the immunities' one such height lower when there's a label (0x7a2d30 or 0x7a2f38 set),
    // else on the label's. The frame's font there is Font16 (byte 10: 10), the belt's (above), so the
    // label's baseline is 0x31. Each line centred on the span's middle, 4 px right
    // (FUN_00502320's last argument 1: centred in its width + 8); a line break between immunities
    // drops Font6's height x the language's pitch / 10 (FUN_00501a80, DAT_0072e000).
    const auto& lines_font = scene.font_tiny;
    const int frame_height = scene.font.tbl_height();
    int baseline = frame_height + 0x27;
    if (!label.empty()) {
        const int label_x = middle - lines_font.measure(label) / 2 + 4;
        if (plain_label) lines_font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, label_x, glyph_top(lines_font, baseline), label, tint[0], tint[1], tint[2]);
        else lines_font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, label_x, glyph_top(lines_font, baseline), label);
        baseline += frame_height;
    }
    const int line_drop = lines_font.tbl_height() * d2d::game::language_font_scales(scene.language).pitch / 10;
    // Then a line per immunity (FUN_004526c0, rules::immunity_lines), each in
    // its font colour: the resists with its states' stats (GetUnitStat), so a
    // curse or Conviction that breaks one drops its line (Monster::res_cut).
    static constexpr std::array<std::array<std::uint8_t, 3>, 10> kFontRgb{ { { 255, 255, 255 }, { 255, 77, 77 }, { 0, 255, 0 }, { 105, 105, 255 }, { 199, 179, 119 },
                                                                             { 105, 105, 105 }, { 255, 255, 255 }, { 255, 255, 255 }, { 255, 168, 0 }, { 255, 255, 100 } } };
    auto resists = monster.target(scene).res;
    for (std::size_t k = 0; k < resists.size(); ++k) resists[k] += monster.res_cut[k];
    for (const auto& immunity : d2d::rules::immunity_lines(type_info.id, resists)) {
        const auto text = string_id(scene, immunity.string);
        const auto& rgb = kFontRgb[std::size_t(immunity.colour)];
        lines_font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, middle - lines_font.measure(text) / 2 + 4, glyph_top(lines_font, baseline), text, rgb[0], rgb[1], rgb[2]);
        baseline += line_drop;
    }
}

namespace {

// The Den's quest open in this game (FUN_004b92e0(0, 1)): neither cleared in it (13) nor closed (15).
bool den_open(const View& view) {
    const auto den = view.game_quests[std::size_t(d2d::rules::DenQuest::kQuest)];
    return !(den >> 13 & 1) && !(den >> 15 & 1);
}

// A level's own name (FUN_00453e70): the Den's by its quest (rules::level_title_string), else its LevelName text;
// nullptr for a level with no Levels.txt row. Kept in the scene, so a Unit may point at it.
const std::string* level_title(const Scene& scene, const View& view, int level_id) {
    if (d2d::rules::level_title_string(level_id, den_open(view))) {
        const auto& den = scene.den_titles[std::size_t(den_open(view))];
        if (!den.empty()) return &den; // a string table without it keeps the LevelName text
    }
    const auto title = scene.level_titles.find(level_id);
    return title != scene.level_titles.end() ? &title->second : nullptr;
}

// A portal's look and light: the red one (object 60, PP) for the game's
// permanent pairs, the true tomb's way down (object 100, SJ), else the town
// portal's (World::portal_object).
const Npc& portal_look(const Scene& scene, int which) {
    if (which == int(d2d::game::World::kGamePortals)) return scene.cain_portal;
    switch (d2d::game::World::portal_object(std::size_t(which))) {
    case 60: return scene.red_portal;
    case 100: return scene.duriel_portal;
    default: return scene.town_portal;
    }
}

// A portal's mode and when it began: a town portal OP for its client counter, then
// ON; the way down to Duriel OP for its client counter (object_op_ticks:
// 16 frames at FrameDelta 200, 20 ticks), then ON (quests-act2.md "The
// way down"); object 189 by its events (rules::CainQuest::portal_mode: OP
// 25 frames, ON, S1 the 25 before its mode 4, then S2 held).
std::pair<std::string_view, std::uint32_t> portal_mode(const Scene& scene, const View::Portal& portal, std::uint32_t now_ms) {
    if (portal.animation.open) {
        const auto& anim = portal.animation;
        if (now_ms - anim.start < anim.opening_ms) return { "OP", anim.start };
        return { "ON", anim.start + anim.opening_ms };
    }
    if (portal.which != int(d2d::game::World::kGamePortals)) {
        const std::uint32_t open_ms = d2d::game::World::portal_object(std::size_t(portal.which)) == 100
            ? std::uint32_t(std::max(d2d::game::object_op_ticks(scene.duriel_portal), 0)) * d2d::game::kTickMs : kPortalOpenMs;
        const bool opening = now_ms - portal.born < open_ms;
        return { opening ? "OP" : "ON", opening ? portal.born : portal.born + open_ms };
    }
    constexpr std::uint32_t kStepMs = 25 * 40;
    const int closed = portal.closed_ms ? int((portal.closed_ms - portal.born) / 40) : 0;
    switch (d2d::rules::CainQuest::portal_mode(int((now_ms - portal.born) / 40), closed)) {
    case 1: return { "OP", portal.born };
    case 2: return { "ON", portal.born + kStepMs };
    case 3: return { "S1", portal.closed_ms - kStepMs };
    default: return { "S2", portal.closed_ms };
    }
}

}  // namespace

void rank_ground_labels(const GameData& game_data, const Level& level, float x, float y, std::span<Unit> units, std::span<const std::uint32_t> arrival) {
    std::vector<Unit*> ground;
    for (auto& unit : units)
        if (unit.npc <= -1000 && unit.npc > -2000) ground.push_back(&unit);
    const auto arrived = [&](const Unit* unit) {
        const auto index = std::size_t(-1000 - unit->npc);
        return index < arrival.size() ? arrival[index] : 0u;
    };
    // The last arrived first; equal (none yet), the newest (last in View::ground) first.
    std::ranges::sort(ground, [&](const Unit* left, const Unit* right) { return arrived(left) != arrived(right) ? arrived(left) > arrived(right) : left->npc < right->npc; });
    int rank = 0;
    for (const auto& room : d2d::game::automap_rooms(game_data, level, x, y)) {
        if (room.level != &level) continue;                                      // View::ground is this level's
        for (auto* unit : ground) {
            const float act_x = unit->x + float(level.world_x), act_y = unit->y + float(level.world_y);
            if (unit->label_rank < 0 && act_x >= float(room.x) && act_x < float(room.x + room.width) && act_y >= float(room.y) && act_y < float(room.y + room.height))
                unit->label_rank = rank++;
        }
    }
}

void view_units(const Scene& scene, const View& view, float camera_x, float camera_y, const std::string* merc_label, std::vector<Unit>& out,
                std::span<const View::Shot> effects , std::uint32_t now_ms , const std::string* corpse_name , int cls ,
                StateClock* clk, const TargetHands& target_hands) {
    auto in_view = [&](float x, float y) { return std::abs(x - camera_x) < 14 && std::abs(y - camera_y) < 14; };
    for (std::size_t i = 0; i < view.ground.size(); ++i) {
        const auto& ground_item = view.ground[i];
        if (!in_view(ground_item.x, ground_item.y)) continue;
        Unit unit{ ground_item.x, ground_item.y, nullptr, 0, &ground_item.label, ground_item.now_ms, -1000 - int(i) };
        const auto file = scene.flippy_file(ground_item.item);
        unit.sprite = scene.flippy(file);
        if (unit.sprite) unit.sprite_file = file;
        unit.cmap = scene.item_map(ground_item.item, false);   // FUN_00471ec0: the character's colours
        unit.rgb = ground_item.rgb;
        unit.glow = item_glow(scene.rules, ground_item.item.code, ground_item.rgb);
        unit.pick_rank = -4;                                   // an item (0x711f98)
        unit.id = std::uint32_t(ground_item.id);
        out.push_back(std::move(unit));
    }
    for (const auto& fire : view.fires) out.push_back({ fire.x, fire.y, &scene.npc_anim(*fire.npc, fire.npc->mode), 0, nullptr, fire.born, -2 });
    // Local co-op's fallen: their bodies where they fell, lying as a corpse lies.
    for (const auto& body : view.bodies) {
        const auto& anim = scene.composite(body.cls, kModeDT, body.gfx, d2d::rules::player_cof_class({}, kModeDT));
        out.push_back({ body.x, body.y, &anim, body.dir, nullptr, now_ms - (anim.length_ms() - 1), -5000 - body.id });
    }
    // The player's corpses: lying (DT's last frame, as the dead player is
    // drawn), in what they wore; named by the player (-3000 - which).
    for (const auto& corpse : view.corpses) {
        const auto& anim = scene.composite(cls, kModeDT, corpse.gfx, d2d::rules::player_cof_class({}, kModeDT));
        out.push_back({ corpse.x, corpse.y, &anim, corpse.dir, corpse_name, now_ms - (anim.length_ms() - 1), -3000 - corpse.which });
        out.back().pick_rank = 1;                              // a dead player (FUN_00464820)
    }
    // Town portals: opening, then ON. Named by where they lead (-2000 - which). Tristram
    // Cain's (which kGamePortals, object 189: its token tP is TP's files, MPQ names
    // being case-blind) has no name: Selectable0..2 all 0.
    // The name is the destination's own (FUN_00454f30 -> FUN_00453e70: level_title), not its Levels.txt key.
    // Each steps at its objects.txt row, as a placed object (object_timing):
    // animdata's TPOPHTH runs 15 frames at 256 (600 ms), and drawn at that
    // OP wrapped back to its first frames. The room draw is in assign_portals.
    for (const auto& portal : view.portals) {
        const std::string* title = portal.which < int(d2d::game::World::kGamePortals) ? level_title(scene, view, portal.destination) : nullptr;
        const auto [mode, mode_ms] = portal_mode(scene, portal, now_ms);
        const Npc& look = portal_look(scene, portal.which);
        out.push_back({ portal.x, portal.y, &scene.npc_anim(look, mode), 0, title,
                        mode_ms, -2000 - portal.which });
        object_timing(look, mode, out.back());
        if (portal.animation.open) out.back().frame_delta = mode == "OP" ? portal.animation.opening : portal.animation.open;
        out.back().shadow = false;
        out.back().pick_rank = -6;                             // an object
    }
    // A merc's attack or cast at its own rate (UnitState::rate_pct); struck, knocked back or dying it plays another.
    const auto play_rate = [](Unit& drawn, const UnitState& unit, std::string_view mode) {
        if (unit.rate_pct != 0 && mode != "GH" && mode != "KB" && mode != "DT") drawn.rate = float(100 + unit.rate_pct) / 100.f;
    };
    // A wraith, a willowisp and a few more cast none (MonStats2 Shadow).
    const auto casts_shadow = [&](int type) { return type < 0 || std::size_t(type) >= scene.mon_npc.size() || scene.mon_npc[std::size_t(type)].shadow; };
    if (view.merc) {
        out.push_back({ view.merc->unit.x, view.merc->unit.y, &scene.npc_anim(*view.merc->npc, view.merc->mode), view.merc->unit.dir,
                        view.merc->mode == "DT" ? nullptr : merc_label, view.merc->unit.mode_ms, -2 });
        out.back().hold = view.merc->mode == "DT";
        out.back().shadow = casts_shadow(view.merc->type);
        if (view.merc->type >= 0 && std::size_t(view.merc->type) < scene.mon_npc.size())
            out.back().cmap = scene.monster_map(view.merc->npc->code, scene.mon_npc[std::size_t(view.merc->type)].type_colour(), view.merc->type);
        play_rate(out.back(), view.merc->unit, view.merc->mode);
        if (view.merc->mode == "GH") out.back().get_hit_rate = std::uint16_t(d2d::rules::get_hit_rate(int(out.back().anim->speed ? out.back().anim->speed : out.back().anim->cof_speed), view.merc->fhr));
        // Its aura states' overlays (its own aura, the player's): its StateClock key below every
        // other's (the player -1, the others -2 - a 24-bit id, monsters their ids).
        constexpr int kMercStateKey = -0x2000000;
        if (scene.fades(view.merc->states)) out.back().effect = d2d::rules::fade_effect(false, 1, false);
        dress(scene, out.back(), kMercStateKey, view.merc->states, clk);
        flash(scene, out.back(), view.merc->one_shots);
    }
    // A party member's merc (party_pets, "hireable") gets hit at its own FHR, as ours. Each wears its aura
    // states (its totem's own, the auras it stands in), keyed by its Monster id; a merc with none below ours.
    int unkeyed = 0;
    for (const auto* pets : { &view.pets, &view.party_pets })
        for (const auto& pet : *pets) {
            // The cursor takes one for a hand whose skill does (FUN_00464ec0 TargetPet, FUN_00464f70 TargetAlly).
            const bool taken = pet.mode != "DT" && (pets == &view.pets ? target_hands.pet : target_hands.ally && std::ranges::contains(target_hands.party, pet.owner));
            const int index = int(&pet - pets->data());
            out.push_back({ pet.unit.x, pet.unit.y, &scene.npc_anim(pet.npc, pet.mode), pet.unit.dir, taken ? &pet.npc.name : nullptr, pet.unit.mode_ms,
                            !taken ? -3 : pets == &view.pets ? kOwnPetNpc - index : kPartyPetNpc - index });
            out.back().id = std::uint32_t(pet.id);
            out.back().hold = pet.mode == "DT";
            out.back().shadow = casts_shadow(pet.type);
            out.back().cmap = scene.monster_map(pet.npc.code, pet.npc.colour, pet.type);
            out.back().jump = pet.unit.jump; out.back().jump_step = pet.unit.jump_step;
            out.back().effect = pet.fade == d2d::rules::kNoEffect && scene.fades(pet.states) ? d2d::rules::fade_effect(false, 1, false) : pet.fade;
            play_rate(out.back(), pet.unit, pet.mode);
            if (pets == &view.party_pets && pet.pettype == "hireable" && pet.mode == "GH")
                out.back().get_hit_rate = std::uint16_t(d2d::rules::get_hit_rate(int(out.back().anim->speed ? out.back().anim->speed : out.back().anim->cof_speed), pet.fhr));
            constexpr int kMercStateKey = -0x2000000;
            dress(scene, out.back(), pet.id >= 0 ? pet.id : kMercStateKey - 1 - unkeyed++, pet.states, clk);
            flash(scene, out.back(), pet.one_shots);
            if (clk && pet.mode != "DT" && pet.id >= 0) born_look(scene, out.back(), pet.id, pet.npc.hc_idx, *clk);
        }
    // A joined game's other players, in what they wear (0x9d), walking,
    // standing or in a skill's mode.
    const bool in_town = view.level && d2d::rules::level_ids::is_town(view.level->id);
    for (std::size_t i = 0; i < view.others.size(); ++i) {                   // -4000 - i: a click asks them to trade
        const auto& other = view.others[i];
        if (!in_view(other.unit.x, other.unit.y)) continue;
        const int mode = other.mode >= 0 ? other.mode : other.running ? kModeRN : other.unit.walking ? (in_town ? kModeTW : kModeWL) : (in_town ? kModeTN : kModeNU);
        const auto* disguised = scene.disguise_anim(other.states, mode);   // a Druid's wolf or bear (FUN_00645270)
        out.push_back({ other.unit.x, other.unit.y, disguised ? disguised : &scene.composite(other.cls, mode, other.gfx), other.unit.dir, &other.name, other.unit.mode_ms, -4000 - int(i) });
        out.back().id = other.id;
        out.back().overlay_class = 1;                 // FUN_006223a0: a player's Height2
        out.back().copies = rush_copies(other.unit);
        out.back().jump = other.unit.jump; out.back().jump_step = other.unit.jump_step;
        // A walk, run or town walk plays at their walk's rate, as our own (FUN_00623f50).
        if (other.mode < 0 && !other.ghost && (mode == kModeWL || mode == kModeRN || mode == kModeTW))
            if (const auto& walk_anim = *out.back().anim; walk_anim.speed || walk_anim.cof_speed)
                out.back().rate = float(d2d::rules::moving_anim_rate_base(scene.move_anim_base(scene.disguise_of(other.states, mode), mode == kModeRN), other.walk_percent))
                                / float(walk_anim.speed ? walk_anim.speed : walk_anim.cof_speed);
        if (other.ghost) { out.back().spirit = true; out.back().shadow = false; out.back().pick_rank = 1; }   // local co-op's dead, walking along
        out.back().effect = d2d::rules::fade_effect(true, scene.fades(other.states) ? 1 : 0, false);
        dress(scene, out.back(), -2 - int(other.id & 0xffffff), other.states, clk, { -1, 0 }, other.stacks);
        flash(scene, out.back(), other.one_shots);
    }
    auto shot = [&](const View::Shot& shot_state) {
        if (int(now_ms - shot_state.born) < 0) return;                       // a trail's piece still to come
        if (shot_state.info && shot_state.info->clt_do == 43) return;        // a catapult's ball: on the catapult (catapult_load)
        Unit unit{ shot_state.x, shot_state.y, nullptr, shot_state.dir, nullptr, shot_state.born, -1 };
        unit.missile = shot_state.info;
        unit.missile_rate = shot_state.anim_rate;
        unit.missile_z = shot_state.motion_z;
        unit.missile_motion = shot_state.motion;
        unit.missile_dies = shot_state.dies;
        unit.missile_born_key = shot_state.host_born;
        unit.missile_seed = shot_state.client_seed;
        out.push_back(std::move(unit));
    };
    for (const auto& shot_state : view.missiles) shot(shot_state);
    for (const auto& shot_state : effects) shot(shot_state);                 // the client's own (the Den's light beams)
    for (std::size_t i = 0; i < view.monsters.size(); ++i) {
        const auto& monster = view.monsters[i];
        if (monster.undrawn || (monster.corpse_used && now_ms >= monster.corpse_hide_at) || !in_view(monster.unit.x, monster.unit.y)) continue;
        // A buried maggot: S1 backwards (seq_maggotdown's rows), then held on its first frame; not hovered.
        // unverified (source: MonSeq seq_maggotdown): how game.exe's client draws one under the sand.
        const bool down = monster.buried, row = !down && monster.seq_frame >= 0;   // a sequence: its row's mode and frame
        const auto& anim = scene.npc_anim(monster.npc, down ? std::string_view("S1") : row ? monster.seq_mode : std::string_view(monster.mode));
        const auto mpf = anim.ms_per_frame();
        // No name, so no hover, for a converted one, and a click there walks.
        // game.exe's hit test (FUN_00466870) drops a unit FUN_00465c60 refuses: outside town a
        // monster of the player's alignment (cursor-units.md).
        const bool selectable = monster.targetable() && !monster.ally_not_interact(scene, view.level ? view.level->id : 0);
        out.push_back({ monster.unit.x, monster.unit.y, &anim, monster.unit.dir, selectable ? &monster.npc.name : nullptr,
                        row ? now_ms - mpf * std::uint32_t(monster.seq_frame) - mpf / 2 : down && monster.mode != "S1" ? 0u : monster.unit.mode_ms, -10 - int(i) });
        out.back().id = std::uint32_t(monster.id);
        out.back().reverse = down;
        out.back().copies = rush_copies(monster.unit);
        out.back().jump = monster.unit.jump; out.back().jump_step = monster.unit.jump_step;
        if (!row && !down && monster.mode != "GH") {
            if (monster.scheduled_anim_position)
                out.back().composite_elapsed = (*monster.scheduled_anim_position / 256) * mpf;
            else
                out.back().rate = float(100 + anim_rate_pct(scene, monster, monster.mode)) / 100.f;
        }
        out.back().hold = !row && monster.mode == "DT";             // a death outlasting its frames (the host's 1500 ms) stays on the last, not back to the first
        if (!row && !down && monster.mode == "GH") out.back().get_hit_rate = std::uint16_t(d2d::rules::get_hit_rate(int(anim.speed ? anim.speed : anim.cof_speed), monster.props.fhr));   // struck: its frame steps at the get-hit rate (rules::get_hit_frame)
        out.back().overlay_class = monster.npc.overlay_class;
        out.back().shadow = casts_shadow(monster.type);
        out.back().cmap = scene.monster_map(monster.npc.code, monster.npc.colour, monster.type);
        if (g_hit_flash && !row && !down && hit_flashes(monster.mode, now_ms - monster.unit.mode_ms)) {
            const auto states = monster_states(scene, monster, now_ms, view.aura);
            constexpr std::size_t kRiding = 0x8f;                    // FUN_00464c40: not a riding imp
            if (scene.state_names.size() <= kRiding || !std::ranges::contains(states, std::string_view(scene.state_names[kRiding])))
                out.back().hit_flash = life_tint(scene.monsters.types[std::size_t(monster.type)].interact, monster.hit_points, monster.stats.hit_points);
        }
        out.back().effect = d2d::rules::fade_effect(false, monster.props.fade, false);   // MonProp's: 1 or 2 in 1.14d, so no item is asked
        out.back().ghostly = monster.alive() && std::ranges::find(monster.mods, d2d::rules::umod::ghostly) != monster.mods.end();
        dress(scene, out.back(), monster.id, monster_states(scene, monster, now_ms, view.aura), clk);
        if (!clk || !duriel_splat(scene, out.back(), monster, mpf, *clk)) flash(scene, out.back(), monster.one_shots);   // its thinks' and casts' overlays
        if (!clk) continue;
        vulture_look(out.back(), monster, *clk);
        if (monster.alive()) born_look(scene, out.back(), monster.id, monster.npc.hc_idx, *clk);
        if (view.level) catapult_load(scene, *view.level, out.back(), monster, std::uint32_t(float(anim.action_ms()) / std::max(out.back().rate, 0.01f)), *clk);
    }
}

// Local co-op's Resurrect (docs/design/local-coop.md): a gold aura round a
// body being raised, on the ground (an isometric ellipse) with a soft rim,
// a column of light and flecks rising; faint and slow at first, brighter and
// strobing faster (0.6 Hz to 5 Hz) as the channel's share done grows.
void draw_raise_aura(const Canvas& framebuffer, int centre_x, int centre_y, float raised, std::uint32_t now_ms) {
    const float progress = std::clamp(raised, 0.f, 1.f), seconds = float(now_ms) / 1000.f;
    const float freq = 0.6f + 4.4f * std::pow(progress, 1.5f);
    const float strobe = 0.5f + 0.5f * std::sin(2 * std::numbers::pi_v<float> * freq * seconds);
    const float level = (0.18f + 0.82f * progress) * (0.65f + 0.35f * strobe);
    const float radius_x = 34 + 18 * progress, radius_y = 15 + 8 * progress, column = 14 + 10 * progress;
    constexpr std::array<float, 3> kGold{ 255, 196, 72 };
    // Not over the HUD.
    const int first_x = centre_x - int(radius_x * 1.4f), first_y = centre_y - 101, end_y = std::min(centre_y + int(radius_y * 1.4f) + 1, ui_height() - 48);
    Sketch aura(first_x, first_y, 2 * (centre_x - first_x) + 1, end_y - first_y);
    const auto add = [&](int x, int y, float light) {
        if (light <= 0) return;
        const auto part = [&](std::size_t channel) { return std::uint8_t(std::min(255.f, kGold[channel] * 1.1f * light)); };
        aura.add(x, y, { part(0), part(1), part(2), 0xFF });
    };
    for (int y = centre_y - 100; y <= centre_y + int(radius_y * 1.4f); ++y)
        for (int x = centre_x - int(radius_x * 1.4f); x <= centre_x + int(radius_x * 1.4f); ++x) {
            const float dx = float(x - centre_x) / radius_x, dy = float(y - centre_y) / radius_y, apart = std::hypot(dx, dy);
            const float glow = std::pow(std::max(1 - apart, 0.f), 1.6f), halo = std::exp(-(apart - 1) * (apart - 1) / 0.05f) * 0.45f;
            const float rising = std::clamp(float(centre_y + 6 - y) / 90.f, 0.f, 1.f) * std::clamp(float(y - (centre_y - 95)) / 95.f, 0.f, 1.f);
            const float beam = std::pow(std::max(1 - std::abs(float(x - centre_x)) / column, 0.f), 2.f) * rising;
            add(x, y, (glow + halo) * level + beam * level * progress * 0.55f);
        }
    d2d::rules::Rng flecks{ now_ms / 50 + 1 };                // a few each frame, drifting up
    for (int k = 0; k < int(14 * progress); ++k) {
        const int x = centre_x + int(flecks.range(-int(radius_x * 0.6f), int(radius_x * 0.6f)));
        const int y = centre_y - int(flecks.range(0, int(70 * progress)));
        for (int fleck_y = y - 1; fleck_y <= y; ++fleck_y)
            for (int fleck_x = x - 1; fleck_x <= x; ++fleck_x) add(fleck_x, fleck_y, level * 0.9f);
    }
    framebuffer.stamp(aura.stamp(), Share{});
}

void view_overlays(const Canvas& framebuffer, const Scene& scene, const View& view, int hovered,
                   float camera_x, float camera_y, float hero_x, float hero_y, const Lighting* light, std::array<int, 2> bar_span, bool unique_label,
                   bool own_button) {
    int chosen = hovered;
    if (chosen < 0) chosen = view.monster(view.attack);
    if (chosen < 0 && light && view.level) {
        std::vector<BarFoe> drawn;
        for (const auto& monster : view.monsters) {
            if (!monster.alive() || monster.buried || monster.corpse_used) continue;
            const float dx = monster.unit.x - camera_x, dy = monster.unit.y - camera_y;
            const float screen_x = (dx - dy) * (kIsoW / 2.f), screen_y = (dx + dy) * (kIsoH / 2.f);
            if (!bar_on_screen(screen_x, screen_y)) continue;
            drawn.push_back({ monster.id, monster.unit.x, monster.unit.y,
                              !monster.ally_not_interact(scene, view.level->id), light->unit_at(monster.unit.x, monster.unit.y), true });
        }
        chosen = view.monster(bar_monster(-1, -1, drawn, hero_x, hero_y));
    }
    if (chosen >= 0 && std::size_t(chosen) < view.monsters.size()) draw_monster_bar(framebuffer, scene, view.monsters[std::size_t(chosen)], bar_span, unique_label);
    // The death screen (FUN_00453100): youdiedhardcore then youdiedinst,
    // centred, from H/2 - 94 down 48 px each; then in Font30, red, centred,
    // 48 px apart: string 0x13e8 "Your deeds of valor..." (hardcore) or
    // 0x13e6 "Death takes its toll of %d Gold" (when goldlost > 0), and in
    // Nightmare / Hell (softcore) 0x13e7 "You have lost experience".
    // FUN_00502680 (align 1) puts the first frame at x - 1 - (the frames'
    // widths summed) / 2 and each next one 0x100 on, each at its own anchor
    // (FUN_004f6480: offsets and all, as blit_at_anchor).
    if (view.pmode == kModeDD && (!view.ghost || view.all_dead)) {   // local co-op's ghost: no death screen while a partner lives
        const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
        int y = ui_height() / 2 - 0x5e;
        for (const auto* spr : { &scene.you_died, &scene.you_died_inst }) {
            if (own_button && spr == &scene.you_died_inst) break;
            unsigned width = 0;
            for (std::uint32_t k = 0; k < spr->frames_per_direction(); ++k) width += spr->frame(0, k).width;
            for (std::uint32_t k = 0; k < spr->frames_per_direction(); ++k)
                blit_at_anchor(framebuffer, spr->frame(0, k), pal, ui_width() / 2 - 1 - int(width >> 1) + int(k) * 0x100, y);
            y += 0x30;
        }
        const auto& f30 = scene.font30.line_height() > 0 ? scene.font30 : scene.font;
        auto line = [&](const std::string& text) {
            if (!text.empty()) f30.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, ui_width() / 2 - f30.measure(text) / 2, y - f30.line_height() + 1, text, 255, 77, 77);
            y += 0x30;
        };
        const bool hardcore = view.header.hardcore();
        if (hardcore) line(string_id(scene, 0x13e8));
        else if (view.gold_lost > 0) {
            auto fmt = string_id(scene, 0x13e6);
            if (const auto found = fmt.find("%d"); found != std::string::npos) fmt.replace(found, 2, std::to_string(view.gold_lost));
            line(fmt);
        }
        if (!hardcore && view.header.active_difficulty() > 0) line(string_id(scene, 0x13e7));
    }
}

std::pair<int, std::uint32_t> view_seq(const Scene& scene, int cls, const std::vector<d2d::d2s::Item>& items, const View& view, std::uint32_t now_ms) {
    const auto frame_index = std::size_t((now_ms - view.player.mode_ms) / std::max<std::uint32_t>(view.seq_frame_ms, 1));
    const auto& frame = view.seq[d2d::rules::seq_row(frame_index, view.seq.size(), view.seq_loop)];
    const auto mpf = scene.composite(cls, frame.mode, view.gfx, d2d::rules::draw_weapon_class(scene.rules, items, cls, frame.mode)).ms_per_frame();
    return { frame.mode, now_ms - mpf * frame.frame - mpf / 2 };
}

// The most light any of its pieces gives (FUN_0063ebd0: their items' lightradius): the Fallen's torch, a slinger's potion.
static int gear_light(const Scene& scene, const Npc& npc) {
    int most = 0;
    for (const auto& piece : npc.comp)
        if (const auto item = piece.empty() || piece == "lit" ? scene.rules.item_base.end() : scene.rules.item_base.find(piece); item != scene.rules.item_base.end())
            most = std::max(most, item->second.light);
    return most;
}

// The frame's light (FUN_00475800, session.hpp), with the environment's
// intensity the raised roofs take.
Lighting frame_light(const Scene& scene, const View& view, float cam_x, float cam_y, std::span<const View::Shot> effects , int ambient ,
                     std::span<const Unit> units , const Unit* player_look , std::uint32_t now, const std::pair<float, float>* player_at, int quality, std::span<const UnitState> npcs) {
    Lighting lighting;
    if (!view.level || scene.act_lit[31].entries().empty()) return lighting;
    lighting.pal = &scene.act_lit;
    // The grid covers the view's corners (half the width in cells over 80
    // plus half the height over 40, halved, in subtiles) and the widest light
    // (18) past them, not game.exe's 48 round the player (bugs.md #11;
    // --toggle light_grid=off for that).
    const int half = (g_view_width / 2 / (kIsoW / 2) + (ui_height() / 2 + kIsoH) / (kIsoH / 2)) * 5 / 2 + 18 + 1;
    const int event_light = ambient;
    if (ambient < 0) ambient = view.level->light >= 0 ? view.level->light : view.day.intensity();
    const auto [player_x, player_y] = player_at ? *player_at : std::pair{ cam_x, cam_y };
    lighting.ambient = ambient;
    lighting.environment = view.day.environment;
    using d2d::rules::LightColour;
    using namespace d2d::rules::level_ids;
    lighting.environment_colour = view.day.colour(act_of(view.level->id), view.level->id);
    const auto own_colour = [&](const Level& level) { return level.light >= 0 ? level.light_colour : lighting.environment_colour; };
    constexpr LightColour kRed{ 0xff, 0x40, 0x30 };                        // FUN_0046bdd0, FUN_0046bd50; a dip keeps the fill's own (FUN_0046ad10)
    const bool reddened = event_light >= 0 && (view.level->id == kDenOfEvil || view.level->id == kRiverOfFlame || view.level->id == kChaosSanctuary);
    const LightColour fill_colour = reddened ? kRed : own_colour(*view.level);
    if (g_light_grid) lighting.grid.reset(int(cam_x * 5), int(cam_y * 5), ambient, half * 2);
    else lighting.grid.reset(int(player_x * 5), int(player_y * 5), ambient);
    if (g_coloured_light) lighting.grid.take_colours(fill_colour);
    // The whole grid is the player's room. Each other near room of another
    // level keeps that level's ambient (FUN_00474610, FUN_00619730).
    const int player_id = view.level->id;
    const bool player_release = d2d::rules::release_light(player_id, view.diablo_red) >= 0;
    const bool den_flash = event_light >= 0 && player_id == d2d::rules::level_ids::kDenOfEvil && !player_release;
    const int dip_light = event_light >= 0 && !den_flash && !player_release ? event_light : -1;
    std::vector<d2d::rules::BorderRoom> border_rooms;
    for (const auto& near_room : d2d::game::automap_rooms(scene, *view.level, player_x, player_y)) {
        if (near_room.level == nullptr || near_room.level == view.level) continue;
        border_rooms.push_back({ near_room.x, near_room.y, near_room.width, near_room.height,
                                  d2d::rules::border_room_light(near_room.level->id, near_room.level->light, view.day.intensity(), dip_light, view.diablo_red),
                                  d2d::rules::release_light(near_room.level->id, view.diablo_red) >= 0 ? kRed : own_colour(*near_room.level) });
    }
    lighting.grid.paint_border_rooms(view.level->world_x, view.level->world_y, border_rooms);
    for (int j = 0; j < lighting.grid.grid_size; ++j)                            // what walls light (FUN_004756d0)
        for (int i = 0; i < lighting.grid.grid_size; ++i)
            lighting.grid.blocked[std::size_t(j * lighting.grid.grid_size + i)] =
                view.level->blocked((float(lighting.grid.origin_x + i) + 0.5f) / 5, (float(lighting.grid.origin_y + j) + 0.5f) / 5, 0x22);
    // Type 0 lights (the player's, objects') are shadowed by walls; type 1
    // (monsters', missiles') aren't (FUN_004755a0).
    struct Ease { int radius8 = 0; std::uint32_t changed_at = 0, seen = 0; };
    static std::unordered_map<std::uint64_t, Ease> eases;         // by light: its radius now, in eighths
    auto eased = [&](std::uint64_t key, int radius, int first) {
        const int want = std::clamp(radius, 0, 18) * 8;
        auto [found, fresh] = eases.try_emplace(key, Ease{ std::clamp(first, 0, 18) * 8, now, now });
        auto& ease = found->second;
        if (const auto steps = int((now - ease.changed_at) / 40); steps > 0) {
            ease.radius8 = ease.radius8 < want ? std::min(want, ease.radius8 + 8 * steps) : std::max(want, ease.radius8 - 8 * steps);
            ease.changed_at += std::uint32_t(steps) * 40;
        }
        ease.seen = now;
        return ease.radius8;
    };
    auto stamp8 = [&](float x, float y, int radius8, bool shadowed, LightColour colour) {
        if (radius8 <= 0) return;
        lighting.stamps.push_back({ int(x * 40), int(y * 40), radius8, shadowed });
        if (shadowed) lighting.grid.stamp_shadowed(int(x * 40), int(y * 40), radius8, 255, colour);
        else lighting.grid.stamp(int(x * 40), int(y * 40), radius8, 255, colour);
    };
    // A light of type 0 (`own`: the player's) or 1 at `quality` (rules::light_radius8);
    // type 0 is shaded above quality 1 (FUN_004755a0, LAB_00475661).
    auto typed8 = [&](float x, float y, int radius8, int type, LightColour colour, bool own = false) {
        stamp8(x, y, d2d::rules::light_radius8(quality, type, own, radius8), type == 0 && quality > 1, colour);
    };
    auto stamp = [&](float x, float y, int radius, LightColour colour) { typed8(x, y, std::min(radius, 18) * 8, 1, colour); };
    auto lamp = [&](std::uint64_t key, float x, float y, int radius, int type, LightColour colour, bool own = false, int first = -1) {
        typed8(x, y, eased(key, radius, first < 0 ? radius : first), type, colour, own);
    };
    // Type 2 (objects', FUN_004bc580): the shade is kept from the light's first
    // stamp (FUN_004750f0, +0x2c) and made again only for a new radius
    // (FUN_004755a0, LAB_004755ff), read off the level's collision (0x22,
    // FUN_0064cb30), so a door or a gate that changes later doesn't re-shade it.
    // `made`: the unit's making (a portal slot holds a new one), 0 for one that's always there.
    // `collision`: d2d's own lights pass its version, to be shaded again with each.
    struct Shade { const Level* level = nullptr; int radius8 = 0; std::uint32_t made = 0, collision = 0, seen = 0; std::vector<int> square; };
    static std::unordered_map<std::uint64_t, Shade> shades;      // by light, as eases
    auto lamp_static = [&](std::uint64_t key, float x, float y, int radius8, LightColour colour, std::uint32_t made = 0, int intensity = 255, std::uint32_t collision = 0) {
        if (radius8 <= 0) return;
        const int light_x = int(x * 40), light_y = int(y * 40);
        auto& shade = shades[key];
        if (shade.level != view.level || shade.radius8 != radius8 || shade.made != made || shade.collision != collision)
            shade = { view.level, radius8, made, collision, now, d2d::rules::LightGrid::shade_square(light_x, light_y, radius8, [&](int subtile_x, int subtile_y) {
                          return view.level->blocked((float(subtile_x) + 0.5f) / 5, (float(subtile_y) + 0.5f) / 5, 0x22); }) };
        shade.seen = now;
        lighting.stamps.push_back({ light_x, light_y, radius8, true });
        lighting.grid.stamp_shaded(light_x, light_y, radius8, intensity, shade.square, colour);
    };
    // A unit's light sits at its position + 4 eighths (FUN_00474160: (x >> 13) + 4);
    // objects' cells already hold that half subtile.
    constexpr float kHalfSubtile = 0.1f;                                   // 4 eighths of a subtile, in cells
    lamp(1, player_x + kHalfSubtile, player_y + kHalfSubtile, std::max(0, 13 + view.light_bonus), 0, LightColour{}, true);   // FUN_00460930: 13 + the bonus, capped at 18
    for (const auto& other : view.others) lamp(0x100000000ull + other.id, other.unit.x + kHalfSubtile, other.unit.y + kHalfSubtile, 13, 0, LightColour{});   // every player's own (their bonus isn't sent)
    static constexpr std::array<std::string_view, 8> kModes{ "NU", "OP", "ON", "S1", "S2", "S3", "S4", "S5" };
    auto lit = [&](const Npc& npc, std::string_view mode) {
        const auto found = std::ranges::find(kModes, mode.empty() ? std::string_view(npc.mode) : mode);
        return npc.root == "objects" && found != kModes.end() ? int(npc.lit[std::size_t(found - kModes.begin())]) >> 1 : 0;   // an object's light is half its Lit (FUN_004bc580)
    };
    const std::span<const UnitState> states = npcs.empty() ? std::span<const UnitState>(view.npc_states) : npcs;
    for (std::size_t i = 0; i < view.level->npcs.size(); ++i) {
        const auto& npc = view.level->npcs[i];
        const auto* state = i < states.size() ? &states[i] : nullptr;
        if (state && state->hidden) continue;
        const std::uint64_t key = 2ull << 32 | i;
        const int lit_now = lit(npc, state ? state->mode : std::string_view{});
        lamp_static(key, state ? state->x : npc.x, state ? state->y : npc.y, eased(key, lit_now, lit_now), npc.light_colour);
    }
    for (const auto& neighbour : view.level->nearby)                  // the torches over the level's edge
        for (std::size_t i = 0; i < neighbour.level->npcs.size(); ++i) {
            const auto& npc = neighbour.level->npcs[i];
            lamp_static(7ull << 56 | std::uint64_t(neighbour.level->id) << 32 | i, npc.x + float(neighbour.dx), npc.y + float(neighbour.dy), std::min(lit(npc, {}), 18) * 8, npc.light_colour);
        }
    const bool open_den = view.level->id == d2d::rules::level_ids::kDenOfEvil && den_open(view);
    // FUN_004ae210: every monster unit's, a merc's and a summon's too; type 0 (0x4ae2ea), so the walls shade it.
    const auto monster_lamp = [&](int id, int type, const Npc& npc, const UnitState& unit, bool unique = false) {
        const auto& types = scene.monsters.types;
        const bool evil = type >= 0 && std::size_t(type) < types.size() && types[std::size_t(type)].align != 1 && types[std::size_t(type)].align != 2;
        lamp(4ull << 32 | std::uint32_t(id), unit.x + kHalfSubtile, unit.y + kHalfSubtile, d2d::rules::monster_light(std::max(npc.light, gear_light(scene, npc)), unique, open_den && evil), 0, npc.light_colour);
    };
    for (const auto& monster : view.monsters)
        if (monster.alive()) monster_lamp(monster.id, monster.type, monster.npc, monster.unit, monster.boss != d2d::rules::Boss::none && monster.boss != d2d::rules::Boss::minion);
    const auto dying = [](std::string_view mode) { return mode == "DT" || mode == "DD"; };
    if (view.merc && view.merc->npc && !dying(view.merc->mode)) monster_lamp(view.merc->id, view.merc->type, *view.merc->npc, view.merc->unit);
    for (const auto* pets : { &view.pets, &view.party_pets })
        for (const auto& pet : *pets) if (!dying(pet.mode)) monster_lamp(pet.id, pet.type, pet.npc, pet.unit);
    const auto cast_lit = [&](std::uint64_t unit_key, const UnitState& unit) {   // from 1 up (FUN_004c5680)
        const std::uint32_t start = unit.cast_lights > 0 ? unit.cast_lights : unit.mode_ms;   // a player's goes with its mode
        if (unit.cast_light > 0) lamp(8ull << 56 ^ unit_key << 32 ^ start, unit.x + kHalfSubtile, unit.y + kHalfSubtile, unit.cast_light, 1, unit.cast_colour, false, 1);
    };
    cast_lit(0xffffff, view.player);
    for (const auto& other : view.others) cast_lit(0x800000ull | (other.id & 0x3fffffu), other.unit);
    for (const auto& monster : view.monsters) if (monster.alive()) cast_lit(std::uint32_t(monster.id) & 0x3fffffu, monster.unit);
    if (view.merc && !dying(view.merc->mode)) cast_lit(std::uint32_t(view.merc->id) & 0x3fffffu, view.merc->unit);
    for (const auto* pets : { &view.pets, &view.party_pets })
        for (const auto& pet : *pets) if (!dying(pet.mode)) cast_lit(std::uint32_t(pet.id) & 0x3fffffu, pet.unit);
    for (const auto& portal : view.portals) {                      // its mode's Lit (Lit1 while it opens, then Lit2 ...)
        const auto key = 5ull << 32 | std::uint32_t(portal.which);
        const auto& look = portal_look(scene, portal.which);
        const int lit_now = int(look.lit[std::size_t(d2d::game::mode_index(portal_mode(scene, portal, now).first))]) >> 1;
        lamp_static(key, portal.x, portal.y, eased(key, lit_now, lit_now), look.light_colour, portal.born);
    }
    for (const auto& ground_item : view.ground) {                  // d2d's own (deviations.md #34)
        const auto glow = item_glow(scene.rules, ground_item.item.code, ground_item.rgb);
        if (!glow || std::abs(ground_item.x - cam_x) * 5 > float(half) || std::abs(ground_item.y - cam_y) * 5 > float(half)) continue;
        const auto key = 9ull << 56 | std::uint32_t(ground_item.id);
        lamp_static(key, ground_item.x, ground_item.y, eased(key, glow->light_radius, 1), glow->colour, ground_item.now_ms, glow->light,
                    view.level->collision_version());
    }
    const auto shot_light = [](const View::Shot& missile) { return missile.light >= 0 ? missile.light : missile.info->light; };
    struct Flicker { int radius8 = 0, heading = 0; std::uint32_t ticked = 0, seen = 0; d2d::rules::Rng seed; };
    static std::unordered_map<std::uint64_t, Flicker> flickers;   // by missile
    const auto shine = [&](const View::Shot& missile) {
        if (!missile.info) return;
        const int light = shot_light(missile);
        if (light <= 0 || missile.info->flicker <= 0) { stamp(missile.x, missile.y, light, missile.info->light_colour); return; }
        const std::uint64_t key = std::uint64_t(missile.host_born) << 32 ^ std::uint64_t(std::uint32_t(missile.info->id)) << 20 ^ std::uint64_t(std::uint32_t(missile.dir)) << 8
                                ^ (missile.motion.none() && missile.info->vel == 0 ? std::uint64_t(std::uint32_t(missile.x * 5)) << 14 ^ std::uint32_t(missile.y * 5) : 0u);
        const auto [found, fresh] = flickers.try_emplace(key, Flicker{ std::min(light, 18) * 8, std::min(light, 18), now, now, d2d::rules::Rng{ std::uint32_t(key >> 32) ^ std::uint32_t(key) } });
        auto& flame = found->second;
        for (; now - flame.ticked >= 40; flame.ticked += 40) {
            flame.heading = d2d::rules::flicker_to(flame.radius8 / 8, flame.heading, light, missile.info->flicker, flame.seed);
            flame.radius8 += std::clamp(flame.heading * 8 - flame.radius8, -8, 8);
        }
        flame.seen = now;
        typed8(missile.x, missile.y, flame.radius8, 1, missile.info->light_colour);
    };
    for (const auto& missile : view.missiles) shine(missile);
    for (const auto& missile : effects) shine(missile);
    std::erase_if(flickers, [&](const auto& entry) { return now - entry.second.seen > 2000; });
    // States' overlays light their unit (Overlay.txt: InitRadius growing to
    // Radius, FUN_00474160 / FUN_00474290).
    auto overs = [&](const Unit& unit, float x, float y) {
        for (std::size_t k = 0; k < unit.overs.size(); ++k) {
            const auto& overlay = unit.overs[k];
            if (overlay.overlay->radius > 0 && d2d::rules::overlay_frame(now - overlay.start, overlay.overlay->rate, overlay.overlay->frames, overlay.once) >= 0)
                lamp(6ull << 56 ^ std::uint64_t(reinterpret_cast<std::uintptr_t>(overlay.overlay)) ^ std::uint64_t(std::uint32_t(unit.npc)) << 40 ^ overlay.start,
                     x, y, overlay.overlay->radius, 1, overlay.overlay->light_colour, false, overlay.overlay->init_radius);   // type 1 (0x470555)
        }
    };
    for (const auto& each_unit : units) overs(each_unit, each_unit.x, each_unit.y);
    if (player_look) overs(*player_look, player_x, player_y);
    std::erase_if(eases, [&](const auto& entry) { return now - entry.second.seen > 2000; });
    std::erase_if(shades, [&](const auto& entry) { return now - entry.second.seen > 2000; });
    return lighting;
}

// The automap's options from Options -> Automap (kept in d2d.cfg, as
// game.exe keeps them in the registry) and this frame's marks.
auto ClientSession::automap_frame() -> void {
        auto& values = game_menu.value[4];
        // 0x4576f0, 0x457740, 0x457750, 0x457780, 0x4577b0, 0x4577c0, 0x4577e0, 0x4577f0, 0x45a710, 0x45a720,
        // 0x47d370, 0x47d3b0, 0x47d3f0, 0x47d430, 0x47d480, 0x47d4a0, 0x47d4d0: the options' getters and
        // setters, out of range 0.
        automap.mini = character.expansion ? values[1] : 0;
        // The mini map turns Centre into another value, unsaved (rules::AutomapFade).
        auto& fade = Automap::fade_option;
        values[2] = fade.frame(values[2], automap.mini == 1, automap.open);
        automap.fade = values[2];
        automap.center = values[3] != 0;
        automap.party = values[4] != 0;
        automap.names = values[5] != 0;
        const int side_state = view_state();
        automap.panel_side = side_state == d2d::rules::panel_view::kRightOpen || side_state == d2d::rules::panel_view::kLeftOpen ? side_state : 0;
        automap.covered = side_state == d2d::rules::panel_view::kCovered;
        g_drawn.panel_side = automap.panel_side;
        automap.act = level ? d2d::rules::level_ids::act_of(level->id) : 0;   // this screen's player's
        if (level) automap_town(automap, *world.game_data, level->layer);   // a town on this layer: its miniature (FUN_004591a0)
        automap.portraits = portraits_shown;
        automap.marks.clear();
        int own_party = 0xffff;                       // FUN_00465400 on our player: its party (FUN_00479c00), 0xffff none
        if (net_game)
            if (const auto self = net_game->units.find(std::uint64_t(net_game->self_id)); self != net_game->units.end()) own_party = self->second.party;
        const float world_x = level ? float(level->world_x) : 0.f, world_y = level ? float(level->world_y) : 0.f;
        // The units of the player's room and its near list (FUN_0045ac90),
        // coloured as FUN_00459bc0 picks: a dead player with their things
        // magenta, our merc and pets teal, interacting NPCs white (but the
        // Ancient statues) with their names in gold (Names on), town and
        // red portals yellow; then the party anywhere (FUN_0045ab60), green,
        // the others red; with Party on, the party's pets green too (a
        // joined game's: the host's monsters whose 0xac owner is in our party).
        const std::vector<std::array<int, 4>> rooms = level && view.level == level ? missile_rooms(*world.game_data, *level, view.player.x, view.player.y, &world.fight.spawning) : std::vector<std::array<int, 4>>{};
        const auto close_by = [&](float x, float y) {
            const int sub_x = int(std::floor((x + world_x) * 5)), sub_y = int(std::floor((y + world_y) * 5));
            return std::ranges::any_of(rooms, [&](const auto& rect) { return sub_x >= rect[0] && sub_y >= rect[1] && sub_x < rect[0] + rect[2] && sub_y < rect[1] + rect[3]; });
        };
        const auto add = [&](float x, float y, std::array<int, 3> rgb, std::string name = {}, std::array<std::uint8_t, 3> name_rgb = {}) {
            automap.marks.push_back({ x + world_x, y + world_y, rgb, std::move(name), name_rgb });
        };
        // Of the automap's colours (FUN_0045a620, 0x7a51b0..0x7a51ba).
        constexpr std::array<int, 3> kMagenta{ 0xff, 0, 0xff }, kTeal{ 0x44, 0x70, 0x74 }, kWhite{ 0xf4, 0xf4, 0xf4 }, kYellow{ 0xf4, 0xf4, 0 };
        constexpr std::array<std::uint8_t, 3> kGold{ 199, 179, 119 }, kGreen{ 0, 255, 0 }, kRed{ 255, 77, 77 };
        // Players and corpses (FUN_0045a860): your mark, and who is named in green or red. A local co-op ghost
        // (d2d's own) walks on, so it keeps its mark.
        using d2d::rules::AutomapPlayer;
        const auto player_mark = [&](AutomapPlayer who, bool dead) { return d2d::rules::automap_player_mark(who, dead, automap.party, automap.names); };
        automap.self_shown = player_mark(AutomapPlayer::self, view.dead && !view.ghost).shown;
        const auto& own_name = focus != 0 ? focused().character.name : character.name;   // the screen's player: their corpses
        const bool corpse_named = player_mark(AutomapPlayer::corpse, true).name_colour != 0;
        for (const auto& corpse : view.corpses)
            if (close_by(corpse.x, corpse.y)) add(corpse.x, corpse.y, kMagenta, corpse_named ? own_name : std::string{}, kRed);
        if (view.merc && view.merc->mode != "DT" && view.merc->mode != "DD" && close_by(view.merc->unit.x, view.merc->unit.y)) add(view.merc->unit.x, view.merc->unit.y, kTeal);
        for (const auto& pet : view.pets) {
            const auto* type = world.game_data->pet_type(pet.pettype);
            if (type && type->automap && pet.mode != "DT" && pet.mode != "DD" && close_by(pet.unit.x, pet.unit.y)) add(pet.unit.x, pet.unit.y, kTeal);
        }
        constexpr std::array<int, 3> kPartyPet{ 0x48, 0xa0, 0x34 };
        // Whether another player is in ours: in a LAN game by the host's roster; local co-op is one party.
        const auto our_party = [&](std::int64_t id) {
            if (!lan_game()) return true;
            const auto row = std::ranges::find(view.roster, std::uint32_t(id), &View::RosterRow::id);
            return view.party >= 0 && row != view.roster.end() && row->party == view.party;
        };
        if (automap.party)
            for (const auto& pet : view.party_pets) {
                if (!our_party(pet.owner)) continue;
                const auto* type = world.game_data->pet_type(pet.pettype);
                if (type && type->automap && pet.mode != "DT" && pet.mode != "DD" && close_by(pet.unit.x, pet.unit.y)) add(pet.unit.x, pet.unit.y, kPartyPet);
            }
        if (automap.party && net_game && own_party != 0xffff)
            for (const auto& monster : view.monsters) {
                const auto unit = net_game->units.find(std::uint64_t(1) << 32 | std::uint32_t(monster.id));
                if (unit == net_game->units.end() || unit->second.owner == 0 || unit->second.owner == net_game->self_id || !monster.alive()) continue;
                const auto owner = net_game->units.find(std::uint64_t(unit->second.owner));
                if (owner != net_game->units.end() && owner->second.party == own_party && close_by(monster.unit.x, monster.unit.y)) add(monster.unit.x, monster.unit.y, kPartyPet);
            }
        const auto npc_mark = [&](const Npc& npc, float x, float y) {
            if (!npc.interact || npc.id.starts_with("ancientstatue") || !close_by(x, y)) return;
            add(x, y, kWhite, automap.names ? npc.name : std::string{}, kGold);
        };
        if (view.level == level && level)
            for (std::size_t i = 0; i < level->npcs.size(); ++i) {
                const auto& npc = level->npcs[i];
                const auto* state = i < view.npc_states.size() ? &view.npc_states[i] : nullptr;
                if (state && state->hidden) continue;
                const float x = state ? state->x : npc.x, y = state ? state->y : npc.y;
                if (npc.root == "monsters") npc_mark(npc, x, y);
                else if (npc.object_id == d2d::rules::object_ids::kPermanentPortal && close_by(x, y)
                         && !std::ranges::contains(std::array{ 0x6f, 0x70, 0x75, 0x7d, 0x7e, 0x7f }, level->id)) add(x, y, kYellow);
            }
        for (const auto& monster : view.monsters) if (monster.alive()) npc_mark(monster.npc, monster.unit.x, monster.unit.y);
        for (const auto& portal : view.portals) {
            // A game slot's red one (object 60) as the object above: no mark on those six levels.
            const bool game_slot = portal.which < int(d2d::game::World::kGamePortals);
            const bool red = game_slot && d2d::game::World::portal_object(std::size_t(portal.which)) == d2d::rules::object_ids::kPermanentPortal;
            if (close_by(portal.x, portal.y) && ((game_slot && !red) || !std::ranges::contains(std::array{ 0x6f, 0x70, 0x75, 0x7d, 0x7e, 0x7f }, level->id)))
                add(portal.x, portal.y, kYellow);
        }
        for (const auto& other : view.others) {
            bool same_party = !net_game && our_party(other.id);
            if (net_game)
                if (const auto unit = net_game->units.find(std::uint64_t(other.id)); unit != net_game->units.end())
                    same_party = own_party != 0xffff && unit->second.party == own_party;
            const bool in_rooms = close_by(other.unit.x, other.unit.y);
            if (!same_party && !in_rooms) continue;
            // A dead player's unit shows nothing. Out of the near rooms there is no unit: the roster marks the
            // party (FUN_0045ab60).
            const bool dead = in_rooms && (other.dead || other.mode == kModeDT || other.mode == kModeDD);
            const auto [shown, name_colour] = player_mark(same_party ? AutomapPlayer::mate : AutomapPlayer::stranger, dead);
            if (!shown) continue;
            add(other.unit.x, other.unit.y, same_party ? std::array<int, 3>{ 0, 0xff, 0 } : std::array<int, 3>{ 0xff, 0, 0 },
                name_colour != 0 ? other.name : std::string{}, name_colour == 2 ? kGreen : kRed);
        }
        // The top right (FUN_0045ad60): the level's name (FUN_0045a050 -> FUN_00453e70: rules::level_title_string, else
        // its LevelName text: level_title), the version, the
        // difficulty past Normal (0x1057 of 0x1423 / 0x1422), EXPANSION (0x58ca).
        // No game name / password lines: game.exe's (FUN_00459e90) show only
        // Battle.net's (config +0x1f / +0x245), empty in a TCP/IP or
        // single-player game (automap.md "The top right").
        automap.lines.clear();
        if (level) {
            const std::string* title = level_title(*scene, view, level->id);
            automap.lines.push_back(title ? *title : level->name);
        }
        automap.lines.emplace_back("v 1.14d");   // 0x45a0a0, 0x45a190
        if (const int difficulty = net_game ? net_game->difficulty : character.header.active_difficulty(); difficulty == 1 || difficulty == 2) {
            auto line = string_id(*scene, 0x1057);
            if (const auto spot = line.find("%s"); spot != std::string::npos) line.replace(spot, 2, string_id(*scene, difficulty == 1 ? 0x1423 : 0x1422));
            automap.lines.push_back(std::move(line));
        }
        if (character.expansion) automap.lines.push_back(string_id(*scene, 0x58ca));
        const std::array<std::pair<std::string, std::string>, 6> now = { {
            { "automap_mode", std::to_string(values[1]) }, { "automap_fade", std::to_string(fade.saved) }, { "automap_center", std::to_string(values[3]) },
            { "automap_party", std::to_string(values[4]) }, { "automap_names", std::to_string(values[5]) }, { "automap_left", automap.left ? "1" : "0" } } };
        if (now != automap_saved) {
            if (automap_saved_once && !cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { now.begin(), now.end() }))
                d2d::log::warn("d2d.cfg: the automap settings not saved");
            automap_saved = now;
            automap_saved_once = true;
        }
    }

// The weather at the join (FUN_00472890): its colours as the palette's
// nearest now, full's base by the act, snow or not.
auto ClientSession::rain_join() -> void {
        const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
        for (int tone = 0; tone < 12; ++tone) {
            for (int kind = 0; kind < 3; ++kind) {
                const auto rgb = d2d::rules::rain_rgb(kind, tone);
                rain.index[std::size_t(kind)][std::size_t(tone)] = pal.nearest(rgb[0], rgb[1], rgb[2]);
            }
            const auto grey = d2d::rules::snow_rgb(tone);
            rain.index[3][std::size_t(tone)] = pal.nearest(grey[0], grey[1], grey[2]);
        }
        for (std::size_t i = 0; i < 4; ++i) {          // FUN_006019f0: the overlays' frame counts
            rain.splash_frames[i] = int(scene->rain_splash[i].frames().size());
            rain.bubble_frames[i] = int(scene->mud_bubble[i].frames().size());
        }
        rain.join(rain.rng, level->id, d2d::rules::level_ids::act_of(level->id));
    }

// The level warp under the cursor and its name (cursor-units.md "The name over a unit"). The pick looks above
// H - 0x31 and not in the half a side panel covers, nowhere with both covered (FUN_00467130: side mode 3, which
// automap_frame keeps as `covered` with panel_side 0); a warp's LvlWarp select box holds the cursor
// (FUN_00463ee0, World::warp_clicked's test); of two, the one nearer the player on screen (FUN_004673c0's tie,
// squared pixels, the first kept on a tie). `hover_x` / `hover_y` the 800-wide view's, -1 none.
auto ClientSession::warp_under_cursor(int hover_x, int hover_y, float view_x, float view_y) const -> WarpLabel {
    WarpLabel label;
    const int side = automap.panel_side, half = ui_width() / 2;
    if (!level || hover_x < 0 || hover_y < 0 || hover_y > ui_height() - 0x31 || automap.covered || (side == 1 && hover_x >= half) || (side == 2 && hover_x < half))
        return label;
    const auto [flat_x, flat_y] = Perspective(ui_width()).cursor(hover_x, hover_y);
    const float iso_u = float(flat_x - half) / (kIsoW / 2), iso_v = float(flat_y - camera_screen_y()) / (kIsoH / 2);
    const float at_x = view_x + (iso_u + iso_v) / 2, at_y = view_y + (iso_v - iso_u) / 2;
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    const auto player_at = subtile_screen(subtile(view.player.x), subtile(view.player.y), view_x, view_y);
    std::int64_t best = 0;
    int under = -1;
    for (std::size_t index = 0; index < level->warps.size(); ++index) {
        const auto& warp = level->warps[index];
        if (!d2d::game::World::warp_clicked(warp, at_x, at_y)) continue;
        const auto unit_at = subtile_screen(subtile(warp.unit_x), subtile(warp.unit_y), view_x, view_y);
        const std::int64_t apart_x = unit_at[0] - player_at[0], apart_y = unit_at[1] - player_at[1], apart = apart_x * apart_x + apart_y * apart_y;
        if (under >= 0 && apart >= best) continue;
        best = apart;
        under = int(index);
    }
    if (under < 0) return label;
    return warp_label_of(under, view_x, view_y);
}

// A warp's name and where it's drawn (rules::warp_label_string / warp_label_spot): the text empty past
// kWarpLabelRange (FUN_006416d0). The pad's aimed warp gets the same label the cursor's does.
// The name is the level it leads to (FUN_00454f30 -> FUN_0061a1d0 -> FUN_0066bac0: the room's
// warp link of the warp's class, that level's id).
auto ClientSession::warp_label_of(int warp_index, float view_x, float view_y) const -> WarpLabel {
    WarpLabel label;
    if (!level || !scene || warp_index < 0 || std::size_t(warp_index) >= level->warps.size()) return label;
    const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
    const int half = ui_width() / 2;
    const auto& warp = level->warps[std::size_t(warp_index)];
    const auto unit_at = subtile_screen(subtile(warp.unit_x), subtile(warp.unit_y), view_x, view_y);
    label.warp = warp_index;
    label.sub = { subtile(warp.unit_x), subtile(warp.unit_y) };
    const auto feet = Perspective(ui_width()).unit(half + unit_at[0], camera_screen_y() + unit_at[1]);
    const auto spot = d2d::rules::warp_label_spot(feet.x, feet.y, warp.select);
    label.x = spot[0];
    label.y = spot[1];
    if (d2d::rules::unit_range(label.sub[0] - subtile(view.player.x), label.sub[1] - subtile(view.player.y), 0, 2) > d2d::rules::kWarpLabelRange) return label;
    label.text = warp_text(warp.destination);
    return label;
}

auto ClientSession::warp_text(int destination) const -> std::string {
    if (const int id = d2d::rules::warp_label_string(destination, den_open(view))) return string_id(*scene, std::uint16_t(id));
    const auto name = scene->level_warp_names.find(destination);
    if (name == scene->level_warp_names.end()) return {};
    const auto text = lookup_string(*scene, std::string_view(name->second));
    return text ? u16_to_utf8(*text) : name->second;
}

// `drawn_npcs`: a copy of the View's states, made here when a door is on its way and there's none yet.
auto ClientSession::swing_doors(std::vector<UnitState>& drawn_npcs, std::uint32_t frame_ms) -> void {
    if (!level) return;
    if (std::exchange(doors_level, level) != level) doors_seen.clear();
    for (std::size_t index = 0; index < level->npcs.size() && index < view.npc_states.size(); ++index) {
        const auto& door = level->npcs[index];
        if (!door.door) continue;
        const auto& state = view.npc_states[index];
        const int mode = game::mode_index(state.mode.empty() ? std::string_view(door.mode) : std::string_view(state.mode));
        auto& seen = doors_seen.try_emplace(int(index), DoorSeen{ mode, mode, frame_ms }).first->second;
        if (seen.mode != mode) seen = { mode, seen.mode, frame_ms };
        const auto shown = d2d::rules::door_show(mode, seen.was, frame_ms - seen.since, { door.frames[1], door.frames[3], door.loop_from[3] });
        if (shown.frame < 0) continue;
        if (drawn_npcs.empty()) drawn_npcs = view.npc_states;
        drawn_npcs[index].mode = shown.mode == 1 ? "OP" : "S1";
        drawn_npcs[index].mode_ms = frame_ms - std::uint32_t(shown.frame) * 40;
    }
}

// deviations.md #40, by the screen's player: in local co-op the one whose panels are up.
auto ClientSession::drawn_waypoints() -> std::vector<UnitState> {
    std::vector<UnitState> drawn;
    if (!level || !scene) return drawn;
    known_waypoints.see(*level, focused().id, character.header);
    known_waypoints.light(*scene, view.npc_states, drawn);
    return drawn;
}

auto ClientSession::object_name(std::size_t npc_index) const -> std::string {
    if (!level || !scene || npc_index >= level->npcs.size() || level->npcs[npc_index].root != "objects") return {};
    const auto& object = level->npcs[npc_index];
    const auto* state = npc_index < view.npc_states.size() ? &view.npc_states[npc_index] : nullptr;
    const int mode = game::mode_index(state && !state->mode.empty() ? std::string_view(state->mode) : std::string_view(object.mode));
    if (object.open_warp && mode == 2) {                         // the warp in its room, else in the rooms about it: the nearest
        const int room = room_of(*level, object.x, object.y);
        const auto under = std::ranges::min_element(level->warps, {}, [&](const auto& warp) { return std::pair(warp.room != room, std::hypot(warp.unit_x - object.x, warp.unit_y - object.y)); });
        if (under != level->warps.end()) return warp_text(under->destination);
    }
    d2d::rules::LabelledObject labelled{ .door = object.door, .shrine = object.shrine_class, .locked = object.locked, .shrine_row = object.shrine };
    if (net_game)
        if (const auto* host_object = net_npc(int(npc_index))) {
            labelled.locked = (host_object->object_data & 0x80) != 0;
            labelled.shrine_row = host_object->object_data;
        }
    const int id = d2d::rules::object_label_string(labelled, mode);
    return id != 0 ? string_id(*scene, std::uint16_t(id)) : std::string{};
}

}  // namespace d2d::client
