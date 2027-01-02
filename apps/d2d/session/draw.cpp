// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): drawing: menus, the view, chat, hints and portraits. The rest is in this
// directory.
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/pages.hpp"
#include "render/draw_list.hpp"
#include "render/perspective.hpp"
#include "session.hpp"

#include "common.hpp"
#include "frontend/roster.hpp"
#include "input/gamepad_map.hpp"
#include "input/keyconfig.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_items.hpp"
#include "input/pad_text.hpp"
#include "internal.hpp"
#include "items/cursor.hpp"
#include "items/items.hpp"
#include "items/use_item.hpp"
#include "near_players.hpp"
#include "panels/controls.hpp"
#include "panels/pad_prompt.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "panels/storage_close.hpp"
#include "panels/store.hpp"
#include "platform.hpp"
#include "render/canvas.hpp"
#include "render/ingame.hpp"
#include "render/object_frames.hpp"
#include "render/overhead.hpp"
#include "render/tile_blit.hpp"
#include "render/unit_slide.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/pad.hpp"
#include "skills/tree.hpp"
#include "skills/tree_close.hpp"
#include "ui.hpp"

#include <ammo_alert.hpp>
#include <client/missiles.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <durability_alert.hpp>
#include <font.hpp>
#include <gamedata.hpp>
#include <hand_pick.hpp>
#include <hire.hpp>
#include <hover_box.hpp>
#include <layer_effect.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <light.hpp>
#include <loading_screen.hpp>
#include <log.hpp>
#include <monster_ids.hpp>
#include <panel_view.hpp>
#include <protocol.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <shrines.hpp>
#include <staff_show.hpp>
#include <text_units.hpp>
#include <userdir.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <functional>
#include <initializer_list>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// Opening an NPC (FUN_004b66b0) first runs Esc's close-all (close_all_shuts): of d2d's
// panels the inventory (UI 1), character panel (2), skill tree (4), quest log (0xf), Scroll
// of Inifuss (0x10), party (0x16), stash (0x19), Cube (0x1a) and hireling (0x24) shut.
auto ClientSession::with_keys(std::string words, int action) const -> std::string {
        for (const int slot : { 1, 0 })
            if (const auto key = keys::key_of(key_table, action, slot); key != keys::kNone) {
                const auto id = keys::name_id(key);
                auto bound = string_id(*scene, 0x1052);
                if (const auto spot = bound.find("%s"); spot != std::string::npos) bound.replace(spot, 2, id ? string_id(*scene, id) : std::string(1, char(key & 0xff)));
                words += bound;
            }
        return words;
    }

auto ClientSession::open_menu(int npc) -> void {
        for (const auto& [ui_flag, open] : { std::pair{ kUiInventory, &inv_open }, std::pair{ kUiCharacter, &char_open }, std::pair{ kUiSkillTree, &tree_open },
                                        std::pair{ 0xf, &quest_log.open }, std::pair{ 0x10, &scroll.open }, std::pair{ 0x16, &party.open },
                                        std::pair{ 0x19, &stash_open }, std::pair{ 0x1a, &cube_open }, std::pair{ 0x24, &hireling.open } })
            if (close_all_shuts(ui_flag)) *open = false;
        touch_more = touch_list.open = false;
        const auto& npc_info = level->npcs[std::size_t(npc)];
        if (game::npc_has_no_menu(npc_info.hc_idx)) { npc_menu = {}; return; }
        const auto& state = view.npc_states[std::size_t(npc)];
        const float dx = (npc_info.path.empty() ? npc_info.x : state.x) - view.player.x, dy = (npc_info.path.empty() ? npc_info.y : state.y) - view.player.y;
        const auto feet = Perspective(ui_width()).at(dx, dy);
        npc_menu = open_npc_menu(*scene, *level, npc, feet.x, feet.y,
            int(character.stats.get(d2d::d2s::kLevel)), d2d::rules::unidentified(character.items), [&] {
                const int difficulty = character.header.active_difficulty();
                const auto& quest_bits = character.header.quests[std::size_t(std::clamp(difficulty, 0, 2))];
                return !d2d::rules::quest::bit(quest_bits, d2d::rules::kRespecQuest, 0) && (d2d::rules::quest::bit(quest_bits, d2d::rules::kRespecQuest, 1) || difficulty == 2);
            }(), character.header.quest_flag(character.header.active_difficulty(),   // table 0x7253e0: Warriv by quest 6, Meshif by quest 14 (bit 0)
                                             npc_info.hc_idx == d2d::rules::monster_ids::kMeshif ? d2d::rules::SevenTombsQuest::kQuest : d2d::rules::AndyQuest::kQuest, 0),
            character.header.quest_flag(character.header.active_difficulty(), npc_info.hc_idx == d2d::rules::SiegeQuest::kLarzuk ? d2d::rules::SiegeQuest::kQuest
                                        : npc_info.hc_idx == d2d::rules::BetrayalQuest::kAnya ? d2d::rules::BetrayalQuest::kQuest : d2d::rules::ToolsQuest::kQuest, 1),
            character.header.merc_seed != 0 && character.header.merc_dead
                ? resurrect_line(*scene, character.header.merc_type, character.header.merc_name,
                                 d2d::rules::merc_resurrect_cost(d2d::rules::merc_stats(scene->rules, character.header.expansion(), character.header.merc_type, character.header.merc_exp).level))
                : std::string());
        if (touch_enabled) layout_npc_menu_touch(*scene, npc_menu);
    }

auto ClientSession::trade_result(const ev::TradeResult& result, int mouse_x, int mouse_y) -> void {
        if (result.npc < 0) {
            if (store.npc >= 0) { store.refused(); npc_menu = open_trade_refused(*scene, store.npc, result.result, mouse_x, mouse_y); }
            return;
        }
        if (!level || std::size_t(result.npc) >= level->npcs.size()) return;
        if (result.result != d2d::rules::Trade::hireling) {
            npc_menu = open_trade_refused(*scene, result.npc, result.result, mouse_x, mouse_y);   // state 0xc, the store's box
            return;
        }
        // 5: FUN_004939b0 shuts the panels (FUN_00455f20(0)) and arms the hireling hint while the
        // registry's PopupHireling (d2d.cfg's popup_hireling) isn't 1; then the NPC's menu again (FUN_004b4830).
        inv_open = char_open = stash_open = cube_open = tree_open = quest_log.open = hireling.open = party.open = scroll.open = touch_more = touch_list.open = false;
        if (!cfg_file.empty()) {
            d2d::userdir::Config cfg;
            d2d::userdir::load_cfg(cfg_file, cfg);
            hireling_hint = cfg["popup_hireling"] != "1";
        }
        open_menu(result.npc);
    }

// Widescreen: the world draws into `framebuffer` (wider than the in-game screen)
// and everything else into its centre 800x600, as it always did.
/**
 * Draw the current ClientSession view and enabled UI overlays, including the optional touch controls.
 */
auto ClientSession::draw(const Canvas& framebuffer, const Mouse& mouse, std::uint32_t frame_ms) -> void {
    present_skill_pad();
    const int screen_w = fb_width(framebuffer);
    if (act_load.take_draw()) {
        // FUN_004565e0: the screen cleared, the loading DC6's frame (0x7a2a6c, 0 at the start: FUN_00456550)
        // in the loading palette (FUN_00454740).
        framebuffer.clear();
        if (scene && scene->loading_screen.frames_per_direction() > 0) {
            const auto& frame = scene->loading_screen.frame(0, 0);
            const auto [left, bottom] = d2d::rules::loading_screen_spot(screen_w, ui_height());
            blit_sprite(framebuffer, frame, scene->loading_pal ? *scene->loading_pal : scene->pal, left, bottom - int(frame.height));
        }
        return;
    }
    if (screen_w == ui_width()) {
        draw_view(framebuffer, nullptr, mouse, frame_ms);
        draw_touch(framebuffer);
        draw_touch_trade_ask(framebuffer);
        draw_touch_effects(framebuffer);
        draw_combat_previews(framebuffer);
        draw_loot(framebuffer);
        draw_coop_portraits(framebuffer, left_panel_open());
        return;
    }
    const int off = (screen_w - ui_width()) / 2;
    draw_view(framebuffer.part(off, ui_width()), &framebuffer, mouse, frame_ms);
    draw_touch(framebuffer);
    draw_touch_trade_ask(framebuffer);
    draw_touch_effects(framebuffer);
    draw_combat_previews(framebuffer);
    draw_loot(framebuffer);
    draw_coop_portraits(framebuffer, left_panel_open());       // on the whole frame: widescreen's spare width
}

// The side panels' quarter (rules::panel_view_shift) onto the camera, in
// place of the last one: at the draw, and as soon as a key opens or shuts a
// panel, so the cursor maps to the world through the same view the frame's
// input uses (FUN_0045aea0 sets 0x7a5214 in the call that moves the cursor).
auto ClientSession::sync_panel_cam() -> void {
    int shift = d2d::rules::panel_view_shift(view_state(), g_view_width);
    if (const auto side = touch_side(); side.shown()) shift = g_view_width / 2 - int(std::max(side.panel.x - 60.f, side.panel.x * .5f));   // the hero in what the two panels leave
    const float want_x = float(shift) / kIsoW, want_y = -float(shift) / kIsoW;
    cam_x += want_x - panel_cam_x; cam_y += want_y - panel_cam_y;
    panel_cam_x = want_x; panel_cam_y = want_y;
}

// The screen as last drawn, for the next tick's blood (client do 2, FUN_004d33e0), in client px: its top left
// (FUN_0045afc0 / FUN_0045afd0: the feet at camera_screen_y()), 0x7a5220 wide and 0x7a521c (the screen's less 0x28) high.
// ponytail: none when hosting: each LAN player has their own screen and the World keeps one splash for all.
auto ClientSession::tick_screen() const -> std::optional<d2d::game::ClientView> {
    if (lan_host || !view.level || view.level != world.level) return std::nullopt;
    const float across = cam_x + float(view.level->world_x), down = cam_y + float(view.level->world_y);
    return d2d::game::ClientView{ .left = int(std::lround((across - down) * (kIsoW / 2))) - g_view_width / 2,
                                  .top = int(std::lround((across + down) * (kIsoH / 2))) - camera_screen_y(),
                                  .width = g_view_width, .height = ui_height() - 0x28 };
}

/**
 * Render the interpolated world view and gameplay panels from the published snapshot. Keep
 * controller panel/run hints and skill-tree close feedback aligned with their input targets.
 */
auto ClientSession::draw_view(const Canvas& framebuffer, const Canvas* wide, const Mouse& mouse, std::uint32_t frame_ms) -> void {
        auto& unit = view.player;                           // the client's copy: its animation clock is the client's
        const int pmode = view.pmode;
        const bool run_on = view.running && character.stats.values[d2d::d2s::kStamina] > 0;   // no run at stamina 0 (FUN_0057f090)
        if (const bool running = unit.walking && run_on; pmode < 0 && (unit.walking != player_walked || running != player_ran)) {
            player_walked = unit.walking; player_ran = running; walk_ms = frame_ms;
        }
        if (pmode < 0) unit.mode_ms = std::max(unit.mode_ms, walk_ms);     // a swing's end restarts it too
        const int ui_cls = kSaveClassToUi[std::max(character.character_class, 0)];
        // Monsters in view, as units the world draws by depth.
        std::vector<Unit> extra;
        // The camera (and the player's unit) between the World's last two
        // ticks; a jump (a warp, devctl) snaps.
        // game.exe draws the other units at the tick rate; d2d slides them
        // too (unit_slide.hpp, deviations.md #16).
        const float blend = std::clamp(float(frame_ms - world_ms) / float(kTickMs), 0.f, 1.f);
        const bool jump = std::hypot(unit.x - prev_x, unit.y - prev_y) > 2.f;
        const float hero_x = jump ? unit.x : prev_x + (unit.x - prev_x) * blend, hero_y = jump ? unit.y : prev_y + (unit.y - prev_y) * blend;
        cam_x = hero_x; cam_y = hero_y;
        // The other units slide too, drawn at the blend (the party camera
        // and the lights read them there) and put back as the frame ends;
        // a jump (a teleport or level change) or an unmatched unit snaps.
        // The client's own room lists (unit_filing), from the tick's positions: filed before the slide
        // below moves the units, so each room change keeps the once-a-tick walk order.
        std::vector<int> in_play;
        if (view.level) {
            for (const auto& [room_level, room] : d2d::game::near_rooms(*world.game_data, *view.level, unit.x, unit.y))
                if (room_level == view.level) in_play.push_back(room);
            if (view.level != unit_filing_level) { unit_filing.clear(); unit_filing_level = view.level; }
            std::vector<client::UnitFiling::Unit> filing;
            filing.reserve(view.others.size() + view.monsters.size() + view.pets.size() + view.party_pets.size() + 1);
            const auto file = [&](int type, int id, const d2d::game::UnitState& filed) {
                filing.push_back({ type, std::uint32_t(id), d2d::game::room_of(*view.level, filed.x, filed.y), filed.room_stamp });
            };
            for (const auto& other : view.others) file(0, int(other.id), other.unit);
            for (const auto& monster : view.monsters) file(1, monster.id, monster.unit);
            for (const auto& pet : client::near_pets(view)) file(1, pet.id, *pet.unit);
            unit_filing.step(filing, in_play);
        }
        const SlidGuard slid(g_unit_slide ? slide_units(view, slide_from, blend) : Slid{});
        if (!coop.empty()) {
            // Local co-op: the camera eases to the party's middle (one screen,
            // World::leash keeps it there); a jump (a level, a warp) snaps.
            float sum_x = hero_x, sum_y = hero_y, count = 1;
            for (const auto& other : view.others)
                if (std::ranges::contains(coop, int(other.id), &CoopPlayer::id)) { sum_x += other.unit.x; sum_y += other.unit.y; ++count; }
            const float want_x = sum_x / count, want_y = sum_y / count;
            const float ease = std::clamp(float(frame_ms - party_ms) / 120.f, 0.f, 1.f);
            party_ms = frame_ms;
            const bool party_jump = jump || std::hypot(want_x - party_x, want_y - party_y) > 8.f;
            party_x = party_jump ? want_x : party_x + (want_x - party_x) * ease;
            party_y = party_jump ? want_y : party_y + (want_y - party_y) * ease;
            cam_x = party_x; cam_y = party_y;
        }
        // Inverse isometric projection: shift the camera, keeping every
        // world unit (including the local player) at its actual position.
        cam_x += float(shake.offset.first) / kIsoW + float(shake.offset.second) / kIsoH;
        cam_y += float(shake.offset.second) / kIsoH - float(shake.offset.first) / kIsoW;
        // A side panel open: the world draws a quarter of the view over, so
        // the player stands in the middle of the half left free
        // (FUN_0045aea0; rules/panel_view.hpp). A screen x offset, as the shake's.
        panel_cam_x = panel_cam_y = 0;
        sync_panel_cam();
        const std::pair<float, float> hero_at{ hero_x, hero_y };
        state_clock.now = frame_ms;
        std::vector<View::Shot> client_effects = den_beams;
        for (const auto& spark : spark_trail.sparks) client_effects.push_back(spark.shot);
        if (staff_show.level == level)   // the staff's light show, on its own level only
            for (const auto& shot : staff_show.shots) client_effects.push_back(shot.shot);
        if (cairn_flash) {
            const std::uint32_t lifetime = std::uint32_t(std::max(cairn_flash->info ? cairn_flash->info->range : 0, 1)) * kTickMs;
            if (frame_ms - cairn_flash->born < lifetime) client_effects.push_back(*cairn_flash);
            else cairn_flash.reset();
        }
        TargetHands target_hands;
        for (const int hand : { skillbar.left, skillbar.right })
            if (const auto* row = scene->skills.get(hand)) { target_hands.pet |= row->target_pet; target_hands.ally |= row->target_ally; }
        if (target_hands.ally)
            for (const auto& other : view.others) if (in_our_party(other.id)) target_hands.party.push_back(other.id);
        view_units(*scene, view, cam_x, cam_y, &merc_label, extra, client_effects, frame_ms, &character.name, std::max(character.character_class, 0), &state_clock, target_hands);
        if (view.level) {
            if (ground_arrival_level != view.level) { ground_arrival.clear(); ground_arrival_level = view.level; }
            std::vector<std::pair<int, int>> lying;
            for (const auto& item : view.ground) lying.emplace_back(item.id, d2d::game::room_of(*view.level, item.x, item.y));
            ground_arrival.step(lying, in_play);
            std::vector<std::uint32_t> arrival;
            for (const auto& item : view.ground) arrival.push_back(ground_arrival.of(item.id));
            rank_ground_labels(*world.game_data, *view.level, unit.x, unit.y, extra, arrival);
        }
        for (const auto& critter : critters)                      // the client's critters: walking or standing, never hovered
            if (std::size_t(critter.row) < world.game_data->mon_npc.size() && std::abs(critter.x - cam_x) < 14 && std::abs(critter.y - cam_y) < 14) {
                const auto& anim = scene->npc_anim(world.game_data->mon_npc[std::size_t(critter.row)], critter.walking ? std::string_view("WL") : std::string_view("NU"));
                if (anim.length_ms() > 0) extra.push_back({ critter.x, critter.y, &anim, critter.dir, nullptr, critter.mode_ms, -3 });
            }
        for (const auto& river : river_objects)                   // the river rows: objects of their own, never hovered
            if (std::size_t(river.kind) < world.game_data->river_objects.size() && std::abs(river.x - cam_x) < 14 && std::abs(river.y - cam_y) < 14) {
                const auto& object = world.game_data->river_objects[std::size_t(river.kind)];
                const auto& anim = scene->npc_anim(object, "NU");
                if (anim.length_ms() == 0) continue;
                extra.push_back({ river.x, river.y, &anim, 0, nullptr, river.made_ms, -3 });
                extra.back().object = true;
                object_timing(object, "NU", extra.back());
            }
        // The host's overhead messages (0x26 type 5): a shrine's comes as
        // its string id in decimal ("3684", ShrMsg1). Each stays
        // min(length, 254) x 8 + 125 frames (FUN_00661110). An object's
        // goes on d2d's object nearest the host's; a player's or monster's
        // on theirs.
        // Which text is a string id: overhead_string (FUN_004a0d20 /
        // FUN_004a0b30); a monster's or object's other text isn't drawn, a
        // player's is as it is when FUN_0049e280 lets it (overhead_text_shown).
        std::vector<UnitState> said_npcs = drawn_waypoints();    // the NPC states drawn, with the host's objects' messages: a copy (the View's are replicated by change)
        if (net_game) {
            for (const auto& said : std::exchange(net_game->overheads, {})) {
                const auto number = overhead_string(said.type, said.text);
                const auto unit_key = std::uint64_t(said.type) << 32 | said.id;
                const bool own_text = !number && said.type == 0 && overhead_text_shown(said.language, said.text, scene->language);
                // The newer node replaces a voice line's too (ours: the hero's local id, not the host's).
                const bool on_us = said.type == 0 && said.id == net_game->self_id;
                subtitles.erase(d2d::game::unit_key(int(said.type), on_us ? hero.id : int(said.id)));
                if (said.text.empty() || (!number && !own_text)) { net_said.erase(unit_key); continue; }   // a new message replaces the old, shown or not
                net_said[unit_key] = { number.value_or(0), frame_ms + std::uint32_t(overhead_frames(said.text.size())) * kTickMs, own_text ? said.text : std::string{} };
            }
            // 0x580b70, 0x5a7f00: a player's line, a monster's, over at its frame.
            std::erase_if(net_said, [&](const auto& entry) { return frame_ms >= entry.second.until; });
            for (const auto& [unit_key, said] : net_said) {
                const auto host = net_game->units.find(unit_key);
                if (host == net_game->units.end()) continue;
                if (host->second.type == 2) {
                    int nearest = -1;
                    float best = 4.f;
                    for (std::size_t i = 0; i < level->npcs.size() && i < view.npc_states.size(); ++i)
                        if (level->npcs[i].root == "objects")
                            if (const float apart = std::hypot((level->npcs[i].x + float(level->world_x)) * 5.f - host->second.x, (level->npcs[i].y + float(level->world_y)) * 5.f - host->second.y); apart < best) { best = apart; nearest = int(i); }
                    if (nearest < 0) continue;
                    if (said_npcs.empty()) said_npcs = view.npc_states;
                    said_npcs[std::size_t(nearest)].says = said.string;
                    continue;
                }
                for (auto& drawn : extra) {
                    const bool is_player = drawn.npc <= -4000 && std::size_t(-4000 - drawn.npc) < view.others.size() && view.others[std::size_t(-4000 - drawn.npc)].id == host->second.id && host->second.type == 0;
                    const bool is_monster = drawn.npc <= -10 && drawn.npc > -4000 && std::size_t(-10 - drawn.npc) < view.monsters.size() && std::uint32_t(view.monsters[std::size_t(-10 - drawn.npc)].id) == host->second.id && host->second.type == 1;
                    if (is_player || is_monster) { drawn.says = said.string; drawn.said = said.text; }
                }
            }
        }
        std::erase_if(state_clock.seen, [&](const auto& entry) { return frame_ms - entry.second.last > 5000; });
        if (alert_level != level) { alert_clocks.clear(); alert_level = level; }
        alert_clocks.resize(view.npc_states.size());
        for (std::size_t i = 0; i < view.npc_states.size(); ++i) {
            alert_clocks[i].set(view.npc_states[i].alert, frame_ms);
            if (net_game && view.npc_states[i].alert) {
                const auto* host_npc = net_npc(int(i));
                const auto shown = host_npc ? net_alerts.start(host_npc->id) : std::nullopt;
                if (shown) alert_clocks[i].start = frame_ms - (world_ms - *shown);
            }
        }
        // The orifice's light_jet (0x46b100): once, from the light show's start, on its level.
        std::vector<ObjectFlash> object_flashes;
        if (staff_show.playing && staff_show.level == level) object_flashes.push_back({ staff_show.orifice, d2d::rules::staff_show::kLightJet, staff_show.born });
        Unit player_look{};
        auto look_states = player_states(*scene, view);
        if (net_game)
            for (const int row : net_game->self_states) if (std::size_t(row) < scene->state_names.size()) look_states.emplace_back(scene->state_names[std::size_t(row)]);
        player_look.x = view.player.x; player_look.y = view.player.y;
        player_look.copies = rush_copies(view.player);
        player_look.jump = view.player.jump; player_look.jump_step = view.player.jump_step;
        player_look.effect = d2d::rules::fade_effect(true, scene->fades(look_states) ? 1 : 0, false);
        player_look.id = net_game ? net_game->self_id : std::uint32_t(hero.id);
        auto stacks = view.stacks;
        if (net_game)
            for (const auto& [seen_key, seen] : net_game->units)
                if (seen.type == 0 && seen.id == net_game->self_id) stacks = host_stacks(*scene, seen);
        dress(*scene, player_look, -1, look_states, &state_clock, { view.armor_pool, view.armor_max }, stacks);
        // Setfunc 7 (FUN_004d9090: Hurricane's) plays the prgsound of the state's skill (its stat 0x15e)
        // on the unit as it comes on; remfunc 4 (FUN_004d90f0) stops it as it goes (stop_owners).
        // Remfunc 4 alone stops it, so a state without one plays it unowned.
        const auto last_frame = std::exchange(state_loops, {});
        for (const int buff : view.buffs)
            if (const auto* skill = scene->skills.get(buff); skill && skill->prg_sound > 0)
                if (const auto state = scene->states.find(skill->aurastate); state != scene->states.end() && state->second.set_func == 7) {
                    const int owner = kStateLoop - buff;
                    state_loops.push_back(owner);
                    if (!std::ranges::contains(last_frame, owner))
                        cues.cue_on(d2d::game::unit_key(d2d::game::kSoundOnPlayer, hero.id), skill->prg_sound, frame_ms, view.player.x, view.player.y,
                                    state->second.rem_func == 4 ? owner : 0);
                }
        flash(*scene, player_look, view.one_shots);
        if (net_game)   // our own overhead text: the host sends it on our unit like another player's
            if (const auto own = net_said.find(net_game->self_id); own != net_said.end()) { player_look.says = own->second.string; player_look.said = own->second.text; }
        // A voice line's subtitle (languages 6, 7, 9: rules::voice_subtitle). FUN_0049f410 frees a unit's
        // old node for the new one, so a unit has a subtitle or a host message, whichever came last: each
        // erases the other where it is set (here, take_heard_sounds).
        std::erase_if(subtitles, [&](const auto& entry) { return frame_ms >= entry.second.until; });
        if (const auto own = subtitles.find(d2d::game::unit_key(d2d::game::kSoundOnPlayer, hero.id)); own != subtitles.end()) {
            player_look.says = own->second.string;
            player_look.said.clear();
        }
        for (auto& drawn : extra) {
            std::uint64_t key = 0;
            if (drawn.npc <= -4000 && std::size_t(-4000 - drawn.npc) < view.others.size())
                key = d2d::game::unit_key(d2d::game::kSoundOnPlayer, int(view.others[std::size_t(-4000 - drawn.npc)].id));
            else if (drawn.npc <= -10 && drawn.npc > -4000 && std::size_t(-10 - drawn.npc) < view.monsters.size())
                key = d2d::game::unit_key(d2d::game::kSoundOnMonster, int(view.monsters[std::size_t(-10 - drawn.npc)].id));
            if (const auto said = key ? subtitles.find(key) : subtitles.end(); said != subtitles.end()) { drawn.says = said->second.string; drawn.said.clear(); }
        }
        // A state gone plays its offsound once, where it was; one leaving the
        // view with its unit (the in_view box, 14 cells) hasn't ended.
        for (auto& [key, seen] : state_clock.seen)
            if (seen.last != frame_ms && !seen.off) {
                seen.off = true;
                if (key.second->off_sound > 0 && std::abs(seen.x - cam_x) < 13 && std::abs(seen.y - cam_y) < 13) state_clock.sounds.push_back({ key.second->off_sound, seen.x, seen.y });
            }
        for (const auto& sound : state_clock.sounds) cues.cue(sound.sound, frame_ms, sound.x, sound.y);
        state_clock.sounds.clear();
        const bool town = d2d::rules::level_ids::is_town(level->id);                       // TN/TW in town, NU/WL outside
        // A dead player has no DD composite: DT held on its last frame.
        const auto cls = std::max(character.character_class, 0);
        // The hero's composite by its unit's weapon class, off what it wears (FUN_0046e740 -> FUN_0064fa00).
        const auto class_in = [&](int drawn_mode) { return d2d::rules::draw_weapon_class(scene->rules, character.items, cls, drawn_mode); };
        if (pmode == kModeDD && !view.ghost) unit.mode_ms = frame_ms - (scene->composite(cls, kModeDT, view.gfx, class_in(kModeDT)).length_ms() - 1);
        int mode = view.ghost ? (unit.walking ? (town ? kModeTW : kModeWL) : town ? kModeTN : kModeNU)   // a ghost walks along, its body lies apart
                 : pmode == kModeDD ? kModeDT : pmode >= 0 ? pmode : unit.walking ? (run_on ? kModeRN : town ? kModeTW : kModeWL) : town ? kModeTN : kModeNU;
        std::uint32_t mode_ms = unit.mode_ms;
        float rate = pmode >= 0 && pmode != kModeDD ? view.prate : 1.f;
        // A walk, run or town walk plays at the walk's rate, not AnimData's (FUN_00623f50; the mode's
        // AnimData record, `composite`, as FUN_00620f00 keeps it at unit +0x50, its speed +0xc).
        // A disguise's walk is its monster's record (Scene::disguise_anim).
        if (pmode < 0 && !view.ghost && (mode == kModeWL || mode == kModeRN || mode == kModeTW)) {
            const auto* shown = scene->disguise_anim(look_states, mode);
            if (const auto& walk_anim = shown ? *shown : scene->composite(cls, mode, view.gfx, class_in(mode)); walk_anim.speed || walk_anim.cof_speed)
                rate = float(d2d::rules::moving_anim_rate_base(scene->move_anim_base(scene->disguise_of(look_states, mode), mode == kModeRN), view.walk_percent))
                     / float(walk_anim.speed ? walk_anim.speed : walk_anim.cof_speed);
        }
        // A stand plays at stat 69's % (FUN_00623f50's last branch): Fanaticism's quicker, a chill's slower.
        if (pmode < 0 && !view.ghost && (mode == kModeNU || mode == kModeTN)) rate = float(view.stance_rate) / 100.f;
        if (!view.seq.empty() && (attack_mode(pmode) || pmode == kModeSC)) { std::tie(mode, mode_ms) = view_seq(*scene, int(cls), character.items, view, frame_ms); rate = 1.f; }   // an SQ skill's frame
        // A get-hit as game.exe's client draws it (FUN_00463390, combat.md "Drawn frame"): its frame steps at the
        // get-hit rate (rules::get_hit_frame), once through and held, and the client's mode ends a tick before the
        // server's event. A knockback slide (drawn GH) keeps its stretch.
        if (pmode == kModeGH && !view.knocked && !view.ghost) {
            const auto* shown_hit = scene->disguise_anim(look_states, kModeGH);   // a wolf's GH record, as Fight::player_anim times it
            const auto& hit_anim = shown_hit ? *shown_hit : scene->composite(cls, kModeGH, view.gfx, class_in(kModeGH));
            const int frames = int(hit_anim.frames ? hit_anim.frames : hit_anim.cof_frames);
            const int hit_rate = d2d::rules::get_hit_rate(int(hit_anim.speed ? hit_anim.speed : hit_anim.cof_speed), view.fhr);
            const int frame = d2d::rules::player_get_hit_frame(frames, hit_rate, int((frame_ms - unit.mode_ms) / kTickMs), int((view.pmode_until - unit.mode_ms) / kTickMs));
            const std::uint32_t per_frame = std::max<std::uint32_t>(hit_anim.ms_per_frame(), 1);
            if (frame < 0) { mode = town ? kModeTN : kModeNU; mode_ms = view.pmode_until - kTickMs; }
            else mode_ms = frame_ms - std::uint32_t(frame) * per_frame - per_frame / 2;
            rate = 1.f;
        }
        player_look.anim = scene->disguise_anim(look_states, mode);   // a Druid's wolf or bear (FUN_00645270), else null: its class's own
        const auto light = frame_light(*scene, view, cam_x, cam_y, client_effects, event_ambient(), extra, &player_look, frame_ms, &hero_at,
                                       light_quality.frame(game_menu.value[3][2], wall_ms), said_npcs);   // LightQuality, the video menu's third row
        // A pad in the field shows no cursor. The highlight is the same PadPick the
        // press uses, by id. A screen point would let a sprite in front take it.
        int hover_x = held ? -1 : mouse.x, hover_y = held ? -1 : mouse.y;
        const bool pad_target = pad_playing && pad_field() && focus_id() == hero.id;
        const bool touch_target = (touch_shows_field_controls() || touch_beside()) && !view.dead && focus_id() == hero.id;   // no cursor either: a finger's targets light as a pad's
        if (pad_target || touch_target) hover_x = hover_y = -1;
        automap_frame();
        const bool touch_compact = touch_hides_classic_hud();
        const auto thumb_page = touch_page();                         // drawn by touch_pages_draw.cpp, over the rest
        const bool thumb_bag = thumb_page == touch::Page::Bag, on_page = thumb_page != touch::Page::None;
        const bool stash_shown = stash_open && !thumb_bag, cube_shown = cube_open && !thumb_bag;
        const bool pad_bar = pad_playing && skillbar.mode_on && (looting() || skillpad::tray_visible(skillbar.legend_on, skillbar.wheel_on, skillbar.picking));
        const bool pad_tips = pad_playing && (pad_screen() != kPadNone || gold_box);   // descriptions stay in one place (draw_pad_tips)
        auto belt_names = belt_key_names;
        if (pad_bar) {
            const auto name = [&](pad::Action action) -> std::string {
                const auto button = pad::button_of(pad_config.bindings, action);
                return looting() || button == pad::Bindings::kNone ? std::string{} : pad::glyph(button);
            };
            belt_names = { name(pad::Action::Belt1), name(pad::Action::Belt2), name(pad::Action::Belt3), name(pad::Action::Belt4) };
        }
        std::vector<HudHover> hud_hovers;   // the bars' hover texts, drawn after the mini-panel as FUN_00503000 does
        // The Transmute flash steps only while the Cube draws (FUN_0048edf0); the tint test reads the frame before the step.
        const bool flash_held = cube_open && transmute_flash.holds_tint();
        const int flash_frame = cube_open ? transmute_flash.frame_at(frame_ms) : -1;
        std::vector<GlobeText> globe_texts;   // the globes' texts, drawn after the level buttons as FUN_00498120 is
        KeptHover item_tip;                 // the inventory's / stash's / cube's hovered item, drawn as late
        SkillTreeTip tree_tip;              // and the skill tree's
        const std::function<void()> draw_tree = [&] {
            if (!tree_open || on_page) return;
            draw_skill_tree(framebuffer, *scene, int(kUiToSaveClass[ui_cls]), tree_tab, character.stats.skills, character.stats, d2d::game::attribute_totals(character), tip_env(),
                            skill_pressed, held ? -1 : mouse.x, held ? -1 : mouse.y, tree_right(), &tree_tip);
            if (scene->store_buttons.frames_per_direction() <= 11) return;
            const auto close = skill_tree_close(character.character_class, tree_tab, tree_right(), tree_bottom());
            const auto& frame = scene->store_buttons.frame(0, tree_close_down ? 11 : 10);
            // FUN_004ab530 supplies the cel's bottom-left; sprite offsets are not a new hit box.
            blit_sprite(framebuffer, frame, scene->act_pal.entries().empty() ? scene->pal : scene->act_pal,
                close.left, close.bottom - int(frame.height) + 1);
        };
        int holy_shield = 0;
        if (const auto skill = scene->skills.by_name.find("Holy Shield"); skill != scene->skills.by_name.end() && std::ranges::contains(view.buffs, skill->second))
            holy_shield = d2d::game::skill_level(*scene, character, skill->second, {});
        // The worn items' durability alerts (FUN_00497fe0) and the hands' ammunition
        // alerts (FUN_00497e00): not with the inventory (UI 1), a store (0xc) or
        // an NPC's item panel (0xe) up.
        // With the automap up, FUN_0047a560 (a player hostile to us: the
        // View's hostile_to_us, from the host's relations) moves them 0x2b lower.
        std::vector<d2d::rules::DurabilityIcon> durability_icons;
        std::vector<d2d::rules::AmmoIcon> ammo_icons;
        if (!inv_open && store.npc < 0 && !use_item.open()) {
            const auto worn_at = [&](int slot) -> const d2d::d2s::Item* {
                const auto worn = std::ranges::find_if(character.items, [&](const d2d::d2s::Item& item) {
                    return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot;
                });
                return worn != character.items.end() ? &*worn : nullptr;
            };
            std::array<d2d::rules::DurabilitySlot, 7> slots{};
            for (std::size_t index = 0; index < slots.size(); ++index)
                slots[index] = d2d::rules::durability_slot(scene->rules, worn_at(d2d::rules::kDurabilitySlots[index]));
            durability_icons = d2d::rules::durability_icons(slots, ui_width(), automap.open, hostile_to_us());
            const auto* right = worn_at(d2d::d2s::body_location::kRightArm);
            const auto* left = worn_at(d2d::d2s::body_location::kLeftArm);
            ammo_icons = d2d::rules::ammo_icons({ d2d::rules::ammo_hand(scene->rules, right, left), d2d::rules::ammo_hand(scene->rules, left, right) },
                                                d2d::rules::ammo_stacks(character.items), ui_width(), automap.open, hostile_to_us());
        }
        // For a thumb they stand beside its buttons (draw_touch_warnings), and the map's lines under those.
        touch_worn_out = touch_compact ? std::exchange(durability_icons, {}) : std::vector<d2d::rules::DurabilityIcon>{};
        touch_low_ammo = touch_compact ? std::exchange(ammo_icons, {}) : std::vector<d2d::rules::AmmoIcon>{};
        automap.first_line = 0x18;
        if (touch_compact) {
            const auto chat = touch::layout_boxes()[touch::kChat];
            automap.first_line = int(chat.y + chat.height) + (touch_low_ammo.empty() ? 20 : 56);
        }
        std::vector<std::uint32_t> npc_ids;                       // a joined game's: the host's ids
        if (net_game)
            for (std::size_t i = 0; i < view.level->npcs.size(); ++i) {
                const auto* host_npc = net_npc(int(i));
                npc_ids.push_back(host_npc ? host_npc->id : 0);
            }
        swing_doors(said_npcs, frame_ms);
        std::vector<std::string> object_names;
        for (std::size_t npc_index = 0; npc_index < view.level->npcs.size(); ++npc_index) object_names.push_back(object_name(npc_index));
        // The cursor's warp: its name (render_ingame), and its record lit while the cursor stays on it (world_view).
        WarpLabel warp_label;
        if (pad_target) {
            if (const PadPick pick = pad_action_pick(); pick.kind == PadPick::kWarp) warp_label = warp_label_of(pick.id, cam_x, cam_y);
        } else warp_label = warp_under_cursor(hover_x, hover_y, cam_x, cam_y);
        const auto* taken = warp_label.warp >= 0 && warp_taken_level == view.level && warp_label.warp == warp_taken ? &view.level->warps[std::size_t(warp_label.warp)] : nullptr;
        warp_label.kept = taken != nullptr;
        g_drawn.warp_glow = taken && taken->lit ? WarpGlow{ view.level, taken->room, taken->lvl_warp } : WarpGlow{};
        g_drawn.pad_marks.clear();
        g_drawn.broad_marks = touch_target;
        const auto* pad_lock = pad_target ? pad_locked(pad, focused().player) : nullptr;
        g_drawn.pad_lock = pad_lock ? std::optional(cursor_pick(-10, std::uint32_t(pad_lock->id))) : std::nullopt;
        const PadPick pad_foe = pad_target ? pad_attack_pick() : PadPick{};
        if (pad_target && !looting()) {
            if (pad_foe.kind == PadPick::kMonster) g_drawn.pad_marks.push_back(cursor_pick(-10, std::uint32_t(pad_foe.id)));
            const PadPick use = pad_action_pick();
            if (use.kind == PadPick::kItem) g_drawn.pad_marks.push_back(cursor_pick(-1000, std::uint32_t(use.id)));
            else if (use.kind == PadPick::kThing) g_drawn.pad_marks.push_back(cursor_pick(use.id, 0));
        }
        // A finger's: the foe the pressed skill, else the big button, goes at, and what the contextual button takes.
        const PadPick touch_foe = touch_target && !touch_beside() ? touch_foe_pick() : PadPick{};
        if (touch_target) {
            if (touch_foe.kind == PadPick::kMonster) g_drawn.pad_marks.push_back(cursor_pick(-10, std::uint32_t(touch_foe.id)));
            if (touch_interact_pick.kind == PadPick::kItem) g_drawn.pad_marks.push_back(cursor_pick(-1000, std::uint32_t(touch_interact_pick.id)));
            else if (touch_interact_pick.kind == PadPick::kThing) g_drawn.pad_marks.push_back(cursor_pick(touch_interact_pick.id, 0));
        }
        // A pad's play names the items at hand without a button; Show Items names them all.
        const bool all_names = !looting() && (alt_held || pad_show_items || touch_show_loot_labels() || function_held(keys::kShowItems));
        const bool near_names = (pad_target || (touch_target && touch_settings.names)) && !all_names && !looting();          // the wheel's own names are up
        g_drawn.name_scale = pad_target ? pad::text_scale(pad_config.text_size) : 1.f;
        g_drawn.names_some = near_names;
        g_drawn.named_items.clear();
        if (near_names) {
            constexpr float kNamedReach = 5.f;   // tiles
            for (const auto& item : view.ground)
                if (std::hypot(item.x - cam_x, item.y - cam_y) <= kNamedReach) g_drawn.named_items.push_back(std::uint32_t(item.id));
        }
        HeldMark mark;
        if (held && !gold_box && !thumb_bag) {
            const int save_cls = std::max(character.character_class, 0);
            mark = held_mark(*scene, character.items, *held, { inv_open, stash_open, cube_open, belt_up.shown, character.expansion },
                             touch_enabled ? touch_inv_layout() : scene->layouts().inv_layout[std::size_t(save_cls)],
                             d2d::game::wearer(*scene, save_cls, character.items, character.stats), d2d::game::required_level(*scene, *held, save_cls), mouse.x, mouse.y, held_cell);
        } else if (!held) held_cell = { -1, -1 };
        render_ingame(framebuffer, *scene, *view.level, ui_cls,
                      view.gfx,
                      character.name, character.hardcore,
                      cam_x, cam_y, mode,
                      unit.dir, frame_ms, hover_x, hover_y, said_npcs.empty() ? std::span<const UnitState>(view.npc_states) : std::span<const UnitState>(said_npcs),
                      inv_open && !thumb_bag ? &character.items : nullptr,
                      char_open && !on_page ? &character.stats : nullptr, &character.stats, &character.panel, mode_ms, &character.items,
                      &hovered_npc, stash_shown || cube_shown ? &character.items : nullptr, character.expansion, belt_up.shown,
                      cube_shown ? (transmute_down ? 2 : 1) : 0, touch_talks() ? nullptr : &npc_menu, &speech, &automap, thumb_bag ? nullptr : &store, stat_pressed,
                      nullptr, nullptr, nullptr, extra, rate, light.pal ? &light : nullptr, &rain,
                      !(pmode == kModeDD && !view.corpses.empty()),    // dead, the corpse lies there instead
                      &player_look, all_names || near_names,   // Alt, or a slot bound to Show Items
                      Hud{ view.poisoned, run_toggled(), run_down, character.header.weapon_set != 0, coop_hud_hidden() || touch_compact,
                          left_panel_open() && !on_page, (inv_open || tree_open) && !on_page, view.stamina_blue, view.stamina_shrine, std::move(belt_names), &character.header, frame_ms / 40, pad_bar, &hud_hovers, view.life_preview, view.mana_preview, life_text, mana_text, holy_shield, run_key_names, false, false, touch_compact, view.uninterruptable, pad_tips, &item_tip, panel_tohit_class, panel_behit_class, &durability_icons, &ammo_icons, &use_marks, warp_fade.alpha(frame_ms), &warp_label, &draw_tree, &globe_texts, gold_box.has_value(), flash_frame, flash_held, mark }, wide, { hero_x - cam_x, hero_y - cam_y }, view.ghost, alert_clocks, object_flashes, class_in(mode), npc_ids, object_names, unclickable_npcs);
        warp_taken_level = view.level;
        warp_taken = warp_label.shown ? warp_label.warp : -1;
        for (const auto& body : view.bodies)                       // local co-op: a body being raised
            if (body.raisers > 0 || body.raised > 0) {
                const auto feet = Perspective(ui_width()).at(body.x - cam_x, body.y - cam_y);
                draw_raise_aura(framebuffer, feet.x, feet.y, body.raised, frame_ms);
            }
        if (scene->store_buttons.frames_per_direction() > 11) {     // the close buttons, over their panels
            const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
            const auto lay = touch_enabled ? touch_inv_layout() : scene->layouts().inv_layout[std::size_t(std::max(character.character_class, 0))];
            if (inv_open && !thumb_bag) blit_at_anchor(framebuffer, scene->store_buttons.frame(0, inv_close_down ? 11 : 10), pal, lay.panel_x + 0x12, lay.panel_y + 416);
            if (char_open && !on_page) blit_at_anchor(framebuffer, scene->store_buttons.frame(0, char_close_down ? 11 : 10), pal, panel_dx() + 0x80, panel_dy() + 420);
            if (stash_shown && !cube_open) {
                const auto spot = d2d::client::stash_close(character.expansion, panel_dx(), panel_foot());
                blit_at_anchor(framebuffer, scene->store_buttons.frame(0, stash_close_down ? 11 : 10), pal, spot.left, spot.bottom);
            }
            if (cube_shown) {
                const auto spot = d2d::client::cube_close(panel_dx(), panel_foot());
                blit_at_anchor(framebuffer, scene->store_buttons.frame(0, cube_close_down ? 11 : 10), pal, spot.left, spot.bottom);
            }
        }
        // A level's "entering" art for 2 s after a change, none for the game's
        // first (FUN_00455510): its frames side by side, centred at W/2 - 1,
        // bottom at H/2 - 140, in text colour 1, red (FUN_00502680's shift); the Den's / the Tower's quest art while that
        // quest's open in this game (FUN_004b92e0: neither done nor closed).
        // 0x44dff0: the 2 s are up.
        if (level->id != entry_level) { entry_until = entry_level != 0 ? frame_ms + 2000 : 0; entry_level = level->id; }
        if (frame_ms < entry_until) {
            static constexpr std::array<std::pair<int, int>, 2> kQuestArt{ { { 8, 1 }, { 20, 5 } } };   // level, quest
            std::string path = scene->level_entry.contains(level->id) ? scene->level_entry.at(level->id) : std::string();
            for (const auto& [quest_level, quest] : kQuestArt)
                if (level->id == quest_level && scene->level_entry_quest.contains(quest_level)
                    && !(view.game_quests[std::size_t(quest)] >> 13 & 1) && !(view.game_quests[std::size_t(quest)] >> 15 & 1))
                    path = scene->level_entry_quest.at(quest_level);
            if (const auto art = scene->entry_art.find(path); art != scene->entry_art.end()) {
                const auto frames = art->second.frames_per_direction();
                int width = 0;
                for (std::uint32_t frame = 0; frame < frames; ++frame) width += int(art->second.frame(0, frame).width);
                const auto& pal = !scene->act_text_red.entries().empty() ? scene->act_text_red : scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
                for (std::uint32_t frame = 0; frame < frames; ++frame)
                    blit_at_anchor(framebuffer, art->second.frame(0, frame), pal, fb_width(framebuffer) / 2 - 1 - width / 2 + int(frame) * 0x100, ui_height() / 2 - 0x8c);
            }
        }
        if (touch_target) hovered_npc = pad_hover_npc(touch_foe.kind == PadPick::kMonster ? touch_foe : touch_interact_pick);
        if (pad_target) hovered_npc = pad_hover_npc(pad_foe.kind == PadPick::kMonster ? pad_foe : pad_action_pick());
        // FUN_00466de0 on the unit the cursor took: a door (IsDoor) not in mode 4 sends C->S 0x3d
        // at most each 500 ms (rules::door_hover_sends); the host switches it between ON and S3.
        if (hovered_npc >= 0 && std::size_t(hovered_npc) < level->npcs.size() && std::size_t(hovered_npc) < view.npc_states.size()
            && level->npcs[std::size_t(hovered_npc)].door) {
            const int shown_mode = d2d::game::mode_index(view.npc_states[std::size_t(hovered_npc)].mode);
            if (d2d::rules::door_hover_sends(true, shown_mode, frame_ms, door_hover_sent[{ level, hovered_npc }])) send(cmd::DoorHover{ hovered_npc });
        }
        if (const int hovered = hovered_monster(); hovered >= 0) {        // FUN_00466de0: the unit the cursor took,
            // picked this frame against this view (a later publish can refill the index)
            const int hover_class = view.monsters[std::size_t(hovered)].type;
            if (hover_class >= 0 && std::size_t(hover_class) < scene->monsters.types.size()) {
                const auto& type_info = scene->monsters.types[std::size_t(hover_class)];
                const bool npc = std::size_t(hover_class) < scene->mon_is_npc.size() && scene->mon_is_npc[std::size_t(hover_class)];
                if (!npc && type_info.align != 1 && type_info.is_att) {
                    panel_tohit_class = hover_class;
                    if (!type_info.inert) panel_behit_class = hover_class;
                }
            }
        }
        // FUN_00454880's panels: the left ones, the right ones (inventory, skill tree), and those that hide the bar.
        const bool left_up = left_page_open();
        const auto bar_span = d2d::rules::monster_bar_span(ui_width(), left_up, right_side_open(), store.npc >= 0 || stash_open || cube_open);
        // FUN_00452580's gate: no unique label with side-panel state 3 or an NPC talk open (FUN_004b3230).
        const bool talk_open = npc_menu.npc >= 0 || speech.npc >= 0 || store.npc >= 0;
        if (touch_death_shown() && touch::touch_interface_visible(touch_enabled, last_device))   // dark and red behind the words, as a question's screen
            (wide ? *wide : framebuffer).box(0, 0, (wide ? *wide : framebuffer).width(), ui_height(), { 26, 6, 4, 255 }, Share{ 3, 7, 10 });
        view_overlays(framebuffer, *scene, view, hovered_monster(), cam_x, cam_y, unit.x, unit.y, &light, bar_span,
                      d2d::rules::unique_label_made(view_state(), talk_open),
                      touch::touch_interface_visible(touch_enabled, last_device));
        if ((!coop_hud_hidden() || skillbar.picking) && (!touch_hides_classic_hud() || skillbar.picking != 0))
            skillbar.draw(framebuffer, held ? -1 : mouse.x, held ? -1 : mouse.y, tip_env());
        if (net_game && net_game->trade.state != 0 && !touch_barter().shown() && !touch_trade_ask().window.shown()) {
            std::vector<d2d::d2s::Item> theirs;
            for (const auto& [id, stocked] : net_game->store_items) {
                theirs.push_back(stocked);
                theirs.back().location = d2d::d2s::item_location::kStored;
                theirs.back().panel = 100;
            }
            const auto& trade = net_game->trade;
            draw_trade(framebuffer, *scene, trade.state, trade_partner(), character.name, theirs, trade.ours, trade.their_gold,
                       trade.our_gold, nullptr, held ? -1 : mouse.x, held ? -1 : mouse.y, nullptr, character.header.active_difficulty());
        }
        draw_portraits(framebuffer, left_panel_open());
        if (!touch_work().shown() && !touch_barter().shown()) use_item::draw(framebuffer, *scene, use_item, held ? &*held : nullptr, mouse.x, mouse.y, frame_ms, touch_enabled && last_device == touch::LastDevice::Touch);
        if (gold_box) draw_gold_box(framebuffer, *scene, *gold_box, frame_ms, mouse.x, mouse.y);
        draw_chat(framebuffer, left_panel_open(), right_side_open());
        if (quest_log_was_open && !quest_log.open) {    // shut by any means (FUN_00455ae0 → FUN_004a28d0)
            quest_log.open = true;
            quest_log_close(quest_log, quest_bits(), quest_state());
        }
        quest_log_was_open = quest_log.open;
        if (quest_log.open && !on_page && draw_quest_log(framebuffer, *scene, quest_log, quest_bits(), quest_state(), frame_ms, character.expansion, mouse.x, mouse.y))
            questdone_sound = true;                    // cursor_questdone
        for (const int quest : std::exchange(quest_log.watched, {})) send(cmd::QuestWatched{ quest });
        const int tree_panel_right = tree_right();
        if (tree_open && pad_playing && !skillbar.picking) {
            const int tree_class = std::max(character.character_class, 0);
            const int index = skill_at(*scene, tree_class, tree_tab, mouse.x, mouse.y, tree_panel_right);
            const auto& ids = scene->skills.class_ids[std::size_t(tree_class)];
            if (index >= 0 && std::size_t(index) < ids.size() && skill_known(character.name, ids[std::size_t(index)]))
                draw_prompt_plate(framebuffer, *scene, ui_width() / 2, ui_height() - 0x4c, pad::glyph(pad::Button::North) + " Assign to button");
        }
        if (waypoint.open && !on_page)
            draw_waypoints(framebuffer, *scene, waypoint, character.header, character.expansion, level->id, mouse.x, mouse.y);
        if (!touch_compact) {
            if (help_button_shown()) draw_help_button(framebuffer, *scene, with_keys(string_id(*scene, 0x1051), keys::kHelp), help_button_down);
            draw_level_buttons(framebuffer, *scene, level_buttons_now(), mouse.x, mouse.y);   // after the panels, as the frame's draw
            draw_quest_log_button(framebuffer, *scene, quest_log_button_now(), quest_log.button_down, mouse.x, mouse.y);
        }
        if (hostile_to_us() && !stash_open && store.npc < 0 && !message_log && !inv_open && !tree_open && !(net_game && net_game->trade.state > 2)
            && scene->hostile_pic.frames_per_direction() > 0) {
            auto [left, bottom] = d2d::rules::hostile_icon(ui_width(), automap.open);
            if (touch_compact) {                             // beside the worn gear's figure, clear of a thumb's buttons
                left = touch_warning_spot().first - 42 - (wide ? (fb_width(*wide) - ui_width()) / 2 : 0);
                bottom = 0x2d;
            }
            blit_half_at_anchor(framebuffer, scene->hostile_pic.frame(0, 0), scene->act_pal.entries().empty() ? scene->pal : scene->act_pal, left, bottom);
        }
        const bool left_open = mini_left();
        if (mini_shown() && !touch_compact) mini.draw(framebuffer, *scene, left_open, mini_right(), mouse.x, mouse.y, true);
        // A mini-panel button's tooltip (FUN_0047f490): string 0x1049 + its
        // action, then 0x1052 " (%s)" for each key bound to it, the second
        // slot first; FUN_00502280 at (x - 3, H - 0x32 - 0x1a). Menu has no key.
        if (int button_x = 0; mini_shown() && !touch_compact)
            if (const int kind = mini.hovered(left_open, mini_right(), mouse.x, mouse.y, button_x); kind >= 0) {
                static constexpr std::array<int, 7> kKeys = { keys::kCharacter, keys::kInventory, keys::kSkillTree, keys::kParty, keys::kAutomap, keys::kMessageLog, keys::kQuestLog };
                std::string tip = string_id(*scene, std::uint16_t(0x1049 + kind));
                if (kind < int(kKeys.size())) tip = with_keys(std::move(tip), kKeys[std::size_t(kind)]);
                const int bottom = ui_height() - 0x32 - 0x1a;
                draw_hover_text(framebuffer, *scene, { { std::move(tip), kTextWhite } }, button_x - 3, button_x - 3, bottom, bottom);
            }
        draw_globe_texts(framebuffer, *scene, globe_texts);   // FUN_00498120, after the buttons and the mini-panel, before FUN_00503000
        if (!pad_tips) draw_kept_hover(framebuffer, *scene, item_tip);   // over the panels' gold and close buttons and the stash (FUN_00503000)
        draw_skill_tree_tip(framebuffer, *scene, tree_tip);
        draw_hud_hovers(framebuffer, *scene, hud_hovers);
        if (game_menu.open) {
            const auto& whole = wide ? *wide : framebuffer;
            if (game_menu.by_touch) whole.darken(0, 0, whole.width(), ui_height(), 3, 10);   // its words are read over any ground
            game_menu.draw(framebuffer, *scene);
        }
        if (pad_playing) draw_pad_tabs(framebuffer);
        if (party.open && !on_page && (net_game || lan_game() || coop_hud_hidden() || !party_preview.empty() || pad_playing)) party.draw(framebuffer, *scene, party_rows(), party_own(), mouse.x, mouse.y);
        if (hireling.open && view.merc_sheet && !thumb_bag)
            hireling.draw(framebuffer, *scene, *view.merc_sheet, merc_label, character.merc_items, held, mouse.x, mouse.y, pad_playing ? &item_tip : nullptr);
        if (pad_playing) { draw_pad_menus(framebuffer); draw_pad_items(framebuffer, mouse, item_tip); }
        draw_pad_hint(framebuffer);
        if (scroll.open) scroll_sound = scroll.draw(framebuffer, *scene, now_ms) || scroll_sound;
        if (help.open && !touch_helping()) {
            help.draw(framebuffer, *scene, key_table);
            if (pad_playing) draw_pad_tabs(framebuffer);
        }
        if (controls.open && !controls.by_touch) controls.draw(framebuffer, *scene, wall_ms);
        // A joining pad's pick: down the left, clear of the action in the middle and of the portraits' column.
        const int spare = wide ? (fb_width(*wide) - ui_width()) / 2 : 0;
        const int roster_x = std::max(15, kCoopPortraitX + kCoopPortraitWidth + 8 - spare);
        int roster_top = 0x60;
        for (const auto& coop_player : coop)
            if (coop_player.roster) roster_top += draw_roster_at(framebuffer, *scene, *coop_player.roster, roster_x, roster_top, coop_player.colour) + 4;
    }

// Chat text wrapped as the edit box's (FUN_00502970, width `width`): FUN_0049e3a0
// calls it on the message after setting the font, as the edit box does.
auto ClientSession::wrap_chat(const std::string& text, int width) const -> std::vector<std::string> {
    const auto& font = scene->font_chat.line_height() > 0 ? scene->font_chat : scene->font;
    return d2d::font::wrap_edit_box(text, width, [&](char16_t code) {
        if (const auto* glyph = font.find(code)) return int(glyph->width);
        return 0;
    }, scene->language);
}

// A chat line (FUN_0049e3a0): it stays 10 s, wrapped to the screen's width
// - 70 (at most 6 lines); past 18 lines on screen the oldest message goes,
// one message an add, however many lines that leaves.
auto ClientSession::add_chat(const std::string& text, int colour, std::size_t gold) -> void {
    // The wrap writes each unit back as UTF-8 (a raw Latin-1 byte becomes two), so the
    // name's end is counted in units and found again in the wrapped first line.
    const std::size_t gold_units = d2d::tbl::unit_count(std::string_view(text).substr(0, gold));
    auto wrapped = wrap_chat(text, ui_width() - 70);
    wrapped.resize(std::min<std::size_t>(wrapped.size(), 6));
    if (!wrapped.empty()) gold = d2d::tbl::first_units(wrapped.front(), gold_units).size();
    const std::uint32_t message = chat_lines.empty() ? 0 : chat_lines.back().message + 1;
    for (auto& line : wrapped) {
        chat_lines.push_back({ std::move(line), now_ms + 10000, colour, gold, message });
        gold = 0;                                               // the name is on the first line
    }
    if (chat_lines.size() > 18) std::erase_if(chat_lines, [oldest = chat_lines.front().message](const ChatShown& line) { return line.message == oldest; });
}

// The chat lines (FUN_0049dc40): FontInGameChat (0xd), at x 15 (the
// right half's when only a left panel is open, FUN_0045ae90 2 (?)),
// baselines 20 + 15 a line, each on a dark box from x - 5, 14 up,
// 16 high, the text's width + 10 (FUN_0046efd0 colour 0, mode 1).
// The edit box (FUN_0047b720, UI\chat.cpp): a dark box at x 0x7f, y H - 0x67,
// W - 0xff wide, 0x2f high; the typed text wrapped to W - 0x109, white, at
// x 0x83 on baselines H - 0x58 + 15 a line, the first 3 lines only; the
// caret, string 0xd4c "_", after the last line drawn, on 500 ms and off
// 100 (FUN_0047b450). Colours 6 / 7 (black, tan) are drawn white.
auto ClientSession::draw_chat(const Canvas& framebuffer, bool left_open, bool right_open) const -> void {
    if (chat_lines.empty() && !chat_typing) return;
    const auto& font = scene->font_chat.line_height() > 0 ? scene->font_chat : scene->font;
    const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const int x = left_open && !right_open ? ui_width() / 2 + 15 : 15;
    int baseline = portraits_shown ? 0x5f : 20;   // below the portraits while UI 0x13 is up (FUN_004538d0(0x13), 0x49dc69)
    static constexpr std::array<std::array<std::uint8_t, 3>, 10> kRgb{ { { 255, 255, 255 }, { 255, 77, 77 }, { 0, 255, 0 }, { 105, 105, 255 }, { 199, 179, 119 },
                                                                          { 105, 105, 105 }, { 255, 255, 255 }, { 255, 255, 255 }, { 255, 168, 0 }, { 255, 255, 100 } } };
    auto darken = [&](int left, int top, int width, int height) {   // FUN_0046efd0 colour 0, mode 1
        framebuffer.darken(left, top, left + width, top + height, 1, 2);
    };
    auto line = [&](const std::string& text, int colour, std::size_t gold) {
        darken(x - 5, baseline - 14, font.measure(text) + 10, 16);
        const auto& rgb = kRgb[std::size_t(colour >= 0 && colour < 10 ? colour : 0)];
        const std::string name = text.substr(0, gold), rest = text.substr(name.size());
        const int top = baseline - font.line_height() + 1;
        if (!name.empty()) font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x, top, name, 199, 179, 119);
        font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x + font.measure(name), top, rest, rgb[0], rgb[1], rgb[2]);
        baseline += 15;
    };
    for (const auto& shown : chat_lines) line(shown.text, shown.colour, shown.gold);
    if (!chat_typing || touch_page() == touch::Page::Party || touch_quick_chat()) return;   // those have their own line
    const int screen_w = ui_width(), screen_h = ui_height();
    darken(0x7f, screen_h - 0x67, screen_w - 0xff, 0x2f);
    // FUN_00502970, width W - 0x109. A trailing space stays when it fits
    // and the next word does not (FUN_00526d30). Language ids 6, 8 and 9
    // (JPN, SIN, CHI: rows of the language table at 0x7303d8) break on that
    // function's other rule (wrap_edit_box's language_id): the install's
    // (FUN_00525150, Scene::language).
    const std::vector<std::string> lines = chat_typing->empty() ? std::vector<std::string>{ std::string{} }
        : d2d::font::wrap_edit_box(*chat_typing, screen_w - 0x109, [&](char16_t code) {
              if (const auto* glyph = font.find(code)) return int(glyph->width);
              return 0;
          }, scene->language);
    const auto shown = std::min<std::size_t>(lines.size(), 3);
    for (std::size_t i = 0; i < shown; ++i)
        font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, 0x83, screen_h - 0x58 + 15 * int(i) - font.line_height() + 1, lines[i], 255, 255, 255);
    if (caret_shown)
        font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, 0x83 + font.measure(lines[shown - 1]), screen_h - 0x58 + 15 * int(shown - 1) - font.line_height() + 1, "_", 255, 255, 255);
    if (now_ms - caret_turned > caret_period) {
        caret_turned = now_ms;
        caret_shown = !caret_shown;
        caret_period = caret_shown ? 500 : 100;
    }
}

// The field's pad prompt over the control panel: the button A is bound to,
// and what it does to the thing it hovers. A d2d extra: game.exe has no pad.
auto ClientSession::pad_action_pick() -> PadPick {
        const UnitState& unit = focused().player;
        return pad_pick(pad, unit, true, {}, false);
    }

auto ClientSession::pad_attack_pick() -> PadPick {
        const UnitState& unit = focused().player;
        int skill = pad.mark_skill;
        if (skill < 0) {                                          // nothing cast yet: the trigger's
            const auto sheet = skill_sheets.find(sheet_key(focused().character.name));
            skill = sheet == skill_sheets.end() ? 0 : std::max(sheet->second.trigger(false), 0);
        }
        if (skill == 0 || !skill_known(focused().character.name, skill))
            return pad_pick(pad, unit, false, pad_aim(0, pad_steering(pad), focused().character.name));
        const auto target = resolve_skill(pad, skill, 0, 0, false, &unit, focused().character.name);
        if (target.unit < 0) return {};
        return { PadPick::kMonster, target.unit, target.x, target.y };
    }

auto ClientSession::pad_hover_npc(const PadPick& pick) const -> int {
        if (pick.kind == PadPick::kMonster) {
            for (std::size_t index = 0; index < view.monsters.size(); ++index)
                if (view.monsters[index].id == pick.id) return -10 - int(index);
        } else if (pick.kind == PadPick::kItem) {
            for (std::size_t index = 0; index < view.ground.size(); ++index)
                if (view.ground[index].id == pick.id) return -1000 - int(index);
        } else if (pick.kind == PadPick::kThing) return pick.id;
        return -1;
    }

// An event message's line (FUN_0049eb10, by +1; the strings by id), or
// "" for one d2d doesn't show. The party's (7, FUN_0049e8f0) name the
// player of +3; a death (6) names the killer by +7: 0 a player (the
// second name), 1 a monster (MonStats NameStr of +3; a SuperUnique's,
// +0x18 its row, when set), 2 an object: Objects.txt row +3 (FUN_00640e90),
// 0xb 0xc98 "an Exploding Barrel", any other its Name's string (the row's
// +0x40, FUN_00524e20 of the Name key at load; LAB_0049f170), both with
// 0xe3f. game.exe halts on a row past the table; d2d says " was slain.".
// A key with no string shows the key (game.exe: 0x524ac0's "-not xlated").
// 0xb formats 0x69b with an empty string (0x49f246..0x49f27e; 1.14d's
// English 0x69b is 33 spaces). 0xf (realm going down, 0xe43) and 0x11
// (SOJs sold, 0x2afc) format their string with +3 (FUN_005269d0's %d /
// %u); 0x12 is 0x2afd as is (its eclipse, quake and sound: update.cpp's
// event loop).
// A party line (0x5a event 7, FUN_0049e8f0): `sub` 1..11 by its table, naming `who`; "" else.
auto ClientSession::party_text(int sub, const std::string& who) const -> std::string {
    static constexpr std::array<std::uint16_t, 11> kParty{ 0x277a, 0x277b, 0xfba, 0xfbb, 0xfbc, 0xfbd, 0xfbe, 0xfbf, 0xfc0, 0x277c, 0x277d };
    if (sub < 1 || sub > 11 || who.empty()) return {};
    auto line = string_id(*scene, kParty[std::size_t(sub - 1)]);
    if (sub <= 2 || sub >= 10) {                              // "%s permits you to loot his corpse."
        if (const auto spot = line.find("%s"); spot != std::string::npos) line.replace(spot, 2, who);
        return line;
    }
    return sub == 8 ? line + who : who + line;                // "You are now allied with " / " has left your party."
}

auto ClientSession::event_text(const NetGame::Event& event) const -> std::string {
    auto text = [&](std::uint16_t id) { return string_id(*scene, id); };
    auto format = [](std::string pattern, std::initializer_list<std::string> values) {
        for (const auto& value : values)
            if (const auto found = pattern.find("%s"); found != std::string::npos) pattern.replace(found, 2, value);
        return pattern;
    };
    switch (event.event) {
    case 0: return event.name + text(0xe37);                   // " dropped due to timeout."
    case 1: return event.name + text(0xe38);
    case 2:                                                    // joined (not us)
        if (event.name == character.name) return {};
        return event.second.empty() ? format(text(0xe39), { event.name }) : format(text(0xe3b), { event.name, event.second });
    case 3: return event.second.empty() ? format(text(0xe3a), { event.name }) : format(text(0xe3c), { event.name, event.second });
    case 4: return event.name + text(0xe3d);                   // " is not in the game."
    case 5: return event.name + text(0xe3e);
    case 6: {
        std::string killer;
        std::uint16_t slain_by = 0xe3f;                              // " was slain by "
        if (event.sub == 0 && !event.second.empty()) { killer = event.second; slain_by = 0xe40; }
        else if (event.sub == 1 && event.second.empty() && event.argument < scene->monsters.types.size()) {
            const auto& key = scene->monsters.types[event.argument].name_key;
            const auto found = lookup_string(*scene, key);
            killer = found ? u16_to_utf8(*found) : key;
        } else if (event.sub == 1 && !event.second.empty() && event.second_id < scene->superuniques.size()) {
            killer = scene->superuniques[event.second_id].name;
            slain_by = 0xe40;
        } else if (event.sub == 2 && world.game_data && world.game_data->builder) {
            const auto& builder = *world.game_data->builder;
            if (const auto row = builder.obj_row.find(std::to_string(event.argument)); row != builder.obj_row.end()) {
                if (event.argument == 0xb) killer = text(0xc98);
                else {
                    const std::string key(builder.objects.get(row->second, "Name"));
                    const auto found = lookup_string(*scene, key);
                    killer = found ? u16_to_utf8(*found) : key;
                }
            }
        }
        return killer.empty() ? event.name + text(0xe41) : event.name + text(slain_by) + killer;
    }
    case 7: {
        std::string who;
        if (net_game)
            if (const auto found = net_game->units.find(std::uint64_t(event.argument)); found != net_game->units.end()) who = found->second.name;
        return party_text(event.sub, who);
    }
    case 8: return event.name + text(0xfcc);                   // " is busy"
    case 9: return text(0xfcf);
    case 0xa: return event.name.empty() ? text(0x1027) : event.name + text(0x1026);
    case 0xb: return format(text(0x69b), { std::string{} });
    case 0xd: return event.name + text(0xe44);
    case 0xf:
    case 0x11: {                                               // the first %d / %u takes +3, %% is one %
        const auto pattern = text(event.event == 0xf ? 0xe43 : 0x2afc);
        std::string line;
        bool numbered = false;
        for (std::size_t at = 0; at < pattern.size(); ++at) {
            if (pattern[at] != '%' || at + 1 >= pattern.size()) { line += pattern[at]; continue; }
            const char spec = pattern[++at];
            if (spec == '%') line += '%';
            else if ((spec == 'd' || spec == 'u') && !numbered) {
                line += spec == 'd' ? std::to_string(std::int32_t(event.argument)) : std::to_string(event.argument);
                numbered = true;
            }
        }
        return line;
    }
    case 0x10: return text(0x2a38);
    case 0x12: return text(0x2afd);
    default: return {};
    }
}

namespace {

// A portrait's bar: `percent` of `width` filled `rgb`, the rest black.
void fill_bar(const Canvas& framebuffer, int x, int top, int width, int height, int percent, const std::array<std::uint8_t, 3>& rgb) {
    const int filled = x + std::clamp(percent, 0, 100) * width / 100;
    framebuffer.box(x, top, filled, top + height, { rgb[0], rgb[1], rgb[2], 0xFF });
    framebuffer.box(filled, top, x + width, top + height, {});
}

// FUN_00493a00's: green, from under 50 % yellow, under 25 % red.
std::array<std::uint8_t, 3> life_colour(int life) {
    return life < 25 ? std::array<std::uint8_t, 3>{ 0xff, 0, 0 } : life < 50 ? std::array<std::uint8_t, 3>{ 0xc0, 0xc0, 0 } : std::array<std::uint8_t, 3>{ 0, 0x80, 0 };
}

}  // namespace

// The portraits (FUN_00494020): each other player in our party
// (FUN_00493b50), the merc (FUN_00493ce0), then the pets by PetType.txt row
// (icon type 1 FUN_00493e10, 2 FUN_00493eb0, 3 FUN_00493f80), left to right
// from x 15, 0x38 apart: the icon with its bottom at y 0x3c (a player's
// Hireables\<Class>Icon; a merc's / pet's the PetType micon of its MonStats
// class, else baseicon, FUN_00493240), a life bar above it (FUN_00493a00:
// x .. x + 0x2e, y 0xe .. 0x13, filled life % of the way, green (0, 0x80,
// 0) / from under 50 % (0xc0, 0xc0, 0) / under 25 % red, the rest black;
// icon type 2 only for one with drawhp), icon type 2's count in Font6 at
// (x + 8, baseline 0x37), and the name (the player's, the merc's, the
// PetType name) in Font6, cut to 0x42 px, centred on x + 0x16, its baseline
// at y 0x48 and 0x52 by turns (FUN_00492fa0). None while a left panel is
// open (FUN_0045ae90 2 / 3 (?)).
// The bars are mode 5 (as is); Z (Show Portraits, DAT_007beecc) hides them.
// The first portraits of an expansion game, the hint armed (FUN_004939b0):
// the Hireling screen opens once (UI 0x24; with no merc it shuts again, the
// hint spent all the same) and d2d.cfg's popup_hireling (game.exe: the
// registry's PopupHireling) is 1.
// A joined game's summons are the host's: its pet list (0x7a), ours by owner.
// Their bar is the list node's life (FUN_00493a00 with the PetType row as
// its flag, nonzero: FUN_00479080, +0x1c), 100 from 0x7a and then 0x7f's
// with +1 0 (FUN_00479010, NetGame::Pet::life); 0 draws no bar, over 99 a
// full one.
auto ClientSession::draw_portraits(const Canvas& framebuffer, bool left_open) -> void {
    portraits_shown = false;
    merc_portrait_x = -1;                                             // none to hover or drop on until drawn
    if (portraits_hidden || coop_hud_hidden()) { merc_hovered = false; merc_hover_at = 0; return; }   // local co-op's: draw_coop_portraits
    // Under a left panel (FUN_0045ae90 2 / 3) FUN_00494020 draws none, but
    // UI 0x13 stays up (FUN_00493340: any portrait to show), so the chat
    // still sits below them (portraits_shown).
    if (left_open) { merc_hovered = false; merc_hover_at = 0; }
    // UI 0x13 is up with any pet of ours, one with no icon too, or another in our party (FUN_00478f70, FUN_0047a2c0).
    portraits_shown = net_game ? std::ranges::any_of(net_game->pets, [&](const auto& pet) { return pet.owner == net_game->self_id; }) : view.merc || !view.pets.empty();
    const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto& font = scene->font_tiny.line_height() > 0 ? scene->font_tiny : scene->font;
    int x = 15, name_y = 0x48;
    // Each icon at draw mode 1 (FUN_004f6480: half over what's there); the
    // merc's at mode 7 while hovered (its table untraced, lighting.md: drawn as is).
    const auto portrait = [&](const d2d::dc6::Sprite* icon, int life, std::string name, int count, bool lit = false) {
        portraits_shown = true;
        if (left_open) return;
        if (icon && icon->total_frames() > 0) {
            const auto& frame = icon->frame(0, 0);
            framebuffer.picture(frame, pal, x, 0x3c - int(frame.height) + 1, lit ? kOver : kHalf);
        }
        if (life >= 0) fill_bar(framebuffer, x, 0xe, 0x2e, 5, std::clamp(life, 0, 100), life_colour(std::clamp(life, 0, 100)));
        if (count > 0) {
            auto text = std::to_string(count);
            while (!text.empty() && font.measure(text) > 0x2e) text.pop_back();
            font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, x + 8, 0x37 - font.line_height() + 1, text);
        }
        while (!name.empty() && font.measure(name) > 0x42) d2d::tbl::pop_unit(name);   // whole units of the UTF-8 name; 0x493b00
        font.draw(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, std::max(x + 0x16 - font.measure(name) / 2, 0), name_y - font.line_height() + 1, name);
        name_y = name_y == 0x48 ? 0x52 : 0x48;
        x += 0x38;
    };
    if (net_game)                                                     // the roster's: a member out of sight keeps theirs
        for (const auto* record : net_game->roster.portraits(net_game->self_id))
            portrait(&scene->class_icons[std::size_t(record->cls)], party_portrait_life(record->life), record->name, 0);
    if (lan_game() && view.party >= 0)                                // a LAN game's: the host's roster (its 0x7f life %)
        for (const auto& row : view.roster)
            if (row.party == view.party && row.cls >= 0 && row.cls <= 6) portrait(&scene->class_icons[std::size_t(row.cls)], party_portrait_life(row.life), row.name, 0);
    const auto& game_data = *world.game_data;
    const auto icon_of = [&](const GameData::PetType& type, int monster_class) {
        for (std::size_t i = 0; i < type.class_icons.size(); ++i)
            if (type.class_icons[i].first == monster_class && !type.class_icons[i].second.empty()) return scene->hireable_icon(type.class_icons[i].second);
        return scene->hireable_icon(type.base_icon);
    };
    const auto gone = [](std::string_view mode) { return mode == "DT" || mode == "DD"; };
    if (view.merc && !gone(view.merc->mode))
        if (const auto* type = game_data.pet_type("hireable")) {
            if (!left_open) { merc_portrait_x = x; merc_portrait_y = name_y; }
            portrait(icon_of(*type, view.merc_sheet ? view.merc_sheet->cls : -1),
                     view.merc_sheet ? int(std::int64_t(view.merc_sheet->life) * 100 / std::max(view.merc_sheet->max_life, 1)) : -1, merc_label, 0, merc_hovered);
        }
    for (const auto& type : game_data.pet_types) {
        if (type.icon_type < 1 || type.icon_type > 3) continue;
        const View::Pet* first = nullptr;
        int count = 0;
        if (!net_game)                                                // a joined game's: the host's list only
            for (const auto& pet : view.pets)
                if (pet.pettype == type.type && !gone(pet.mode)) { if (!first) first = &pet; ++count; }
        int first_class = first ? first->npc.hc_idx : -1, first_life = first ? first->life : -1;
        if (net_game) {
            const auto row = int(&type - game_data.pet_types.data());
            for (const auto& pet : net_game->pets) {                 // FUN_00478ee0: the nodes of this row and owner
                if (pet.owner != net_game->self_id || pet.pettype != row) continue;
                if (count++ == 0) { first_class = pet.cls; first_life = pet.life == 0 ? -1 : std::min(pet.life, 100); }
            }
        }
        if (count == 0) continue;
        auto name = lookup_string(*scene, std::string_view(type.name));
        portrait(icon_of(type, first_class), type.icon_type != 2 || (count == 1 && type.draw_life) ? first_life : -1,
                 name ? u16_to_utf8(*name) : std::string{}, type.icon_type == 2 ? count : 0);
    }
    if (hireling_hint && character.expansion && !hireling.open) {
        hireling_hint = false;
        hireling.open = true;
        if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { "popup_hireling", "1" } })) d2d::log::warn("d2d.cfg: popup_hireling not saved");
    }
    // The merc's hint (FUN_00494020's tail): 0x58a3 "Right-click to Open
    // Inventory (%s)" with the Hireling key (FUN_0046a530: action 0x36), 0xf9e
    // "\n", 0x58a2 "Drop Potion on Portrait to Heal"; FUN_00502280 at
    // (x, y + 0x24), last line on top.
    if (merc_hovered && merc_portrait_x >= 0) {
        auto key = keys::key_of(key_table, keys::kHireling, 1);
        if (key == keys::kNone) key = keys::key_of(key_table, keys::kHireling, 0);
        const auto id = keys::name_id(key);
        const std::string key_name = key == keys::kNone ? std::string{} : id ? string_id(*scene, id) : std::string(1, char(key & 0xff));
        auto open = string_id(*scene, 0x58a3);
        if (const auto spot = open.find("%s"); spot != std::string::npos) open.replace(spot, 2, key_name);
        draw_hover_text(framebuffer, *scene, { { string_id(*scene, 0x58a2), kTextWhite }, { std::move(open), kTextWhite } }, merc_portrait_x, merc_portrait_x,
                        merc_portrait_y + 0x24, merc_portrait_y + 0x24);
    }
}

// Local co-op's portraits (d2d's own): every player, the first first, one
// under the other down the frame's left edge (widescreen's spare width when
// there is some, clear of the 800x600 UI), each a life and a mana bar, the
// class icon and the name in the seat's colour. Room to their right for
// more. Under a left panel (no spare width) they don't show.
auto ClientSession::draw_coop_portraits(const Canvas& framebuffer, bool left_open) -> void {
    if (!coop_hud_hidden() || portraits_hidden) return;
    const int frame_w = fb_width(framebuffer), spare = (frame_w - ui_width()) / 2;
    if (left_open && spare < kCoopPortraitX + kCoopPortraitWidth) return;
    using namespace d2d::d2s;
    const auto percent = [](const Stats& stats, int now, int most) {
        return int(std::clamp<std::int64_t>(stats.fixed(now) * 100 / std::max<std::int64_t>(stats.fixed(most), 1), 0, 100));
    };
    const auto& pal = scene->act_pal.entries().empty() ? scene->pal : scene->act_pal;
    const auto& font = scene->font_tiny.line_height() > 0 ? scene->font_tiny : scene->font;
    constexpr int kBarWidth = 0x2e;
    const int x = kCoopPortraitX, bar_x = x + (kCoopPortraitWidth - kBarWidth) / 2;
    int top = 8;
    for (const auto& member : world.players) {
        const int cls = int(member->character.header.cls);
        if (cls < 0 || cls > 6) continue;
        const auto& stats = member->character.stats;
        const int life = percent(stats, kLife, kMaxLife);
        fill_bar(framebuffer, bar_x, top, kBarWidth, 5, life, life_colour(life));
        fill_bar(framebuffer, bar_x, top + 6, kBarWidth, 3, percent(stats, kMana, kMaxMana), { 0x20, 0x40, 0xe0 });
        int below = top + 12;
        if (const auto& icon = scene->class_icons[std::size_t(cls)]; icon.total_frames() > 0) {
            const auto& frame = icon.frame(0, 0);
            blit_sprite(framebuffer, frame, pal, x + (kCoopPortraitWidth - int(frame.width)) / 2, below);
            below += int(frame.height);
        }
        const auto seat = std::ranges::find(coop, member->id, &CoopPlayer::id);
        const auto& colour = kSeatColours[std::size_t(std::clamp(seat == coop.end() ? lead_colour : seat->colour, 0, 3))];
        std::string name = member->character.name;
        while (!name.empty() && font.measure(name) > kCoopPortraitWidth) name.pop_back();
        font.draw_tinted(framebuffer, std::uint32_t(frame_w), std::uint32_t(ui_height()), pal, x + (kCoopPortraitWidth - font.measure(name)) / 2, below + 2, name, colour[0], colour[1], colour[2]);
        top = below + 2 + font.line_height() + 10;
    }
}

}  // namespace d2d::client
