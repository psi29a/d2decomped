// SPDX-License-Identifier: GPL-3.0-or-later
// Fighting: the Blood Moor's monsters and missiles, the player's combat
// modes (swing, flinch, block, death) and Fighter (components/rules/
// combat.hpp), hits and kills, damage over time, the merc in a fight,
// potions and regeneration, monster sounds.
#pragma once

#include "ai/units.hpp"
#include "character.hpp"
#include "client/missiles.hpp"
#include "cues.hpp"
#include "fight/hero.hpp"
#include "gamedata.hpp"
#include "gamedata/npc.hpp"
#include "loot.hpp"
#include "spawning.hpp"

#include <combat.hpp>
#include <d2s_items.hpp>
#include <hit_records.hpp>
#include <item_events.hpp>
#include <missile_damage.hpp>
#include <monsters.hpp>
#include <overlays.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <shake.hpp>
#include <skills.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::game {

using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;

// Skill and weapon checks (fight/skill_checks.cpp: what game.exe gates each on).
// Whether a skill runs this start and do function pair.
bool runs(const d2d::rules::Skill& skill, ServerStartFunction start, ServerDoFunction action);
// Whirlwind, Charge, Leap Attack: the skills that move the player.
bool moving_skill(const d2d::rules::Skill& skill);
// The melee skills d2d swings as game.exe does so far; every other swings a plain attack.
bool skill_built(const d2d::rules::Skill& skill);
// A self cast (right click, no target): its aurastate on the caster.
bool self_cast(const d2d::rules::Skill& skill);
// A skill held on state inferno (0xc), its do a tick apart: Inferno, Arctic Blast, Blade Fury.
bool channelled(const d2d::rules::Skill& skill);
// A throwable: a stacking weapon with a weapons.txt missiletype.
bool throwable(const GameData& game_data, const std::string& code);
bool throwing_potion(const GameData& game_data, const std::string& code);
// Throw's weapon gate: the item it would throw is a throwable.
bool throw_ready(const GameData& game_data, const Character& character, bool left = false);
// One hand's item (null: none) against one of a skill's item-type sets, `other` the other hand's.
bool hand_fits(const GameData& game_data, const d2d::d2s::Item* item, const d2d::d2s::Item* other, const d2d::rules::Skill& skill,
               const std::array<std::string, 3>& itypes, const std::array<std::string, 2>& etypes, bool bare);
// The skills' weapon-type gate: the hands fit the skill's item-type sets a and b, either way round.
bool weapon_gate(const GameData& game_data, const Character& character, const d2d::rules::Skill& skill);
// A known skill the character can't use now: drawn greyed, and a cast stops with impossible_1.
bool skill_refused(const GameData& game_data, const Character& character, int id);
inline bool attack_mode(int mode) { return mode == kModeA1 || mode == kModeKK || mode == kModeS1 || mode == kModeS3 || mode == kModeS4 || mode == kModeSQ; }
// A finishing move, which releases the charge-ups' charges: Attack, Dragon Talon, Dragon Tail, Dragon Claw.
bool finisher(const d2d::rules::Skill* skill);

// The character's points in a skill (a class skill's, Attack's and the class's start skills' 1), without gear.
int skill_base_level(const GameData& game_data, const Character& character, int id);
// The character's level in a skill: skill_base_level, then what the gear and `extra` (a shrine's +skills) give.
int skill_level(const GameData& game_data, const Character& character, int id, const std::vector<d2d::d2s::ItemProp>& extra);

struct Fight {
    const GameData* game_data;
    const Level* const& level;             // ClientSession's: where the player is
    d2d::rules::Rng& rng;
    Loot& loot;
    Cues& cues;

    std::vector<Monster> monsters;         // mon_level's (Level::spawns), kept while the game runs
    struct MadeBoss { int id, type, level; };
    std::vector<MadeBoss> made_bosses;     // qualifying unique placements, in creation order (the Golden Bird)
    // A monster by unit id: its index in `monsters`, or -1.
    [[nodiscard]] int monster_index(int id) const;
    int add_monster(Monster monster);                         // its index in the list it joined (a minion's Monster::leader)
    int add_monster(Monster monster, const Level* where);   // into that level's (kept) monsters

    const Level* mon_level = nullptr;                // whose monsters `monsters` are
    AreaSeen area_seen;                              // their spawn areas' "seen" flags (ai.cpp search_target)
    OpenDoor open_door;                              // a monster's door at a think (the world's doors)
    using Hero = FightHero;
    using Curse = Hero::Curse;
    using Leap = Hero::Leap;
    using Charge = Hero::Charge;
    using SelfState = Hero::SelfState;
    using Pet = Hero::Pet;
    using PetSummon = Hero::PetSummon;
    using SkillMove = Hero::SkillMove;
    using MercBuff = Hero::MercBuff;
    using Regen = Hero::Regen;
    using PotionState = Hero::PotionState;
    using Boost = Hero::Boost;
    using Blessing = Hero::Blessing;
    // The players in the game (the World's, join order) and the one acting
    // now: the acting player's state is what `actor` points at, and the loot
    // drops and picks up for them too.
    std::vector<Hero*> heroes;
    // Each unit's place in its room's list (UnitState::room_stamp): a unit seen in a room
    // other than its last gets the next stamp (FUN_0064c2c0 puts it at the head).
    std::uint32_t room_stamps = 0;
    void restamp();
    Hero* actor = nullptr;
    void act_as(Hero& hero);
    // The player of that id, or null (gone).
    [[nodiscard]] Hero* hero_of(int id) const;
    // The acting player's level in a skill: points, and with item bonuses
    // (ClientSession points these at its SkillBar).
    std::function<int(int)> skill_base, skill_level;
    std::function<int(const Hero&, int)> hero_level;   // any hero's skill level, as skill_level for the actor (World binds both)
    // FUN_00554200 for two players: the attacker's relation toward the struck has bit 8 (World binds it).
    std::function<bool(const Hero& attacker, const Hero& struck)> players_hostile;
    // Chill's -50 attackrate / velocitypercent (FUN_0057af80 -> FUN_00623f50).
    [[nodiscard]] int chill_rate(std::uint32_t now_ms) const { return now_ms < actor->chilled ? -50 : 0; }
    // State 0x18's -attackrate / other_animrate on the actor (Hero::slow_rate), 0 when it's off.
    [[nodiscard]] int slow_rate(std::uint32_t now_ms) const { return now_ms < actor->slow_until ? -actor->slow_rate : 0; }
    // A healer's and a well's cure.
    bool cure(std::uint32_t now_ms, bool well);
    int game_difficulty = 0;                         // new_game's
    bool game_expansion = true;                      // new_game's: the acting character's (game +0x70); add_monster marks a classic game's
    bool remote_monsters = false;                    // a game joined on a game.exe host: its monsters (S->C 0xac), none made here
    // The chat box's /players count (DAT_00883d70, FUN_00535780): 0 until
    // set, never reset, so a later game keeps it (new_game leaves it).
    int players_setting = 0;
    // During a split-level turn (World::tick): the players on the other
    // levels who aren't dead, whom `heroes` (this level's) leaves out; 0 otherwise.
    int players_elsewhere = 0;
    // The players a monster's life and experience and NoDrop count
    // (FUN_00535790): every player in the game who isn't dead, or the /players
    // count when it's larger.
    [[nodiscard]] int game_players() const;

    std::unordered_map<const Level*, std::vector<Monster>> kept;   // the other levels', while the player is away
    std::unordered_map<const Level*, std::vector<Missile>> kept_missiles;   // a level's in flight while another has its turn (World::swap_to)
    std::unordered_map<const Level*, std::vector<Missile>> kept_pending;    // and its `pending`
    std::unordered_map<const Level*, std::uint32_t> fought_at;     // when each level last had its frame, ms (stand_down)
    std::unordered_set<const Level*> away_on;                      // the levels with monsters put away (bring_back)
    Spawning spawning;                                   // the game's rooms in play and what they spawned (new_game)
    std::vector<Missile> missiles;         // in flight in the Blood Moor
    int missile_sounds = 0;                // the last Missile::sound handed out
    std::uint32_t neutral_ms = 0, neutral_gap = 0;   // any monster's last Neutral and the ticks till the next may (0x7c88b8 / 0x7c88c0)
    d2d::rules::Rng sound_rng{ 0x5d1u };   // the sounds' own rolls (game.exe's are the client's seed, FUN_004e40a0), apart from the game's
    // The floor's material at (x, y) cells: the first floor tile's DT1 flags, else the level's SoundEnviron
    // Material 1.
    [[nodiscard]] int floor_material_at(float x, float y) const;
    std::vector<Missile> pending;          // made this frame, joining `missiles` after its update (join_pending)
    struct Flying { int sound; std::uint32_t dies; float x, y; int hit_sound; };
    std::vector<Flying> flight_sounds(std::uint32_t now_ms);
    void landing_sounds(std::span<const Flying> flying, std::uint32_t now_ms);   // of those gone since flight_sounds
    void join_pending(std::uint32_t now_ms);
    std::vector<int> told;                 // skills logged as not built yet
    // The stats as a save keeps them: the maxima without items or Battle Orders.
    [[nodiscard]] d2d::d2s::Stats own_stats() const;
    [[nodiscard]] std::int64_t own_stat(int id) const;   // one of own_stats()'s
    [[nodiscard]] int merc_cry_stat(int stat) const;
    void merc_buff_events(Foe& foe, std::uint32_t now_ms);
    // Frozen Armor's event (2, FUN_005cac50) on the monster that struck its wearer: `length` the wearer's calc1, its cold pierce.
    void frozen_armor_freeze(std::size_t monster_index, int length, int cold_pierce, std::uint32_t now_ms);
    // A footstep at subtile (x, y): written over the oldest, the cursor on.
    void footstep(int x, int y, std::uint32_t now_ms);

    // A fresh game at `difficulty`: its monsters, nothing in flight.
    void new_game(int difficulty);
    // The save's merc joins: its fighting stats at its experience. Its unit seed is made now (merc_seed)
    // unless it comes with the save (`from_save`: player_joins makes it in the load's order).
    void merc_joins(bool from_save = false);
    // A merc unit's seed as FUN_005774f0 makes it (FUN_00555230 type 1): a game seed step, then its stat
    // init's draws on it (make_monster: its look off the level's region, its life, MonProp, MonEquip).
    void merc_seed();
    // The player joins with `own_records` item records in its save (its list and its corpse's, a socketed
    // item each a record) and `merc_records` in its merc's list: its unit seed is a game seed step, then
    // each record made a unit takes two; its saved merc is made between the two lists (merc_seed).
    void player_joins(std::size_t own_records, std::size_t merc_records = 0);
    // A player coming near the merc: its client is given it (FUN_00571f90),
    // SetStat(0x148, (x + y) & 0xffff); one gone off forgets it (merc_given).
    void merc_gives();
    [[nodiscard]] bool merc_near(const Hero& hero) const;   // within the 30-cell window a client is sent it in
    // The merc's stats and skill levels for its experience.
    void merc_level_stats();
    // Back in camp after dying: full life, mana and stamina, no potions or poison working.
    void revive(std::uint32_t now_ms);

    // Keys 1-4 drink the belt's bottom-row potion in that column.
    void drink(int col, std::uint32_t now_ms);
    // Shift with the key: the merc drinks it.
    void feed_merc(int col, std::uint32_t now_ms);
    // A healing, antidote or thawing potion in hand given to the merc: true when it drank it.
    bool feed_merc_item(const d2d::d2s::Item& item, std::uint32_t now_ms);
    std::int64_t golem_share(std::int64_t healing);     // what's left of a drink's life (256ths) once a Blood Golem has had its part
    void merc_drinks(const std::string& code, std::uint32_t now_ms);
    void drink_item(int id, std::uint32_t now_ms);
    void potion(const std::string& code, std::uint32_t now_ms);
    // A misc.txt pSpell 6 potion's state on the player (antidote, thawing), or on the merc.
    void drink_state(const GameData::StateSpell& spell, std::uint32_t now_ms);
    void merc_drink_state(const GameData::StateSpell& spell, std::uint32_t now_ms);
    // The spell's state into `states` for its length on `env`, its stats set: the ones set, none when it's too short.
    std::vector<std::pair<int, int>> put_drink_state(std::vector<PotionState>& states, const GameData::StateSpell& spell,
                                                     const d2d::rules::CalcEnv& env, std::uint32_t now_ms);
    // Every state of the player's that `ends` names leaves it, whichever list holds it: true when one did.
    bool end_player_states(const std::function<bool(std::string_view)>& ends);
    void end_disguise(std::uint32_t now_ms);                 // the wolf's or bear's shape off (FUN_00646020)
    // Potions and poison, then the steady regeneration: replenish life (hpregen, N/256 a tick) and mana.
    void apply_regen(std::uint32_t now_ms, std::uint32_t last_ms);
    // A monster's new mode sounds off (MonSounds.txt): an attack's cry (at
    // its chance) and weapon, get-hit, death, each after its delay in ticks.
    void monster_sounds(Monster& monster, std::uint32_t now_ms);
    // A skill start's cast overlay on its caster's one-shots `shown`: the player's, a monster's, the merc's or a
    // pet's.
    void start_cast_overlay(const d2d::rules::Skill& skill, bool from_item, d2d::rules::OneShots& shown, std::uint32_t now_ms) const;
    // What the character wears (the save's appearance, else the class's starting gear).
    [[nodiscard]] const GameData::Appearance& gfx() const;
    // The hero's AnimData record in player mode `mode`: its disguise's monster's, else its class's in its gear.
    [[nodiscard]] const GameData::AnimTiming& player_anim(int mode) const;
    // The monster look a Werewolf / Werebear state gives the hero in player mode `mode`, none without one.
    [[nodiscard]] std::optional<GameData::Disguise> player_disguise(int mode) const;
    // A shapeshifted hero's swing rate when it starts from player mode `from`, 0 for AnimData's (rules::shifted_attack_speed).
    [[nodiscard]] int shifted_rate(int from) const;
    // A swing takes attack_ticks for the item attack speed and weapon speed; a cast takes cast_ticks (FCR),
    // get-hit and block recover faster with FHR / FBR (rules::speed_frames on the base frame count).
    void set_pmode(int mode, std::uint32_t now_ms);
    // ms from the mode's start to its action frame: an attack's is the tick FUN_005539b0 files it on (attack_action_tick), any other mode's the
    // action frame scaled by prate.
    [[nodiscard]] std::uint32_t action_at() const;
    // Impact and the class cry.
    void play_player_hit(std::uint32_t now_ms);
    void do_sounds(std::uint32_t now_ms);           // the skill's do: its dosound, and tgtsound on its target
    // What only a client shows of a cast (client/casts.cpp): its cltstfunc's and cltdofunc's own missiles.
    Missile* lay_sight(const std::string& name, int lvl, float x, float y, std::uint32_t now_ms);
    static void send_sight(Missile& made, int off_x, int off_y);
    void monster_shows(Monster& monster, std::uint32_t now_ms);
    void sheds_blood(Monster& monster, int count, bool seldom, std::uint32_t now_ms);
    std::uint32_t wounds_bled_ms = 0;               // Open Wounds' next drop, one for every bleeder (DAT_007c78b0)
    void start_sights(const d2d::rules::Skill& skill, int lvl, float x, float y, float to_x, float to_y, std::uint32_t now_ms);
    void revive_sight(const d2d::rules::Skill& skill, int lvl, const Monster& corpse, std::uint32_t now_ms);
    void corpse_sights(const d2d::rules::Skill& skill, int lvl, const Monster& corpse, d2d::rules::Rng& seed, std::uint32_t now_ms);
    void ring_sight(const d2d::rules::Skill& skill, int lvl, int range, float to_x, float to_y, std::uint32_t now_ms);
    void blood_sight(const d2d::rules::Skill& skill, int lvl, const UnitState& unit, int kinds, d2d::rules::Rng& seed, std::uint32_t now_ms);
    void do_sights(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    void light_cast(UnitState& unit, const d2d::rules::Skill& skill) const;
    [[nodiscard]] int cast_light(const d2d::rules::Skill& skill) const;   // the caster's light from its start to its do
    void light_monster_cast(Monster& monster, const d2d::rules::Skill& skill) const;
    void sanctuary_gleams(std::uint32_t now_ms);
    void town_sights(std::uint32_t now_ms);   // a town's frame of the state functions' sights
    void blade_sights(std::uint32_t now_ms);  // a client frame of the actor's Blade Fury, its blades the client's own
    void falling_rock(const d2d::rules::Skill& skill, int lvl, float x, float y, std::uint32_t now_ms);
    void release_sights(const d2d::rules::Skill& skill, int lvl, int radius, float x, float y, std::uint32_t now_ms);
    [[nodiscard]] bool dead() const;
    // State 0x36 (uninterruptable, FUN_005544b0) on the player: a Whirlwind,
    // Leap or Leap Attack under way (their starts set it, their ends clear it).
    [[nodiscard]] bool uninterruptable() const { return actor->leap || (actor->smove.active && (actor->smove.fly || actor->whirl_next != 0)); }
    // Life 0 and the death plays (DT, then DD).
    void die(std::uint32_t now_ms);

    // The player as combat sees them.
    [[nodiscard]] d2d::rules::Fighter player_fighter(d2d::rules::Fighter* kick = nullptr,
                                                     const d2d::rules::StatSum* states = nullptr,
                                                     const std::vector<d2d::rules::PassiveStat>* passives = nullptr,
                                                     d2d::rules::StatSum* sum_out = nullptr,
                                                     const d2d::d2s::Item* only_hand = nullptr, bool melee = false) const;
    // `only_hand`: that weapon in hand as the wielded one and the other hand's weapon's stats off, as
    // FUN_00627910 sets them for one hand of two (FUN_004e9260 / FUN_004e9300, the panel's dual line).
    // `melee`: the melee masteries whatever the skill in use (the panel's lines pick their own).
    // The player's fighter this frame, with the self states' aurastats
    // (FUN_005c6cc0): skill_armor_percent and armor_override_percent as %
    // of the panel defense (the override after), damageresist to DR %;
    // every other aurastat but life joins the stat sum (below).
    void update_fighters(std::uint32_t now_ms);
    // Stats 0..3 whole as they stand now: its own, the gear's as it is worn now, the passives' and states'.
    [[nodiscard]] std::array<int, 4> attribute_totals() const;

    // What calcs ask of the player (skills.hpp).
    [[nodiscard]] d2d::rules::CalcEnv calc_env();
    // The merc's: its level, no skills or stats behind it (mercs have no synergies).
    [[nodiscard]] d2d::rules::CalcEnv merc_calc_env();
    // A swing starts: the skill in use when it's built, paid for from mana; short of mana, a skill with
    // AttackNoMana swings a plain attack instead, any other doesn't swing.
    bool start_swing(std::uint32_t now_ms, bool shown = false);
    // Start an explicit touch/controller location swing without changing pointer casts.
    bool start_direct_swing(std::uint32_t now_ms);
    // Short of mana for a skill (the client's FUN_00647960 reason 1:
    // FUN_00647540's cost, FUN_006440f0's startmana) the class says so: message
    // 0x15 (table 0x711ddc) -> FUN_004cb9c0, the class table's +0xc,
    // <class>_needmana_1 (class_voice).
    void need_mana(std::uint32_t now_ms);
    // Reason 0x13 (status 2, skill_refused): the class table's +8,
    // <class>_impossible_1 (amazon 0xb89), as need_mana.
    void impossible(std::uint32_t now_ms);
    // The acting player's action at (x, y) cells: its facing turns there a step a frame (turn_to).
    void turn_toward(float x, float y);
    // FUN_004cb9c0's messages 0x13..0x18: the class line on the player, none
    // while one of its speech lines plays (FUN_004b9e90: Cue::hush); the
    // last line again within 75 client frames of it is skipped, on the
    // client (Cues::repeat_line), as game.exe's client does it.
    void class_voice(std::string_view name, std::uint32_t now_ms);
    // An SQ skill plays its sequence at the attack's speed; with no frames for the weapon it swings once.
    void start_sequence(std::uint32_t now_ms);
    [[nodiscard]] std::span<const d2d::rules::SeqFrame> skill_sequence() const;   // the swing skill's frames for the weapon, none for a plain mode
    // The movement a moving skill starts with (its srvstfunc).
    void start_move(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    // Where the frames stand: the frame index (looping or held on the
    // last) and how many event-1 frames have passed since the start.
    [[nodiscard]] std::size_t seq_at(std::uint32_t now_ms) const;
    [[nodiscard]] int seq_events(std::uint32_t now_ms, int event = 1) const;   // the frames with `event` past
    // What the player shows in a sequence: its frame's mode, and a start
    // time that lands the renderer (frame = elapsed / ms_per_frame) on it.
    [[nodiscard]] std::pair<int, std::uint32_t> seq_view(std::uint32_t now_ms) const;
    // The swing's animation: KK for kicks, S1 for Smite, else A1.
    [[nodiscard]] int swing_mode() const;
    [[nodiscard]] bool skill_in_use() const;     // the unit's mode holds a used skill (FUN_00620250 non-null): a swing or a cast
    [[nodiscard]] bool hit_interrupts();   // a big hit may put the player in a get-hit now (FUN_005809d0: FUN_0057edd0 and FUN_0057eec0)
    // What the swing's skill adds to the blow.
    [[nodiscard]] d2d::rules::Swing swing();
    // A melee skill's hit at `lvl` with `env`'s calcs: swing()'s, and the merc's (Jab, Bash, Stun).
    [[nodiscard]] d2d::rules::Swing skill_swing(const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, bool by_player);

    // A hit on monster i (the player's or the merc's): blocked, it blocks; otherwise the damage, life/mana leech
    // (the player's), poison and bleeding over time, a chill, a knockback.
    // `striker`: the Foe::id it came from (-1 none), kept even on a miss or
    // A melee swing's `attack_event` raises the player's event 7 (skill on attack) before the take, hit or not.
    bool land(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_player, std::uint32_t now_ms, int striker, bool attack_event = false);
    void player_thorns(std::size_t target, const d2d::rules::Blow& blow);   // a MonProp thorns monster's flat value back on the player's melee blow that landed, through the whole hero's DR
    void merc_strike(std::size_t target, const d2d::rules::Swing& swing, std::uint32_t now_ms);   // the merc's melee blow on a monster, and its thorns back
    // Clay Golem's damagedinmelee event, on a pet whose summoning skill hooks it.
    void clay_slows(const Pet& pet, const Foe& foe, std::uint32_t now_ms);
    void pet_strike(Pet& pet, std::size_t target, const d2d::rules::Blow& blow, std::uint32_t now_ms);   // a pet's melee blow, and its thorns back
    // A monster with GH and KB modes knocked back away from (from_x, from_y): land's knockback, a monster foe's (Smite, MonProp knock).
    void knock_back(Monster& target, float from_x, float from_y, std::uint32_t now_ms);
    // A landed hit's event 4 on it (Monster::struck_event), after its get-hit and knockback.
    void struck_event(Monster& target, bool knockback) const;
    // A monster foe's landed blows of a tick, one damage record each; true when they kill it.
    auto take_blows(Monster& struck, const Foe& foe, std::uint32_t now_ms) -> bool;

    // Poison and bleeding tick on the monsters near the player.
    void monster_dots(std::uint32_t now_ms, float elapsed);

    // The player's swing: the hit lands on the attack's event frame (at the
    // swing's own speed) — player_blow: hit chance, the monster's block,
    // deadly strike, resistances, elemental damage, crushing blow, leech.
    // The swing's hits: a sequence's on each of its event-1 frames, else
    // one on the attack's event frame.
    void strike(std::uint32_t now_ms);
    void hit(std::uint32_t now_ms, float reach = -1.f);   // reach < 0: game.exe's (FUN_0057ec10); else the cells
    // The swing's blow on the hostile player it's at (attack_player), into their player_blows.
    // A missile's blow on `target` (strike's, the defender's rolls on `struck_seed`); `function`: the row's damage function.
    // `struck_monster`: the monster it is at, -1 a player: its owner's skills on hit are cast at it as the hooks run.
    d2d::rules::Blow missile_hit_blow(Missile& missile, const d2d::rules::Target& target, d2d::rules::Rng& struck_seed, int& freeze,
                                      d2d::rules::MissileRoll* roll, bool direct, d2d::rules::MissileFunction& function,
                                      const d2d::rules::HitLengths& lengths = {}, int struck_monster = -1, std::uint32_t now_ms = 0);
    void hit_player(std::uint32_t now_ms, float reach);
    // A blow on a player into their player_blows, the actor's leech with it; true when it hit.
    bool land_on_player(Hero& struck, const d2d::rules::Blow& blow);
    // A blow's record in the struck player's frame.
    [[nodiscard]] static d2d::rules::Taken taken_of(const d2d::rules::Blow& blow);
    // One of the actor's pets' blows on a hostile player, into their pet_hits, with what a melee hit raises
    // (its slow, their thorns); true when it hit.
    bool pet_hits_player(Pet& pet, Hero& struck, const d2d::rules::Blow& blow, std::uint32_t now_ms, bool melee);
    // The actor's missile reaching a hostile player (FUN_005a8730's type 0): true, it ends.
    bool player_missile_hits(Missile& missile, Hero& struck, std::uint32_t now_ms);
    // The missile's blow on a hostile player, landed as its shooter's (a pet's through pet_hits_player); `lengths`,
    // `roll` and `direct` as strike's.
    void missile_on_player(Missile& missile, Hero& struck, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths, d2d::rules::MissileRoll* roll, bool direct);
    // `struck` as a player's blow takes it (rules::player_target), the attacker's game's leech divisors.
    [[nodiscard]] d2d::rules::Target player_struck(const Hero& struck) const;
    // `struck` is a hostile player the actor can strike: another hero, not dying or dead (FUN_00554200).
    [[nodiscard]] bool may_strike(const Hero& struck) const;
    // The swing's blow at a monster as it stands now: the to-hit roll, the damage, what it leaves.
    Hero::BuiltBlow build_blow(std::size_t monster_index, bool stored = false);
    // The same at `target` (a monster's, a hostile player's), its block on `struck_seed`; `knock_column` the calc a
    // Talon's last kick reads there (rules::knockback_calc).
    // `stored`: kept for the skill's do, its strike hooks not run yet.
    Hero::BuiltBlow build_blow(const d2d::rules::Target& target, d2d::rules::Rng& struck_seed, int knock_column, bool stored = false);
    // A stored blow's strike hooks, now that it resolves on `target` (FUN_0057d4f0 -> FUN_0057c6c0); `struck_monster` as above.
    void resolve_hooks(Hero::BuiltBlow& made, const d2d::rules::Target& target, int struck_monster, std::uint32_t now_ms);
    [[nodiscard]] d2d::rules::UnitKey player_key() const { return { 0, actor->id }; }   // the player as unit lists name it

    // Charged Strike: calc1 of its missile from the monster struck, on away from the player (to twice its spot
    // less the player's), each wandering as Charged Bolt's.
    void strike_bolts(const d2d::rules::Skill& skill, std::size_t monster_index, std::uint32_t now_ms);
    // The same from the unit struck at `centre`: `struck_key` its key in the missiles' struck lists (Missile::struck).
    void strike_bolts(const d2d::rules::Skill& skill, const UnitState& centre, int struck_key, std::uint32_t now_ms);
    // A monster Conversion or Mind Blast turned (its state already on): good,
    // no target, and down to the caster's level when above it.
    void turn_good(Monster& turned, int caster_level);
    // Corpse i goes up (Corpse Explosion, Death Sentry's 'mon death sentry'): rules::corpse_blast_fine, calc3 %
    // of it fire and the rest physical, on what its aurafilter takes within half the aurarange.
    void corpse_blast(const d2d::rules::Skill& skill, int lvl, std::size_t corpse_index, int caster_level, int fire_pierce, std::uint32_t now_ms);
    // Skills that act where they're cast, with no missile of their own.
    [[nodiscard]] static bool spot_skill(const d2d::rules::Skill& skill);
    // Who casts a skill: where from, at what level, at which monster (-1
    // none) and point, and whether it's the merc's (its missiles strike with
    // its damage, attack rating and level).
    // pet: a summon's cast; unit_id its Monster::id, the striker its hits
    // record (FUN_00621d50 keeps the summon's own unit).
    struct Caster { float x = 0, y = 0; int level = 1, target = -1; float to_x = 0, to_y = 0; bool merc = false, pet = false; int unit_id = -1; int target_player = -1; };
    [[nodiscard]] int striker_of(const Caster& caster) const { return caster.unit_id >= 0 ? caster.unit_id : caster.merc ? merc_foe_id() : player_foe_id(); }
    [[nodiscard]] Caster player_caster(int skill) const;
    // The caster's unit seed: the merc's, the summon's (Caster::unit_id) or the player's.
    d2d::rules::Rng& caster_seed(const Caster& caster);
    // A blow's striker's (land's `striker`): the merc's, a pet's, a monster's or the player's.
    d2d::rules::Rng& striker_seed(int striker);
    bool casting_merc = false;             // launch() marks what's fired as the merc's
    int flight_part = 3;                   // spot's Dragon Flight: 1 the flight, 2 the kick (one event's, FUN_005d7850), 3 both
    int casting_unit = -1;                 // ... and as a summon's (Missile::striker)
    void spot(const d2d::rules::Skill& skill, std::uint32_t now_ms) { spot(skill, now_ms, player_caster(skill.id)); }
    void spot(const d2d::rules::Skill& skill, std::uint32_t now_ms, const Caster& caster);
    // The skill's own element on its hit (FUN_0056e0c0: EMin..EMax with
    // brackets, synergy and the element's mastery (flag 1); Power Strike's
    // lightning, Poison Dagger's poison). Stun is elsewhere.
    void skill_element(d2d::rules::Fighter& fighter, const d2d::rules::Skill& skill);
    void add_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t until);
    // A state an item's cast puts on the merc, the player's own add_state's rules; false for a kind d2d's merc can't hold.
    bool merc_add_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    void merc_blaze(std::uint32_t now_ms);
    void self_state(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    // Werewolf / Werebear's shift back.
    bool shift_back(const d2d::rules::Skill& skill);
    // A state's States.txt group, 0 none.
    [[nodiscard]] int state_group(const std::string& aurastate) const;

    // A self cast's state: auralen frames — none (Bone Armor, Cyclone Armor) lasts until its absorb is spent.
    // Returns false when the skill refuses the cast (Cloak of Shadows while already active, FUN_005d6630).
    bool start_state(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    [[nodiscard]] const SelfState* state_of(std::string_view name) const;
    // The player's buffs as the fight goes.
    int absorb(Foe& foe, std::uint32_t now_ms);
    // Takes back out the Inferno records (hit 55) that find no mana once the frame's earlier records had their absorbs,
    // with what each added: such a hit makes no record at all. Run before anything reads the frame's blows.
    void drop_dry_infernos(Foe& foe, std::uint32_t now_ms);
    bool dry_absorb = false;             // absorb on a copy (drop_dry_infernos): no sound
    const Crowd* frame_crowd = nullptr;  // the units world() runs with, while it runs: an item cast's spot test
    void buff_events(Foe& foe, std::uint32_t now_ms);
    void frozen_armor_events(const Foe& foe, std::uint32_t now_ms);   // Frozen Armor's freeze, after the absorbs (hurt_side)
    // Chilling Armor's answer, after the frame's missiles have struck.
    void return_fire(const Foe& foe, std::uint32_t now_ms);
    // A monster's answer (its self state's srvmissilea) to the player's or
    // merc's ReturnFire missile striking it.
    void monster_return_fire(std::size_t monster_index, const Missile& missile, bool by_merc, std::uint32_t now_ms);
    void buff_tick(std::uint32_t now_ms);
    // Hurricane's debris round the acting player this frame, while its state is on: the client's, a sight only.
    void hurricane_debris(std::uint32_t now_ms);
    // The skill states on the monsters (their curse and cry slots): what
    // they add up to this frame.
    void monster_states(std::uint32_t now_ms);
    // A charge-up's hit lands: one more charge (up to 3), for auralencalc
    // ticks more (FUN_005d3320), and its prgsound row for the count on the
    // unit (`unit`, at x, y; rules::sound_ids::charge_up).
    void charge(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    void charge(std::vector<Charge>& held, const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms, std::uint64_t unit, float x, float y);
    // What the charges add to a finishing blow (FUN_005d3ba0 / FUN_005d3ac0,
    // at the higher of the stored level and today's), and progressive_tohit's
    // par4 a charge as the swing's to-hit %.
    void add_charges(d2d::rules::Fighter& fighter, d2d::rules::Swing& swing) { add_charges(actor->charges, fighter, swing, true); }
    // The player's charges' progressive_tohit: Dragon Flight's to-hit % on top of its own.
    [[nodiscard]] int progressive_tohit();
    void add_charges(const std::vector<Charge>& held, d2d::rules::Fighter& fighter, d2d::rules::Swing& swing, bool player_levels);
    // A row with no Skill: its own physical and element at level lvl with their synergies (DmgSymPerCalc,
    // EDmgSymPerCalc on `env`), the weapon at its SrcDamage.
    [[nodiscard]] d2d::rules::MissileDamage row_damage(const GameData::MissileInfo& missile_info, int lvl, const d2d::rules::CalcEnv& env, int skill_id) const;
    // The skill whose damage a missile's hit takes (FUN_0064b860), null for a row with no Skill (row_damage's).
    [[nodiscard]] const d2d::rules::Skill* damage_skill(const Missile& missile) const;
    // A finishing hit on monster `on` releases every charge (FUN_005d5220):
    // with n charges (1..3) the skill's srvprgfunc n runs — prgstack skills
    // (Fists of Fire, Claws of Thunder, Blades of Ice) run 1..n, each with
    // the count set to its own — at the charges' level or the skill's now,
    // whichever is higher; then the charges are gone. d2d runs:
    //   38 (FUN_005d3e80): the skill's physical and element (FUN_0056e170,
    //      FUN_0056e0c0) on every monster within prgcalc n subtiles of it;
    //   36 (FUN_005d4db0): a nova of the count's missile round it
    //      (FUN_0056d400), calc1 added to its velocity;
    //   39 (FUN_005d3f90): prgcalc n squared tries at points within that
    //      many subtiles (rules::release_scatter_offset), each a missile of
    //      the count's (fire, ice cubes), drawn on {a step of the caster's
    //      seed, 666};
    //   40 / 41 (FUN_005d5010 / FUN_005d5080, Royal Strike's first and
    //      third) and 37 / 143 (FUN_005d4e70 / FUN_005d4f40): prg's notes.
    // The count's missile (FUN_005d3cf0): 1 srvmissilea, 2 b, 3 c.
    void release(std::size_t monster_index, std::uint32_t now_ms) { release(actor->charges, monster_index, now_ms, true, actor->seed); }
    // `seed`: the releasing unit's (the player's, a Shadow's): the prg's rolls are on it.
    void release(std::vector<Charge>& held, std::size_t monster_index, std::uint32_t now_ms, bool player_levels, d2d::rules::Rng& seed);
    void release(std::vector<Charge>& held, float target_x, float target_y, std::uint32_t now_ms, bool player_levels, d2d::rules::Rng& seed);
    void prg(const d2d::rules::Skill& skill, ServerDoFunction func, int count, int lvl, float target_x, float target_y, std::uint32_t now_ms, d2d::rules::Rng& seed);
    void prg(const d2d::rules::Skill& skill, ServerDoFunction func, int count, int lvl, float target_x, float target_y, std::uint32_t now_ms);
    // Dragon Tail's kick hit.
    void dragon_tail(const d2d::rules::Skill& skill, std::size_t target, int phys, std::uint32_t now_ms);
    void dragon_tail(const d2d::rules::Skill& skill, const UnitState& centre, int phys, std::uint32_t now_ms);   // round a kicked player too
    // Rabies on a unit for `length` frames (FUN_005c7db0): `struck` a monster index, or -2 - 2 x Hero::id.
    void rabies_infect(int struck, int length, const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    // A Rabies plague's frame (do 30): it rides its unit and sends the contagion; `age` its frames since made.
    void rabies_plague(Missile& plague, const d2d::rules::Skill& skill, int age, std::uint32_t now_ms);
    // The contagion's frames left (hit 53, dmg 11: data less the game frame) when it may infect, else nullopt.
    [[nodiscard]] std::optional<int> contagion_left(const Missile& contagion, int frame);

    // A unique's mods in the fight (uniques.hpp, monsters.md "Boss mods in the fight"), each tick.
    void boss_events(std::span<Foe> foes, std::uint32_t now_ms);
    // A boss's missile from where it stands, at level mlvl / 2 (at least 1), the row's own element.
    void boss_missile(const Monster& monster, const char* name, float dx, float dy, const std::shared_ptr<std::vector<int>>& ring, std::uint32_t now_ms, int missile_level = -1);
    // Fire Enchanted's death blast (uniques.hpp fire_blast): physical and fire, each a 64th of the roll in
    // 256ths, on everyone within difficulty + 4 subtiles; the corpse's guts (monstercorpseexplode).
    void fire_blast(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms);
    void death_damage(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms);   // MonStats deathDmg, as its death starts
    void corpse_guts(const Monster& monster, std::uint32_t now_ms);                   // monstercorpseexplode on it, looks alone
    void death_look(std::string_view missile, const Monster& monster, std::uint32_t now_ms, bool about = false);   // `about`: its four diagonals too
    void redeemed_look(const Monster& corpse, std::uint32_t now_ms);                  // the soul let go and its sound
    // Umod 33's (a suicide minion's) death blast: its A1 roll as physical
    // and its aip1's element, within its aip4 (fight/).
    void suicide_blast(Monster& monster, std::span<Foe> foes, std::uint32_t now_ms);
    [[nodiscard]] bool blast_reaches(const Monster& monster, const Foe& foe, int radius) const;
    // MonUMod 22's death hook (rules::killself_hooks): killself on the
    // monsters about the boss; Radament's and Mephisto's death missiles.
    void quest_death(Monster& boss, std::uint32_t now_ms);
    // A show's control (client/shows.cpp) at (x, y) cells, level 1; nullptr with no such row.
    Missile* start_show(std::string_view name, float x, float y, std::uint32_t now_ms);

    // What the killer's kill event (9) carries for its gear: none raised (a reflected record, a monster's or a
    // pet's kill), no record (a death by its life alone), a weapon hit's record (hit flag 0x20), another's.
    enum class KillRecord : std::uint8_t { none, no_record, weapon, other };
    // Monster i died (the player's or the merc's doing): the player gets the
    // experience, its pack may scatter, it drops its loot.
    void killed(std::size_t monster_index, std::uint32_t now_ms, bool credit = true, KillRecord record = KillRecord::no_record);
    // A monster as a foe of the monsters' side (a converted one's, a revived pet's), and those blows landing on it.
    [[nodiscard]] auto monster_foe(Monster& monster, std::uint32_t now_ms) -> Foe;
    void land_on_monster(std::size_t monster_index, const Foe& foe, std::uint32_t now_ms, bool by_pet = false);
    [[nodiscard]] Monster* pet_monster(int id);
    // Hit 31's leech: the live shooter (a monster's or a pet's Monster::id) gains `rolled` 256ths of life, up to its max.
    void leech_shooter(int owner, int rolled);
    // Hit 43's heal on the unit behind a foe (a player, a merc, a pet, a monster), the draw on `seed`.
    void vortex_heals(const Foe& foe, const Missile& missile, d2d::rules::Rng& seed, std::uint32_t now_ms);
    // The player whose pet has that Monster::id, or null (FUN_0058f0d0's owner, a player).
    [[nodiscard]] Hero* pet_owner(int id) const;
    // Every revived pet's unit id and its owner (Hero::id), this game: a kill by its shot is that hero's after the
    // pet is gone too (game.exe's unit outlives it).
    std::vector<std::pair<int, int>> revived_ids;
    // The killer's merc's share of it (rules::merc_kill_exp) and its level, its gear's skills on
    // level-up; the owner's unit event 0x5b on a level-up (FUN_00553380) isn't traced or played.
    void merc_share(const Monster& monster, std::uint32_t now_ms);
    bool merc_blow = false;                // the blow being landed is the merc's (its strike, arrow or skill missile)
    bool item_summoned = false;            // item_cast summoned: the missile pass puts its pet foes' seeds back (tick)
    // The players in the game (game_players: the /players count when it's larger) and those of them alive (the
    // party on the level: one screen), for NoDrop (Loot::drop); alone, game_players() and 1.
    [[nodiscard]] std::pair<int, int> drop_counts();
    // The acting player's share of a kill: its level penalty (kill_exp),
    // item_addexperience, the experience (levels gained, their sound).
    void gain_exp(std::int64_t share, const Monster& monster, std::uint32_t now_ms);
    // After rules::gain_exp raised the acting player's level from `before`'s: the panel at the
    // new level, the maxima raised by what it adds to the gear's share, the refill to them, then
    // the gear's skills on level-up.
    void levelled_up(const d2d::d2s::Stats& before, std::uint32_t now_ms);
    struct Kill { int type; float x, y; int level; int super = -1; int id = -1; int killer = 0; int align = 0; };   // align: the dead one's side; super: its SuperUniques row; id: its unit id; killer: the player's (Hero::id), 0 a monster's
    std::vector<d2d::rules::Quake> quakes;         // the shows' since the World last took them
    std::optional<ClientView> screen;              // the one screen this level shows on, set before each tick; none with LAN players
    std::vector<Kill> kills;                       // since the World last looked (its quests' death hooks)
    std::vector<int> cloaks;                       // Cloak of Shadows' state (153) put on a player or a Shadow since then: its auralen

    // The merc as a fighter: its hireling damage, attack rating, defense.
    [[nodiscard]] d2d::rules::Fighter merc_fighter() const;
    // The friendly auras (do 65) covering (x, y) cells: the player's, the
    // merc's and a totem's, each while (x, y) is within its aurarangecalc
    // subtiles of its holder, at the holder's level and calc env.
    // `by_hero`: the hero itself holds it (its own aura or its gear's), so its passivestats are its too.
    struct AuraOn { const d2d::rules::Skill* skill = nullptr; int level = 0; d2d::rules::CalcEnv env; bool by_hero = false; };
    // `taker`: whose they are asked for, none the player, else its merc or a pet: its own aura needs no filter.
    [[nodiscard]] std::vector<AuraOn> friendly_auras(float x, float y, const Monster* taker = nullptr) const;
    // The aura states on a unit at (x, y) whose own aura is `own_aura` (0 none), by
    // States.txt name, for its look: its own aura's, then the friendly auras it stands in.
    [[nodiscard]] std::vector<std::string_view> aura_states_on(float x, float y, int own_aura, const Monster* taker = nullptr) const;
    // The aurastates of `hero`'s gear's auras on their holder (the merc's with `merc`), and its gear's own states:
    // each do puts its aurastate on its caster as it pulses (FUN_0056b740), in a town too.
    [[nodiscard]] std::vector<std::string_view> gear_aura_states(const Hero& hero, bool merc) const;
    // The same names from a list of auras (auras_of's, several heroes' joined).
    [[nodiscard]] std::vector<std::string_view> aura_states_of(int own_aura, const std::vector<AuraOn>& auras) const;
    // Whether an aura's filter takes the unit asked about, from its holder's spot (from_x, from_y).
    // `holder`: the merc or pet that holds it, none the hero itself.
    using AuraFilter = std::function<bool(const d2d::rules::Skill&, const Monster* holder, float from_x, float from_y)>;
    // `from`'s auras (its own, its merc's, its totems') covering (x, y) that `takes` passes, one of each state.
    [[nodiscard]] std::vector<AuraOn> auras_of(const Hero& from, float x, float y, bool enemy, const AuraFilter& takes) const;
    // A player at (x, y) by FUN_0056b3e0's type 0 (`ally`: FUN_00554de0 to the aura's holder; `dead`: a ghost).
    [[nodiscard]] bool player_takes(std::uint32_t filter, float x, float y, bool dead, bool ally, float from_x, float from_y) const;
    // Concentration's share at (x, y) of a skill with that Param1, %: Blessed Hammer's.
    [[nodiscard]] int concentration_share(float x, float y, int param1) const;
    // The enemy auras (do 66, Holy Freeze's 81) over the monster the same way.
    [[nodiscard]] std::vector<AuraOn> enemy_auras(const Monster& monster) const;
    // `taker`: for an enemy aura, the monster its filter must take; for a friendly one, friendly_auras'.
    [[nodiscard]] std::vector<AuraOn> auras_at(float x, float y, bool enemy, const Monster* taker = nullptr) const;
    // An enemy aura's pulse (do 66 / 81 with an EType): its element at every
    // live monster within its aurarange of (x, y), struck by `striker`.
    void enemy_pulse(const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, float x, float y, const std::array<int, 4>& pierce, int striker, std::uint32_t now_ms);
    // What the merc wears (World::character.merc_items): its items' stats
    // summed (sockets, set bonuses), the weapon's own, its weapon and shield,
    // the items' own defence (after their enhanced defence), defence per level.
    // `sum` has the per-level stats' shares at its level; life per level's apart, in 256ths.
    struct MercGear {
        d2d::rules::StatSum sum{}, weapon_sum{};
        const d2d::d2s::Item *weapon = nullptr, *shield = nullptr;
        std::int64_t item_def = 0, per_level = 0, life_per_level = 0, mana_per_level = 0;
    };
    [[nodiscard]] MercGear merc_gear(const Hero& hero) const;   // any player's merc (a party member's FHR)
    // A monster unit's worn `items` at its `unit_level`: every one, or of the hands' weapons only `swinging` (one), or none.
    enum class Hands { both, one, none };
    [[nodiscard]] MercGear worn_gear(const std::vector<d2d::d2s::Item>& items, int unit_level, Hands hands = Hands::both, const d2d::d2s::Item* swinging = nullptr) const;
    [[nodiscard]] MercGear merc_gear() const { return merc_gear(*actor); }
    // The merc's curse's, potions', friendly auras' and a boss's Holy Freeze list's stats into `sum`.
    void merc_state_stats(d2d::rules::StatSum& sum) const;
    // A boss's Holy Freeze list on the merc (Hero::merc_holy_freeze, dropped at its end by merc_foe and the frame's
    // state ends): its stats as FUN_005cedc0 sets them (rules::aura_list, floored at its MonStats coldeffect).
    [[nodiscard]] std::vector<std::pair<int, int>> merc_holy_freeze_stats() const;
    // The same of a boss's Holy Freeze list on any monster unit (the merc, a pet).
    [[nodiscard]] std::vector<std::pair<int, int>> holy_freeze_stats(const Hero::BossAura& list, const Monster& unit) const;
    // Its maximum life with its gear.
    [[nodiscard]] int merc_max_life() const;
    // Its maximum mana with its gear (256ths), and its mana leech's points onto its mana, up to that.
    [[nodiscard]] std::int64_t merc_max_mana() const;
    void merc_mana_back(int points);
    // The Act 1 merc's shot (RogueMissile, do 110) at `skill_lvl`, with its gear's stats 157 / 158: the Missiles row and
    // the level it's made at; null with no row.
    struct MercShot { const GameData::MissileInfo* info = nullptr; int level = 0; };
    [[nodiscard]] MercShot merc_shot(const d2d::rules::Skill& skill, int magic, int exploding, int skill_lvl) const;

    // The merc's turn.
    void merc_turn(std::uint32_t now_ms, float elapsed, const Crowd& crowd, bool town);

    // The player's combat modes this frame.
    bool player_modes(bool held, std::uint32_t now_ms, float elapsed);
    // A step of a moving skill.
    void skill_step(std::uint32_t now_ms, float elapsed);
    // A moving skill's event frame (its srvdofunc).
    void move_event(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    // FUN_0056bd10 handed the last target: the enemy in reach with the next
    // higher unit id, else the lowest (round the ring; the same one when
    // it's alone).
    void other_target();
    // The fighter a blow swings with: with two weapons, the hand the skill's weapsel picks.
    [[nodiscard]] d2d::rules::Fighter blow_fighter(const d2d::rules::Skill* skill) const;
    // One hand's throw: that slot's throwing weapon flies.
    void throw_hand(const d2d::rules::Skill& skill, int lvl, int slot, std::uint32_t now_ms);
    // Impale's price: calc2 % of the time the weapon loses calc3 durability (stat 72); a throwing weapon one of
    // its quantity instead.
    void impale_wear(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    // Ammo.
    [[nodiscard]] int ammo_index() const;
    // A bow's or crossbow's shot: magicarrow with stat 157 (item_magicarrow), explodingarrow with 158, else
    // arrow / bolt; null for any other weapon.
    [[nodiscard]] const GameData::MissileInfo* weapon_missile(int* shot_level = nullptr) const;
    // Whether the shot takes ammo: the plain attack's, a skill with decquant, Throw; the ammo checks too.
    [[nodiscard]] bool needs_ammo(const d2d::rules::Skill& skill) const;
    void spend_ammo(int index = -1);   // that item, or ammo_index()'s
    // Ammo run out.
    void out_of_ammo(std::size_t index);
    // FUN_0057ff70 (ReEquip): the kept weapon (Hero::kept_weapon) back on,
    // when the pack holds it and it finds a slot (rules::reequip_slot); the
    // kept id cleared either way. Whether it went on.
    bool reequip();
    // A landed hit's wear.
    void wear_weapon(std::uint32_t now_ms);
    void wear_armor(std::uint32_t now_ms);
    // One item's wear: armour 10 %, a throwable 10 %, any other weapon 4 % to lose 1 durability.
    void wear(std::size_t index, std::uint32_t now_ms);
    // The missile a skill fires, when d2d builds it.
    // `any_owner`: a trap's shot, whose row names the player's skill.
    [[nodiscard]] const GameData::MissileInfo* skill_missile(const d2d::rules::Skill& skill, bool any_owner = false) const;
    [[nodiscard]] bool missile_skill(const d2d::rules::Skill& skill) const;
    // Casting one at (tx, ty). `sight` is the named unit's spot for the start's line test, else (tx, ty).
    bool cast_missile(int skill, float target_x, float target_y, std::uint32_t now_ms, std::optional<std::pair<float, float>> sight = std::nullopt);
    // A skill missile of row `mi` from (x, y) toward (x + dx, y + dy) for `range` ticks (0 velocity: it stays
    // put).
    [[nodiscard]] int pierce_chance(bool for_merc) const;
    [[nodiscard]] bool pierce_armed(bool for_merc) const;
    void seed_pierce(Missile& missile, bool for_merc);
    // Missiles from `from` on with no seed yet take their unit seed off the game seed, in order (a
    // visual-only one none): a monster's as its think returns, any left at the frame's missile tick.
    void seed_missiles(std::size_t from);
    // A town NPC's unit id as its shots' owner: kNpcOwner + its index in its level's npcs, apart from the monsters'.
    static constexpr int kNpcOwner = 0x40000000;
    // A town NPC's MissA1 (Flavie's arrow) from (x, y) at (to_x, to_y), its target `target` (a monster id).
    void npc_shot(const Npc& npc, int npc_index, float x, float y, float to_x, float to_y, std::uint32_t now_ms);
    // A friendly missile's owner's unit seed: the merc's, the summon's that cast it (Missile::striker) or the player's.
    d2d::rules::Rng& owner_seed(const Missile& missile);
    // A missile's unit seed off the game seed as it's made (FUN_0059fa30), unless it's visual only or seeded already;
    // a friendly one taking the weapon's damage rolls its crit on its caster's seed then (Missile::crit).
    void seed_made(Missile& missile);
    Missile& launch(const GameData::MissileInfo& missile_info, const d2d::rules::Skill& skill, int lvl, float x, float y, float dx, float dy,
                    int range, std::uint32_t now_ms);
    // A ring of `sub` from the subtile at x, y: every `even`'th of the 16 ways, then with `odd` every `odd`'th of the rest.
    void ring(const GameData::MissileInfo& sub, const d2d::rules::Skill& skill, int lvl, float x, float y, int odd, int even, int frames,
              std::uint32_t now_ms);
    [[nodiscard]] int calc(const d2d::rules::Skill& skill, const d2d::rules::Calc& calc_row, int lvl);
    // Psychic Hammer's knockback on monster `index`, or Dragon Talon's last kick's (`talon`), rolled on `seed`.
    [[nodiscard]] bool knockback_on(const d2d::rules::Skill& skill, int lvl, std::size_t index, bool talon, d2d::rules::Rng& seed);
    // The skill's missiles from the caster: toward the cast point, across its line, all round, at a monster;
    // the player's spends its ammo first.
    void fire(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    void fire(const d2d::rules::Skill& skill, std::uint32_t now_ms, const Caster& caster);
    // A lobbed row that lands (hit function 36: Fire Blast, Shock Web) comes
    // down at its target: its range is the frames to get there.
    // Once a frame for the player's skill missiles (their pSrvDoFunc).
    void player_shots(std::uint32_t now_ms);
    void guide_arrives(Missile& missile, std::uint32_t now_ms);
    bool blade_do(const d2d::rules::Skill& skill, std::uint32_t now_ms);   // one do of Blade Fury's channel; true when it threw
    void breath_do(const d2d::rules::Skill& skill, std::uint32_t now_ms);   // one do of Inferno's channel (FUN_005c8ca0)
    bool breath_again(const d2d::rules::Skill& skill, float target_x, float target_y, std::uint32_t now_ms);   // a held re-cast while it burns
    // A sequence a new command may cut (its skill has a seqinput: FUN_0057ed90), and the cut.
    [[nodiscard]] bool sequence_open() const;
    void cut_sequence(std::uint32_t now_ms);
    // Whether the acting player's press or held frame sends its skill now (rules::press_goes).
    [[nodiscard]] bool press_open(std::uint32_t now_ms) const;
    void inferno_client_start(const d2d::rules::Skill& skill, std::uint32_t now_ms);   // cltstfunc 15's list (LAB_004e3060)
    bool bolt_heals_ally(Missile& missile, std::uint32_t now_ms);   // Holy Bolt on another player it crossed this frame
    int missile_frame = -1;                // the frame missile_tick last ran
    void missile_tick(std::uint32_t now_ms);
    // An element in 256ths a frame on monster i (a burner's): less its resistance, gathered until whole points
    // come off (no hit recovery: its record has result flag 1 alone).
    // The element is the record's (FUN_005a8910: min + rand(max - min), none unless both are over 0): on the
    // missile's own seed, then its damage function's soft hit (soft_hit), as FUN_005adf10 makes them.
    void burn(std::size_t monster_index, const d2d::rules::MissileDamage& damage, std::uint32_t now_ms, Missile& missile);
    void burn_roll(std::size_t monster_index, int etype, int roll, std::uint32_t now_ms, bool soft);
    [[nodiscard]] std::array<int, 4> pierce() const;
    // A missile's: its owner unit's pierce (the merc's gear, a Shadow's, none for another pet), else the player's.
    [[nodiscard]] std::array<int, 4> missile_pierce(const Missile& missile) const;
    // A skill's missile reaching monster i.
    bool skill_missile_hits(Missile& missile, std::size_t monster_index, std::uint32_t now_ms);
    // A missile with no skill on monster i: the merc's plain arrow, its bow's
    // blow.
    bool plain_missile_hits(Missile& missile, std::size_t monster_index, std::uint32_t now_ms);
    // A skill missile's damage on monster i: with a weapon share (the
    // skill's SrcDam, or a row with no Skill its SrcDamage) the weapon's
    // blow at that share; only a ToHit row rolls the attack rating; then
    // the skill's damage (missile_blow).
    // `lengths`: hit function 13's over the record (a Glacial Spike's freeze), frames. `roll`: the burst's one
    // record, drawn by the first blow and resisted by each unit. `direct`:
    // the missile's own hit, which runs the row's damage function (a burst's doesn't).
    void strike(Missile& missile, std::size_t monster_index, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths = {}, d2d::rules::MissileRoll* roll = nullptr, bool direct = true);
    // A blow's freeze length on monster i: its chill goes on the blow; stand() then stands it for the freeze,
    // after the blow lands.
    [[nodiscard]] d2d::rules::Freeze freeze_on(std::size_t monster_index, const d2d::rules::Target& target, d2d::rules::Blow& blow, int freeze);
    // The same with the striker's cold pierce (a missile's owner's: missile_pierce).
    [[nodiscard]] d2d::rules::Freeze freeze_on(std::size_t monster_index, const d2d::rules::Target& target, d2d::rules::Blow& blow, int freeze, int cold_pierce);
    void stand(std::size_t monster_index, const d2d::rules::Freeze& frozen, std::uint32_t now_ms);
    // Every monster within r subtiles of (x, y) takes the missile's damage, then every player the owner is
    // hostile to; `one_roll`: from one roll for all of them (hit functions 1 and 13).
    void area(Missile& missile, float x, float y, int radius, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths = {}, bool one_roll = false);
    // A missile's hit function where it is.
    // `struck`: the monster the missile struck, -1 none.
    void burst(Missile& missile, std::uint32_t now_ms, int struck = -1);
    static constexpr std::array<int, 16> kNoUnitHit{ 1, 2, 3, 4, 9, 13, 14, 20, 22, 26, 29, 36, 47, 48, 51, 56 };
    // The aura's pulse, every perdelay ticks while it's on.
    void aura_pulse(std::uint32_t now_ms);
    // One pulse of an aura the player holds (its own or its gear's) at level `lvl`.
    void player_aura_pulse(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    // The gear's part of it, which a town's frame runs by itself: gear_worn, then the pulses due.
    void gear_aura_frame(std::uint32_t now_ms);
    // Hero::gear_auras after the gear (stat 151): an item's change arms that item's
    // pulse, and casts at once when the skill is `immediate`; a total of 0 turns the aura off.
    void gear_auras_worn(std::uint32_t now_ms);
    // The stat callback for one item's change: `total` the new sum at that skill.
    void gear_aura_changed(int skill, bool merc, int item, int total, std::uint32_t now_ms);
    // A level gained relinks the player's items (FUN_0055f500): each aura item off, then on.
    void gear_auras_relinked(std::uint32_t now_ms);
    // Hero::gear_states after the gear (stat 98: a full set's state), and the stat callback for one change:
    // `total` the new sum at that States.txt row.
    void gear_states_worn();
    void gear_state_changed(int row, bool merc, int total);
    // The gear's states of that States.txt group go off `hero` or its merc: true when one did.
    bool end_gear_states(Hero& hero, bool merc, int group) const;
    // Their names, for the look and the disguise.
    [[nodiscard]] std::vector<std::string_view> gear_states(const Hero& hero, bool merc) const;
    // Hero::gear_aura_events[index]'s pulse (unit event 9) and its cast.
    void gear_aura_pulse(std::size_t index, std::uint32_t now_ms);
    void gear_aura_cast(const d2d::rules::Skill& skill, int lvl, bool merc, std::uint32_t now_ms);
    // Redemption's pulse (do 82) from the player or its merc: a corpse in reach may give the caster life and mana.
    void radament_redeems(std::uint32_t now_ms);                       // radamentdeath's do, on the corpses round it
    void redemption_pulse(const d2d::rules::Skill& skill, int lvl, bool merc, std::uint32_t now_ms);
    // When an aura pulsing now (at level `lvl`) pulses next, ms (FUN_0056cda0).
    [[nodiscard]] std::uint32_t aura_due(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    // A friendly aura's life (Prayer, aurastat hitpoints) on a pulse: every
    // perdelay frames, on the player and the merc within its aurarange.
    void prayer_pulse(const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, float from_x, float from_y, bool player_cast = false);
    // Whether the skill's aurafilter takes the monster (aura_filter.hpp).
    [[nodiscard]] bool aura_takes(const d2d::rules::Skill& skill, const Monster& monster, float from_x, float from_y, bool ally = false) const;
    // Whether FUN_0056b7e0's walk with a FUN_0056b3e0 filter, centred on a
    // unit at (from_x, from_y), takes the monster (aura_filter.hpp): its
    // mode (DD a corpse, any other without life dying), MonStats npc, unit
    // flags 4 and 8 as `targetable` (flags 0xe), the level a town, and a
    // clear line, mask 4, when the filter asks.
    [[nodiscard]] bool filter_takes(std::uint32_t filter, const Monster& monster, float from_x, float from_y, bool ally = false) const;
    [[nodiscard]] bool filter_line(std::uint32_t filter, float from_x, float from_y, float to_x, float to_y) const;
    // The player's aura over the monster: in range and taken by its filter,
    // so its auratargetstate shows (Conviction's; never Might's).
    [[nodiscard]] bool in_aura(const Monster& monster);
    // Monster i as the player's blows see it.
    [[nodiscard]] d2d::rules::Target target_of(std::size_t monster_index, bool enemy_auras_over = true, std::uint32_t now_ms = 0);
    // The same under the merc's blow: a MonStats boss takes the game's HireableBossDamagePercent.
    [[nodiscard]] d2d::rules::Target merc_target(std::size_t monster_index);
    void apply_target_stats(const d2d::rules::Skill& skill_row, int lvl, d2d::rules::Target& target, const std::array<int, 6>& base, const d2d::rules::CalcEnv* env = nullptr);
    // A summoning skill d2d builds.
    [[nodiscard]] bool summon_skill(const d2d::rules::Skill& skill) const;
    // A trap's shooting skill.
    [[nodiscard]] int trap_shot(const d2d::rules::Skill& skill) const;
    // Casting one at (tx, ty) (the corpse there for Raise Skeleton), or at
    // ground item `item` (its unit id; Iron Golem's): its mana and SC, the
    // summon on the action frame. `unit`: a unit was named (Bone Prison needs one).
    bool cast_summon(int skill, float target_x, float target_y, std::uint32_t now_ms, int item = -1, bool unit = false);
    // The unraised corpse within 2 cells of (x, y) nearest it, or -1; with a corpse skill's start, one its test passes.
    [[nodiscard]] int corpse_near(float x, float y, d2d::rules::ServerStartFunction start = d2d::rules::ServerStartFunction::kNone) const;
    [[nodiscard]] bool corpse_takes(d2d::rules::ServerStartFunction start, const Monster& corpse) const;
    // The pet arrives.
    [[nodiscard]] const d2d::rules::Skill* skill_named(std::string_view name) const;
    // The missile row a pet's skill shoots.
    [[nodiscard]] const GameData::MissileInfo* pet_missile(const d2d::rules::Skill& skill, int variant = 0) const;
    void summon(const d2d::rules::Skill& skill, std::uint32_t now_ms) { summon(skill, skill_level ? skill_level(skill.id) : 1, actor->cast_x, actor->cast_y, now_ms); }
    void summon(const d2d::rules::Skill& skill, int lvl, float x, float y, std::uint32_t now_ms);
    // Blade Sentinel's do 44: its bladecreeper on the caster (at `from`, of level `caster_level`), its line to the point.
    void blade_sentinel(const d2d::rules::Skill& skill, int lvl, float from_x, float from_y, float to_x, float to_y, int caster_level, std::uint32_t now_ms);
    void pet_blade(Pet& pet, std::uint32_t now_ms);   // its think's blade, riding it (do 20)
    static void add_pet_fire(Pet& pet, d2d::rules::Blow& blow, int resistance);
    [[nodiscard]] static std::pair<int, int> pet_fire(const Pet& pet);   // its blows' fire: the Fire Golem's own, Enchant's
    [[nodiscard]] static int pet_buff_stat(const Pet& pet, int stat);
    // Its IAS, FCR, FHR and stats 68 / 69 on its monster: as made, then its buffs' (its mode rates read them).
    static void pet_speeds(Pet& pet);
    void pet_buffs(Pet& pet);
    // A boss's Holy Freeze list on a pet ends at its frame (Pet::holy_freeze), its stats with it.
    void pet_holy_freeze_end(Pet& pet, std::uint32_t now_ms);
    // A Shadow's: the owner's fighter with its own damagepercent (a curse's) in.
    [[nodiscard]] static d2d::rules::Fighter shadow_fighter(const Pet& pet, d2d::rules::Fighter fighter);
    // A Shadow's own blow record: its MonEquip gear at its level (a kick's with no weapon), as any monster unit's.
    [[nodiscard]] d2d::rules::Fighter kick_fighter() const;            // the player's, for a kick
    [[nodiscard]] d2d::rules::Fighter shadow_gear_fighter(const Pet& pet, bool kick) const;
    [[nodiscard]] d2d::rules::Fighter shadow_blow_fighter(const Pet& pet, bool kick) const;
    // The blow record of a friendly missile's owner: the merc's, a Shadow's own, else the player's.
    [[nodiscard]] d2d::rules::Fighter missile_owner_fighter(const Missile& missile) const;
    [[nodiscard]] const Pet* missile_pet(const Missile& missile) const;   // the pet that made it (Missile::pet, a Shadow's striker)
    [[nodiscard]] static bool pet_made(const Missile& missile);           // a friendly missile a pet made, gone or not
    [[nodiscard]] d2d::rules::Fighter pet_swing(const Pet& pet) const;   // its own A1 blow, a curse's damagepercent in
    void blade_shield(const d2d::rules::Skill& skill, int lvl, float x, float y, const d2d::rules::Fighter& fighter, bool by_player, int striker, d2d::rules::Rng& seed,
                      std::uint32_t now_ms);
    int summon_one(const d2d::rules::Skill& skill, int type, int lvl, const d2d::rules::CalcEnv& env, float x, float y, std::uint32_t now_ms, int corpse = -1);   // the pet's id; Revive's corpse
    // Iron Golem's item: ground item `item` (a unit id) when its check passes, its index in loot.ground; else -1.
    [[nodiscard]] int golem_ground_item(int item) const;
    std::optional<d2d::d2s::Item> golem_item;   // the one do 57 took off the floor, for summon_one's golem to wear
    // A pet as the monsters see it: its defense, its MonStats resistances
    // (traps aren't there to hit).
    [[nodiscard]] Foe pet_foe(Pet& pet) const;
    void pet_hurt(Pet& pet, int damage, std::uint32_t now_ms, int hit_class = 0, bool marked = false, int fraction = 0, bool rolls_get_hit = true);
    // A Crushing Blow on a pet (crushing_blow at `divisor` less `damage_resist`): off its life, no get-hit, no regen event.
    void pet_crushed(Pet& pet, int divisor, int damage_resist, std::uint32_t now_ms);
    // The poison its foe took this frame (Foe::poison, poison_ticks) on a pet, its life event filed for the next frame.
    void pet_poisoned(Pet& pet, const Foe& foe, std::uint32_t now_ms);
    // The player crossed from `from` to `to` (shifted by dx, dy): the pets
    // with them come along, traps stay where they were set.
    void pets_cross(const Level* from, const Level* destination, float dx, float dy);
    // An item's reanimate: rolled on the actor's kill, risen as its corpse settles in DD.
    void reanimate_roll(Monster& monster);
    // Howl's run (FUN_005ddd00): Terror's state for `frames`, special AI 11.
    void howl_run(Monster& howled, int frames, std::uint32_t now_ms);
    // An item event's cast (rules::EventCast): `skill` at `level` by the player or its merc, at monster `target`
    // (-1 none: at the caster's own spot), `item_flag` the helpers' last argument (ItemEffect's do in srvdofunc's).
    // target: a monster index; target_player: a Hero::id; spot: a unit d2d keeps no index for (an object), its spot.
    // dying: the merc's skill on death, cast as the killing hit takes its life (its life already 0).
    struct ItemCast { int skill = 0, level = 0, target = -1; bool merc = false, item_flag = false; int target_player = -1;
                      std::optional<std::pair<float, float>> spot; bool dying = false; };
    // Whether it went out: no mana, no delay, no animation.
    bool item_cast(const ItemCast& cast, std::uint32_t now_ms);
    // The wearer's (the player's, or the merc's) skills of event stat `stat` (195 on attack, 196 on kill, 198 on
    // hit), each rolled and cast at monster `other`; `record` / `record_flag_20` as rules::event_cast takes them.
    void item_event_skills(int stat, bool merc, int other, bool record, bool record_flag_20, std::uint32_t now_ms);
    // `rolled` >= 0: the draw of its chance was made ahead (rules::roll_hit_hooks), not on the seed now.
    void item_event_skill(const d2d::rules::EventSkill& event_skill, bool merc, int other, bool record, bool record_flag_20, std::uint32_t now_ms, int rolled = -1);
    // The player's or the merc's event skills of `stat`, in the order its hooks run (rules::item_hooks).
    [[nodiscard]] std::vector<d2d::rules::EventSkill> worn_event_skills(int stat, bool merc);
    // Its hooks of `stats` in its event walk's order, its filing brought up to its gear first.
    [[nodiscard]] std::vector<d2d::rules::ItemHook> worn_hooks(bool merc, std::span<const int> stats);
    // Its hook filing brought up to its gear (rules::file_hooks): a tick's look, as the stat callback would see it.
    void file_worn_hooks(bool merc);
    // Its hooks of Crushing Blow, Open Wounds, freeze, Howl and skill on hit in the order its event walk runs them
    // (Fighter::hook_order), off the filing as it stands.
    [[nodiscard]] std::vector<d2d::rules::ItemHook> hit_hook_order(bool merc) const;
    // `fighter`'s (the player's or the merc's) skills on hit cast at monster `struck_monster` inside their hooks.
    void cast_in_hooks(d2d::rules::Fighter& fighter, std::size_t struck_monster, bool merc, std::uint32_t now_ms);
    // Both wearers' hook filings and gear auras brought up to what they wear now.
    void gear_worn(std::uint32_t now_ms);
    // The wearer's skills of stat 197 (on death) or 199 (on level-up), each rolled and cast at monster `other`
    // (-1 none: at the wearer's own spot).
    void death_level_skills(int stat, bool merc, int other, std::uint32_t now_ms, const Hero::Striker& killer);
    // A landed blow's striker's gear events (Blow::striker_events): freeze target and the monster fleeing
    // (Blow::item_freeze / item_howl), its skills on hit.
    void item_hit_events(std::size_t monster_index, const d2d::rules::Blow& blow, int striker, std::uint32_t now_ms);
    void item_freeze(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_merc, std::uint32_t now_ms);
    void item_howl(std::size_t monster_index, const d2d::rules::Blow& blow, bool by_merc, std::uint32_t now_ms);
    // The killer's other kill events (9): its gear's mana after kill, heal after kill and after a demon's.
    void kill_events(Monster& monster, KillRecord record, std::uint32_t now_ms);
    void reanimate_rise(std::uint32_t now_ms, const Crowd& crowd);
    // The player moved from `from` to (x, y) on `destination` (a warp, a portal, a waypoint): each pet by
    // its PetType (rules::relocated_pet); those that come along cross as pets_cross.
    void pets_die(std::uint32_t now_ms);                             // every pet on a PetType's list, and the merc (FUN_00575bc0)
    void merc_lost();                                                // dead and gone, to be paid for
    void pets_relocate(const Level* from, const Level* destination, float x, float y, std::uint32_t now_ms);   // the merc too
    // The player's pets cut to each pet type's cap at the skills' current levels (oldest first).
    void pets_recap(std::uint32_t now_ms);
    [[nodiscard]] bool potion_wielded() const;                // a throwing potion as the weapon: Attack doesn't start
    [[nodiscard]] int blow_hand_of(const d2d::rules::Skill* skill) const;   // 0 the right's weapon, 1 the left's
    [[nodiscard]] bool talon_knocks(int column);              // Dragon Talon's last kick's roll
    [[nodiscard]] int shape_to_hit(int lvl);                  // the to-hit % of the shapes the player is in
    [[nodiscard]] bool rabies_starts(const d2d::rules::Skill& skill);
    [[nodiscard]] std::pair<d2d::rules::Blow, d2d::rules::Blow> rabies_blows(const d2d::rules::Skill& skill, const d2d::rules::Target& target, d2d::rules::Rng& struck_seed);   // the bite, the disease's poison
    void drop_pet(Pet& pet, std::uint32_t now_ms);          // off its list and dead, with no killer (FUN_00574850 -> FUN_00574450)
    // Walking over an edge into `destination` (shifted by dx, dy): the monsters
    // near the players come along, as game.exe's walk from room to room does.
    // `movers` (stage 9: the players who crossed, already shifted): those near
    // them and near none of the players staying.
    void monsters_cross(const Level* destination, float dx, float dy, std::span<const UnitState* const> movers = {});
    // A pet's enemy aura (Fire Golem's Holy Fire: srvdofunc 66) pulses
    // round the pet, as the player's does round the player (aura_pulse).
    void pet_aura(Pet& pet, std::uint32_t now_ms);
    // The pets' turn, the merc's way.
    void pets_turn(std::uint32_t now_ms, float elapsed, const Crowd& crowd, bool regen = true);
    // Each pet's own regeneration this frame (its unit event 3), after every hit on it (pets.cpp).
    void pets_regen(std::uint32_t now_ms);
    // A SkillDamage pet's swing damage and to-hit at its owner's level in the summoning skill now, run each
    // frame before it acts.
    void pet_skill_damage(Pet& pet);
    void necropet_turn(Pet& pet, std::uint32_t now_ms, float elapsed, const Crowd& crowd);
    bool pet_walking(Pet& pet, std::uint32_t now_ms, float elapsed, const Crowd& crowd);
    void pet_think_turn(Pet& pet, std::uint32_t now_ms, float elapsed, const Crowd& crowd);
    // The corpse a pet's think sees (PetUnit::nearby): an index in monsters, or -1.
    [[nodiscard]] int pet_corpse(const Pet& pet);
    // The owner's other pets, the merc among them, within 2 of this one: a think's mode 4 crowd.
    [[nodiscard]] int pet_crowd(const Pet& pet) const;
    // What a pet's mode 5 search takes: the monsters, then the players its owner is hostile to; an index of
    // near_of past the monsters is players[index - monsters.size()]. `ordered`: in the near rooms' lists' order.
    struct PetNears { std::vector<d2d::rules::NearFoe> nears; std::vector<int> near_of; std::vector<Hero*> players; };
    [[nodiscard]] PetNears pet_nears(const Monster& searcher, int size, bool need_sight, bool ordered);
    // The unit a pet is at (its monster's, or its hostile player's) and that unit's size; null for none.
    [[nodiscard]] const UnitState* pet_foe_unit(const Pet& pet, int& size) const;
    // A pet's ranged shot at (at_x, at_y) cells.
    void pet_shoot(Pet& pet, const GameData::MissileInfo& missile_info, float at_x, float at_y, std::uint32_t now_ms);
    // A pet's attack tick at a hostile player: its shot, or its swing in reach.
    void pet_attack_player(Pet& pet, Hero& struck, std::uint32_t now_ms);
    // The Fire Golem's death blast and a trap's, 4 frames after it dies.
    [[nodiscard]] bool blast_due(const Monster& golem) const;
    bool golem_blast(Pet& pet, std::uint32_t now_ms);
    // A Shadow's, from golem_blast.
    void shadow_nova(Pet& pet, std::uint32_t now_ms);
    // FUN_005ddc30's foe for a pet of `size` (-1 none): a monster's index, or past the monsters one of `players`
    // (pet_nears'); `gap` its distance.
    [[nodiscard]] int pet_second_foe(const Monster& searcher, int size, const Crowd& crowd, int& gap, std::span<Hero* const> players = {}) const;
    void pet_cast(Pet& pet, std::uint32_t now_ms, const Crowd& crowd);
    // Poison Creeper's Vine Attack (do 130) at (at_x, at_y) cells.
    void vine_attack(Pet& pet, const d2d::rules::Skill& pet_skill, const d2d::rules::Skill& skill, float at_x, float at_y, std::uint32_t now_ms);
    void shadow_give(Pet& pet, int skill, int lvl) const;
    void shadow_cast(Pet& pet, std::uint32_t now_ms, const Crowd& crowd, int dragon_part = 3);
    void shadow_sequence(Pet& pet, std::uint32_t now_ms);   // a Shadow's Dragon Flight: its MonSeq sequence starts
    void trap_fire(Pet& pet, std::size_t target, std::uint32_t now_ms);
    void trap_fire_at(Pet& pet, float at_x, float at_y, std::uint32_t now_ms);   // its pet.target (or target_hero) set
    // A breath under way (do 95, FUN_005cc4e0 re-run): a flame at its target every calc3 frames till its end.
    void pet_breath(Pet& pet, std::uint32_t now_ms);
    // Holy Shield: the holyshield state for auralencalc ticks, its aurastats (toblock dm56) on the player.
    // `point` is the command's (the start's line test), else the player's own spot.
    bool cast(int skill, std::uint32_t now_ms, std::optional<std::pair<float, float>> point = std::nullopt, int unit = -1, int unit_type = 1);
    // The acting player's pet of that id that Unsummon takes, else null.
    [[nodiscard]] Pet* unsummonable(int id);
    // Where a Leap at the point lands (FUN_005d9a10), in subtiles, or none.
    [[nodiscard]] bool can_pay(const d2d::rules::Skill& skill) const;   // its cost now, in mana, life (Blood Mana) or a charge
    [[nodiscard]] std::optional<std::pair<int, int>> leap_spot(const d2d::rules::Skill& skill, int lvl, float x, float y);
    void hold_landing(std::pair<int, int> spot);
    [[nodiscard]] std::vector<std::pair<float, float>> whirl_route() const;
    // What a moving skill's start makes of its target, before the cost.
    enum class MoveStart : std::uint8_t { kRefused, kPlainAttack, kMove };
    [[nodiscard]] MoveStart move_start(const d2d::rules::Skill& skill);
    // Enchant at the unit the cast names; false when it goes on the caster.
    bool enchant_unit(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms);
    void replace_state(std::vector<SelfState>& states, const d2d::rules::Skill& skill, SelfState next) const;
    [[nodiscard]] int state_stat(const d2d::rules::Skill& skill, const SelfState& state, std::size_t index, const d2d::rules::CalcEnv& env) const;
    // A cast's cost: a charged entry's (Hero::charge, for that skill) is a charge and no mana, else the skill's
    // mana.
    [[nodiscard]] bool from_charges(int skill) const;
    // The cast's entry still there at cast time: its item active, the same level, charges left.
    [[nodiscard]] bool charge_live() const;
    // A cast's level where it's paid for: 0 (no cast) from an entry that
    // went between the command and the cast (used up, unequipped, swapped).
    [[nodiscard]] int cast_level(int skill) const;
    // What the check asks (FUN_0056c160: no minmana floor); pay takes what FUN_0056bfe0 takes.
    [[nodiscard]] int cost_of(const d2d::rules::Skill& skill, int lvl) const;
    // Whether the player's skill can go now, game.exe's status.
    [[nodiscard]] int skill_status(int skill, std::uint32_t now_ms);
    // The player in state 0x72: a succubus witch's Blood Mana (srvdofunc 30) as its curse, while it lasts.
    [[nodiscard]] bool blood_mana() const;
    // FUN_005d2b60, a cost paid in state 0x72 (FUN_0056bfe0, FUN_0056c110): `cost` 256ths off life.
    bool blood_pay(std::int64_t cost);
    // The client's ask before a skill goes: status 1, 2 or 4 on a skill with AttackNoMana asks again for Attack
    // (0), which goes in its place, silently.
    int ask(int skill, std::uint32_t now_ms);
    // The server start's line test (Skills.txt lineofsight): may the skill start at that point? A refusal pays
    // nothing and plays no mode. `from`: a caster other than the acting player (a Shadow, a merc's item).
    [[nodiscard]] bool start_sight_open(const d2d::rules::Skill& skill, float target_x, float target_y,
                                        std::optional<std::pair<float, float>> from = {}) const;
    // The end of the swing skill's do: its delay (Skills.txt `delay`, frames) above 0 puts the player in
    // skilldelay till now plus it.
    void start_delay(std::uint32_t now_ms);
    // A joined game's cast at the ground, which plays no mode here: the end of the client's own skill guard
    // (FUN_004c6680) had its do run, from `now_ms`; 0 for a skill with no delay.
    [[nodiscard]] std::uint32_t ground_cast_guard(int skill, std::uint32_t now_ms);
    void pay(const d2d::rules::Skill& skill, int lvl);
    void owe(const d2d::rules::Skill& skill, int lvl);
    void settle_cast();
    void cancel_swing();
    // Frenzy's state: each hit that lands raises it a level, up to the skill's, for auralencalc ticks; its
    // aurastats (velocitypercent dm34, attackrate dm56) are taken at that level.
    void frenzy(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    // Who the next strike of a chain goes for: Zeal's and Fend's next hit
    // (do 13) the next in reach by FUN_0056bd10's pick (other_target);
    // the rest stay on their monster while it lives.
    bool next_target();
    // Dragon Talon's kicks on a swing's action frame: two on the first, one on each after it.
    void talon_kicks(std::uint32_t now_ms);
    // Do 13's next hit, on the hit's action frame.
    void repeat_hit(int struck, std::uint32_t now_ms);
    void repeat_hit_player(int struck_player, std::uint32_t now_ms);   // the same after a hit at a hostile player
    // The swing starting over now: from (100 - keep) % of the frames played.
    void restart_swing(int keep, std::uint32_t now_ms);
    // Strafe's next arrow: at strafe_at, calc2 its damage %; then, with arrows left, the next target, none
    // ending the run.
    void strafe_shot(const d2d::rules::Skill& skill, std::uint32_t now_ms);
    [[nodiscard]] std::vector<int> strafe_reach(const d2d::rules::Skill& skill, int lvl);   // the monsters within its aurarange
    [[nodiscard]] std::vector<int> foes_within(int radius);   // FUN_0056bd10's walk (flags 3) within `radius` subtiles
    void charge_do(std::uint32_t at_ms, bool path_ended);     // Charge's do (FUN_005cf900, rules::charge_do) at its frame
    // FUN_0056bd10's pick among `found` (monster indices): the next by unit id after the monster at `last` (-1: none).
    [[nodiscard]] int pick_after(std::span<const int> found, int last) const;
    // The monsters in reach, by unit id (d2d's index), as FUN_0056b7e0
    // walks the units in the rooms around the player with flags 0x2a783:
    // within FUN_0056e510's radius (the weapon's range + 4, squared
    // subtiles, FUN_006492a0), alive and targetable, hostile (0x8000), out
    // of town (0x100 / 0x2000), in melee (0x20000, FUN_00622c40: within the
    // range + 1 by FUN_00641530 and a clear line, mask 0x804; under 1 always;
    // a tentacle or its head, classes 0x102 / 0x105, within the range + 8),
    // the bare line to it clear of mask 4 (0x200, FUN_0064e260).
    [[nodiscard]] std::vector<int> in_reach() const;
    // The range of the weapon in hand, 0 with none.
    [[nodiscard]] int weapon_range() const;
    // Closing in on the monster being attacked: in reach, swing; else the
    // point to walk to (nullopt: nothing to do).
    std::optional<std::pair<float, float>> engage(std::uint32_t now_ms);
    // The monster is in the player's melee reach, as the walk's end has it (`blow` false) or as the blow's
    // to-hit test does (true).
    [[nodiscard]] bool melee_reach_to(const Monster& target, bool blow, bool allow_moving = true) const;
    [[nodiscard]] bool melee_reach_to(const Hero& target, bool blow, bool allow_moving = true) const;   // a player's: size 2, mode 2 while it moves
    // The monsters around the player, in the crowd that blocks walkers.
    void crowd(Crowd& crowd_out);
    // The same about (x, y): the monsters within 12 of it and every hero's pets on the level.
    void crowd_around(Crowd& crowd_out, float x, float y);
    // One frame of the fight outside town (`in_moor`: in the level whose
    // monsters these are), and the merc's turn (following, in town).
    void world(bool in_moor, std::uint32_t now_ms, float elapsed, const Crowd& crowd);
    // The acting player and their merc as the monsters see them this frame.
    [[nodiscard]] Foe player_foe(std::uint32_t now_ms);
    [[nodiscard]] Foe merc_foe(std::uint32_t now_ms);
    [[nodiscard]] int player_foe_id() const { return -2 - 2 * actor->id; }   // below the monsters' ids (a guided missile finds it again)
    [[nodiscard]] int merc_foe_id() const { return -3 - 2 * actor->id; }
    void on_foe_states(Foe& foe, std::size_t which, std::uint32_t now_ms) const;
    [[nodiscard]] bool zealots_spare() const;
    // Whether (x, y) is within 30 cells of a player (the rooms in play).
    [[nodiscard]] bool near_players(float x, float y) const;
    void hurt_side(std::span<Foe> side, std::uint32_t now_ms);
    // The player's life, mana and stamina as the records so far leave them, for the next record's drain heal.
    struct DrainPreview { std::int64_t life = 0, mana = 0, stamina = 0, max_life = 0; bool over = false; };
    [[nodiscard]] DrainPreview drain_preview() const;
    // One record's strike events on its striker: Iron Maiden's record back, then Thorns'.
    void iron_maiden_back(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms);
    void thorns_back(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms);
    // The struck player's own event 1 / 2 on one record: its gear's damage to mana.
    void struck_events(const d2d::rules::StruckBlow& blow, std::uint32_t now_ms);
    // The struck player's or merc's skill when struck (stat 201) on one record.
    void get_hit_casts(const d2d::rules::StruckBlow& blow, bool merc, std::uint32_t now_ms);
    // A monster's record on the player with a life or mana drain heals its striker (FUN_0057c420).
    void drain_heal(const d2d::rules::StruckBlow& blow, DrainPreview& preview);
    // The same on a merc or a pet, which keep no stamina: the life drain of the physical, at most `target_life`, and the
    // mana drain of `target_mana` (the merc's; a pet has none), which it drains.
    void unit_drain_heal(const d2d::rules::StruckBlow& blow, std::int64_t target_life, std::int64_t* target_mana = nullptr);
    // The pet foes from `pet_foes` on (Foe::pet) back on their pets by id after pets_turn dropped or moved some:
    // each one's seed its own pet's, one gone not alive.
    static void rebind_pet_foes(std::span<Foe> pet_foes, std::vector<Pet>& pets);
    [[nodiscard]] Hero::Curse monster_curse(const Foe::Cast& cursed, std::uint32_t now_ms, int curse_resistance = 0);
    // The stats a monster's curse puts on the player's side: its skill's
    // aurastats at its level, or a random curse's own by its pick.
    [[nodiscard]] std::vector<std::pair<int, int>> curse_stats(const Hero::Curse& curse, const d2d::rules::CalcEnv& env) const;
    // Bosses' auras (Aura Enchanted), each at its level within its aurarange.
    void monster_auras(std::vector<Foe>& foes, std::uint32_t now_ms);
    // A magic shrine's missiles from (x, y), at level clvl / 5 (1..8).
    void shrine_missiles(int code, float x, float y, int clvl, std::uint32_t now_ms);
    // A shrine's potion going off, on a monster or where its Range runs out (AlwaysExplode).
    void shrine_potion_burst(Missile& missile, std::uint32_t now_ms);
    // The player went to `to`: an outdoor level's monsters come back, the last one's are kept as they were;
    // nothing in flight follows.
    void enter(const Level* destination);
    // Back on a level no player was on for a while: a swing or a cast that ran out meanwhile is over, and struck no one.
    void stand_down(std::uint32_t now_ms);
    // Rooms just freed (sweep_idle_rooms), and rooms up again: their monsters put away, and back.
    void put_away(std::span<const std::pair<const Level*, std::size_t>> freed, std::uint32_t frame, std::uint32_t now_ms);
    void bring_back(std::uint32_t frame);
    // Another level's turn (lan-host stage 9, World::swap_to): its monsters
    // and missiles in, this one's kept, nobody's target dropped.
    void take_turn(const Level* destination);
    // The player at (x, y) in `here`: the rooms coming into play round the player populate (player_moved), their
    // monsters joining `monsters` or the level's `kept`.
    void rooms_up(const Level& here, float x, float y, bool arrived);
};

}  // namespace d2d::game
