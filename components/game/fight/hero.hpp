// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "../ai/units.hpp"
#include "../client/missiles.hpp"
#include "../gamedata/npc.hpp"

#include <character.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <hire.hpp>
#include <hit_records.hpp>
#include <hotkey.hpp>
#include <hud_globe.hpp>
#include <item_events.hpp>
#include <monsters.hpp>
#include <overlays.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <shadows.hpp>
#include <spawning.hpp>
#include <tome_count.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

// One player in the fight (docs/design/local-coop.md): their unit, character
// and merc, and everything their combat keeps from frame to frame. The
// World's Player adds the rest of their state; `actor` is the one acting.
struct FightHero {
    FightHero();
    FightHero(const FightHero&);
    FightHero(FightHero&&) noexcept;
    FightHero& operator=(const FightHero&);
    FightHero& operator=(FightHero&&) noexcept;
    ~FightHero();

    int id = 0;                        // the player's unit id in the game (World::join): 1, 2 ...
    d2d::rules::Rng seed;              // its unit seed (+0x20): the rolls game.exe makes on the player's own (player_joins)
    int party = -1;                    // their party's id (World::parties; FUN_00540710), -1 none (game.exe's 0xffff)
    // Where the player is walking to: its path's target (+0x10, SP1); the target the
    // path was last worked out to (+0x18, SP3, FUN_00649970) is player.goal_x / goal_y.
    float target_x = 0, target_y = 0;
    bool reassigned = false;           // put somewhere at once (Teleport): the World tells its client (ev::Reassigned)
    bool storm_struck = false;         // a Thunder Storm bolt struck (its client do 84): the client's lightning (ev::Lightning)
    Character character;               // the World's own copy (the client's is a copy of the View's)
    std::optional<d2d::d2s::Item> held;   // the item in the player's hand (the cursor; inventory +0x20, FUN_0063c1e0)
    int kept_weapon = 0;               // a unit id, 0 none: the weapon wielded when an item last went on (player data +0x90, FUN_006233a0)
    d2d::rules::TomeCounts tomes;      // its scroll and tome skill entries' counts (+0x30), as the items moved (World::tome_add)
    UnitState player;                  // DS1 cells (x.5 = a cell centre)
    std::optional<Monster> merc;       // the save's mercenary, a monster on the player's side (merc_turn)
    const Npc* merc_npc = nullptr;
    int list_serial = 0, merc_listed = 0;   // when each pet entered the player's list (FUN_005b1900): the merc on hire, join and revive (spawn_merc), a summon where it is made
    // The player's / merc's curse from a monster (do 30, FUN_005c37c0: one
    // at a time, the newest): a Cursed boss's Amplify Damage, the
    // Summoner's Weaken. The player's aurastats join its self states'.
    struct Curse { int skill = -1, level = 0; std::uint32_t until = 0; int pick = -1; };   // pick: as Foe::Cast's
    std::array<Curse, 2> curses{};
    // A missile hit's state on the player / merc (hit 19, FUN_005ab110: the
    // skill's auratargetstate for auralen frames, at least 5, with its
    // aurastats): the finger mage's fingermagecurse (0x54).
    std::array<Curse, 2> marks{};
    Curse rabies;                      // Rabies' auratargetstate on the player (FUN_005c7b10): the skill, its level, its end
    // A boss's Holy Freeze list on the player (state holywindcold): put on a pulse by
    // monster_auras, read by update_fighters; the boss's level for its calcs.
    struct BossAura { int skill = -1, level = 0, monster_level = 0; std::uint32_t until = 0; };
    BossAura boss_aura;
    BossAura conviction;               // a boss's Conviction list on the player (state conviction), put the same way: its foe's cuts
    BossAura merc_conviction;          // the same on its merc
    BossAura merc_holy_freeze;         // a boss's Holy Freeze list on its merc (state holywindcold), put the same way
    // The player's one-shot overlays: its casts' and a monster's skill's
    // (Cry Help's srvoverlay, FUN_00621e40); the merc's and pets' are
    // their Monster::one_shots.
    d2d::rules::OneShots one_shots;
    std::uint32_t chilled = 0;                       // the player's chill (state 11, a monster's cold) runs out
    // State inferno (0xc, FUN_005c8e30): on 20 frames from an Inferno / Arctic Blast start, and
    // 6 frames past each start while it's on (a held cast). State skilldelay (0x79, FUN_0056ef90): till the frame
    // the last skill's do plus its delay.
    std::uint32_t burning = 0, skill_delay = 0;
    // The client's own state-inferno list (LAB_004e3060: FUN_006251f0 flags 2, +0x18 timeout 0x15 frames, on the
    // unit), counted down a frame at a time (FUN_00627460 from FUN_00480810) and set to 7 by each later start;
    // the frame it runs out (0 none). It clears the state as it goes (LAB_004e3050).
    std::uint32_t inferno_list = 0;
    // The player's stun (state 21, FUN_0057aae0: a monster's Smite) runs out.
    // It stops nothing; a hit while it runs is a get-hit (FUN_0057cee0), unless one is already running (FUN_0057edd0).
    std::uint32_t stunned = 0;
    // State 0x18 (slowed) from a Clay Golem's blow (pet_hits_player, FUN_005c0310): -velocitypercent and
    // -attackrate / other_animrate until then.
    int slow_speed = 0, slow_rate = 0;
    std::uint32_t slow_until = 0;
    int strafe_left = 0, strafe_at = -1;       // Strafe's arrows to come (one a restarted swing) and the next one's target
    int channel = -1, last_frame = -1;     // Inferno's skill while its cast lasts
    int blade_wait = 0;                    // Blade Fury throws once the frame is past it (the skill entry's +0x18)
    int blade_count = 0;                   // and the client's own frames to its next blade (blade_throw)
    bool channel_armed = false;            // its do has run once (the skill entry's +0x18, FUN_005c8ca0): a flame each do from then
    // The monster being attacked (walked up to, then struck), the player's
    // non-walking mode (A1 attack, GH get-hit, BL block, DT dying, DD dead;
    // -1 none) and when it ends.
    int   attack_mon = -1;
    int   attack_player = -1;          // a hostile player being attacked (Hero::id; FUN_00554200), -1 none
    // The blows other players landed on it since its last frame (their Hero::id): hurt_side takes them. A knockback
    // (the record's result flag 8) carries the striker's spot as it struck.
    struct PlayerBlow {
        d2d::rules::Taken taken;
        int striker = -1;
        std::optional<std::pair<float, float>> knocked_from;
        int stun_ticks = 0;                // a Stun's or Smite's (EType stun: FUN_0057aae0 on the struck unit)
    };
    std::vector<PlayerBlow> player_blows;
    // What another player's pets did to it since its last frame, their owner hostile to it (pets_turn): each pet's
    // foe for it in that pet's own list. hurt_side takes them.
    std::vector<Foe> pet_hits;
    std::uint32_t just_hit_until = 0;  // a NextHit missile's justhit (state 0x56): its missiles pass it by till then
    int   pmode = -1;
    std::uint32_t pmode_until = 0;
    // Knocked back (mode 0x13, drawn as GH: PlrMode.txt): from, to, cells.
    std::optional<std::array<float, 4>> knock;
    // Leap in flight (do 77): from, to, its start and landing, its skill and level.
    struct Leap { float from_x = 0, from_y = 0, to_x = 0, to_y = 0; std::uint32_t start = 0, lands = 0; int skill = -1, level = 1; };
    std::optional<Leap> leap;
    // Leap Attack ends where it is: its flight, the rest of its sequence, its landing's hold.
    void stop_leap();
    UnitState landing_mark;                // Leap's, Leap Attack's and Whirlwind's landing, no other unit's while `landing_held`
    bool landing_held = false;             // from the start (FUN_005d9d50, FUN_005da540) till it lands (FUN_005da120)
    bool  pstruck = false;                 // this swing's hit is resolved
    struct Owed { int skill = -1, lvl = 0; } owed;   // a cast's mana, taken on its action frame (FUN_0056f7f0)
    std::int64_t last_paid = 0;                      // what the last pay() took (a refused Teleport gives it back)
    std::uint32_t action_ms = 0;           // the current mode's action frame, ms from its start
    float prate = 1.f;                     // the mode's animation rate (attack speed, FHR, FBR)
    d2d::rules::Fighter player_combat;                // the player in a fight, as of this frame
    // FUN_006223f0's defense: the bare one, scaled once by the states' skill_armor_percent + item_armor_percent
    // (`armor_pct`, a boss's Conviction list's `more`), then armor_override_percent.
    int defense_bare = 0;
    std::int64_t armor_pct = 0, armor_override = 0;
    auto defense(std::int64_t more = 0) const -> int {
        const int scaled = defense_bare + int(defense_bare * (armor_pct + more) / 100);
        return std::max(int(scaled + scaled * armor_override / 100), 0);
    }
    d2d::rules::Fighter pf_kick;          // the same without the weapon (kicks: FUN_00646280 takes it off)
    int attack_ar_pct = 0;                 // Attack's own to-hit %: the melee masteries even after a throw (a shrine's, FUN_00583840)
    // A Barbarian's or Assassin's two weapons, each alone (the other's stats off, FUN_00623c80): [0]
    // the right hand's, [1] the left's; `two_hands` while both hold a usable weapon.
    std::array<d2d::rules::Fighter, 2> hand_combat{};
    bool two_hands = false;
    d2d::d2s::SkillPlaces charged;               // the items (Item::id, -1 none) the hotkeys' and the hands' charged skills come from
    std::optional<d2d::d2s::Item> kept_golem;   // the save's Iron Golem, not yet up (World::raise_golem)
    std::uint32_t phrase_ms = 0;           // the frame of its last spoken phrase (World, cmd::Phrase)
    int talon_column = 0;                  // the calc of Dragon Talon's knockback at the unit it kicks (rules::knockback_calc)
    int blow_hand = -1;                    // a blow that names its hand (Whirlwind's each weapon), -1 by the skill
    d2d::rules::StatSum psum{};            // the player's stats (gear, passives, masteries, states) as of this frame
    int other_rate = 100;                  // stat 69 other_animrate: its stance's (NU, TN) animation %, unclamped
    // Stat 0x148 (pierce_idx, not saved): each skill command adds 1 (C->S 0x05 / 0x06 / 0x0c / 0x0d,
    // FUN_00549d00), the seed of its missiles' pierce charges (FUN_0059f940).
    std::uint32_t pierce_idx = 0;
    float cast_x = 0, cast_y = 0;          // where a missile skill was sent
    int cast_unit = -1, cast_unit_type = 1;   // the unit the cast names (cmd::UseSkill's), -1 none
    int cast_player = -1;                  // player id at cast start, independent of subsequent clicks
    int cast_item = -1;                    // a summon's target item (a unit of type 4: Iron Golem's), its unit id; -1 none
    int aura = 0;                          // the aura on (ClientSession: the right skill when it's one)
    // State 0x55 (nomanaregen): on while the player's Prayer pays for a
    // pulse that heals (prayer_pulse); a right skill picked clears it.
    bool no_mana_regen = false;
    // The player's summons (skills.md "Summons"): a Monster of the skill's
    // summon row on the player's side, the skill that raised it, and the
    // monster it's after.
    // A trap (do 45) shoots instead: its skill (a monster skill whose
    // missile carries the player's), at its level, `shots` times.
    struct Charge { int skill = 0, level = 0, count = 0; std::uint32_t until = 0; };   // see `charges`
    // `most`: Feral Rage's and Maul's calc2 at the cast, `level` their charges (Fight::frenzy).
    // `given`: its aurastats as another unit's cast set them (Enchant), else they're the holder's own to work out.
    struct SelfState { int skill = 0, level = 0; std::uint32_t until = 0; std::uint64_t instance = 0; std::optional<std::array<int, 6>> given{}; int most = 0; };
    struct Pet {
        Monster monster; int skill = 0, level = 0; int target = -1; int shot_skill = -1, shot_level = 0, shots = 0;   // level: its skill's at the cast
        int listed = 0;                     // Hero::list_serial when it entered the player's list
        // Its sumskills d2d uses (FUN_0056deb0 at their sumsk calcs): a
        // missile it shoots (the skeletal mage's, the hydra's), an aura it
        // runs (Fire Golem's Holy Fire, the totems').
        int ranged = -1, ranged_level = 0, aura = -1, aura_level = 0;
        std::uint32_t aura_next = 0;
        // What the summoning skill's stats gave it (FUN_005c4470).
        std::array<int, 4> res{};                  // fire, lightning, cold, poison
        int thorns = 0, fire_lo = 0, fire_hi = 0, speed_pct = 0;
        int slow = 0;                              // item_slow (Clay Golem's aurastat): its damagedinmelee event (FUN_005c6760) slows the striker
        // Its speeds as made, before its buffs': MonProp's and its gear's IAS / FCR / FHR, its weapon's stat 68.
        d2d::rules::MonProps made_props;
        int made_attack_rate = 0;
        std::optional<d2d::d2s::Item> golem_item;  // an Iron Golem's, as it was picked up: the save keeps it (World::saved_golem)
        std::vector<d2d::d2s::Item> gear;          // its MonEquip items (FUN_005d6b60), worn
        BossAura conviction;                       // a boss's Conviction list on it (Hero::conviction)
        BossAura holy_freeze;                      // a boss's Holy Freeze list on it (Hero::merc_holy_freeze): in buff_stats
        // Its A1 before damagepercent and to-hit before item_tohit_percent,
        // those percents, and its summoning skill's damage and to-hit in its
        // swings (a SkillDamage row's: pet_skill_damage) as they stand now.
        std::array<int, 2> a1_unscaled{};
        int to_hit_unscaled = 0, damage_pct = 0, to_hit_pct = 0;
        bool skill_damage = false;
        int skill_low = 0, skill_high = 0, skill_to_hit = 0;
        const Level* where = nullptr;              // the level it's on (pets follow the player across)
        // A Blade Sentinel's line (FUN_0058ef40's record +0xc..+0x18): the caster's subtile, then the point.
        std::array<std::pair<int, int>, 2> line{};
        bool lined = false;
        std::uint32_t until = 0;                   // it goes then (Decoy, Revive, Hydra; 0 never)
        bool homing = false;                       // a revived monster on its walk back to its owner (FUN_005b0ff0)
        bool killself = false;                     // its end is MonUMod 21's event 7 (FUN_005a3aa0): Revive, an item's reanimate
        bool unlisted = false;                     // in no PetType list (an item's reanimate): no cap, left behind by a warp
        int variant = 0;                           // a skeletal mage's element (its +0xf, FUN_005ce0b0)
        bool untargetable = false;                 // unit +0xc4 bit 2 cleared (FUN_005c6910 0x5c6a06: Raven)
        bool idle = false, mirror = false;         // Decoy stands; a Shadow (do 49)
        bool chase = false;                        // walking at its target (FUN_005ded40)
        bool to_owner = false;                     // walking at its owner (PetFollow)
        std::array<int, 3> ctrl{};                 // its AI control's +0x14 / +0x18 / +0x1c (rules::PetBrain)
        int cast = -1;                             // the skill its attack mode does (a traced think's), -1 a swing
        int target_hero = -1;                      // a hostile player it's at (Hero::id; `target` -1 then), its search's pick
        float cast_x = 0, cast_y = 0;              // a skill at a spot (a wolf's Teleport)
        // A Shadow's Dragon Flight while it plays: its MonSeq sequence, the rows
        // past, the rate it steps at (1/256 rows a tick).
        const std::vector<GameData::MonSeqFrame>* seq = nullptr;
        int seq_done = 0, seq_rate = 256;
        // A Shadow's skills in its list's order (pet-ai.md "Their skill lists")
        // and the Shadow Master's left skill (FUN_00643bc0; -1 none).
        std::vector<d2d::rules::ShadowListed> skill_list;
        int left_skill = -1;
        std::vector<Charge> charges;               // a Shadow's charge-ups' charges (as the player's)
        std::vector<SelfState> buffs;              // a Shadow's self states (Burst of Speed, Fade, Venom, Cloak, Blade Shield)
        Curse curse;                               // a monster's curse on it (the newest, as the player's)
        std::unordered_map<int, int> buff_stats;   // their aurastats summed (pet_buffs)
        int bo_life = 0;                           // a war cry's maxhp percent on its life (pet_buffs)
        std::uint32_t blade_next = 0;              // its Blade Shield's next strike
    };
    // What a Shadow summons while the pets take their turns (traps, Blade
    // Sentinel), made once they're done.
    struct PetSummon { int skill = 0, level = 0; float x = 0, y = 0; float from_x = 0, from_y = 0; int caster_level = 1; };   // from: Blade Sentinel's caster
    std::vector<PetSummon> pet_summons;
    std::vector<Pet> pets;
    std::uint32_t aura_next = 0;           // its next pulse
    std::uint32_t merc_aura_next = 0;      // the merc's aura's next pulse
    // The gear's auras (item_aura, stat 151): the player's (`merc` false) and the merc's, each pulsing
    // on its own clock (unit event 9), kept in step with what's worn (Fight::gear_auras_worn).
    struct GearAura {
        static constexpr std::uint32_t kDropped = 0xffffffff;   // its event dropped (its holder dead): no pulse, no effect
        int skill = 0, level = 0;
        bool merc = false;
        bool cast = false;                    // it has cast (at once if `immediate`, else on its first pulse)
        std::uint32_t next = 0;
        // Its effects are on: it has cast and its event still runs.
        [[nodiscard]] bool on() const { return cast && next != kDropped; }
    };
    std::vector<GearAura> gear_auras;
    // Unit event 9, one an item (FUN_005bf510 keys it by the item whose list changed the stat): its own clock,
    // each pulse at the stat's summed level. `next` kDropped: dropped while its holder was dead.
    struct GearAuraEvent { int skill = 0, item = -1; bool merc = false; std::uint32_t next = 0; };
    std::vector<GearAuraEvent> gear_aura_events;
    // Each item's stat 151 at a skill, as last seen: a change is the stat callback's (FUN_0055b800 case 0x97).
    struct GearAuraSource { int skill = 0, item = -1; bool merc = false; int value = 0; };
    std::vector<GearAuraSource> gear_aura_sources;
    // The States.txt rows its gear's stat 98 holds on the player (`merc` false) and the merc, and the lists they come
    // from as last seen (Fight::gear_states_worn); `stamp`: when the list went on (Item::set_stamp).
    struct GearState { int row = 0; bool merc = false; friend bool operator==(const GearState&, const GearState&) = default; };
    std::vector<GearState> gear_states;
    struct GearStateSource {
        int row = 0, item = -1;
        bool merc = false;
        std::uint32_t stamp = 0;
        int value = 0;
        friend bool operator==(const GearStateSource&, const GearStateSource&) = default;
    };
    std::vector<GearStateSource> gear_state_sources;
    // The order its gear's event hooks were filed in, the player's and the merc's (rules::file_hooks).
    d2d::rules::HookFiling hook_filing, merc_hook_filing;
    // The skill the player attacks with (Skills.txt id; 0 Attack), the one
    // this swing uses (Attack when it's not built or can't be paid for),
    // and the strikes still to come (Dragon Talon's kicks, Zeal's hits).
    int   attack_skill = 0, swing_skill = 0, kicks_left = 0;
    bool direct_swing = false;   // this active swing came from a touch/controller location cast
    // Frenzy's skill node flag (+0x18): its last blow landed; and whether the swing now running had a target.
    bool frenzy_landed = false, frenzy_aimed = false;
    ChargedSkill item_charge;             // the charged entry the cast came from (UseSkill::item; item -1 none): its level, a charge for its cost
    bool  attack_pad = false;             // the queued attack came from a controller (cmd::UseSkill::pad): its stick's walk doesn't keep it going
    ChargedSkill attack_charge;           // the queued attack's (attack_skill's) entry, item_charge once its swing starts
    int   struck_class = 0;               // the last hit on the player's hit class (unit +0xb0): its impact on GH / DT
    int   shown_class = 0;                // the hit class the client last had, any landed hit's (GH or S->C 0x0c): its block sound
    std::int64_t self_hurt = 0;            // life (256ths) the player's own skills cost (Sacrifice), taken with the monsters' hits
    // The totals (256ths) of this frame's own records that roll a get-hit (result flag 4, hit class 0, no attacker):
    // a Paladin's raise or revive (FUN_005c2ff0 -> FUN_0057cee0). Their life is in self_hurt.
    std::vector<int> self_struck;
    // Who last hurt the player (FUN_0057cee0's attacker; kind 1 a monster, id its Monster::id;
    // 2 an object, id its Objects.txt row, at x / y cells; 0 a player, id its Hero::id; -1 none), and so who
    // killed them (FUN_00580ec0's killer, the slain message FUN_0054d8a0 names).
    struct Striker { int kind = -1, id = -1; float x = 0, y = 0; bool player_owned = false; } struck_by, killer;   // player_owned: a monster killer a player owns, fixed when the life is lost (die)
    int merc_hurt = 0;                     // life the merc lost besides the hits (thorns on its swings, its poison), taken with the monsters' hits
    // An SQ skill's sequence while it plays (sequences.hpp, for the weapon
    // class): its frames, each seq_frame_ms long, and the hits (event 1)
    // already struck.
    std::span<const d2d::rules::SeqFrame> seq{};
    std::uint32_t seq_frame_ms = 40;
    std::uint32_t seq_since = 0;           // the mode's start for its frame counter (+0x38), which a breath's re-filed do (FUN_00553c70: +0x44) doesn't move
    int seq_speed = 256;                   // the sequence's rate, 256ths of a row a frame (attack_speed: rules::seq_step_row)
    int seq_struck = 0;
    int seq_sounded = 0;                   // its event-3 frames already past (Jab's dosound a)
    int seq_loop = 0;                      // a run that plays over until it arrives (rules::seq_row)
    // A skill that moves the player (Whirlwind, Charge, Leap Attack):
    // toward (tx, ty) at `speed` cells/s while `on`; `fly` ignores walls
    // (a leap); whirl_next is Whirlwind's next hit time (FUN_005d9320).
    struct SkillMove { float target_x = 0, target_y = 0, speed = 0; bool active = false, fly = false; std::vector<std::pair<float, float>> route; bool at_point = false; float from_x = 0, from_y = 0; std::uint32_t took_off = 0; };   // route: Whirlwind's points, cells
    SkillMove smove;
    float move_x = 0, move_y = 0;          // where the click sent a moving skill
    std::uint32_t whirl_next = 0;
    std::uint32_t charge_next_do = 0;      // Charge's next do (FUN_005cf900): a frame on while it runs and once it reaches; 0 none
    // Whirlwind's skill node: +0x24 set (its first pass struck) and flag 0x2000 (weapsel 2's left hand), both clear at its start.
    bool whirl_begun = false, whirl_left = false;
    // A charge-up's charges (FUN_005d3320: its aurastate, the skill and
    // level in stats 0x15e / 0x15f, the count, at most 3, in aurastat1),
    // until auralencalc ticks after the last one.
    std::vector<Charge> charges;
    // Self states from a swing (aurastate): Concentrate's lasts while its
    // swing does (made with no length; its removal isn't traced), Berserk's
    // calc2 ticks (FUN_005d97f0, 10 when that's 0).
    std::vector<SelfState> self_states;
    // A joined game's: the host's states on the player with a skill in their stat list (stats 0x15e / 0x15f),
    // by States.txt name; the client's own state funcs run on them (hurricane_debris).
    std::vector<std::pair<std::string, SelfState>> host_states;
    std::array<std::int64_t, 4> attributes_not_gear{};   // stats 0..3 its passives and states add (update_fighters)
    std::uint64_t effect_serial = 0;
    std::uint64_t next_effect_instance() { return effect_serial == UINT64_MAX ? 0 : ++effect_serial; }
    // The blows a do-2 skill's swings built as they started (the record FUN_0057dbf0 builds, with
    // the swing's freeze length), by the monster each is against, till its do lands it (unit +0xac).
    // `striker`: a stored one's, whose strike hooks run as it resolves (resolve_hooks); none once they have.
    struct BuiltBlow { d2d::rules::Blow blow; int freeze_len = 0; std::optional<d2d::rules::Fighter> striker; };
    d2d::rules::HitRecords<BuiltBlow> hit_records;
    int absorb_pool = 0, absorb_skill = -1;        // Bone / Cyclone Armor's damage left to absorb, whole points
    int absorb_max = 0;                            // its bonearmormax (stat 0x85), 256ths: the client's layers go by the pool against it
    int absorb_frac = 0;                           // and the 256ths of a point the pool holds beyond them
    std::pair<int, int> blaze_subtile{ -1, -1 };   // the subtile the player stood in at the last Blaze check
    std::uint32_t storm_next = 0;                  // Thunder Storm's next bolt
    int storm_last = -1;                            // the unit id Thunder Storm struck last (FUN_00644560)
    std::uint32_t blade_next = 0;                  // Blade Shield's next strike
    std::uint32_t armageddon_next = 0, hurricane_next = 0;   // their timer events (type 5) next
    std::uint32_t armageddon_word = 0;     // its skill record's +0x18: each pulse's seed (FUN_005c8190, FUN_005c8520)
    std::int64_t bo_life = 0, bo_mana = 0;         // Battle Orders' life and mana on the maxima (256ths)
    std::int64_t stamina_share = 0;                // stats 162 / 163's share of max stamina (256ths): op 1
    // What worn items (and passives) put on the maxima (256ths): the
    // character's own, as a save keeps them, are the maxima less these.
    std::array<std::int64_t, 3> item_max{};        // life, mana, stamina
    // The merc in a fight: its stats (hireling.txt at its level), the
    // monster it's after and whether it's walking at it. The rest is its
    // Monster's (World::merc): life, mode (NU / WL / RN follow, A1 attack,
    // GH, DT), mode_until, struck, its seed (+0x20, the think's rolls),
    // next_act (its next think), move_pct (a move's pace).
    d2d::rules::MercStats merc_st;
    std::int64_t merc_mana = 0;   // its stat 8 (256ths): its leech (merc_mana_back), a drain, its Redemption
    int   merc_target = -1;
    bool  merc_chase = false;
    // Its hireling skills (Skills.txt ids, levels: rules::merc_skill_levels),
    // the AI control's +0x14 (the attack think's chance growth), the aura it
    // started (FUN_005701b0: running from then, its effect not built) and
    // the skill (and level) its attack mode carries (-1: a plain blow).
    std::array<int, 6> merc_ids{}, merc_levels{};
    int   merc_growth = 0, merc_aura = -1, merc_skill = -1, merc_skill_level = 0;
    // Stat 0x148 (FUN_0059f940's seed for a merc's Pierce missiles): FUN_00597e20 adds 1 as
    // it sends a client the merc's turn to NU (mode 1), so 1 for each player it's near.
    // Giving a client the unit (FUN_00571f90) sets it to its subtile x + y: the owner's
    // at merc_joins, another player's as it comes near (merc_turn, `merc_given`). The
    // give's queue replay (FUN_00571cd0) sends no mode, so it adds nothing.
    std::uint32_t merc_pierce_idx = 0;
    std::vector<int> merc_given;          // the heroes (Hero::id) whose clients have it now
    // An SQ skill's sequence while it plays (Jab: MonSeq seq_act2guardjab,
    // its MonStats Sk*mode), and the sequence frames already past.
    const std::vector<GameData::MonSeqFrame>* merc_seq = nullptr;
    int   merc_seq_done = 0;
    // A self cast's state on the merc (Frozen Armor, do 18 FUN_005c9480):
    // the skill, its level, until when. Its aurastats go on its fighter
    // (skill_armor_percent), a melee striker freezes or chills (merc_buff_events), and
    // the pick passes it over while it runs (FUN_005e4d30, its state on).
    struct MercBuff { int skill = -1, level = 0; std::uint32_t until = 0; } merc_buff;
    // A war cry's state on it (hit 18, FUN_005ab0b0 -> FUN_005d8290: Shout's
    // defense %, Battle Orders' life %, Battle Command's), apart from its own.
    MercBuff merc_cry;
    // What the merc's think reads of the player: its mode (2 walk, 3 run, 6
    // walk in town, 1 else) and footsteps (player data +0xa0 / +0xa8, 20
    // subtile spots, `footstep_cursor` the next to write), World's to fill.
    int   owner_mode = 1;
    std::array<std::pair<int, int>, 20> footsteps{};
    int   footstep_cursor = 0;
    std::uint32_t footstep_ms = 0;
    std::uint32_t step_sound_ms = 0;        // when its last footstep sounded (unit +0x84)
    std::uint32_t walk_from_ms = 0;         // when its walk began: its animation's phase for the footsteps
    bool          stepping = false;         // walking as of the last footstep tick
    // Where the player last arrived through a warp (player data +0x148 /
    // +0x14c, FUN_00554ea0; subtiles): a pet near it steps out of the crowd.
    std::pair<int, int> warp_spot{};
    // Potions working: life / mana (8.8 fixed) a millisecond, until when.
    struct Regen { double life = 0, mana = 0; std::uint32_t until = 0; bool poison = false; };
    struct StaminaPot { int bonus = 0; std::uint32_t until = 0; } stamina_pot;   // the staminapot state
    // A potion's state (pSpell 6, FUN_005beda0): its stats until when, and its States.txt name.
    struct PotionState { std::vector<std::pair<int, int>> stats; std::uint32_t until = 0; std::string state; };
    std::vector<PotionState> potion_states;   // the player's, one per state
    std::vector<Regen> regen;
    // A shrine's boost (Shrines.txt booster: its stats, FUN_00583b30), one
    // at a time, until when.
    struct Boost { int shrine = 0; std::vector<std::pair<int, int>> stats; std::uint32_t until = 0; std::uint64_t instance = 0; } boost;
    double merc_heal_rate = 0;                     // the merc's healthpot: life per ms
    std::uint32_t merc_heal_until = 0;
    double merc_poison_rate = 0, merc_poison_acc = 0;  // the merc's poison (FUN_0057ac50, as the player's): life per ms, its fraction
    std::uint32_t merc_poison_until = 0;
    std::vector<PotionState> merc_potion_states;   // the merc's, one per state (merc_drinks)
    // The merc's own states from its gear's casts (merc_add_state: Venom, Fade, Blaze, Enchant), and the subtile it
    // stood in at the last Blaze check (blaze_subtile's).
    std::vector<SelfState> merc_self_states;
    std::pair<int, int> merc_blaze_subtile{ -1, -1 };
    double regen_acc_life = 0, regen_acc_mana = 0;
    d2d::rules::LifeSent life_sent;                // the server's life update: what the client last heard (the globes' preview)
    bool portal_due = false;                       // Town Portal's action frame came
    int portal_skill = -1;                         // ... from that skill's cast (srvdofunc 113, FUN_005bf3d0: an item read), -1 a quest's portal
    // The wisps' dance's blessing on the player (FUN_005f39b0): stat 0x50
    // (magic find) for 0x1a5e00 frames, the last one's.
    struct Blessing { int find = 0; std::uint32_t until = 0; } wisp_blessing;
};

}  // namespace d2d::game
