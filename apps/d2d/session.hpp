// SPDX-License-Identifier: GPL-3.0-or-later
// The client's end of a game, in town or out (multiplayer.md's GameSession / PlayerSession
// are the server's): the in-game character's state (position, walking, panels, NPC menus,
// store, merc, ...) and one frame of play — input, movement, NPCs, then the render.
#pragma once

#include "audio/audio.hpp"
#include "common.hpp"
#include "frontend/roster.hpp"
#include "input/gamepad_map.hpp"
#include "input/hold_confirm.hpp"
#include "input/loot_chooser.hpp"
#include "input/pad_hints.hpp"
#include "input/pad_hold.hpp"
#include "input/pad_items.hpp"
#include "input/pad_snap.hpp"
#include "input/stick_gait.hpp"
#include "input/teleport_aim.hpp"
#include "input/touch/bag.hpp"
#include "input/touch/barter.hpp"
#include "input/touch/controls.hpp"
#include "input/touch/effects.hpp"
#include "input/touch/fade.hpp"
#include "input/touch/feel.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/gestures.hpp"
#include "input/touch/help.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/menus.hpp"
#include "input/touch/pages.hpp"
#include "input/touch/potions.hpp"
#include "input/touch/settings.hpp"
#include "input/touch/skill_list.hpp"
#include "input/touch/strip.hpp"
#include "input/touch/tap.hpp"
#include "input/touch/trade.hpp"
#include "input/touch/ui_sound.hpp"
#include "input/touch/walk_goal.hpp"
#include "items/equip_choice.hpp"
#include "items/item_use.hpp"
#include "items/use_item.hpp"
#include "netgame.hpp"
#include "panels/automap_reveal.hpp"
#include "panels/belt_popup.hpp"
#include "panels/controls.hpp"
#include "panels/gamemenu.hpp"
#include "panels/help.hpp"
#include "panels/hireling.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "panels/scroll.hpp"
#include "panels/store.hpp"
#include "panels/store_selection.hpp"
#include "platform.hpp"
#include "render/ground_arrival.hpp"
#include "render/tile_blit.hpp"
#include "render/unit_slide.hpp"
#include "render/world_view.hpp"
#include "scene.hpp"
#include "session/host_leap.hpp"
#include "session/host_shows.hpp"
#include "session/lan_ignore.hpp"
#include "session/lan_recovery.hpp"
#include "session/unit_filing.hpp"
#include "session/waypoint_lit.hpp"
#include "skills/bar.hpp"
#include "skills/dispatch.hpp"
#include "skills/pad.hpp"
#include "skills/point_plan.hpp"
#include "ui.hpp"

#include <ambient_dip.hpp>
#include <ammo_alert.hpp>
#include <births.hpp>
#include <chat_history.hpp>
#include <client/missiles.hpp>
#include <client/sparks.hpp>
#include <critters.hpp>
#include <d2s_items.hpp>
#include <durability_alert.hpp>
#include <flight.hpp>
#include <game_clock.hpp>
#include <hire.hpp>
#include <hotkey.hpp>
#include <lan.hpp>
#include <light.hpp>
#include <loading_screen.hpp>
#include <npc_alert.hpp>
#include <outdoor.hpp>
#include <overlays.hpp>
#include <panel_view.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <transmute_flash.hpp>
#include <use_marks.hpp>
#include <vendor.hpp>
#include <warp_fade.hpp>
#include <weather.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// The hovered monster's name on its life bar (FUN_00503000's hover box: the name + 8 wide, its life share dark red,
// the rest dimmed), its bottom 0x22, in the middle of `span` (rules::monster_bar_box), its label lines under it.
// `unique_label` false (FUN_00452580's gate, rules::unique_label_made): the plain Demon / Undead + DescStr label.
void draw_monster_bar(const Canvas& framebuffer, const Scene& scene, const Monster& monster, std::array<int, 2> span, bool unique_label);

// The client's drawing of what the World told it (View): the ground
// items, fires, the merc, pets, missiles and monsters near (cx, cy) as
// units the world draws by depth (npc -2 the merc, -3 pets, -10 - i
// monster i of the View, -1000 - i ground item i).
//
// A unit's states' look (Scene::StateInfo) onto it: the colour shift of
// the one with the highest colorpri, each one's overlays while it lasts,
// its cast overlay once from when the client first saw it (StateClock).
// Overlay lights are stamped by frame_light. These overlay kinds don't
// use LoopWaitTime (FUN_00470c30: only kind 6 waits). With a clock, an
// aura state's overlay1 / 2 show one state's at a time (kind 8,
// rules::aura_overlays_tick, states.md "Rotating overlays").
struct StateClock {
    // `wait`: how long its overlay1 / 2 wait for its castoverlay to end; `cast`: that plays (FUN_004d9920).
    struct Seen { std::uint32_t start = 0, last = 0; float x = 0, y = 0; bool off = false, cast = true; std::uint32_t wait = 0; };
    std::map<std::pair<int, const GameData::StateInfo*>, Seen> seen;   // by (unit key, state)
    std::uint32_t now = 0;
    struct Sound { int sound; float x, y; };
    std::vector<Sound> sounds;             // its states' onsound as they come (ClientSession::frame plays them, and the offsounds)
    struct Auras { std::vector<d2d::rules::AuraOverlay> list; std::uint32_t ticked = 0, since = 0; };   // since: when the unit was first seen
    std::map<int, Auras> auras;            // a unit's kind-8 overlays (row: overlay1 0, overlay2 1), by unit key
    // Bone / Cyclone Armor's layers (States setfunc 6 / 8), by (unit key, state row): staged as the pool changes.
    struct Armor { d2d::rules::ArmorOverlays layers; int pool = -1, max = 0; std::uint32_t ticked = 0, last = 0; };
    std::map<std::pair<int, int>, Armor> armors;
    // Setfunc 16's rows now shown and since when (a kind 3 overlay starts as it is added), by (unit key, state row).
    struct Stacked { std::array<int, 2> rows{ -1, -1 }; std::array<std::uint32_t, 2> since{}; };
    std::map<std::pair<int, int>, Stacked> stacked;
    std::map<int, d2d::rules::Flight> flights;                // a vulture's, by monster id
    std::map<int, std::uint32_t> splats;                      // when Duriel's death burst, by monster id
    struct Load { const GameData::MissileInfo* ball = nullptr; std::uint32_t since = 0, fired = 0; bool attacks = false; d2d::rules::Rng seed; };
    std::map<int, Load> loads;                                // a catapult's ball, by monster id
};
void vulture_look(Unit& unit, const Monster& monster, StateClock& clk);
bool duriel_splat(const Scene& scene, Unit& unit, const Monster& monster, std::uint32_t frame_ms, StateClock& clk);   // true once it's on
void catapult_load(const Scene& scene, const Level& level, Unit& unit, const Monster& monster, std::uint32_t fires_ms, StateClock& clk);
// A Bone / Cyclone Armor state's layers on the unit (FUN_004d8b90 / FUN_004d8e60 as the pool changes, FUN_00470c30
// ticks, rules::ArmorOverlays); true when it drew them. `armor`: the unit's pool and its max (256ths), -1 none.
inline bool dress_armor(const Scene& scene, Unit& unit, int key, const GameData::StateInfo& state, std::pair<int, int> armor, StateClock& clk) {
    if ((state.set_func != 6 && state.set_func != 8) || armor.first < 0) return false;
    const auto timing = [&](int row) {
        if (row < 0 || std::size_t(row) >= scene.overlay_timing.size()) return d2d::rules::OverlayTiming{};
        const auto& [frames, rate, one_of_n] = scene.overlay_timing[std::size_t(row)];
        return d2d::rules::OverlayTiming{ frames, rate, one_of_n };
    };
    auto [found, fresh] = clk.armors.try_emplace({ key, state.row }, StateClock::Armor{ {}, -1, 0, clk.now, clk.now });
    auto& armor_state = found->second;
    if (!fresh && clk.now - armor_state.last > 200) armor_state = { {}, -1, 0, clk.now, clk.now };   // gone a while: a new state list, tier 0
    armor_state.last = clk.now;
    for (; clk.now - armor_state.ticked >= 40; armor_state.ticked += 40) armor_state.layers.tick(timing);
    if (armor.first != armor_state.pool || armor.second != armor_state.max) {
        armor_state.layers.stage(state.set_func == 6, state.rows, armor.first, armor.second, timing);
        armor_state.pool = armor.first; armor_state.max = armor.second;
    }
    for (const auto& node : armor_state.layers.nodes) {
        const auto* info = node.row >= 0 && std::size_t(node.row) < scene.overlay_rows.size() ? scene.overlay_rows[std::size_t(node.row)] : nullptr;
        if (!info) continue;                                   // the delays' "null" rows draw nothing
        const int rate = std::max(timing(node.row).rate, 1);
        const int ticks = ((node.counter >> 8) * 16 + rate - 1) / rate;   // the frame the counter is on (overlay_frame)
        unit.overs.push_back({ info, clk.now - std::uint32_t(ticks) * 40, false });
    }
    return true;
}
// Each state's start, sound and castoverlay, as it comes on: the cast row first, its overlay1 / 2 as it
// ends (FUN_004d9920, rules::state_cast_row, rules::overlay_once_ms); an aura state after another casts none.
inline void see_states(const Scene& scene, const Unit& unit, int key, std::span<const std::string_view> names, StateClock& clk) {
    for (const auto name : names) {
        const auto found = scene.states.find(std::string(name));
        if (name.empty() || found == scene.states.end()) continue;
        const auto& state = found->second;
        auto [seen, fresh] = clk.seen.try_emplace({ key, &state }, StateClock::Seen{ clk.now, clk.now });
        const bool again = !fresh && clk.now - seen->second.last > 200;   // gone a while: a new one
        if (again) seen->second.start = clk.now;
        if (fresh || again) {
            const bool other_aura = std::ranges::any_of(names, [&](std::string_view with) {
                const auto other = scene.states.find(std::string(with));
                if (with == name || other == scene.states.end() || !other->second.aura) return false;
                const auto earlier = clk.seen.find({ key, &other->second });
                return earlier != clk.seen.end() && clk.now - earlier->second.last <= 200;
            });
            const int row = d2d::rules::state_cast_row(state.rows, state.aura, other_aura);
            const bool timed = row >= 0 && std::size_t(row) < scene.overlay_timing.size();
            seen->second.cast = row >= 0;
            seen->second.wait = timed ? d2d::rules::overlay_once_ms(scene.overlay_timing[std::size_t(row)][1], scene.overlay_timing[std::size_t(row)][0]) : 0;
        }
        if (seen->second.start == clk.now && state.on_sound > 0) clk.sounds.push_back({ state.on_sound, unit.x, unit.y });
        seen->second.last = clk.now;
        seen->second.x = unit.x; seen->second.y = unit.y; seen->second.off = false;
    }
}
// A Maul or Feral Rage state's front and back overlay by its charges (FUN_004d9480, rules::stacked_overlay_rows);
// each loops from when its row came on.
inline void dress_stacks(const Scene& scene, Unit& unit, int key, const GameData::StateInfo& state, View::Stacks stacks, std::uint32_t start, StateClock* clk) {
    const auto rows = d2d::rules::stacked_overlay_rows(state.rows, stacks.count, stacks.max);
    auto* held = clk ? &clk->stacked[{ key, state.row }] : nullptr;
    for (std::size_t run = 0; run < rows.size(); ++run) {
        const int row = rows[run];
        if (held && held->rows[run] != row) { held->rows[run] = row; held->since[run] = clk->now; }
        if (row >= 0 && std::size_t(row) < scene.overlay_rows.size() && scene.overlay_rows[std::size_t(row)])
            unit.overs.push_back({ scene.overlay_rows[std::size_t(row)], held ? held->since[run] : start, false });
    }
}
// The unit's state overlays and colour shift by its states' names; `clk` times those that play once or wait.
inline void dress(const Scene& scene, Unit& unit, int key, std::span<const std::string_view> names, StateClock* clk, std::pair<int, int> armor = { -1, 0 }, View::Stacks stacks = {}) {
    StateClock::Auras* auras = nullptr;
    if (clk) see_states(scene, unit, key, names, *clk);
    if (clk) {
        auto [found, fresh] = clk->auras.try_emplace(key, StateClock::Auras{ {}, clk->now, clk->now });
        auras = &found->second;
        std::vector<const GameData::StateInfo*> active;
        for (const auto name : names)
            if (const auto state = scene.states.find(std::string(name)); !name.empty() && state != scene.states.end() && state->second.aura) active.push_back(&state->second);
        // The ticks since the last call run on the overlays already there; a state come on since joins now.
        for (; clk->now - auras->ticked >= 40; auras->ticked += 40)
            d2d::rules::aura_overlays_tick(auras->list, [&](int row) { return std::ranges::contains(active, row, &GameData::StateInfo::row); });
        for (const auto* state : active) {
            const auto& since = clk->seen.at({ key, state });
            if (clk->now - since.start < since.wait) continue;   // still casting
            for (int row = 0; row < 2; ++row)   // FUN_004d9920: overlay1, then overlay2, each at the head
                if (state->over[std::size_t(row)] && std::ranges::none_of(auras->list, [&](const auto& made) { return made.state == state->row && made.row == row; }))
                    d2d::rules::aura_overlay_made(auras->list, { .state = state->row, .row = row });
        }
    }
    int pri = -1;
    for (const auto name : names) {
        const auto found = scene.states.find(std::string(name));
        if (name.empty() || found == scene.states.end()) continue;
        const auto& state = found->second;
        // colorshift counts from 1: "blue" (108) is table 107, blue; 108
        // is purple. "red" (100) → 99 red, "poison" (104) → 103 green.
        if (state.shift >= 1 && state.shift <= 111 && state.pri > pri && scene.colour_shifts.size() >= 111 * 256) {   // 0x4d97f0
            pri = state.pri;
            unit.shift = scene.colour_shifts.data() + (state.shift - 1) * 256;
        }
        const StateClock::Seen since = clk ? clk->seen.at({ key, &state }) : StateClock::Seen{};
        if (clk && dress_armor(scene, unit, key, state, armor, *clk)) continue;
        if (state.set_func == 16) { dress_stacks(scene, unit, key, state, stacks, since.start, clk); continue; }
        for (std::size_t row = 0; row < state.over.size(); ++row) {
            const bool kind8 = auras && state.aura && row < 2;   // shown only while its state's turn
            const bool casting = clk && row < 2 && clk->now - since.start < since.wait;
            if (state.over[row] && !casting && (!kind8 || std::ranges::any_of(auras->list, [&](const auto& made) { return made.state == state.row && made.row == int(row) && made.shown; })))
                unit.overs.push_back({ state.over[row], since.start + (row < 2 ? since.wait : 0), false });
        }
        if (state.cast && since.cast) unit.overs.push_back({ state.cast, since.start, true });
    }
}
// The unit's one-shot overlays (rules::OneShots: Overlay.txt rows), each
// played once from its start, together.
inline void flash(const Scene& scene, Unit& unit, const d2d::rules::OneShots& shots) {
    for (const auto& shot : shots)
        if (shot.row >= 0 && std::size_t(shot.row) < scene.overlay_rows.size() && scene.overlay_rows[std::size_t(shot.row)])
            unit.overs.push_back({ scene.overlay_rows[std::size_t(shot.row)], shot.start, true });
}
// Its birth's overlay and motion (rules::monster_birth), from when it was first seen: after dress.
inline void born_look(const Scene& scene, Unit& unit, int key, int row, const StateClock& clk) {
    const auto* birth = d2d::rules::monster_birth(row);
    const auto seen = birth ? clk.auras.find(key) : clk.auras.end();
    if (seen == clk.auras.end()) return;
    const std::uint32_t since = seen->second.since;
    const auto over = [&](int overlay, std::uint32_t start, bool once) {
        if (overlay >= 0 && std::size_t(overlay) < scene.overlay_rows.size() && scene.overlay_rows[std::size_t(overlay)])
            unit.overs.push_back({ scene.overlay_rows[std::size_t(overlay)], start, once });
    };
    over(birth->overlay, since, !birth->loops);
    if (birth->then >= 0 && std::size_t(birth->overlay) < scene.overlay_rows.size() && scene.overlay_rows[std::size_t(birth->overlay)]) {
        const auto& first = *scene.overlay_rows[std::size_t(birth->overlay)];
        over(birth->then, since + d2d::rules::overlay_once_ms(first.rate, first.frames), false);
    }
    unit.missile_motion.position = birth->place;
    unit.missile_motion.velocity[2] = birth->rise;
    unit.missile_motion.limit[2] = birth->rise_to;
    unit.missile_motion.until_over = birth->until_over;
    unit.motion_since = since;
}

// The states on a monster and on the player, by States.txt name.
inline std::vector<std::string_view> monster_states(const Scene& scene, const Monster& monster, std::uint32_t now, int player_aura = 0) {
    std::vector<std::string_view> out;
    if (!monster.alive()) return out;
    if (now < monster.poison_until) out.push_back("poison");
    if (now < monster.chill_until) out.push_back("cold");
    if (now < monster.stun_until) out.push_back("stunned");
    for (const auto& effect : monster.curse_and_states())
        if (effect.skill >= 0 && now < effect.until)
            if (const auto* skill = scene.skills.get(effect.skill)) out.push_back(skill->auratarget);
    if (monster.aura > 0)
        if (const auto* skill = scene.skills.get(monster.aura)) out.push_back(skill->aurastate);
    if (monster.in_aura && player_aura > 0)
        if (const auto* skill = scene.skills.get(player_aura)) out.push_back(skill->auratarget);
    out.insert(out.end(), monster.host_states.begin(), monster.host_states.end());
    if (monster.looks & 1) out.push_back("blue");                    // states 0x5a / 0x5b from its thinks
    if (monster.looks & 2) out.push_back("red");
    return out;
}
inline std::vector<std::string_view> player_states(const Scene& scene, const View& view) {
    std::vector<std::string_view> out;
    if (view.poisoned) out.push_back("poison");
    if (view.chilled) out.push_back("cold");
    if (view.stunned) out.push_back("stunned");
    if (const auto* skill = scene.skills.get(view.curse)) out.push_back(skill->auratarget);   // a monster's curse: its auratargetstate
    for (const int buff : view.buffs) if (const auto* skill = scene.skills.get(buff)) out.push_back(skill->aurastate);
    // Its own aura's state and those of the auras it stands in (the merc's, a totem's: View::aura_states).
    if (!view.aura_states.empty()) out.insert(out.end(), view.aura_states.begin(), view.aura_states.end());
    else if (view.aura > 0) if (const auto* skill = scene.skills.get(view.aura)) out.push_back(skill->aurastate);
    if (const auto state = d2d::rules::shrine_state(view.boost_code); !state.empty()) out.push_back(state);   // its overlays
    return out;
}
// A joined game's Maul or Feral Rage charges on a player's unit (FUN_004d9480): its state list's stat 0xa9 and the
// skill's calc2 at the list's level (stats 0x15e / 0x15f).
inline View::Stacks host_stacks(const Scene& scene, const NetGame::Unit& unit) {
    for (const auto& [row, held] : unit.charged_states) {
        if (row < 0 || std::size_t(row) >= scene.state_names.size()) continue;
        const auto state = scene.states.find(scene.state_names[std::size_t(row)]);
        const auto* skill = scene.skills.get(held.skill);
        if (skill && state != scene.states.end() && state->second.set_func == 16)
            return { held.charges, d2d::rules::eval_calc(scene.skills, skill->calc[1], {}, skill->id, held.level) };
    }
    return {};
}
constexpr std::uint32_t kPortalOpenMs = 15 * 40 * 256 / 200;
// Whether either hand's skill takes a pet of ours / of our party (Skills.txt TargetPet, TargetAlly).
struct TargetHands { bool pet = false, ally = false; std::vector<std::uint32_t> party{}; };   // party: whose pets `ally` takes
class TouchPainter;                                 // session/touch_paint.hpp
[[nodiscard]] bool lands_there(const d2d::rules::Skill& skill);
[[nodiscard]] bool placed_skill(const d2d::rules::Skill& skill);   // a pad's hold places it on the ground
void view_units(const Scene& scene, const View& view, float camera_x, float camera_y, const std::string* merc_label, std::vector<Unit>& out,
                std::span<const View::Shot> effects = {}, std::uint32_t now_ms = 0, const std::string* corpse_name = nullptr, int cls = 0,
                StateClock* clk = nullptr, const TargetHands& target_hands = {});
// Show Items' walk (FUN_004c0810) over view_units' ground items (npc -1000
// - their View::ground index): the near list of the room holding (x, y)
// cells in order (game::automap_rooms, FUN_00619790), each room's items
// newest first (FUN_0064c2c0 adds a unit at its room's head). Sets each
// one's Unit::label_rank; one in no near room keeps -1.
// Within a room, by `arrival` (by View::ground index; client::GroundArrival), the last arrived first.
void rank_ground_labels(const GameData& game_data, const Level& level, float x, float y, std::span<Unit> units, std::span<const std::uint32_t> arrival);
// Over the world: the hovered (else attacked) monster's life bar in `bar_span` (rules::monster_bar_span; empty:
// none), the death message. `unique_label`: draw_monster_bar's. `own_button`: a finger's, in place of "Press ESC to continue".
void view_overlays(const Canvas& framebuffer, const Scene& scene, const View& view, int hovered,
                   float camera_x, float camera_y, float hero_x, float hero_y, const Lighting* light, std::array<int, 2> bar_span,
                   bool unique_label, bool own_button = false);
// An SQ skill's frame now, in `items`' weapon class: the mode and when it started, as Fight::seq_view.
std::pair<int, std::uint32_t> view_seq(const Scene& scene, int cls, const std::vector<d2d::d2s::Item>& items, const View& view, std::uint32_t now_ms);

// The client (docs/design/multiplayer.md): input, panels, camera,
// drawing and sound, over a World (world.hpp) it sends commands to. The
// references below are the World's, for the code that reads them.
// The frame's light (FUN_00475800): the grid round the player at the
// level's own light or the day's, then each light stamped. Positions in
// eighths of a subtile (a cell is 40).
// A light's radius moves toward a new one 8 eighths (a subtile) a frame
// (FUN_004755a0: +0x18 toward +0x1c); a new light starts at its first
// radius (FUN_00474160; an overlay's InitRadius).
// `quality`: Light Quality (rules::LightQuality, FUN_00475780), ClientSession::light_quality's.
// `player_at`: where the player stands when it isn't the camera's point (local co-op's camera).
// `npcs`: the NPC and object states drawn (ClientSession::drawn_waypoints), empty for the View's.
Lighting frame_light(const Scene& scene, const View& view, float cam_x, float cam_y, std::span<const View::Shot> effects = {}, int ambient = -1,
                     std::span<const Unit> units = {}, const Unit* player_look = nullptr, std::uint32_t now = 0,
                     const std::pair<float, float>* player_at = nullptr, int quality = 2, std::span<const UnitState> npcs = {});

struct ClientSession {
    const Scene* scene = nullptr;
    CharCreateUI& character;                      // the in-game character (save, items, stats)
    World world;                           // the game server's side (in-process: single player)
    const Level* level = nullptr;          // where the character is (the View's): the town, the Blood Moor, the Den of Evil
    d2d::rules::Rng rng{ 0x7f4a7c15u };    // the client's own rolls (which gossip, sound variations)
    Cues cues{ scene };                    // the world's sounds the View brought, due to play
    // The World's state by name, for the devctl verbs (admin and tests, on
    // the server's side); the client itself reads only `view`.
    World::Player& hero = *world.players[0];   // this client's player
    UnitState& player = hero.player;
    std::vector<UnitState>& npc_states = world.npc_states;
    std::optional<Monster>& merc = hero.merc;
    Loot& loot = world.loot;
    Fight& fight = world.fight;
    float& target_x = hero.target_x;
    float& target_y = hero.target_y;
    LocalTransport net;                    // the commands to the World, as their wire form (single player)
    View view;                             // what the World told the client after its last tick
    ViewEncoder view_enc;                  // the host's memory of what this client was sent
    std::unique_ptr<NetGame> net_game;     // --join: a game on a game.exe host (its other players and monsters)
    std::unordered_map<std::uint32_t, Monster> net_monsters;
    struct HostMissile {
        d2d::game::Missile missile;
        std::optional<std::uint64_t> target;
        std::uint32_t stepped = 0;
    };
    std::vector<HostMissile> net_missiles;
    std::unique_ptr<client::HostShows> net_shows;   // from another player's first cast
    struct NetLeap { client::HostLeap flight; std::span<const d2d::rules::SeqFrame> rows; int skill = -1; float host_x = 0, host_y = 0; };   // host_*: where the host had it, act subtiles
    std::unordered_map<std::uint64_t, NetLeap> net_leaps;   // by unit key (type << 32 | id)
    const d2d::game::Level* net_missile_level = nullptr;
    struct ShownMode { int mode = -1; std::uint32_t skill_ms = 0, since = 0; };   // since: world ms
    std::unordered_map<std::uint32_t, ShownMode> net_other_modes;   // another player's mode, by unit id   // the host's monsters as d2d draws them, by unit id
    int net_attack = -1, net_attack_type = 1, net_attack_skill = 0;   // the host unit being attacked (type 0 player, 1 monster), with what
    client::GroundArrival ground_arrival;                    // the ground items' order in the client's room lists
    const d2d::game::Level* ground_arrival_level = nullptr;  // the level it's for
    client::UnitFiling unit_filing;                          // the players' and monsters' order in them (the searches')
    const d2d::game::Level* unit_filing_level = nullptr;
    // The client's own skill delay for its player (0x7a04fc, FUN_004c6680 at 0x4c68b8): set at its do to the clock plus
    // min(delay, 12) frames; FUN_004d9fc0 turns a status 0 into 8 before then. World ms; net_seen_delay is the
    // World's Hero::skill_delay last seen, so a do that set it is caught once.
    std::uint32_t net_skill_guard = 0, net_seen_delay = 0;
    int net_warp_sent = -1;                                  // the warp whose 0x13 went to the host
    int net_pick = -1;                                       // the host item being walked to, to pick up
    std::uint32_t net_cursor = 0;                            // the host's id for the item in our hand
    std::uint32_t net_object_panel = 0;                      // the host's unit for our open object item panel (S->C 0x58 UI 0)
    bool net_items_checked = false;                          // the once-a-game item match logged
    std::size_t net_store_shown = 0;                         // the host stock count the store last showed
    std::uint32_t net_waypoint_object = 0, net_waypoint_ms = 0;   // a waypoint we operated: its id, when
    int net_waypoint_level = -1, net_waypoint_tries = 0;                              // ... the level asked for once its menu's open (0x63), -1 none
    std::uint32_t net_drift_ms = 0;                          // since when d2d's player has been far from the host's (0: not)
    std::uint32_t net_follow_ms = 0;                         // when the host was last told where our walk is
    bool inv_close_down = false, char_close_down = false, tree_close_down = false;   // the inventory's / character panel's close button held
    bool stash_close_down = false;                           // the stash's close button held (0x7bce38)
    bool cube_close_down = false;                            // the Cube's close button held (0x7bce40)
    bool right_hold = false;                                 // the right press reached the field: its hold casts (0x7a0654, FUN_0044c180 / FUN_0044c2c0)
    int click_target = -1;                                   // the monster a field press of either button took, for held frames (0x7a6a94; hand_hold.hpp)
    bool hold_interact = false;                              // the left press sent an Interact: the hold walks no more till it's done (LAB_00462b1d)
    std::uint32_t warp_click_until = 0;                      // a warp's click is refused till then (0x7a04c8, FUN_00461dc0)
    std::uint32_t held_walk_tick = 0;                        // the tick the last ground move went (0x7a5268, FUN_004623c0)
    int entry_level = 0;                                     // the level whose "entering" art last started (0: the game's first)
    std::uint32_t entry_until = 0;                           // shown till then (2 s from a level change)
    bool net_clicked_walk = false;                           // this walk went to the host as a click (its target): no follow-ups
    std::uint32_t net_clicked_ms = 0;                        // when, steady ms (World starts the walk a tick later)
    // An act change's load (S->C 0x05 to 0x04): the client builds the act, drawing the loading screen
    // (FUN_0044e100 -> FUN_004565e0), and runs no game frame (0x7a061c clear: FUN_0044efa0 skips
    // FUN_00481600). d2d's act is built: one frame of it drawn, and no input from the mouse, pad or touch
    // at the next input stage.
    d2d::rules::ActLoad act_load;
    // The fade from black after a warp in the same act (FUN_004654c0 -> FUN_004dbfe0, drawn by FUN_004dc000).
    d2d::rules::WarpFade warp_fade;
    int net_interact_pending = -1;                           // a level NPC whose host unit we wait for before its 0x13
    int net_trade_pending = -1;                              // the host NPC being walked to for a trade
    // Its C->S 0x38: kind 1 trade, 2 gamble, 0 travel (the extra: the handler's
    // level, 0x28 Warriv's east and Meshif's west, 0x4b Meshif's east, 1 Warriv's west).
    int net_trade_kind = 1, net_trade_extra = 0;             // 0 travel, 1 trade, 2 gamble, -1 a talk alone (0x2f, no 0x38)
    bool net_trade_asked = false;                            // its 0x59 + 0x13 went out, NPC info awaited
    int net_operate_type = 2;                                // the host unit being walked to (0x13 once there): 2 object, 0 our corpse
    std::uint32_t net_operate = 0, net_operate_ms = 0;       // ... its id, when
    bool net_operate_moves = false;                          // ... a warp or portal: it takes us to another area
    float net_warp_x = 0, net_warp_y = 0;                    // ... a warp: its mouth (act subtiles), the host's player walked there first
    int net_warp_to = -1;                                    // the level the host's warp takes us to (its 0x15 lands us there)
    auto add_chat(const std::string& text, int colour = 0, std::size_t gold = 0) -> void;
    auto draw_portraits(const Canvas& framebuffer, bool left_open) -> void;
    auto draw_coop_portraits(const Canvas& framebuffer, bool left_open) -> void;
    static constexpr int kCoopPortraitX = 6, kCoopPortraitWidth = 0x42;   // the column, from the frame's left edge
    struct Said { std::uint16_t string = 0; std::uint32_t until = 0; std::string text; };   // `text`: a player's own, when `string` is 0
    std::map<std::uint64_t, Said> net_said;                 // the host's overhead messages by unit key (0x26 type 5)
    std::map<std::uint64_t, Said> subtitles;                // voice lines' string ids by game::unit_key (rules::voice_subtitle)
    auto take_heard_sounds(Audio& audio, std::uint32_t frame_ms) -> void;
    bool portraits_shown = false;                           // last frame drew party portraits (the chat moves down)
    int merc_portrait_x = -1, merc_portrait_y = 0;          // where last frame drew the merc's (DAT_007beed4 / beed8), -1 none
    std::uint32_t merc_hover_at = 0;                        // since when the cursor's been on it (DAT_007beee8), 0 not
    bool merc_hovered = false;                              // 700 ms on it with nothing in hand: drawn mode 7, its hint shown
    // The warp the cursor took last frame (its level and Level::warps index; -1 none): its record is lit
    // (FUN_00466de0 -> FUN_0061ac50) while the cursor stays on it, back (FUN_0061ac90) when it leaves.
    const Level* warp_taken_level = nullptr;
    int warp_taken = -1;
    auto warp_under_cursor(int hover_x, int hover_y, float view_x, float view_y) const -> WarpLabel;
    auto warp_label_of(int warp_index, float view_x, float view_y) const -> WarpLabel;
    auto warp_text(int destination) const -> std::string;
    auto object_name(std::size_t npc_index) const -> std::string;   // as its state has it, "" its own Name
    auto event_text(const NetGame::Event& event) const -> std::string;
    auto party_text(int sub, const std::string& who) const -> std::string;
    auto draw_chat(const Canvas& framebuffer, bool left_open, bool right_open) const -> void;
    auto wrap_chat(const std::string& text, int width) const -> std::vector<std::string>;
    std::optional<std::string> chat_typing;                 // a chat message, being typed (Enter)
    d2d::rules::ChatHistory chat_history;                   // this game's last lines sent: Up and Down while typing
    // Its caret (FUN_0047b450): drawn while shown; a draw past its period
    // since the last turn turns it, shown 500 ms, hidden 100 (0x713000 /
    // 0x713004, from 500 and shown; the clock only moves while it's drawn).
    mutable std::uint32_t caret_turned = 0, caret_period = 500;
    mutable bool caret_shown = true;
    std::string typed;                                      // this frame's typed text (SDL text input)
    struct ChatShown { std::string text; std::uint32_t until = 0; int colour = 0; std::size_t gold = 0; std::uint32_t message = 0; };   // gold: that many letters first in gold (a speaker's name); message: which add_chat made it
    std::vector<ChatShown> chat_lines;                      // the top-left chat lines, oldest first
    std::optional<GoldBox> gold_box;                        // the gold box up (store.hpp): drop, offer, deposit or withdraw
    int net_operate_waypoint = -1;                           // ... a waypoint: then 0x49 to this level
    std::uint32_t net_moving_until = 0;                      // such a 0x13 went: no following walks till the host moves us (0x15) or then
    std::uint32_t net_trade_ms = 0, frame_now = 0;           // when it began; walk()'s frame time for send()
    std::unordered_map<std::uint32_t, Loot::GroundItem> net_ground;   // the host's ground items as drawn, labels made once
    int talking_sent = -1;                 // the NPC last reported as talked to (cmd::Chat)
    int talking_for = -1;                  // the player whose talk that was (local co-op: the screen's then)
    std::uint32_t net_chat_npc = 0;   // a joined game: the host NPC our talk is open with (0x2f sent, 0x30 due), 0 none
    d2d::rules::NpcAlertBoard net_alerts;   // a joined game: the NPCs the host ballooned (0x8a) and when, until a talk opens
    NetGame::NpcQuest net_early_quest;    // the host's quest lines that came before d2d's menu opened
    std::uint32_t net_early_ms = 0;   // when net_early_quest came (world ms)
    bool press_on_ui = false;              // the held left button was pressed on the UI
    std::uint32_t world_ms = 0;            // the World's clock: when it last ticked
    d2d::rules::GameClock clock;           // the session's: within a tick of world_ms
    std::uint32_t wall_ms = 0, wall_last_ms = 0;   // the wall's this frame and last, for what runs regardless
    float prev_x = 0, prev_y = 0;          // the player a tick before: the camera slides between the two
    d2d::rules::ScreenShake shake;
    d2d::rules::Rng shake_rng{ 666 };  // d2d seed; random offsets are not oracle-checked
    std::vector<d2d::rules::QuestQuake> quest_quakes;
    // The other units a tick before (monsters, other players, the merc, pets,
    // missiles), by slide key (unit_slide.hpp): drawn sliding between there
    // and where the last tick put them, as the player.
    SlideFrom slide_from;
    float cam_x = 0, cam_y = 0;            // where the camera is this frame
    float party_x = 0, party_y = 0;        // local co-op: the camera's eased point, toward the party's middle
    std::uint32_t party_ms = 0;            // when it last eased
    // A gamepad playing a hero in the field (no cursor): the left stick walks
    // towards a screen direction (unit length), walking or running as the run
    // toggle says; `attack` / `attack_down` / `alt` are its buttons, which
    // hit what is in reach. The first player's is set each frame by main,
    // the other co-op players' by coop_pad.
    struct PadMove { float x = 0, y = 0; bool active = false, attack = false, attack_down = false, alt = false; bool aim = false; float aim_x = 0, aim_y = 0, aim_magnitude = 0; float tilt = 1; };
    struct PadPlayer {
        PadMove move;
        TeleportAim teleport;
        pad::StickGait gait;                      // a slight tilt walks with the run toggle on
        bool walking = false;                     // last frame's stick walk, to send a fresh walk once
        bool stands = false;                      // the stick is pushed at what the hero can't pass: no walk is sent
        touch::LastWalk last_walk;                // the way a thumb's walk went
        float face_x = 0.707f, face_y = 0.707f;   // the facing the pad last pointed (world, south at first)
        int target = -1;                          // the monster the held button stays on
        std::uint32_t target_ms = 0;              // when a skill button was last down: `target` is let go a while after
        int locked = -1;                          // the monster its target lock is on (drive_pad_lock)
        bool lock_held = false, flick_ready = false;   // Interact's button held near a foe; the stick has been let go since the lock moved
        std::uint32_t lock_ms = 0;                // when that hold began
        std::optional<Command> early;             // a tapped spell pressed while the hero was still at something: sent as that ends
        std::uint32_t early_ms = 0;
        int mark_skill = -1;                      // the skill last aimed at a foe, -1 none yet: whose target is lit
        skillpad::HoldSet slot_hold;              // the set a held skill button started on
        skillpad::TriggerHold trigger_hold;       // the set RT started on
        skillpad::Going going;                    // the skill one press keeps up (pad::Config::held_skills)
        bool names_on = false, names_down = false;   // and Show Items' names
        int aura_return = 0;                      // the non-aura right skill to restore when an aura toggles off
        std::array<bool, skillpad::kSlots + 1> used_hold{};  // a press used an object: don't replace its queued walk with an attack
        int wants_panel = -1;                     // an assigned panel action, consumed by this seat
        bool wants_menus = false;                 // this pad's Start asked for the last panel
    };
    LootChooser loot_chooser;
    bool open_loot_chooser(const PadPlayer& player_pad, const UnitState& unit, bool for_touch);
    void touch_loot(const touch::LootPick& pick, bool slid);
    // Chosen on the wheel and still to fetch, the next one last.
    std::vector<int> touch_takes;
    std::uint32_t touch_takes_until = 0;
    int touch_takes_now = -1;
    void touch_take_all();
    void drive_touch_takes();             // touch's list: the row tapped
    // The items `player_pad`'s Interact could reach, a pad's best first.
    [[nodiscard]] std::vector<LootChoice> loot_choices(const PadPlayer& player_pad, const UnitState& unit, bool for_touch) const;
    [[nodiscard]] bool looting() const { return loot_chooser.open && !loot_chooser.touch; }   // the pad's loot wheel is up
    [[nodiscard]] bool bag_takes(int ground_id) const;   // the item would find room: the bag, the belt, a stack, or worn
    void draw_loot_wheel(const Canvas& framebuffer) const;
    void loot_pad_event(const pad::Actions& actions);
    void draw_loot(const Canvas& framebuffer);
    void draw_touch_loot(const TouchPainter& paint) const;
    PadPlayer pad;                                // the first player's
    using Send = std::function<void(const Command&)>;
    // The pad's walk and its buttons for the hero at `unit` (`field`: no
    // panel or menu is up), the commands out through `out`.
    void pad_walk(PadPlayer& player_pad, const UnitState& unit, bool running, bool dead, bool field, const Send& out, bool by_thumb = false);
    // The wasd_move toggle's walk for the screen's player this frame (`field`: the keys are free to
    // walk; `other_walks`: the stick or the mouse walks now, so letting go sends no stop).
    void key_walk_frame(bool field, bool other_walks, const Send& out);
    [[nodiscard]] bool run_toggled() const { return view.running || pad.gait.eased || touch_player.gait.eased; }   // the toggle, whatever the stick's tilt does
    void toggle_run();
    struct PadPick { enum Kind { kNone, kMonster, kItem, kThing, kWarp } kind = kNone; int id = -1; float x = 0, y = 0; };
    PadPick contextual_pick;
    static constexpr int kWarpThings = -5000;        // usable_things: warp `i` is kWarpThings - i
    [[nodiscard]] std::vector<pad::Candidate> usable_things() const;
    std::string skill_note;                          // why the last pad press didn't go, shown until skill_note_until
    std::uint32_t skill_note_until = 0;
    [[nodiscard]] auto refusal(int skill) const -> std::string;   // "" when it can go
    [[nodiscard]] PadPick pad_pick(const PadPlayer& player_pad, const UnitState& unit, bool uses, const pad::Aim& aim = {}, bool monsters = true) const;
    // The pad's reach for `skill`: a ranged one's (it fires a missile, srvmissile, or its Skills.txt
    // range is "range") locks on across the screen, the nearest any way round unless the stick
    // (`steering`) points it; a swing's is in reach in the facing.
    [[nodiscard]] pad::Aim pad_aim(int skill, bool steering, std::string_view name) const;
    bool pad_playing = false;                     // the pad was the last input: the bottom bar shows the bound skills (main sets it)
    bool pad_a_edge = false, pad_a_down = false, pad_a_up = false;   // Primary outside the field (main sets them)
    bool pad_south_down = false, pad_south_edge = false;             // the south button, outside the field
    bool pad_rt_down = false, pad_rt_edge = false;                   // the right trigger, outside the field
    hold_confirm::Hold pad_hold;
    pad::Family pad_family = pad::Family::Xbox;   // the screen's pad's button labels (main sets it)
    void draw_pad_tips(const Canvas& framebuffer, int mouse_x, const KeptHover& tip, const d2d::d2s::Item* item) const;
    void draw_pad_menus(const Canvas& framebuffer) const;   // the buttons of the screens without an item bar
    void draw_pad_items(const Canvas& framebuffer, const Mouse& mouse, const KeptHover& tip) const;
    [[nodiscard]] PadPick pad_action_pick();
    [[nodiscard]] PadPick pad_attack_pick();       // the foe the pad's skill would hit now: lit, and named at the top
    [[nodiscard]] std::vector<pad::Candidate> pad_foes(int skill, const UnitState& unit) const;   // in reach and in sight, as `skill` likes them
    [[nodiscard]] std::vector<pad::Candidate> pad_corpses(const PadPlayer& player_pad, bool explodes, const UnitState& unit) const;
    [[nodiscard]] std::optional<std::pair<float, float>> teleport_spot(const UnitState& unit, float x, float y) const;
    [[nodiscard]] bool pad_sees(const UnitState& unit, float x, float y) const;
    [[nodiscard]] const Monster* pad_locked(const PadPlayer& player_pad, const UnitState& unit) const;
    [[nodiscard]] bool drive_pad_lock(PadPlayer& player_pad, const UnitState& unit, const pad::Actions& actions);   // true: Interact now
    [[nodiscard]] bool pad_steering(const PadPlayer& player_pad) const { return player_pad.move.aim || player_pad.move.active; }
    [[nodiscard]] bool pad_shoots(std::string_view name) const;   // a bow or crossbow in that hero's hands
    [[nodiscard]] int pad_hover_npc(const PadPick& pick) const;
    // Local co-op's other players at this screen (seats 1..3,
    // docs/design/local-coop.md): their World player (id 0 while their
    // roster is up), pad and orders. A panel or menu they open takes the
    // screen (take_focus).
    struct CoopPlayer { int seat = 0, id = 0, colour = 0; PadPlayer pad; pad::Mapper mapper; std::vector<Command> orders; std::optional<Roster> roster; };
    std::vector<CoopPlayer> coop;
    // --host (docs/design/lan-host.md): d2d players joined over the LAN, each a World
    // player with its own View stream. lan_poll takes their joins, commands and
    // leaves (once a frame); lan_publish sends each their View after the ticks.
    struct LanPlayer {
        int client = -1, id = 0; ViewEncoder view_enc; std::vector<Command> orders;
        std::vector<std::byte> save;            // their .d2s as last sent (the Hello's, then each Save): the next one's base
        std::uint32_t saved_ms = 0;             // when it was last sent (D2D_LAN_SAVE_SECONDS)
        LanQuestNotices quest_notices{};
        LanPanelHistory panel_history{};
        std::vector<d2d::game::Cues::Cue> kept_cues{};   // on them, from a turn after their level's: their next View's (joiner_cues)
    };
    std::optional<d2d::net::lan::Host> lan_host;
    std::vector<LanPlayer> lan_players;
    void lan_poll();
    void lan_publish();
    std::size_t lan_cue_from = 0;                          // split levels: this turn's sounds start here in cues.due
    // A joiner's character, built and sent to them (their machine keeps it). False if it couldn't be.
    bool lan_send_save(LanPlayer& lan_player);
    // A joiner gone: out of the World, never saved on this machine. `dropped`: its connection failed.
    void lan_remove(LanPlayer& lan_player, const std::string& why, bool dropped);
    // --connect: this d2d plays in a d2d host's game. Its World doesn't tick; the host's Views
    // come in and are taken as publish takes the local one, its commands go out over the socket.
    std::optional<d2d::net::lan::Client> lan_client;
    // A d2d-to-d2d LAN game, hosting or joined: a multiplayer game (the wide mini-panel, the Party screen).
    [[nodiscard]] bool lan_game() const { return lan_host.has_value() || lan_client.has_value(); }
    // A LAN game's squelched names on this screen (session/lan_ignore.hpp); a joined game.exe host's are NetGame's.
    d2d::rules::IgnoreList lan_ignored;
    // A Party screen click in a LAN game: its command to the host (World::party_action).
    void lan_party_click(const PartyPanel::Click& click);
    std::string lan_lost;                         // why the host's game ended for us ("" while it's on)
    const CharacterStore* lan_store = nullptr;    // where the host's Saves of our character go
    LanRecovery lan_recovery;                    // last applied quest notices and whether a whole View is owed
    int lan_views = 0;                            // Views from the host so far
    d2d::rules::HostClock lan_host_clock;         // the host's clock onto ours (its missiles' times)
    // Goodbye to the host: its last Save of our character written, then out (ClientSession::save on leaving).
    void lan_leave();
    void lan_client_frame(const Mouse& mouse, Audio& audio, std::uint32_t frame_ms);
    // Our Level::npcs laid out as the host's (View::npc_keys): our rooms never come up
    // (this World doesn't tick), and would in another order if they did.
    void lan_take_npcs();
    // A View's bytes taken as the screen's (publish's second half; the client's every View).
    // `local`: the World's own View when it made these (a local game keeps its merc's FHR).
    bool take_view(std::span<const std::uint8_t> bytes, const View* local);
    int lead_colour = 0;                          // the first player's seat colour (pad::Seats::colour)
    // A pad took seat `seat` (its colour `colour`): its roster comes up (a held seat's player stays).
    // `pad_now`: the pad as it is, so what it holds (the Start that seated it) isn't pressed in the roster.
    void coop_seat(int seat, int colour, const pad::Sample& pad_now = {});
    // The first player leaves a co-op game: saved, the next joined player
    // leads (World::leave), still played by their own pad; their seat, for
    // that pad to take seat 0, or -1 (no one to lead: the game ends as alone).
    int lead_leaves();
    int handed_over = -1;                         // the seat a hand-over in the game menu gave seat 0 (main swaps the pads, frees the leaver's)
    int partner_left = -1;                        // the seat whose player Save and Exit logged out (main frees it)
    // A seat's player joins with `character` / leaves (saved).
    void coop_join(int seat, const Character& joining);
    void coop_leave(int seat);
    void coop_ending(int player_id);               // a partner took the last portal: their pad's player leaves (C->S 0x69)
    // Seat `seat`'s pad is gone: the skill its button held stops.
    void coop_let_go(int seat);
    // Typed text for a roster's name (Steam's keyboard on a Deck); whether one wants it.
    void coop_text(std::string_view text, bool backspace);
    [[nodiscard]] bool coop_typing() const;
    // Two players or more at this screen (local co-op). A LAN joiner (own_screen) plays on its own machine.
    [[nodiscard]] bool coop_partners() const { return world.screen_players() > 1; }
    // Local co-op with two players in or more: no HUD (orbs, belt, skills,
    // mini-panel), each player's portrait down the left edge instead (draw_coop_portraits).
    [[nodiscard]] bool coop_hud_hidden() const { return !net_game && coop_partners(); }
    // A panel on the screen's left (FUN_00455f20's UIs; Party 0x16 and Hireling 0x24 too).
    [[nodiscard]] bool left_panel_open() const {
        return left_page_open() || stash_open || cube_open || store.npc >= 0 || use_item.open();
    }
    /** The character, the quests, a waypoint, the party or the mercenary at the left; a thumb's pages have them at the right. */
    [[nodiscard]] bool left_page_open() const { return (char_open || quest_log.open || waypoint.open || party.open || hireling.open) && touch_page() == touch::Page::None; }
    [[nodiscard]] bool right_side_open() const { return inv_open || tree_open || touch_page() != touch::Page::None; }
    // FUN_0045ae90's view state (rules/panel_view.hpp): the inventory or tree
    // on the right, the left panels, a store / stash / cube over both.
    // Waypoints UI 0x14 (left), stash 0x19 and cube 0x1a (both sides): FUN_00455f20's
    // second switch (menu.md "The view with panels open").
    [[nodiscard]] int view_state() const { return d2d::rules::panel_view_state(left_side_open(), right_side_open(), view_covered()); }
    [[nodiscard]] bool left_side_open() const { return left_page_open() || scroll.open; }
    [[nodiscard]] bool view_covered() const { return stash_open || cube_open || store.npc >= 0 || use_item.open(); }   // UI 0xe too: state 3 (menu.md)
    // A panel on the right, for the mini-panel (FUN_0047eb50): the inventory
    // or skill tree, or the belt popup up (belt_popup::moves_mini_panel).
    [[nodiscard]] bool mini_right() const;
    // The keyboard's Enter on that name: the new character is made, as the pad's A.
    void coop_enter();
    // A seat's pad this frame: its field play, as that player's orders.
    void coop_pad(int seat, const pad::Sample& sample, float seconds);
    // A pad's field play for `hero_there` (walk, hit, belt, run, weapons) out
    // through `out`; the keys it pressed that open something (panels, the
    // game menu; Up: the skill picker), which need the screen.
    std::vector<pad::Key> field_play(PadPlayer& player_pad, pad::Mapper& mapper, const World::Player& hero_there, const pad::Sample& sample, float seconds,
                                     const Send& out);
    // Local co-op's screen (docs/design/local-coop.md): the player whose
    // panels, menus, store and character the UI shows. A partner takes it by
    // opening one (or an NPC opening to them) while the first player has
    // nothing open; it's the first player's again once the partner's are shut.
    int focus = 0;                                // that player's id; 0: the first player's
    [[nodiscard]] int focus_id() const;
    [[nodiscard]] World::Player& focused();
    [[nodiscard]] bool focus_free() const;        // the first player's, with nothing open
    [[nodiscard]] int focus_seat() const;         // the seat whose pad plays the UI (0: the first player's)
    [[nodiscard]] int focus_colour() const;       // its colour (the cursor's)
    void take_focus(int id);
    // `command` as `player_id`'s order, whoever has the screen when the tick drains it.
    void order_as(int player_id, Command command);
    // A stash or Cube shut since the last call: the World hears it from the screen's player.
    void report_storage_closes();
    void watch_transmute_flash(std::uint32_t now);
    // Local co-op: the fallen body nearest (x, y) within `reach` cells, or null.
    [[nodiscard]] const View::Body* body_near(float x, float y, float reach) const;
    std::vector<SDL_Keycode> focus_keys;          // the keys a partner took the screen with, for this frame's UI
    // The first player's pad while a partner has the screen: field play only.
    void lead_pad(const pad::Sample& sample, float seconds);
    bool coop_choose(int seat, const RosterChoice& choice);
    PadPlayer lead_field;
    pad::Mapper lead_mapper;
    // The pads' settings (d2d.cfg pad_*): every player's mapper plays by them.
    void set_pad_config(const pad::Config& config);
    // The key config (docs/research/re/controls.md) and Configure Controls.
    keys::Table key_table = keys::defaults();
    std::filesystem::path key_dir;                // where <name>.key and default.key live (the saves; empty: not kept)
    ControlsUI controls;
    pad::Button controls_pad_press = pad::Button::Count;   // a pad button just pressed, for the pad page's edit (main sets it)
    bool pad_controls_page = true;                // the "pad_controls" toggle
    keys::Clicks click_keys = keys::kNoClicks;    // d2d.cfg click_attack / click_skill (keyconfig.hpp Clicks)
    bool click_keys_on = true;                    // the "click_keys" toggle: their rows show and main clicks by them
    bool wasd_move = false;                       // the "wasd_move" toggle: W, A, S, D walk (key_walk.hpp), not their functions
    bool pad_config_changed = false;              // Accept changed the pad's settings: main's mapper takes them
    void load_keys();
    void say(int phrase);
    void automap_frame();
    std::array<std::pair<std::string, std::string>, 6> automap_saved{};   // the automap options last kept in d2d.cfg
    bool automap_saved_once = false;
    void clear_screen();
    [[nodiscard]] bool pad_field_or_free() const;
    bool run_held = false;                        // Run's key made the player run
    bool portraits_hidden = false;
    bool hireling_hint = false;                   // FUN_004939b0: armed at a game's start while d2d.cfg's popup_hireling isn't 1
    bool life_text = false, mana_text = false;    // "Show HP Text" / "Show MP Text" (0x7befdc / 0x7befe0): d2d.cfg's show_hp_text / show_mp_text, read at a game's start (FUN_004967f0)
    bool message_log = false;
    HelpScreen help;                              // UI 0x21
    ScrollPanel scroll;                           // UI 0x10: the Scroll of Inifuss read
    bool scroll_sound = false;                    // a symbol came last draw: Sounds.txt 0xa6f, played by update
    HirelingPanel hireling;                       // UI 0x24
    PartyPanel party;                             // UI 0x16 (a joined game's)
    std::vector<PartyPanel::Row> party_preview;   // devctl `debug party on`: rows to show without a joined game
    [[nodiscard]] std::vector<PartyPanel::Row> party_rows() const;
    [[nodiscard]] PartyPanel::Own party_own() const;
    bool help_opened_mini = false;
    void toggle_help();                     // UI 0x18: only a flag in 1.14d (FUN_00456ee0 draws nothing for it)                // Show Portraits toggled them off
    std::filesystem::path shot_dir;               // Screen Shot's folder (main sets it)
    std::uint32_t last_shot_ms = 0;
    bool screenshot_wanted = false;               // Screen Shot: the next frame drawn goes to a file (main)
    int audio_say = -1;                           // a Say's sound, played by update (it has the audio)
    void save_keys(bool shared) const;
    void update_hotkey_names();
    void skill_hotkey(int slot, int mouse_x, int mouse_y);
    void accept_controls();
    [[nodiscard]] bool function_held(int action) const;
    pad::Config pad_config;
    std::vector<Command> lead_orders;
    // True when no panel, menu or dialog is up: the pad plays without a cursor.
    [[nodiscard]] bool pad_field() const;
    // The left stick walks: the field, or a panel that needs no standing still.
    [[nodiscard]] bool pad_walks() const;
    // The mini-panel, away while a pad plays: Start and the shoulders reach its screens.
    [[nodiscard]] bool mini_shown() const { return !coop_hud_hidden() && !pad_playing; }
    // An NPC's menu or speech, the game menu or a waypoint: B leaves, the d-pad steps the choices.
    [[nodiscard]] bool pad_dialog() const { return npc_menu.npc >= 0 || speech.npc >= 0 || game_menu.open || waypoint.open; }
    // Where the pad's cursor goes when a menu opens (or its lines change): the choice to start on.
    struct PadFocus { int key = 0, x = 0, y = 0; };
    [[nodiscard]] std::optional<PadFocus> pad_focus() const;
    [[nodiscard]] int pad_screen() const;                           // PadScreen
    [[nodiscard]] const Scene::InvLayout* pad_grid(int panel) const;
    [[nodiscard]] std::vector<pad::SnapBox> pad_boxes() const;
    void pad_snap(Mouse& mouse, int step_x, int step_y);
    void pad_buttons(pad::Actions& actions, Mouse& mouse);
    void pad_say(std::string words);
    [[nodiscard]] std::string pad_bar_text() const;
    PadItems pad_items;
    void pad_goes(Mouse& mouse, const pad::SnapBox& box);
    [[nodiscard]] const d2d::d2s::Item* pad_item(const pad::SnapBox& box, const Mouse& mouse) const;
    [[nodiscard]] std::pair<int, int> pad_room(const d2d::d2s::Item& item, int panel) const;
    void pad_carry(int item, const Command& first, Command next, bool stow);
    void drive_pad_chore();
    void pad_answer(pad::Actions& actions, Mouse& mouse);            // an NPC's menu: its lines' own buttons
    void pad_belt_from(const d2d::d2s::Item& item, const Mouse& mouse);   // a bag potion over the belt, to pick its place
    void drive_pad_belting(pad::Actions& actions, Mouse& mouse);
    void pad_leaves(const pad::SnapBox& box, const Mouse& mouse);
    void drive_pad_leaving(Mouse& mouse);
    [[nodiscard]] PadSend pad_move(const d2d::d2s::Item& item, bool worn_by_merc) const;
    void pad_moves(const pad::SnapBox& box, const d2d::d2s::Item& item, const Mouse& mouse);
    [[nodiscard]] bool pad_repairs() const;                          // a repair vendor's store with an empty hand
    void drive_pad_repair(const d2d::d2s::Item* item, float seconds);
    [[nodiscard]] bool pad_stows() const;                            // the stash with an empty hand
    void drive_pad_stow(float seconds);
    void drive_pad_side(const pad::SnapBox* box, const Mouse& mouse, float seconds);
    void pad_fill_bar(const pad::SnapBox* box, const d2d::d2s::Item* item, const PadHoldQuery& query, const EquipChoice& choice, int stat, bool shelf, bool sells_marked,
                      const Mouse& mouse);
    [[nodiscard]] const d2d::d2s::Item* bag_at(int mouse_x, int mouse_y) const;
    [[nodiscard]] Scene::InvLayout touch_inv_layout() const;
    void drive_pad_hold(Mouse& mouse, float seconds);   // the holds and the action bar, each update
    [[nodiscard]] ItemUse item_use(const d2d::d2s::Item& item) const;
    // The pad's Secondary (B) is Back with the gold box up, or where the stash
    // or Cube is up (no key toggles them) and the cursor's on no item: true when it's taken.
    [[nodiscard]] bool pad_back(int mouse_x, int mouse_y) const;
    // The skill tooltips' calcs: the character's skill points and their
    // item bonuses, and the stats the World's calcs read (View::stat_sum:
    // gear, passives, masteries, states).
    [[nodiscard]] d2d::rules::CalcEnv tip_env() const;
    std::array<std::string, 4> belt_key_names{};
    std::array<std::string, 2> run_key_names{};    // Toggle Run's keys by name, slot 1 then 0 (update_hotkey_names)
    bool menu_press = false;                       // an NPC menu took this press: the store ignores it till it's let go   // Use Belt 1..4's keys by name (update_hotkey_names)
    [[nodiscard]] int pad_panel() const;
    // A panel of the shoulders' row with nothing in hand: another button may leave it.
    [[nodiscard]] bool pad_leaves_panel() const { return pad_panel() >= 0 && !game_menu.open && !held && identify_with < 0 && !use_item.open() && !gold_box; }
    void draw_pad_hint(const Canvas& framebuffer);         // the screen's first-use hint, once
    pad::HintTimer pad_hint;
    void draw_pad_tabs(const Canvas& framebuffer) const;   // the shoulders' row over an open panel
    void pad_tab(int step);
    void open_pad_panel(int panel);                // one of kPadTabs, the others shut
    [[nodiscard]] bool pad_panel_there(int panel) const;                // the mercenary's: only with one
    void pad_open_picker();
    // The pad's skill buttons. The sheet is <name>.padskills beside the .key;
    // an empty key_dir (--no-save) keeps it in memory only.
    bool touch_enabled = false;
    // Kept with touch off too: pad_playing and pad focus read it.
    touch::LastDevice last_device = touch::LastDevice::MouseKeyboard;
    /** Touch on, last device is a finger/Pencil, and classic PC bottom bar suppressed. */
    [[nodiscard]] bool touch_hides_classic_hud() const;
    /** Field thumb cluster (move/skills/attack); false during panels, NPC, store, or speech. Automap overlay keeps it. */
    [[nodiscard]] bool touch_shows_field_controls() const;
    /** @deprecated Use touch_shows_field_controls for field chrome; touch_hides_classic_hud for HUD. */
    [[nodiscard]] bool touch_compact_field() const;
    void drive_touch_hold(float seconds);
    touch::Input touch_input;
    touch::HoldGesture touch_get_hold;
    bool touch_get_inside = false;
    bool touch_show_loot_labels() const { return last_device == touch::LastDevice::Touch && (touch_get_hold.activated || (loot_chooser.open && loot_chooser.touch)); }
    touch::EffectGesture touch_effect;
    touch::DeathTap touch_death;
    [[nodiscard]] bool touch_death_shown() const;
    int touch_effect_level = -1;
    bool touch_effect_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_effects(const Canvas& framebuffer);
    touch::SkillHold touch_skill_hold;
    TeleportAim touch_teleport;
    bool touch_stop_chase = false;
    touch::Target touch_blow;                     // one blow asked for with the stick over: it may still step up, until then
    std::uint32_t touch_blow_until = 0;
    PadPlayer touch_player;
    PadPlayer key_player;                         // the WASD walk's (wasd_move): a stick's walk for the screen's player
    std::map<std::string, skillpad::Sheet> touch_sheets;
    std::int64_t touch_item_finger = -1;
    int touch_item = -1, touch_sell_vendor = -1, touch_sell_tab = -1, touch_fingers = 0;
    StoreSelection touch_stock;
    std::int64_t touch_cancelled_item_finger = -1;
    const d2d::d2s::Item* touch_bag_item() const;
    bool touch_can_sell(const d2d::d2s::Item* item) const;
    touch::Box touch_trade_drop() const;
    touch::BagDrop touch_bag_drop(float x, float y) const;
    void draw_touch_trade_hint(const Canvas& framebuffer) const;
    void close_touch_item();
    void cancel_touch_item();
    bool touch_trade(touch::ItemAction action);
    std::uint32_t touch_item_start = 0;
    float touch_item_x = 0, touch_item_y = 0;
    int touch_panel_state = 0;
    bool touch_sold = false;
    bool touch_item_drag = false;
    int touch_identify_target = -1;
    struct TouchPointer {
        bool active = false, press = false, release = false;
        float x = 0, y = 0;
    };
    TouchPointer touch_pointer;
    touch::ItemSheet touch_sheet;
    hold_confirm::Hold touch_hold;
    bool touch_hold_edge = false;
    float touch_hold_fraction = 0.f;
    std::string touch_item_hint;
    struct TouchWords { int skill = -1; float slid = 0.f, from = 0.f, most = 0.f; };
    TouchWords touch_words;                    // how far the skill's words are slid
    int touch_learn_skill = -1;                // the skill picked for points, by its place in the class
    touch::TapMark touch_mark;
    [[nodiscard]] PadPick touch_foe_pick();
    void touch_tap_world(float x, float y);
    [[nodiscard]] std::pair<PadPick, bool> touch_tap_pick(float x, float y) const;   // what a tap there means, and whether it is a foe
    std::string touch_told;                    // a line over the field, till touch_told_until
    std::uint32_t touch_told_until = 0;
    bool touch_told_no = false;                // it's a refusal: in red, others in gold
    std::string touch_why;                     // why the skill let go last wouldn't go, or empty
    /** Most of what's told is a refusal, and feels like one. */
    void touch_tell(std::string_view line, touch::Feel feel = touch::Feel::Refused);
    void touch_feel(touch::Feel what) const;
    bool touch_attack_used = false;
    std::int64_t touch_ground_finger = -1;
    float touch_ground_x = 0, touch_ground_y = 0;
    PadPick touch_attack_pick, touch_interact_pick;
    // What's in reach, got, used or talked to by a thumb: in the fight and beside a page (touch_use.cpp).
    std::int64_t touch_beside_finger = -1;
    void touch_use(const PadPick& pick);
    [[nodiscard]] bool touch_beside() const;
    [[nodiscard]] touch::Box touch_beside_box() const;
    bool touch_beside_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_use(const TouchPainter& paint, const touch::Box& box) const;
    int touch_assign = skillpad::kUnset;
    std::string touch_feedback;
    enum class TouchBindPhase { Off, PickSlot, PickSkill };
    TouchBindPhase touch_bind = TouchBindPhase::Off;
    touch::UiClickThrottle touch_clicks;
    void touch_play_ui_click(touch::UiClick action, int destination = 0);
    std::vector<int> touch_bind_ids;
    int touch_bind_slot = -1;
    int touch_bind_wheel_at = 0;
    int touch_bind_wheel_page = 0;
    bool touch_bind_hit = false;
    std::int64_t touch_bind_finger = -1;
    float touch_bind_origin_x = 0, touch_bind_origin_y = 0;
    void touch_rebuild_bind_wheel();
    void touch_open_bind();
    void touch_close_bind();
    bool touch_apply_bind(int slot, int skill);
    [[nodiscard]] int touch_bound_skill(int slot, bool other = false) const;    // `other`: the set that isn't up
    [[nodiscard]] int touch_store_panel_x() const;
    bool touch_event(std::int64_t finger, touch::Phase phase, float x, float y);
    // The fight's controls (touch_fight.cpp).
    touch::Settings touch_settings;
    touch::Fades touch_fades;
    touch::BeltRefill touch_refill;
    touch::FlickLesson::Ask touch_ask = touch::FlickLesson::Ask::None;
    std::uint32_t touch_enemy_seen = 0;
    bool touch_fighting = false;
    float touch_life_was = 1.f;                    // the frame before
    std::uint32_t touch_skill_down_ms = 0;
    float touch_still_x = 0, touch_still_y = 0;    // where the thumb on a skill last came to rest
    std::uint32_t touch_quests_until = 0;          // the quest line is up till then
    std::vector<d2d::rules::DurabilityIcon> touch_worn_out;    // the original's signs for gear to repair and arrows running low
    std::vector<d2d::rules::AmmoIcon> touch_low_ammo;
    std::string touch_quests_told;                 // what it last said, and where
    [[nodiscard]] bool touch_quests_shown() const { return std::int32_t(touch_quests_until - wall_ms) > 0; }
    struct TouchPrompt {
        touch::AskWindow window{};
        std::string words, more_words, yes_words, no_words;
    };
    [[nodiscard]] TouchPrompt touch_prompt() const;
    bool touch_prompt_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_answer(bool yes);
    [[nodiscard]] std::vector<touch::PotionEntry> touch_potions() const;
    [[nodiscard]] const d2d::d2s::Item* touch_hand_weapon() const;
    [[nodiscard]] const d2d::d2s::Item* touch_spare_weapon() const;
    [[nodiscard]] float touch_life_share() const;
    [[nodiscard]] bool touch_enemy_near() const;
    void touch_update_layout();
    void load_touch_settings();
    void save_touch_settings() const;
    void touch_drink(int column);
    void touch_globe_tap(const touch::GlobePress::Tap& tap);
    bool touch_field_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_skill_event(std::int64_t finger, touch::Phase phase, float x, float y, int button);
    void touch_toggle_map();
    void drive_touch_upkeep();
    void draw_touch_field(const Canvas& framebuffer, TouchPainter& paint);
    [[nodiscard]] std::pair<int, int> touch_warning_spot() const;   // where the original's worn gear figure stands, as its pictures are placed
    void draw_touch_warnings(const Canvas& framebuffer) const;
    void draw_touch_stick(TouchPainter& paint) const;
    void draw_touch_told(const TouchPainter& paint, float x, float y, float left = 0) const;
    // The bag for thumbs (touch_bag.cpp, touch_bag_draw.cpp), in place of the game's inventory while a finger plays.
    enum class BagAction { Use, PutIn, TakeOut, Drop, Keep, GoldLess, GoldMore, GoldHalf, GoldAll, GoldDrop, GoldPutIn, GoldTakeOut, Close, Buy, BuyFull, Sell, Repair, Give, Yes, Place, Offer, GoldOffer };
    struct BagCard {                               // what stands over the game beside the bag: an item compared, a question, gold
        enum class Kind : std::uint8_t { Words, Gold };
        struct Line { std::string text; std::array<int, 3> colour{}; std::string change; bool large = false; };   // `change`: at the right, the text at the left
        struct Choice { BagAction action; std::string words; touch::Box box{}; };
        Kind kind = Kind::Words;
        touch::Box box{}, well{};                  // `well`: gold's amount
        float line_high = 0, title = 0;
        int rule = -1;                             // the line over which a thin one parts the worn item's
        std::vector<Line> lines;
        std::vector<Choice> choices;
    };
    struct BagButton {
        enum Part : std::uint8_t { kNone, kChoice, kPickUp, kPart } part = kNone;
        touch::BagPart bag = touch::BagPart::None;
        int index = -1;                            // a BagAction, or the bag's part's
        bool operator==(const BagButton&) const = default;
    };
    struct TouchBag {
        touch::BagPress press;                     // a finger on an item
        int felt = -1;                             // where the last tick of the phone was for (touch_bag_lands)
        touch::ButtonPress<BagButton> down;        // and one on a button
        touch::DoubleTap taps;
        int chosen = -1, beside = -1;              // the item whose card is up, and the worn one it is compared with
        int sure = -1;                             // a valuable item let go over the game or a shop: asked about first
        enum class Ask : std::uint8_t { Drop, Sell, Marked, RepairAll };
        std::optional<Ask> ask;                    // what's asked; the first two are about `sure`
        // At a shop: the piece of its stock whose card is up, what's marked to sell, and which of the two a narrow screen shows.
        StoreSelection stock;
        bool several = false, bag_side = false;
        std::vector<int> marks;
        std::vector<int> stowing;                  // Stash all: what's still to go
        int stowed = 0, no_room = 0;
        int dropped = -1;
        std::uint32_t dropped_until = 0;           // "Pick up" is there till then
        bool gold_up = false;
        std::int64_t gold = 0;
        enum class GoldPart : std::uint8_t { None, Half, All } gold_part = GoldPart::None;   // of the purse it comes from, known once Put in or Take out is tapped
        int spin = 0;                              // gold's minus or plus held
        std::uint32_t spin_next = 0;
        bool beside_side = false;                  // the stash or the cube was up, the frame before
        // An item on its way: each command waits for the hand, or the switch, the one before it left.
        int moving = -1;
        std::vector<Command> steps;
        int sets_before = 0, home_set = 0;
        std::uint32_t wait_until = 0;
        // On its way into the window beside: the item, where it goes back to, the one to follow it, and whether the bag shuts then.
        struct WorkHome { Command to; bool spare = false; };
        int work_item = -1, work_next = -1;
        std::optional<WorkHome> work_home;
        bool work_leaves = false;
        // A trade: the item on its way into your offer, and the one in either offer whose card is up, by the host's id.
        struct Offering { int item = -1, column = 0, row = 0; };
        std::optional<Offering> offering;
        int offered = -1;
        enum class Wait { None, Lifted, Placed, Switched, Stowed } wait = Wait::None;
        /** Nothing chosen and nothing asked. */
        void put_down() { chosen = beside = sure = offered = -1; ask.reset(); stock = {}; gold_up = false; }
        void clear() { press.clear(); down = {}; put_down(); spin = 0; several = bag_side = false; marks.clear(); stowing.clear(); }
    } touch_bag;
    // Points planned on the skill page and the character panel, spent together (touch_points.cpp).
    PointPlan touch_plan;
    [[nodiscard]] PlanHero touch_plan_hero() const;
    void touch_apply_plan();
    void touch_plan_skill(bool more);              // the skill picked
    [[nodiscard]] std::string touch_skill_needs(int index) const;
    void touch_plan_stat(bool more, int row);
    void touch_tree_tap(float x, float y);
    void draw_touch_skills(const Canvas& framebuffer, TouchPainter& paint, const touch::PageLayout& page);
    void draw_touch_stats(TouchPainter& paint, const touch::PageLayout& page) const;
    // The half-screen panel's pages (touch_pages.cpp, touch_pages_draw.cpp): the bag, skills, stats and more in one place.
    bool touch_more = false;                       // More is open; the other pages have their panels' flags
    bool touch_exit = false;                       // Save and exit, for update()
    // Skills onto buttons, over the game (touch_list.cpp).
    struct TouchSkillList {
        static constexpr std::uint32_t kUndoMs = 5000, kHurtMs = 2200;
        enum class On : std::uint8_t { None, Row, Place, Done, Undo };
        bool open = false;
        float scroll = 0.f;                        // how far the row has slid
        int picked = skillpad::kUnset;             // tapped: the next button tapped takes it
        // One finger: on what it came down, the skill under it, and that one's button where it has one.
        std::int64_t finger = -1;
        On on = On::None;
        int skill = skillpad::kUnset;
        touch::SkillPlace from{}, over{};
        bool carries = false, inside = false;
        float start_x = 0, start_y = 0, x = 0, y = 0;
        touch::StripDrag strip;
        // The last change, to tell of and to take back.
        std::vector<std::pair<touch::SkillPlace, int>> before;
        std::string told;
        std::uint32_t undo_until = 0;
        float life = 1.f;                          // the frame before
        std::uint32_t hurt_until = 0;              // blows landed: told of till then
        void let_go() { finger = -1; on = On::None; skill = skillpad::kUnset; from = over = {}; carries = inside = false; strip.clear(); }
    } touch_list;
    void touch_open_list(int skill);
    void touch_close_list();
    bool touch_list_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_list_let_go(touch::Phase phase, float x, float y);
    void touch_list_change(const std::vector<std::pair<touch::SkillPlace, int>>& changes, std::string told);
    void drive_touch_list();
    [[nodiscard]] bool touch_list_undoes() const;
    [[nodiscard]] std::string touch_skill_name(int skill) const;
    [[nodiscard]] std::string touch_place_word(touch::SkillPlace place) const;
    [[nodiscard]] touch::Box touch_list_named(std::string_view name, int index) const;
    void draw_touch_list(TouchPainter& paint) const;
    void draw_touch_hurt(const TouchPainter& paint) const;
    [[nodiscard]] bool touch_skill_refused(int skill) const;
    [[nodiscard]] std::string touch_refusal(int skill) const;
    [[nodiscard]] bool touch_casting(int skill) const;
    [[nodiscard]] bool touch_pressed(int button) const;
    void draw_touch_list_card(TouchPainter& paint) const;
    // The party and an NPC's menu (touch_town.cpp).
    int touch_rows = 0, touch_rows_from = 0;       // the first of the party's rows shown; as the finger came down
    float touch_from_x = 0, touch_from_y = 0;   // the page's finger, and whether it has moved off
    bool touch_carries = false;
    std::uint32_t touch_hostile_to = 0;            // asked about
    std::uint32_t touch_row_id = 0;                // the party's player pressed
    bool touch_type_again = false;                 // the phone's keyboard, wanted back
    [[nodiscard]] std::uint32_t touch_row_at(touch::PageSpot spot) const;
    int touch_menu_line = -2;                      // the NPC menu's line let go on, -1 to shut it, for update()
    std::int64_t touch_menu_finger = -1;
    std::uint32_t touch_hire_ms = 0;               // since when
    int touch_hire = -1;                           // the hire list's row asked about
    int touch_menu_down = -1;
    [[nodiscard]] std::vector<int> touch_pick_ids() const;
    bool touch_put_skills(const std::vector<std::pair<touch::SkillPlace, int>>& changes);
    [[nodiscard]] int touch_skill_in(touch::SkillPlace place) const;
    void touch_town_act(touch::PageSpot spot);
    void touch_party_click(const PartyPanel::Click& click);
    [[nodiscard]] bool touch_talks() const;
    [[nodiscard]] bool touch_speaks() const;
    void draw_touch_said(const TouchPainter& paint, const Speech& said, const touch::Box& words, const d2d::font::Font& font) const;
    void draw_touch_speech(const TouchPainter& paint) const;
    [[nodiscard]] std::vector<int> touch_menu_choices() const;   // lines, or the hire list's rows and the last line
    [[nodiscard]] touch::TalkWindow touch_talk_window() const;
    bool touch_talk_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_talk(const TouchPainter& paint) const;
    void draw_touch_waypoint(const TouchPainter& paint, const touch::PageLayout& page) const;
    void draw_touch_party(const TouchPainter& paint, const touch::PageLayout& page) const;
    enum class PageAsk : std::uint8_t { None, Points, Exit, Hostile } touch_page_ask = PageAsk::None;   // asked over the page
    touch::PagePress touch_press;
    touch::BagPress touch_game;                    // a finger on the game beside a page
    [[nodiscard]] touch::Page touch_page() const;
    touch::Page touch_last_page = touch::Page::Bag;   // Menu opens it, as the pad's Start does pad_last_panel
    [[nodiscard]] bool touch_chips_up() const;
    [[nodiscard]] bool touch_panel_takes(float x, float y) const;
    [[nodiscard]] const d2d::rules::MercOffer* touch_offer(int row) const;
    void touch_open_page(touch::Page page);
    void touch_close_page();
    void touch_shut_pages();
    bool touch_page_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_page_act(touch::PageSpot spot, float x, float y);
    void touch_more_act(touch::MoreEntry entry);
    [[nodiscard]] bool touch_more_live(touch::MoreEntry entry) const;
    bool touch_game_press(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_page(const Canvas& framebuffer, TouchPainter& paint);
    void draw_touch_tabs(const TouchPainter& paint, const touch::PanelFrame& frame, touch::Page page, int pressed, bool close_down) const;
    void draw_touch_life(const TouchPainter& paint, const touch::Box& box) const;
    void draw_touch_quests(TouchPainter& paint, const touch::PageLayout& page);
    void draw_touch_ask(const TouchPainter& paint, const touch::AskWindow& window, const std::array<std::string_view, 4>& words, bool meant = true) const;   // two lines, yes, no; `meant`: yes is lit
    // The screen that moves the buttons (touch_arrange.cpp).
    bool touch_arranging = false;
    std::int64_t touch_arrange_finger = -1;
    int touch_arrange_button = -1;                 // kButtonCount: the stick
    float touch_arrange_x = 0, touch_arrange_y = 0;
    touch::LayoutState::Offset touch_arrange_from{};
    struct TouchArrangement { touch::Settings settings; skillpad::Sheet sheet; };
    std::vector<TouchArrangement> touch_arrangements;    // since the screen opened, the last at the end
    touch::FreePlaces touch_free;                  // its plus signs
    int touch_arrange_picked = -1;                 // the last one touched: Smaller and Larger are its
    void touch_resize(int steps);
    void touch_add_button(int extra);
    void touch_remove_button();
    void touch_arrange_changing();                 // before each change there: what Undo goes back to
    void touch_arrange_undo();
    [[nodiscard]] skillpad::Sheet touch_sheet_now() const;
    [[nodiscard]] bool touch_quick_chat() const;
    bool touch_chat_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_quick_chat(const TouchPainter& paint) const;
    void touch_arrange_act(touch::PageSpot spot);
    void touch_set_second_skills(touch::SecondSkills way);
    void touch_open_arrange();
    void touch_bring_out();
    bool touch_arrange_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_arrange(const Canvas& framebuffer, TouchPainter& paint);
    [[nodiscard]] bool touch_bag_up() const;
    [[nodiscard]] touch::BagLayout touch_bag_layout() const;
    [[nodiscard]] const d2d::d2s::Item* touch_bag_find(int id) const;
    [[nodiscard]] const d2d::d2s::Item* touch_bag_item_at(const touch::BagSpot& spot, float x, float y) const;
    [[nodiscard]] std::vector<int> touch_bag_slots(const d2d::d2s::Item& item) const;     // that take it now
    [[nodiscard]] std::string touch_bag_refusal(const d2d::d2s::Item& item) const;
    [[nodiscard]] std::vector<int> touch_worn_beside(const d2d::d2s::Item& item) const;
    [[nodiscard]] int touch_bag_compared() const;  // the worn item the chosen one's card shows
    [[nodiscard]] BagCard touch_bag_card() const;
    [[nodiscard]] BagCard touch_gold_card() const;
    [[nodiscard]] BagButton touch_bag_button(float x, float y) const;
    [[nodiscard]] touch::Box touch_item_box(const d2d::d2s::Item& item) const;
    [[nodiscard]] touch::SideLayout touch_side() const;   // the stash or the cube beside the bag; none: not shown
    [[nodiscard]] touch::Box touch_bag_pick_up() const;
    bool touch_bag_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_bag_tap(const touch::BagSpot& spot, int item);
    void touch_bag_act(BagAction action);
    void touch_bag_double_tap(const d2d::d2s::Item& item);
    [[nodiscard]] bool touch_bag_fits_worn(const d2d::d2s::Item& item) const;
    [[nodiscard]] std::string_view touch_bag_hold_word(const d2d::d2s::Item& item) const;
    void drive_touch_bag_hold();
    void draw_touch_bag_hold(const TouchPainter& paint) const;
    void draw_touch_portrait_hold(const TouchPainter& paint) const;
    void touch_bag_let_go(const d2d::d2s::Item& item, float x, float y, bool sure);
    touch::Box draw_touch_carried(const TouchPainter& paint, const d2d::d2s::Item& item, float cell) const;
    [[nodiscard]] int touch_bag_lands(float x, float y) const;
    [[nodiscard]] bool touch_bag_room_at(const d2d::d2s::Item& item, int panel, int column, int row) const;
    void touch_bag_carry(const d2d::d2s::Item& item, std::vector<Command> steps, bool to_spare = false);
    void touch_bag_to_grid(const d2d::d2s::Item& item, int panel);
    void touch_fill_belt();
    void drive_touch_bag();
    // Configure Controls under thumbs (touch_controls.cpp).
    struct TouchControls {
        touch::ControlsTab tab = touch::ControlsTab::Touch;  // the one used last
        int first = 0;                                       // the list's first line shown
        touch::ButtonPress<touch::ControlsSpot> press;
        touch::ListSlide slide;
        int mouse_x = 0, mouse_y = 0;
        std::uint32_t asked_ms = 0;                          // when a key was last waited for
    } touch_controls;
    [[nodiscard]] touch::ControlsPlaces touch_controls_places() const;
    [[nodiscard]] touch::ControlsTab touch_controls_tab(int place) const;
    void drive_touch_controls(const Mouse& mouse);
    void touch_take_controls();
    bool touch_controls_event(std::int64_t finger, touch::Phase phase, float x, float y);
    [[nodiscard]] touch::Box touch_controls_named(std::string_view name, int index) const;
    void draw_touch_controls(const Canvas& framebuffer);
    // Imbue, Add Sockets, Personalize and the staff's orifice beside the bag (touch_work.cpp).
    enum class TouchWorkAsk : std::uint8_t { None, Place, TakeOut, Do, Cancel } touch_work_ask = TouchWorkAsk::None;   // for drive_use_item
    [[nodiscard]] touch::WorkLayout touch_work() const;
    void touch_work_place(const d2d::d2s::Item& item);
    void touch_work_tap(touch::BagPart part);
    bool drive_touch_work();
    void draw_touch_work(const TouchPainter& paint, const d2d::d2s::Item* dragged, const touch::BagSpot& over) const;
    // Help over the real buttons (touch_help.cpp).
    touch::PagePress touch_help;
    struct HelpShown { touch::Layout layout; touch::SecondSkills way{}; std::vector<touch::HelpPlate> plates; float names = 1.f, words = 1.f; } touch_help_shown;   // kept: finding the places takes longer than a frame
    [[nodiscard]] bool touch_helping() const;
    bool touch_help_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void draw_touch_help(const Canvas& framebuffer, TouchPainter& paint);
    // A trade with another player (touch_barter.cpp).
    int touch_traded = 0;                          // its state, the frame before
    touch::PagePress touch_trade_press;            // a finger on its question
    [[nodiscard]] bool trade_covers() const;
    [[nodiscard]] bool touch_trading() const;      // its window is open
    [[nodiscard]] touch::BarterLayout touch_barter() const;
    [[nodiscard]] touch::AskWindow touch_trade_ask() const;   // none: nobody asks
    bool touch_trade_ask_event(std::int64_t finger, touch::Phase phase, float x, float y);
    [[nodiscard]] std::string trade_partner() const;
    [[nodiscard]] std::vector<touch::OfferPlace> touch_offer_places() const;
    [[nodiscard]] const d2d::d2s::Item* touch_offered_item() const;
    [[nodiscard]] const d2d::d2s::Item* touch_offered_at(const touch::BagSpot& spot, int& id) const;
    void touch_offer(const d2d::d2s::Item& item, int column, int row);   // column -1: wherever there's room
    void touch_barter_tap(const touch::BagSpot& spot);
    void trade_offer(int column, int row);         // what's in the hand, into our offer
    void drive_touch_trade();
    bool drive_touch_barter();
    void draw_touch_barter(TouchPainter& paint, const d2d::d2s::Item* dragged) const;
    void draw_touch_trade_ask(const Canvas& framebuffer) const;
    // The same bag at a shop and beside the mercenary's gear (touch_shop.cpp).
    int touch_gambler = -1;                        // the NPC talked to last, where it has gambling
    bool touch_merc_more = false;                  // the mercenary's other values are shown
    touch::HoldGesture touch_merc_hold;                // a finger on its portrait
    [[nodiscard]] bool touch_merc_up() const;
    [[nodiscard]] touch::ShopLayout touch_shop() const;
    [[nodiscard]] touch::BagSpot touch_bag_spot(float x, float y) const;
    [[nodiscard]] int touch_bag_pressed_stock() const;
    [[nodiscard]] bool touch_left_taken() const;   // by one of the game's own panels
    [[nodiscard]] const d2d::d2s::Item* touch_stock_item() const;   // the stock's chosen one
    [[nodiscard]] const d2d::d2s::Item* touch_card_item() const;
    [[nodiscard]] bool touch_valuable(const d2d::d2s::Item& item) const;   // one that it would hurt to lose
    [[nodiscard]] int touch_price(const d2d::d2s::Item& item, bool stock) const;
    [[nodiscard]] int touch_marked_price() const;
    void touch_buy(bool full);
    void touch_sell(const d2d::d2s::Item& item, bool sure);
    void touch_shop_tap(const touch::BagSpot& spot);
    void touch_leave_shop();
    struct MercTakes { int slot = 0; bool drinks = false; [[nodiscard]] bool any() const { return drinks || slot > 0; } };
    [[nodiscard]] MercTakes touch_merc_takes(const d2d::d2s::Item& item) const;
    [[nodiscard]] bool touch_merc_wears(const d2d::d2s::Item& item) const;
    [[nodiscard]] bool touch_merc_hurt() const;    // and there's a potion for it
    void touch_give(const d2d::d2s::Item& item);
    void touch_heal_merc();
    bool touch_portrait_event(std::int64_t finger, touch::Phase phase, float x, float y);
    void touch_stash_all();
    void drive_touch_stow();
    void draw_touch_worn(TouchPainter& paint, const touch::BagLayout& layout, const d2d::d2s::Item* dragged, const touch::BagSpot& over);
    void draw_touch_merc(TouchPainter& paint, const touch::BagLayout& layout, const d2d::d2s::Item* dragged, const touch::BagSpot& over) const;
    void draw_touch_shop(TouchPainter& paint, const d2d::d2s::Item* dragged) const;
    void draw_touch_bag(TouchPainter& paint);
    void draw_touch_side(TouchPainter& paint, const d2d::d2s::Item* dragged) const;
    void draw_touch_card(const TouchPainter& paint) const;
    // Where a touch control is now, by name (devctl's touchat): "skill 2", "item 17", "tab 1", "choice Use".
    [[nodiscard]] touch::Box touch_named(std::string_view name, const std::string& which) const;
    void commit_gold(int mode, std::int64_t gold); // the gold box's modes: 1 drop, 2 offer, 3 deposit, 4 withdraw
    void draw_touch_feedback(const TouchPainter& paint) const;
    /** Refresh the latched skill preview from drag direction and its current target. */
    void touch_refresh_skill_aim();
    void touch_begin_skill_hold(std::int64_t finger);
    [[nodiscard]] bool touch_stationary(int skill) const;
    /** A blow: it walks up to an enemy and swings. */
    [[nodiscard]] bool touch_chases(const d2d::rules::Skill& skill) const;
    void drive_touch_skill_hold();
    [[nodiscard]] bool touch_hold_strikes() const;
    void touch_cancel_skill_chase();
    void touch_stop_skill_chase(bool keep_walk);
    /** The stick's walk. A swing under way keeps its blow: the walk begins as it ends. */
    void touch_walk(const Send& out);
    /** A tap's or a flick's skill; a blow with the stick over gets a moment to step up. */
    void touch_strike(const touch::Target& target);
    void touch_follow_through();
    void draw_combat_previews(const Canvas& framebuffer);
    void drive_touch();
    void draw_touch(const Canvas& framebuffer);
    void load_touch_sheet(const std::string& name);
    bool save_touch_sheet(const std::string& name, const skillpad::Sheet& sheet) const;
    // Where the ground spell a pad is placing would land.
    [[nodiscard]] touch::Target placed_target(PadPlayer& player_pad, const UnitState& unit, std::string_view name) const;
    [[nodiscard]] touch::Target resolve_skill(PadPlayer& player_pad, int skill, float dx = 0, float dy = 0, bool manual = false, const UnitState* owner = nullptr, std::string_view owner_name = {}, int sticky = -1) const;
    void cast_resolved(PadPlayer& player_pad, const touch::Target& target);
    pad::Actions skill_actions;
    std::map<std::string, skillpad::Sheet> skill_sheets;
    int pad_last_panel = kPadFirstPanel;          // the shoulders' screen Start opens (kPadTabs), the last one open but the game menu
    skillpad::MenuHandoff menu_handoff;           // the South press that opened a panel is not the next screen's click
    bool wheel_actions = false, assignment_from_tree = false, touch_assignment_from_tree = false;
    std::string assignment_feedback;
    int wheel_at = 0;
    int wheel_page = 0;                           // first icon of the wheel's visible window
    std::vector<int> wheel_ids;
    [[nodiscard]] skillpad::Sheet played_sheet(const std::string& name) const;
    [[nodiscard]] std::string sheet_key(const std::string& name) const;
    void ensure_skill_sheet(std::string_view name);
    void load_skill_sheet(const std::string& name);
    void save_skill_sheet(const std::string& name) const;
    void rebuild_wheel();
    void present_skill_pad();
    // The wheel and the panel list. True when this frame's clicks and keys
    // belong to that screen.
    bool drive_skill_ui(const pad::Actions& actions, int mouse_x = -1, int mouse_y = -1);
    void open_assignment(int skill);
    void close_assignment();
    [[nodiscard]] std::string pick_label(const PadPick& pick) const;
    void apply_skill_pad(PadPlayer& player_pad, const UnitState& unit, bool dead, bool field, std::string_view name, int right_skill,
                         bool expansion, const pad::Actions& actions, const Send& out);
    [[nodiscard]] int portal_tome(std::string_view name, bool charged = true) const;
    [[nodiscard]] bool skill_known(std::string_view name, int skill) const;
    void drive_wheel(const pad::Actions& actions);
    void open_assigned_panel(int index);           // skillpad::panel_index's
    std::unordered_map<int, Automap> other_automaps;   // other Layers' maps, while elsewhere
    std::uint32_t level_ms = 0;            // when the player entered `level`
    bool have_world = false;
    bool  stash_open = false;
    std::optional<d2d::d2s::Item> held;   // the item on the cursor (the View's)
    int identify_with = -1;               // a right-clicked Scroll / Tome of Identify's id: the next click picks the item
    std::vector<d2d::rules::UseMark> use_marks;   // items just asked to be used: refused and red for 12 frames (use_marks.hpp)
    use_item::Panel use_item;            // UI 0xe: Charsi's Imbue, Larzuk's sockets, Anya's personalize (use_item.hpp)
    void open_use_item(int npc);
    void open_object_item(int object);    // S->C 0x58 kind 0: an object's panel (the orifice)
    void close_use_item();
    [[nodiscard]] bool use_item_takes(const d2d::d2s::Item& item) const;   // the panel that's open
    void drive_use_item(Mouse& mouse, std::vector<SDL_Keycode>& keys, Audio& audio);
    void use_item_reply(int kind, Audio* audio = nullptr);   // `audio`: kind 5's sound
    int   stat_pressed = -1;               // char panel stat button held down
    bool  tree_open = false;               // skill tree ('T')
    QuestLog quest_log;                    // the quest log ('Q'), where the character panel goes
    int   tree_tab = 1;                    // 1..3, bottom tab first (0x724bec starts at 1)
    int   skill_pressed = -1;              // skill icon held down
    std::vector<d2d::rules::MercOffer> hire_offers;   // Kashya's list while it's open (the View's)
    std::string merc_label;
    bool  belt_open = false;               // UI 0x1f: the belt popup kept up (its key, ` by default)
    belt_popup::State belt_up;             // the popup up: belt_open, or the mouse onto the belt
    bool  cube_open = false;               // right-click the Horadric Cube item
    void open_cube(int item_id);
    bool  transmute_down = false;          // its Transmute button held (FUN_0048a190)
    bool  stash_was_open = false, cube_was_open = false;   // at the last report_storage_closes
    int   waypoint_was_npc = -1;           // the waypoint panel's object then, -1 shut
    d2d::rules::TransmuteFlash transmute_flash;
    std::vector<std::uint32_t> transmute_flash_items;      // the ids of the staff or Khalim's Will in the Cube last frame
    bool  transmute_flash_items_known = false;              // that list taken once: what a loaded save holds flashes nothing
    bool  net_cube_open = false;           // a joined game: the host has our Cube open (0x77 0x15; 0x4f 0x17 shuts it)
    NpcMenuState npc_menu;                 // open NPC menu (npc < 0: none)
    Automap automap;                       // Tab
    AutomapReveal automap_reveal;          // what the reveal keeps across layers and games (its seed, the flags)
    Store store;                           // an open vendor store (npc < 0: none): the View's stock, the client's tab and buttons
    WaypointUI waypoint;                   // the waypoint panel
    Speech speech;                         // NPC talking (npc < 0: none; up is FUN_004a0000, [0x7bf0a4] != 0)
    std::vector<d2d::rules::QuestMsg> npc_quest;   // what the NPC being talked to has on quests
    // The level's random ambient sound (SoundEnviron Day / Night Event,
    // FUN_004e42e0): its sound, the gap to the next and the last one's
    // time, in sound ticks (25 Hz).
    int amb_event = 0;
    std::uint32_t amb_next = 0, amb_last = 0;
    d2d::rules::Rng sound_rng{ 0x5eed5u };
    std::vector<int> gossip_pick;          // per world NPC: chosen gossip topic, -1 = not yet
    SkillBar skillbar{ scene, character };        // the skill buttons, picker and hotkeys (skills/bar.hpp)
    int skillbar_set = -1;                        // the weapon set the buttons' skills are for
    // A joined LAN game's places of the hotkeys' and hands' charged items, till the first View brings the host's ids.
    std::optional<d2d::d2s::SkillPlaces> lan_places;
    int   hovered_npc = -1;                // Level::npcs index under the cursor (last frame); <= -10: monster -10 - i
    // Each door's last C->S 0x3d (the client unit's +0xd4, FUN_00466de0), by level and Level::npcs index.
    std::map<std::pair<const Level*, int>, std::uint32_t> door_hover_sent;
    // The char panel's hover monsters (FUN_00466de0, as the cursor takes a unit): a monster not a MonStats
    // npc, Align not 1, MonStats2 isAtt sets the to-hit one (0x711f90), not inert as well the be-hit one
    // (0x711f94); a new game starts both at 0x13 (FUN_00467a00).
    int   panel_tohit_class = 0x13, panel_behit_class = 0x13;
    std::uint32_t now_ms = 0;              // this frame's ms (devctl)   // shrines / chests used: when
    bool  player_walked = false;           // `walking` as of the last frame
    // The Help button (UI 0x22): shown till Help is first used, for good (d2d.cfg help_menu, the registry's Help Menu).
    [[nodiscard]] bool hostile_to_us() const;   // any player in the game (FUN_0047a560): the View's word, or a joined game's roster
    [[nodiscard]] bool mini_left() const;       // the mini-panel stands aside of the left half (FUN_0047ea60)
    bool help_used = false, help_button_down = false;
    [[nodiscard]] bool help_button_shown() const;
    [[nodiscard]] std::string with_keys(std::string words, int action) const;   // and each key bound to it, " (H)"
    bool alt_held = false;                 // devctl `debug alt on`: "Show Items" held
    bool pad_show_items = false;           // a skill slot bound to Show Items is held this frame
    StateClock state_clock;                // when each unit's states were first seen (their cast overlays)
    std::vector<d2d::rules::OverlayClock> alert_clocks;
    const Level* alert_level = nullptr;     // reset on a level change and on enter (ClientSession is reused between games)
    // The level's objects' modes as last seen (ClientSession::object_sounds), by level->npcs index: "" not seen.
    std::vector<std::string_view> object_modes;
    // The level's doors as last drawn, by level->npcs index: the mode, the one before it and when it changed (rules::door_show).
    struct DoorSeen { int mode = 0, was = 0; std::uint32_t since = 0; };
    std::map<int, DoorSeen> doors_seen;
    std::pair<int, int> held_cell{ -1, -1 };   // held_mark's
    const Level* doors_level = nullptr;
    void swing_doors(std::vector<UnitState>& drawn_npcs, std::uint32_t frame_ms);
    KnownWaypoints known_waypoints;
    [[nodiscard]] std::vector<UnitState> drawn_waypoints();   // the View's states with the waypoints the player had lit; empty: as they are
    std::vector<char> object_called;          // an object's call has played (unit +0x80: rules::object_call), by level->npcs index
    const Level* object_level = nullptr;
    std::vector<int> object_loops;          // the objects' loops wanted now (their owners, -1 - index)
    std::vector<int> state_loops;           // the player's states' prgsound loops on now (their owners, kStateLoop - skill)
    static constexpr int kStateLoop = -(1 << 20);   // below every object's owner (-1 - index)
    void object_sounds(const Audio& audio, std::uint32_t frame_ms, float sight_x, float sight_y);
    std::uint32_t walk_ms = 0;             // when the player last started or stopped walking (the client's clock)
    bool  player_ran = false;
    bool  inv_open = false;   // 'I' — inventory panel
    bool  char_open = false;  // 'C' — character panel
    bool  stats_down = false, skills_down = false;   // New Stats / New Skills held (DAT_007c02e4 / DAT_007c02e8)
    bool  run_down = false;                          // the run button held (DAT_007befd8)
    GameMenu game_menu;                    // Esc's menu (UI 9)
    d2d::rules::LightQuality light_quality;    // the Video Options row and the frame rate (FUN_00475780)
    MiniPanel mini;                        // the mini-panel (UI 0x15) and the HUD's button for it
    std::function<void(std::size_t choice, const std::string& value)> on_choice;   // likewise one of extras::kChoices
    std::function<void(std::size_t extra, bool enabled)> on_extra;   // main applies one of the menu's D2D Options (extras::kExtras)
    bool auto_party = true;                // the "autoparty" option, the World's from the next game (enter)
    std::filesystem::path cfg_file;        // where the menu's volumes are kept (d2d.cfg; empty: not kept)

    ClientSession(const Scene* game_scene, CharCreateUI& player_character, int start_x = -1, int start_y = -1)
        : scene(game_scene), character(player_character), world(game_scene, start_x, start_y) {
        have_world = world.level && !world.level->dt1s.empty();
        view = world.view();
        level = view.level;
    }

    // What the World tells the client: its View, over as bytes too. The
    // character in it becomes the client's (the panels draw it); the store
    // keeps the client's tab and buttons.
    void publish();
    void send(const Command& command);    // to the World, and to a joined host
    void buy_stock(int index, bool fill = false);   // the open tab's stock item `index`, by its unit id (C->S 0x32)
    bool net_items(const Command& command);   // a joined game: our item moves and uses to the host; false: not sent (no host id)
    const NetGame::Unit* net_npc(int index) const;   // the host's NPC for d2d's NPC index

    // Into the game with the character the client has (a save loaded, or
    // made): the World takes it.
    void enter();
    // The game's end (FUN_00456d80 -> FUN_0047f130): d2d.cfg's mini_panel
    // (game.exe: the registry's "Mini Panel") is 1 when the mini-panel was
    // shut as the game menu last opened (0x71315c, the menu's saved UI 0x15),
    // else 0; enter() leaves it shut while it's nonzero (FUN_004567f0).
    void game_ended();

    // Saving the character: the item on the cursor goes back first, then
    // the World writes it.
    std::string save();

    // devctl: operate object i now, as the server would on arrival.
    void operate(int npc_index, std::uint32_t frame_ms, int force = -1);

    // A fresh game for the character: the Blood Moor's monsters at its
    // difficulty, no loot about.
    void net_overlay();                   // the joined host's units into `view`
    void net_launch_missile(const NetGame::Unit& caster, const std::string& name, int skill_level, std::uint32_t born, bool lobbed = false);
    void net_start_leap(std::uint64_t unit_key, NetGame::Unit& unit, const d2d::rules::Skill& skill);
    std::optional<client::LeapPose> net_leap_pose(std::uint64_t unit_key, NetGame::Unit& unit);
    void net_step_missiles();
    void net_show_cast(const NetGame::Unit& caster, std::vector<d2d::d2s::Item> worn);
    void net_show_cast(const NetGame::Unit& caster, const Monster& monster, std::string_view mode, bool sequence);
    void net_step_shows();
    void net_quests(std::uint32_t frame_ms);                    // ... and its NPCs' quest lines and balloons
    void take_npc_quest(int npc, std::vector<d2d::rules::QuestMsg> lines, std::uint32_t frame_ms);   // an NPC's quest lines: a greeting plays, the rest under Talk
    void new_game();

    // The game menu (FUN_0047e090 / FUN_0047e200): opening closes the
    // panels, the automap and the mini-panel; closing reopens those two.
    void open_game_menu();
    void close_game_menu();
    void save_extras();   // D2D Options switched and not yet in d2d.cfg

    // One InGame frame: keys, panels, clicks, walking, NPCs, then the render.
    // Esc with nothing open opens the game menu; its Exit saves and goes
    // back to the roster (screen).
    void update(const Canvas& framebuffer, const Mouse& frame_mouse, const std::vector<SDL_Keycode>& frame_keys,
                Screen& screen, Audio& audio, std::uint32_t frame_ms, std::uint32_t last_ms);

    // The monster / ground item under the cursor (hovered_npc -10 - i / -1000 - i), or -1.
    [[nodiscard]] int hovered_monster() const;
    [[nodiscard]] bool in_our_party(std::uint32_t player_id) const;
    [[nodiscard]] std::optional<std::pair<int, int>> hovered_ally(int skill) const;
    [[nodiscard]] int shift_pick(int skill) const;   // a shift-click's SearchEnemyXY monster (FUN_00467660), or -1
    // A SearchEnemyNear skill's unit nearest the click (FUN_00467490): false for another skill, else
    // `unit` (a player or monster id, -1 the ground), its native `unit_type`, and the spot
    // (cells) as the search leaves them.
    [[nodiscard]] bool near_pick(int skill, int& unit, int& unit_type, float& at_x, float& at_y) const;
    // A SearchOpenXY skill's free spot off a wall (FUN_004677b0), in cells, or none.
    [[nodiscard]] std::optional<std::pair<float, float>> open_spot(int skill, int unit, float click_x, float click_y) const;
    [[nodiscard]] int hovered_ground() const;
    // The New Stats / New Skills buttons as the panels stand.
    [[nodiscard]] LevelButtons level_buttons_now() const;
    // The quest log's inputs: this difficulty's flags, what the server told.
    [[nodiscard]] const d2d::rules::QuestBits& quest_bits() const;
    [[nodiscard]] QuestState quest_state() const { return { net_game ? view.quest_log : quest_log.shown, view.game_quests, view.den_left, view.arreat_left, net_game != nullptr }; }
    int view_act() const;
    void toggle_quest_log();               // Q and the mini-panel (FUN_004a3fe0)
    void toggle_inventory();               // I, C, T and the mini-panel (FUN_00455f20 via FUN_00453910)
    void toggle_character();
    void toggle_skill_tree();
    void toggle_party();                   // P and the wide mini-panel's button 3 (UI 0x16): a left-hand panel
    [[nodiscard]] QuestLogButton quest_log_button_now() const;

    // The client's side of a click: what it asks the server for
    // (protocol.hpp). A held left button re-aims the walk; a press picks
    // what's under the cursor: a monster to attack, an item, an object or
    // NPC, else the ground. The right button uses the right skill there.
    [[nodiscard]] std::vector<Command> input(const Mouse& mouse, bool over_ui) const;
    [[nodiscard]] bool click_goes(cmd::Move& move, std::uint32_t frame_ms);

    // The game this frame: what the player asks for (input), the World's
    // step, then what it told the client (events).
    void walk(const Mouse& mouse, bool over_ui, Audio& audio, std::uint32_t frame_ms, std::uint32_t last_ms);

    // What the World told the client.
    void handle(const Event& event, Audio& audio, std::uint32_t frame_ms);
    void shut_npc_windows(int npc);                // S->C 0x62 (0x4b5320): a quest took the NPC away
    // S->C 0x89 {event} (the quest event table 0x7129d8): 3 starts the staff's light show.
    void unique_event(int event, std::uint32_t frame_ms);
    // The light show's client missiles (FUN_004cd540): moving `step_x`, `step_y`
    // cells a frame for `life` frames; `rises` 1 the staff, 2 a lightning
    // bolt (rules::staff_show heights).
    struct ShowShot { View::Shot shot; float step_x = 0, step_y = 0; int life = 0, age = 0, rises = 0; };
    struct StaffShow {
        bool playing = false;
        const Level* level = nullptr;
        int orifice = -1;                // its Level::npcs index
        float x = 0, y = 0;              // the orifice's spot, cells
        std::uint32_t born = 0;
        int frames = 0;                  // client frames since 0x89 {3}
        d2d::rules::Rng seed;            // the staff's (unit +0x20): the dust's spread
        std::vector<ShowShot> shots;
    };
    StaffShow staff_show;                // 0x46b100: the orifice it plays at, from when
    void staff_show_tick(std::uint32_t frame_ms);   // a client frame of it (FUN_004d6820 on the staff)
    int menu_after_speech = -1;                    // the NPC whose menu opens once its quest speech ends
    std::vector<int> unclickable_npcs;             // Level::npcs indices a quest's 0x5d made unclickable (ev::OpenUI::unclickable), till the level changes
    bool questdone_sound = false;                  // the quest log's done animation began (draw → update)
    bool quest_log_was_open = false;               // UI 0xf last frame: shutting it marks the animations seen (FUN_004a28d0)
    d2d::rules::Rain rain;                         // the weather (its state lasts the session, like game.exe's)
    auto rain_join() -> void;
    std::uint32_t thunder_at = 0;                  // the thunder queued by a strike (FUN_004b9a00's delay)
    int thunder_x = 0, thunder_y = 0;
    bool thunder_due = false;
    std::uint32_t rain_ms = 0;
    float rain_cam_x = 0, rain_cam_y = 0;          // the camera at the last weather tick
    float panel_cam_x = 0, panel_cam_y = 0;        // the side panels' part of cam_x / cam_y (the weather scrolls without it)
    std::optional<std::pair<int, int>> cursor_move; // where a panel key put the cursor (rules::panel_view_cursor_x), for main to warp it there
    void sync_panel_cam();                         // the panels' quarter onto cam_x / cam_y (draw.cpp)
    [[nodiscard]] std::optional<d2d::game::ClientView> tick_screen() const;   // the screen the next tick keeps blood on (draw.cpp)
    int rain_vol = 0;                              // the rain sound's volume 0..255
    // The Den of Evil cleared (docs/research/re/quests.md "The Den lights
    // up"): S→C 0x89 event 0 starts a count (FUN_0046b0c0); for 30 frames
    // the Den's ambient falls from 80 (FUN_0046bd50), then its rooms get
    // light beams, missile denofevillight, three to a room at free spots
    // (FUN_0046b0d0 / FUN_0046af70), and keep them (client func 23).
    int den_flash = -1;
    bool den_seen = false, den_lit = false;
    std::vector<View::Shot> den_beams;
    std::optional<View::Shot> cairn_flash;              // LAB_0046aee0: client missile 0x120 at StoneAlpha
    void cairn_opened(std::uint32_t frame_ms);
    [[nodiscard]] int den_ambient() const;
    // The client's own fill, ahead of the level's light (FUN_0046bdd0): the
    // Den's, Diablo's release (rules::release_light), the dip; -1 none.
    [[nodiscard]] int event_ambient() const;
    // The ambient's dip to black (ev::AmbientDip), a step each client frame
    // (FUN_0046beb0 -> FUN_0046ad10) from the level's own fill.
    d2d::rules::AmbientDip dip;
    void dip_tick();
    void den_tick(std::uint32_t frame_ms);
    // The lightning's trails (client do 8, d2d::game::SparkTrail): drawn and
    // lit with the client's other missiles, never told to the host.
    d2d::game::SparkTrail spark_trail;
    // The client's critters (docs/research/re/critters.md): the level's
    // Levels.txt cmon / cpct / camt, made per room on its seed as the room
    // comes up (FUN_0046c460 / FUN_0046c1a0), thinking a client frame at a
    // time (FUN_0046d780). The host never hears of them.
    struct Critter {
        int row = -1;                              // MonStats row
        float x = 0, y = 0, goal_x = 0, goal_y = 0;   // cells
        int dir = 0;
        bool walking = false, marked = false;      // marked (+0x34): a bird that's taken off, a rat resting at a corpse
        int wait = 0, after = 0;                   // frames to its next think; to wait once its walk is done
        std::uint32_t mode_ms = 0;
        d2d::rules::Rng seed;                      // its unit seed (+0x20)
        std::vector<std::pair<int, int>> path;     // the subtiles its walk takes, the next first (FUN_00649970)
    };
    std::vector<Critter> critters;
    int critters_level = -1;
    struct Maggots { int made = 0; d2d::rules::Rng seed; };
    std::map<int, Maggots> maggots;                // out of Duriel's body, by its monster id
    std::vector<bool> critter_rooms;               // by Level::rooms index: its critters made
    std::vector<bool> lan_rooms_up;                // a LAN joiner's: by Level::rooms index, come up round its player
    d2d::rules::ClientRooms client_rooms;          // the critter level's room lists (FUN_0046c570)
    // Act 1's river rows (drlg::river_rows): River1..3, each made as the room
    // of its own preset that holds it comes up, after the room's critters
    // (FUN_00466820, the client's units with flags bit 0). Drawn, never told
    // to the host. `kind` indexes GameData::river_objects.
    struct RiverObject { int kind = 0; float x = 0, y = 0; std::uint32_t made_ms = 0; };
    std::vector<RiverObject> river_objects;
    // Their sounds (object 0x41, "invisible river sound1", one every 40 subtiles down the river): not drawn, each
    // playing its loop in sight as the level's objects do (object_sounds).
    struct RiverSound { float x = 0, y = 0; };
    std::vector<RiverSound> river_sounds;
    std::map<std::pair<int, int>, std::vector<d2d::drlg::Unit>> river_presets;   // by preset origin, its rows as made
    void river_up(const d2d::drlg::Outdoor::RoomSeed& room, std::uint32_t frame_ms);
    void critter_tick(std::uint32_t frame_ms);
    // NPC `npc`'s menu, placed by its feet on screen as render_world
    // projects them.
    void open_menu(int npc);
    // S->C 0x2a's answer at the mouse (FUN_004b6390): a store's refusal box,
    // or a resurrect's (dialog state 10, FUN_004b5640).
    void trade_result(const ev::TradeResult& result, int mouse_x, int mouse_y);

    // The frame: the world with its units, the open panels, the tree and
    // the waypoint panel.
    void draw(const Canvas& framebuffer, const Mouse& mouse, std::uint32_t frame_ms);
    // draw's body; `wide` (widescreen) is where the world draws, `framebuffer` the 800x600 UI.
    void draw_view(const Canvas& framebuffer, const Canvas* wide, const Mouse& mouse, std::uint32_t frame_ms);

    void preload_near(Audio& audio, std::uint32_t frame_ms);
    const Level* preload_level = nullptr;  // where and when it last looked, and the areas it asked for
    std::uint32_t preload_ms = 0;
    std::vector<std::pair<int, bool>> preload_asked;
};

}  // namespace d2d::client
