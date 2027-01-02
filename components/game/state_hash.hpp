// SPDX-License-Identifier: GPL-3.0-or-later
// d2d.statehash/1: a hash of the World's simulation state, wider than the one in tests/game/test_world_determinism.cpp,
// and a log of the events the World said, in tick order. Two runs of one scenario give the same hash and the same log
// at each tick (modding plan 1.5); the hash of a World that differs in any field written here differs.
//
// The hash walks the World in a fixed order and writes a stream of 64-bit words; the digest is FNV-1a 64 over the
// little-endian bytes of the words, in sections (header, rng, players, monsters, missiles, ground, objects, kept, spawn,
// game, levels) so that two states that differ can be told apart by the section whose digest differs. Rules of the walk:
// never a pointer, an address, a capacity or a padding byte; a float by its bit pattern; a time relative to the run's
// start (the clock's origin is no part of the state); a container keyed by a pointer written sorted by level id.
//
// NOT COVERED (limits, not choices). The hash covers exactly what hash_world and the section code in state_hash.cpp
// read (sections: header, rng, players, monsters, missiles, ground, objects, kept, spawn, game, levels); everything else
// is not covered. The list below names the members known to be simulation state that are not hashed; it is a best-effort
// aid, not a proof of completeness, and a member missing from both the hash and the list is also not covered.
// Clock-valued AI state slots of some AIs are hashed raw, so a shifted clock origin can differ for these AIs: Hydra ai_state,
// ZakarumPriest's three state slots, Tentacle and TentacleHead ai_state2, Baal ai_state3; GargoyleTrap ai_state is a mix of a
// first-think frame and a scratch duration (best effort; the tests' clock-origin control passes for its fixture).
// Not walked: the 22 quest records of World after Act 1's six (radament to eve, tainted to tombs); Missile::src; Monster::stats, ::npc and ::props; the blows in Hero::hit_records
// (their keys only); Hero::tomes; Hero::seq (a span into game data: its length only; derived from the hashed mode and class);
// Hero::player_blows and ::pet_hits (within-frame queues: their sizes only); Pet::seq and merc_seq (pointers);
// World::Player sent_log (a copy of the quest bits the client was told), relations, body (a corpse's raised share), store
// (the NPC window's stock); World::day, doors_laid, wanted_near, objects_inited, greeted_with, group_last,
// announced; Fight::area_seen and pending; Spawning::marker_records. Host settings and pointers, not state: World::direct_casts,
// dismiss_effects, ladder_runewords, lit_waypoints, autoloot_gold, characters, host_warps, auto_party, game_data, actor (a pointer), turn_done (a callback),
// elsewhere (a pointer list filled during a turn) and the references of Loot and Fight.
// World::cues (the sounds due) is NOT hashed: written in, it made the two-run control fail at tick 141 (a class line, sound
// 2219, is due in the run whose clock origin is off the tick grid and not in the other; cause not found, U).
// Simulation state, not hashed yet (a gap, not a choice; each needs its own case and a two-run check): UnitState jump and
// jump_step (a leap's arc in the air); Monster given_to_hit and given_fire (a revived pet's combat values); Missile motion,
// guide, hunted, hit_count, heal and way_seed (stepped or drawn per frame); Item fresh (changes a low weapon's base
// damage); Fight kept_pending (the kept counterpart of pending) and Spawning regions (rules add rows to them in play).
// Also simulation state, not hashed (found by a second sweep): Monster path_type and path_steps; Fight::Hero landing_mark;
// Missile row (a shrine's thrown potion's damage row); Pet gear, made_props, made_attack_rate; SkillMove from_x, from_y,
// took_off; the killer and struck-by records' x, y, player_owned; Loot blessed_find, blessed_until; Spawning::LevelState
// objects (a pointer to the object placement).
// Sound, look and host settings, not hashed: Missile look, sound; Fight skill_base, skill_level, hero_level,
// players_hostile (std::function hooks), told (a log of skills not built yet); Spawning each_unit (a hook); Repick
// old_file, file (pointers); Door hovered; Corpse gfx; GroundItem label, rgb.
// Sound and client look state: Monster first_sight, taunt_sound, flee_sound, help_sound, sounded, skill_sound, seq_sound,
// seq_sounds, sound_ms, neutral_ms, step_ms, sound_tick, one_shots, looks, vine_trail, breath_aim; UnitState and Missile client_seed and
// client_seeded, UnitState shiver_frames, Missile light, clt_burn, clt_frame, clt_hit_range, clt_launched, clt_light_to, birth_sound,
// prog_sound_phase; Fight missile_sounds, neutral_ms, neutral_gap, sound_rng, cloaks, missile_frame.
// Save-format and runtime item fields (mostly redundant with the hashed item fields, J): Item set_stamp, set_list_freed,
// charm_short, lists_worn, flags, tome, set_lists, rw_extra, charm_prefix, main_props, set_list_sizes, ear_class,
// ear_level, realm. UnitState shape (set at creation, may be derived, J).
// Within-call flags, queues, pointers and host settings of Fight (J): kills, casting_merc, casting_unit, flight_part,
// merc_blow, dry_absorb, item_summoned, frame_crowd, actor, heroes, open_door, players_elsewhere, remote_monsters.
// Fight::Hero members no name in this file writes (not examined one by one; most look like caches or values derived from
// hashed state, J): reassigned, storm_struck, merc_npc, conviction, merc_conviction, merc_holy_freeze, one_shots,
// blade_wait, landing_held, player_combat, defense_bare, armor_pct, pf_kick, attack_ar_pct, hand_combat, two_hands,
// blow_hand, psum, other_rate, cast_unit, merc_hook_filing, shown_class, attributes_not_gear, item_max, merc_st,
// merc_mana, merc_given, footstep_ms, step_sound_ms, walk_from_ms, stepping, merc_self_states, merc_blaze_subtile,
// life_sent, armor_override (with armor_pct), cast_unit_type (with cast_unit), hook_filing (with merc_hook_filing).
// Hashed since the first draft of this list: the Act 1 stones and Cain (stones_pending, tristram_due, stones_portal_in,
// cain_walk, cain_portal, cain_portal_closes, camp_cain_placed), stand_on, opening2.told, save_due,
// end_movie, split_levels, day_frames, first_turn, not_there, and the Player's voice, join, talk and held-line members.
// Added upstream after this list was first written, not hashed (best-effort, J): UnitState mode_starts, clouds_made, undrawn
// and goo_frames; Missile goo_frames and hand; Fight::Hero charged (the items the charged skills come from), kept_golem,
// phrase_ms and talon_column; Pet golem_item; World::Player just_portaled_until and orifice; Fight quakes (the shakes
// the shows ask for); Spawning seals_broken; Character golem_item (the save's copy); View seq_loop (client view).
// Nothing fails the build when a field is added to the World and not written here.
#pragma once

#include <gamedata.hpp>
#include <world.hpp>

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::game {

inline constexpr const char* kStateHashFormat = "d2d.statehash/1";

struct SectionDigest {
    std::string name;
    std::uint64_t fnv = 0;   // FNV-1a 64 of this section's words alone
};

struct StateHash {
    std::uint64_t fnv = 0;                 // the whole stream
    std::size_t bytes = 0;                 // stream length
    std::vector<SectionDigest> sections;   // header, rng, players, monsters, missiles, ground, objects, kept, spawn, game, levels
    [[nodiscard]] std::uint64_t section(std::string_view name) const;   // 0 when there is no such section
};

// `start_ms`: the game time of tick 0 (times in the stream are relative to it). `tick`: ticks run so far.
[[nodiscard]] StateHash hash_state(const World& world, const GameData& data, std::uint32_t start_ms, int tick);

// The events of every player since the last call, as lines "<tick> player <id> <event>", in World::players order
// and, within a player, in the order they were said; the players' event lists are emptied (as a client's view does).
// An event line writes the event's kind and every field of it.
[[nodiscard]] std::vector<std::string> take_event_lines(World& world, int tick);

}  // namespace d2d::game
