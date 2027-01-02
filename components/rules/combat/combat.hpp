// SPDX-License-Identifier: GPL-3.0-or-later
// Combat: the player (or merc) as a Fighter built from gear and stats, one
// blow each way (hit chance, block and the defender's rolls, damage,
// resistances, crushing / deadly / critical strike, leech, poison, chill),
// swing speed breakpoints, experience and levels. Traced in game.exe where
// noted: docs/research/re/combat.md.
#pragma once

#include "item_events.hpp"
#include "monsters.hpp"
#include "points.hpp"
#include "rules.hpp"

#include <d2s_items.hpp>
#include <montypes.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::rules {

// Chance to hit in percent: negative defense adds to the attack rating (and vice versa); c = AR x 100 / (AR +
// DEF), then c x 2 x alvl / (alvl + dlvl), clamped to 5..95.
int hit_chance(int attack_rating, int def, int alvl, int dlvl);

// Item stats summed by ItemStatCost id: what's worn, charms carried, and
// what's socketed in them (the caller resolves sockets).
using StatSum = std::array<std::int64_t, 512>;

// The player in a fight: what an attack does and what protects them.
// Elements index 0 fire, 1 lightning, 2 cold, 3 poison, 4 magic.
struct Fighter {
    int min = 1, max = 2, attack_rating = 1;                   // physical damage, attack rating (as the panel shows them)
    // Before their percentages, so a skill's % joins the same sum as in
    // game.exe: the weapon damage in 256ths and its % (FUN_0057b420), the
    // attack rating and its % (FUN_0057d9b0).
    int phys_lo = 256, phys_hi = 512, phys_pct = 0;
    // The unit's stats 21 / 22 (23 / 24 with a two-hander): the weapon's with its own %, + the gear's flat.
    int stat_lo = 0, stat_hi = 0;
    bool armed = false;                             // a usable weapon in hand (make_fighter's, bare 1-2 otherwise)
    int throw_lo = 0, throw_hi = 0;                 // stats 159 / 160 the same way: the weapon's minmisdam / maxmisdam
    // The unit's stats 18 / 17 beside the weapon's own (op 13 keeps those on the weapon), and the
    // weapon's own stat 111: the char panel's sum (FUN_004e86f0).
    int unit_min_pct = 0, unit_max_pct = 0, item_normal = 0;
    int ar_base = 1, ar_pct = 0;
    int ar_base_bare = 1;                           // ar_base with the weapon's own stats off (FUN_004e9040)
    int mastery_tohit = 0;                          // ar_pct's share from the weapon mastery (342, or 345 throwing)
    // Kicks (FUN_00646280): stat 137 + the boots' kick damage, and its % —
    // the boots' StrBonus / DexBonus on strength / dexterity, + 25, + 17.
    int kick_lo = 0, kick_hi = 0, kick_pct = 0;
    int smite_lo = 0, smite_hi = 0, smite_pct = 0;  // the shield's (Smite, FUN_005ce9f0 -> FUN_0057b420 on the shield)
    bool blunt = false;                             // the weapon is a Blunt type (ItemTypes Equiv chain: club, hammer, mace, scepter, wand, staff)
    bool two_handed = false;                        // the weapon is a two-hander (weapons.txt 2handed, Items +0x11c, FUN_006289c0)
    int undead_pct = 0;                             // stat 122 (item_undeaddamage_percent) over all the gear (the game reads the unit's own stat)
    int demon_pct = 0;                              // stat 121 (item_demondamage_percent), the same way: against demons, melee or missile
    int ignore_target_def = 0;                      // stat 115: any nonzero ignores a plain monster's defense (target_defense)
    int target_def_pct = 0;                         // stat 116: -n% target defense
    int demon_tohit = 0, undead_tohit = 0;          // stats 123 / 124: attack rating against demons / the undead
    std::array<std::pair<int, int>, 5> elem{};      // added damage (poison: its total over poison_len)
    int cold_len = 0, poison_len = 0;               // ticks
    int monster_crit = 0;                           // a pet's or hireling's MonStats Crit (rules::monster_crit)
    // The gear's element stats as summed, before the masteries: fire 48 / 49, lightning 50 / 51, cold 54 / 55
    // (whole points), poison 57 / 58 (256ths a frame, before poison_len), magic 52 / 53; a missile's record
    // takes them (missile_record), with stat 101 else 59 as its poison length (record_poison_len).
    std::array<std::pair<int, int>, 5> elem_stats{};
    int record_poison_len = 0;
    int record_poison_count = 0;               // stat 326 (poison_count) when stat 101 isn't over 0 (the record's +0x40)
    int poison_mastery = 0;                         // stat 332, the % on the poison's total
    int stun_len = 0;                               // stat 66 (gear), ticks
    int crushing = 0, deadly = 0, critical = 0, open_wounds = 0;   // chances, %
    int item_slow = 0;                    // item_slow (stat 150): gear's event 19 (FUN_005c0310) slows the unit a landed hit strikes
    int item_freeze = 0, item_howl = 0;   // item_freeze (134, event 14 FUN_005bfc60), item_howl (112, event 8 FUN_005bfa10): gear's on a landed hit
    bool hit_events = true;               // its blows raise its event 5 / 6 (a fan's side missile's don't: missile_owner_event_fighter)
    // Its hooks of Crushing Blow, Open Wounds, freeze, Howl and skill on hit in the order its event walk runs them
    // (item_hooks); empty: Crushing Blow, then Open Wounds, the rest rolled by the caller. player_blow rolls them in this order.
    std::vector<ItemHook> hook_order;
    // Casts a skill on hit inside its hook (its roll given), before the older hooks draw; the struck unit's life after
    // it, 256ths. Empty: the caller casts it once the blow lands (Blow::hook_rolls).
    std::function<int(const ItemHook& hook, int roll)> skill_hook;
    int mastery_crit = 0;                           // stat 344, the weapon's mastery (FUN_00645830)
    int bypass = 0;                                 // the record's 0x100 / 0x200 / 0x400: skill_bypass_undead / _demons / _beasts (103, 104, 106; Sanctuary's)
    int weapon_block = 0;                           // stat 348, two claws only (FUN_0057dca0)
    bool knockback = false;
    bool prevent_heal = false;                      // stat 117 (item_preventheal)
    int hit_class = 1;                              // the weapon's (Weapons.txt hit class; 1 hand to hand), FUN_00623c20
    int attack_start = 0;                           // the frame an A1 swing starts on with this weapon (attack_start_frame)
    bool bow = false;                               // its weapon's wclass is bow: a do 8 / 10 / 12 keeps srvmissilea
    int life_steal = 0, mana_steal = 0;             // %
    int ias = 0, wsm = 0, frw = 0, fhr = 0, fbr = 0, fcr = 0;
    int sias = 0;           // stat 68 attackrate the states give (auras, skills): added raw, not diminished (FUN_00623f50, 0x6241e7)
    int velocity_pct = 0;   // stat 0x43 velocitypercent on top of the 100 (Vigor, Burst of Speed, ...)
    int defense = 0, block = 0;                     // block %, standing still
    // FUN_006223f0's parts where they're kept (a merc's, Fight::merc_fighter): the bare defense and the armor % that
    // scales it once; a boss's Conviction list's skill_armor_percent joins the % (Fight::monster_auras).
    struct Armor { std::int64_t bare = 0, pct = 0; };
    std::optional<Armor> armor;
    int def_melee = 0, def_missile = 0;             // stats 33 / 32: extra defense vs each
    int dodge = 0, avoid = 0, evade = 0;            // stats 338 / 339 / 340, %
    int dr_pct = 0, dr_flat = 0, mdr = 0;
    // The gear's absorb by element type (0 fire, 1 lightning, 2 cold, 4 magic; stats 142..149): percent, and flat in whole points.
    std::array<int, 5> absorb_pct{}, absorb_flat{};
    std::array<int, 4> res{};                       // fire, lightning, cold, poison, %
    int res_magic = 0;                              // magic resist (stat 37), % (a player's capped: make_fighter)
    // Each one's total (the penalty in) before the -100 floor and the cap, and the cap: FUN_0057be00 floors and caps the
    // unit's total stat, so a curse's or aura's lowering counts before the cap (add_resist). make_fighter: `res`, no cap.
    static constexpr int kNoResCap = 1 << 20;
    std::array<int, 4> res_total{}, res_max{ kNoResCap, kNoResCap, kNoResCap, kNoResCap };
    // A monster (a pet, a monster foe): FUN_005c3540 takes a fifth of a lowering (toward 0) of a resistance whose base
    // (`res_base`: no state in it) is 100 or more; a player or a hireling keeps it whole.
    bool res_monster = false;
    std::array<int, 4> res_base{};
    int plr = 0;                                    // poison length reduced, % (stat 110 + the difficulty's penalty, at most 75)
    bool half_freeze = false, cannot_freeze = false; // stats 118 / 153
    int thorns = 0, thorns_light = 0;               // attackers take (melee)
    int thorns_pct = 0;                             // stat 131: % of a melee hit's damage back (Thorns)
    int life_regen = 0, mana_regen = 0;             // hpregen; manarecoverybonus %
    int prime_evil_pct = 100;                       // FUN_0057c060's percent on a prime evil's blow: a hireling 200, a player's other pet 400
};

// A weapon's base damage pair as its stats hold it: the record's min / max
// bytes, low quality's 3/4 and ethereal's 3/2 (`thrown`: the throw pair).
// `fresh`: made this game, not loaded since (FUN_005c2d40's rule for a low one); `throwable` its ItemTypes Throwable.
std::pair<int, int> weapon_base_damage(int min_byte, int max_byte, bool low, bool ethereal, bool thrown, bool fresh = false, bool throwable = false,
                                       int ethereal_mods = 0);

// A state's resistance stat on the fighter (a curse, an aura, a shrine): onto the total, then the floor and the cap.
void add_resist(Fighter& fighter, std::size_t element, int value);

// Builds the Fighter from the worn weapon / shield, the summed item stats (`sum`.
// `other_hand`: the other hand's item, whatever it is, for hands_wield (`shield` when null).
Fighter make_fighter(const Tables& tables, const d2d::d2s::Item* weapon, const d2d::d2s::Item* shield,
                     const StatSum& sum, const StatSum& weapon_sum, const d2d::d2s::Stats& stats,
                     const ClassGains& gains, int defense, const std::array<int, 4>& res,
                     const d2d::d2s::Item* boots = nullptr, bool thrown = false, const d2d::d2s::Item* other_hand = nullptr,
                     bool barbarian = false);

// A fighter with just damage, attack rating and defense (the merc, its
// arrows, tests).
Fighter simple_fighter(int min, int max, int attack_rating, int defense = 0);

// Diminishing returns on the speed stats (FUN_00621740, table 0x6e8e24): IAS / FHR / FBR count
// 120 x v / (120 + v), FRW 150 x v / (150 + v), for any v but 0, a negative too (truncated toward zero).
// At v = -cap game.exe's IDIV divides by zero; d2d keeps v (deviations.md #13, as get_hit_rate).
inline int effective_speed(int speed, int cap = 120) { return speed != 0 && speed != -cap ? cap * speed / (cap + speed) : speed; }

// A player's walk / run / town-walk animation rate, 1/256 frames a tick.
int moving_anim_rate(bool run, int walk_percent);
// The same on an explicit base (FUN_006213d0's): a look's MonStats walk / run base.
int moving_anim_rate_base(int base, int walk_percent);

// Ticks an attack animation of `frames` frames at AnimData `rate` takes with `ias` and weapon speed `wsm`
// (1.10).
// `ias` and weapon speed `wsm` (1.10): EIAS = effective IAS - WSM, clamped
int attack_speed(int rate, int ias, int wsm, int sias = 0);
// What FUN_00623f50's attack branch adds to stat 68 for a two-handed class (FUN_006235a0: a Barbarian or Assassin
// player, MonStats 0x1a1 / 0x1a2: the Shadows) with a usable weapon (FUN_0062a4e0, type 0x2d) in each of slots 4
// and 5: the two weapons' own stat 68 (minus their speed) summed, halved toward 0, less slot 4's (0x624251..0x62428e).
int dual_wield_rate(int right_rate, int left_rate);
// A shapeshifted player's attack rate (FUN_00646170), in place of AnimData's: `frames_256`, the frames of the
// mode it swings from << 8 (unit +0x48), over its weapon's attack frames (`weapon_frames`, 19 with no weapon);
// 0 (keep AnimData's) when those are below 1.
int shifted_attack_speed(std::int32_t frames_256, int weapon_frames);
// The tick animation frame `frame` is reached on, counted from the tick a mode starts, when it starts on frame
// `start` and plays `speed` / 256 frames a tick.
int frame_tick(int frame, int start, int speed);
// A monster's mode from frame 0 at `rate`: the tick its end comes on, and its action's (the AnimData
// event frame `action`; nullopt with none, or when it would come on the unfloored end tick,
// frame_tick(frames, 0, rate), or later: one tick before mode_end_tick's floor of 2 at most).
int mode_end_tick(int frames, int rate);
std::optional<int> mode_action_tick(int action, int frames, int rate);

// A frame-zero animation on FUN_00623e00's clock. Rate changes leave the
// accumulated position in place. An empty result marks the end of the mode.
struct FixedAnimationClock {
    std::uint32_t ticks = 0;
    std::uint64_t position = 0;

    constexpr auto advance(std::uint32_t elapsed_ms, std::uint32_t speed, std::uint32_t frames)
        -> std::optional<std::uint32_t> {
        const auto now = elapsed_ms / 40;
        if (now > ticks) {
            position += std::uint64_t(now - ticks) * speed;
            ticks = now;
        }
        if (position >= std::uint64_t(frames) * 256) return std::nullopt;
        return std::uint32_t(position);
    }
};

int attack_ticks(int frames, int rate, int ias, int wsm, int sias = 0, int start = 0);
// The tick a swing strikes on: its action frame (the AnimData flag byte), the same clock as attack_ticks.
int attack_action_tick(int action, int rate, int ias, int wsm, int sias = 0, int start = 0);
// The char panel's hover percentages: the chance to hit (FUN_004a7340: the player's attack rating against
// the monster's defence, the player's level first) and to be hit (FUN_004a74a0: the monster's rating
// against the player's defence, its level first), the inputs as the caller scaled them; held to 5..95.
int panel_hit_chance(int rating, int defense, int attacker_level, int defender_level);

// The frame a player's A1 or A2 swing starts on (FUN_00623b10, 0x623b88 .. 0x623bfa; every other mode and a monster start on frame 0):
// the weapon in hand (FUN_00623990) gives its class key (FUN_00629fe0: the weapons.txt wclass through the map at 0x7446a0), which picks
// a row of the table at 0x6e8e60, one dword a player class (d2s order). Only an Amazon and a Sorceress start in: frame 1 barehanded,
// frame 2 with a one-hand sword or thrusting weapon, a staff or a two-hand sword or thrusting weapon, 0 with a bow, crossbow or claws.
// A class key the map lacks gets row 0 (FUN_00629fe0, 0x62a040), the nothing-in-hand row: no vanilla weapon has one.
struct AttackStart { std::string_view wclass; std::array<int, 7> by_class; };
inline constexpr std::array<AttackStart, 9> kAttackStart = {{
    { "",    { 1, 1, 0, 0, 0, 0, 0 } },   // row 0: nothing in hand
    { "bow", { 0, 0, 0, 0, 0, 0, 0 } },   // row 1
    { "1hs", { 2, 2, 0, 0, 0, 0, 0 } },   // row 2
    { "1ht", { 2, 2, 0, 0, 0, 0, 0 } },   // row 3
    { "stf", { 2, 2, 0, 0, 0, 0, 0 } },   // row 4
    { "2hs", { 2, 2, 0, 0, 0, 0, 0 } },   // row 5
    { "2ht", { 2, 2, 0, 0, 0, 0, 0 } },   // row 6
    { "xbw", { 0, 0, 0, 0, 0, 0, 0 } },   // row 7
    { "ht1", { 0, 0, 0, 0, 0, 0, 0 } },   // row 12
}};
int attack_start_frame(int player_class, std::string_view wclass);

// Frame count after a speed stat (FCR / FHR / FBR) shortens `base_frames`: E = 120 v / (120 + v); shown =
// ceil(base x 256 / (256 + floor(256 E / 100))).
int speed_frames(int base_frames, int speed_stat);

// The get-hit test on a landed hit.
// `max_life` and `damage` in 256ths; `marked`: an element or a doubled hit.
int get_hit_divisor(int hit_class);
bool get_hit(std::int64_t max_life, std::int64_t damage, int hit_class, bool marked, Rng& rng);

// FUN_0057c1e0 (0x57c252..0x57c2a4): the flat (stat 34 or 35, whole points) in 256ths, scaled by the record's +0x54 / 1024
// (FUN_00483360) when that is above 0.
int frame_rate_flat(int flat, int rate);
// A fine damage (256ths) through a resistance as FUN_0057bf80 does it: nothing
// at or under 0 (LAB_0057bf94) or at 100 % or more, untouched at 0 %, else
// MulDiv (FUN_00483360), which over 0x100000 divides first and multiplies in
// 32 bits; a wrapped (negative) result deals nothing.
int resisted_fine(int fine, int res);
// FUN_0057bf80 on a damage record's physical field, in 256ths: the flat
// reduction (stat 34, whole points) comes off first, then the percent (stat 36)
// of what is left; a field already at 0 stays 0, the product through MulDiv
// (FUN_00483360: over 0x100000 it divides first). reduce_fine clamps a result under 0; game.exe stores it, sums it into the
// record total and only ignores a total not above 0 (0057c852): reduce_fine_signed keeps it.
// FUN_0057c1e0 scales the whole record by FUN_0057c060's pair percent
// first (monster_blow: a prime evil's on a pet). A burner's hit scales the
// flat first: frame_rate_flat. reduce_fine_by takes the flat in 256ths.
int reduce_fine_by(int fine, int percent, int flat_fine);
inline int reduce_fine_signed(int fine, int percent, int flat) { return reduce_fine_by(fine, percent, flat * 256); }
inline int reduce_fine(int fine, int percent, int flat) { return std::max(reduce_fine_signed(fine, percent, flat), 0); }
// One landed blow on a unit this frame, as game.exe keeps one damage record a
// hit: its damage (whole points), hit class and element mark (an element or
// poison, Foe::take), and of the damage the physical part (record +0x08) and
// the fire / lightning / cold part (+0x10, +0x1c, +0x24) an absorb reads.
struct StruckBlow {
    int damage = 0, hit_class = 0;
    bool marked = false;
    int physical = 0, elemental = 0;
    bool poisoned = false;
    int frac = 0;                        // 256ths of a point the record total carries beyond `damage` (Taken::frac)
    // The physical field before the defender's reduction, in 256ths, and the reduction (percent, flat) to put back on it:
    // game.exe absorbs first (state event 0xb, 0x57c2fc) and reduces after (the loop at 0x57c378). -1: not known,
    // the physical and `frac` are taken as they are (nothing to reduce again).
    int raw = -1, pct = 0, flat = 0;
    // Its striker wears Iron Maiden: its physical goes back once the absorbs took theirs (Fight::hurt_side).
    bool reflect = false;
    // The struck player's Thorns percent (stat 131, FUN_005d10c0) on a melee blow: it goes back on what the absorbs
    // and the reduction left of the physical (Fight::hurt_side), as the struck unit's event 0xb runs first. 0: none.
    int thorns_pct = 0;
    // The fire / lightning / cold / magic parts before the defender's resistance (Taken::element_raw, by monster_blow's
    // element type: 0 fire, 1 lightning, 2 cold, 4 magic; 3 is poison, which has no record field an absorb reads): the rolls
    // summed (whole points), what the blow carries of them now (`dealt`, whole points) and the resistance they went through.
    // An Energy Shield works on these, as game.exe's absorb event runs before the resistance pass (energy_shield_blows).
    // `fine`: the field as the resistance pass stores it, in 256ths and possibly under 0 (kNoFine: not known, `dealt` x 256 stands).
    static constexpr int kNoFine = std::numeric_limits<int>::min();
    // abs_*: the gear's absorb (Fighter::absorb_pct / absorb_flat); took: what that absorb took off the field, in 256ths and signed (FUN_0057bf10 adds it to the record's +0x48)
    // moved: what a missile's damage function 1 moved into the field from the physical (FUN_005ad050), 256ths, on top of raw x 256
    struct Part { int raw = 0, dealt = 0, res = 0, fine = kNoFine, abs_pct = 0, abs_flat = 0, took = 0, moved = 0; };
    std::array<Part, 5> parts{};
    int mdr = 0;                         // the flat magic damage reduction taken off each of them before the resistance
    // The record total (+0x4c) in 256ths BEFORE it is clamped, when monster_blow built the blow from its fields: `damage` and
    // `frac` hold it clamped at 0. Unset: damage x 256 + frac is the total (a blow built by hand or by another path).
    std::optional<int> sum;
    // Result flag 4: FUN_0057cee0 tests the get-hit only with it. A burner's record (pSrvDoFunc 5) has 1 alone:
    // FUN_005ad730 sets 4 for a row with GetHit (Missiles.txt +4 bit 0x40, FUN_00661b20), and the flames have none.
    bool landed = true;
    bool struck_event = true;            // the struck unit's event 1 / 2 runs on it (Taken::struck_event)
    int striker = -1;                    // the Monster::id it came from, -1 none: the killer when it takes the life under a point
    int life_drain_fine = 0, mana_drain_fine = 0, stamina_drain_fine = 0;   // a monster's drains (Taken's; Mana Burn's in the mana), 256ths
    // The target's mana (256ths) its mana drain found, once an Energy Shield charged this record and the earlier
    // ones had their drains: the drain is then already taken. -1: not taken yet, the frame's running mana stands.
    std::int64_t mana_found = -1;
    int inferno_pct = 0;                 // hit 55's sHitPar1 on a player (FUN_005acb60): its drain comes before this record's shield
    std::uint32_t inferno_born = 0;      // ... and that flame's birth: with `striker`, the missile a dry drain ends
};
inline int part_fine(const StruckBlow::Part& part) { return part.fine != StruckBlow::kNoFine ? part.fine : part.dealt * 256; }
// The record's absorbed total (+0x48) in 256ths: the sum over the four fields of what FUN_0057bf10 took, signed (a field under 0 gives a negative share).
std::int64_t blow_absorbed(const StruckBlow& blow);
// The record total in 256ths, unclamped when known.
inline std::int64_t blow_total(const StruckBlow& blow) { return blow.sum ? *blow.sum : (std::int64_t(blow.damage) << 8) + blow.frac; }
// The physical field now, in 256ths: under 0 when the blow keeps its fields signed (`sum`), else as `damage` holds it (clamped).
std::int64_t physical_now(const StruckBlow& blow);
// A monster's record with drains on a player (all 256ths): the life its striker gains (before its max life's cap) and the
// target's mana and stamina after.
struct DrainHit { std::int64_t heal = 0, mana = 0, stamina = 0; };
DrainHit drain_hit(std::int64_t physical, const StruckBlow& blow, std::int64_t mana, std::int64_t stamina);
void store_total(StruckBlow& blow, std::int64_t total);

// FUN_005c8780, Cyclone Armor's pool on one field in 256ths (FUN_005c87a0 calls it on fire, cold, then lightning): only a field
// above 0; the pool takes all of it it can. Returns the cut.
int cyclone_take(int& pool, int field);
// The gear's absorb of one elemental or magic field.
int absorbed_fine(int field, int pct, int flat);
// FUN_0057bf80 on an elemental or magic field in 256ths after the absorb: one at or under 0 is stored as 0; else the flat magic
// reduction comes off FIRST (and may leave it under 0, which is stored and summed), then the resistance on what is still above 0
// (magic's own too, stat 0x25: FUN_0057be00's row 4; `resist` false skips it, as a caller with no resistance may).
int elemental_fine(int field, int mdr_fine, int res, bool resist, int abs_pct = 0, int abs_flat = 0);
// What the absorb took off that same field (elemental_fine without it less elemental_fine with it), in 256ths, signed.
int elemental_took(int field, int mdr_fine, int res, bool resist, int abs_pct, int abs_flat);
// The life the absorbed amounts give back, in 256ths: FUN_0057c6c0 hands the record's +0x48 to
// FUN_0057a980 (0x57c844) BEFORE it takes the record total (+0x4c) off the life
// (0x57c852..0x57c874). `life` is the life before the frame's blows.
std::int64_t absorb_heal(std::span<const StruckBlow> blows, std::int64_t life, std::int64_t max_life);

// Puts a blow's reduced physical (`physical`, and its share of the total) back in line with `raw`; `old` is the physical field it had
// (physical_now before `raw` changed).
void settle_blow(StruckBlow& blow, std::int64_t old);

// A state's absorb pool on the frame's blows.
int absorb_blows(std::span<StruckBlow> blows, int& pool, bool elemental);

// FUN_0057cb00 once per landed blow (FUN_0057c6c0 then FUN_0057cee0 per
// record): each blow rolls on what is left of it (the record's total in
// 256ths, as clamped: `damage` and `frac`), its own class and mark; a
// get-hit if any is.
bool struck_big(std::span<const StruckBlow> blows, std::int64_t max_life, Rng& seed);

// The get-hit's animation rate, 1/256 frames a tick.
int get_hit_rate(int speed, int fhr);

// How many server ticks the get-hit mode holds.
int get_hit_ticks(int frames, int speed, int fhr);

// The block animation's rate, 1/256 frames a tick.
int block_rate(int speed, int fbr, bool holy_shield);
int block_ticks(int frames, int speed, int fbr, bool holy_shield);

// The frame game.exe's client draws `tick` ticks into a get-hit (tick 0 the mode set).
int get_hit_frame(int frames, int rate, int tick);
// A player's.
int player_get_hit_frame(int frames, int rate, int tick, int held);

// A player's attack sequence (mode SQ, 0x12) runs 30 points slower than its attack rate: FUN_00623f50's attack branch takes 30 off the
// percent (0x624290..0x62429b: unit type 0, mode 0x12, sub esi, 0x1e) before the clamp to 15..175. The branch is the one FUN_00621580 picks for
// a skill whose UseAttackRate is set (record +6 against the mask at 0x6ce274); FUN_006216e0 sends a skill whose seqtrans is SC (Lightning,
// Chain Lightning) to the cast branch, which has no such term. tools/emu/seq_rate.py runs the function on every sequence record.
inline constexpr int kSequenceRatePenalty = 30;
int sequence_sias(bool use_attack_rate, std::string_view seqtrans);
// FUN_00623f50's last branch (Leap, Leap Attack: no UseAttackRate, not a cast): AnimData speed x stat 69 (other_animrate,
// 100 on a player's unit, FUN_00460bf0) held to 15..175. Attack speed (stats 93 and 68) isn't read.
int other_rate_speed(int speed, int other_rate);
// The row a sequence stands on as it reaches row `row`: +0x38 goes on by the
// rate (`speed`, 256ths of a row a frame) from 0, one step a frame
// (FUN_00623e00), and an event is read with +0x38 at the step's row
// (FUN_00621210), the first step at or past `row`.
constexpr int seq_step_row(int row, int speed) {
    if (speed <= 0) return row;
    const int steps = (row * 256 + speed - 1) / speed;
    return steps * speed / 256;
}
static_assert(seq_step_row(9, 256) == 9 && seq_step_row(14, 179) == 14 && seq_step_row(9, 512) == 10);

// A cast animation's speed, 1/256 frames a tick (FUN_00623f50's cast branch at
// 0x623fcb: FUN_00621740 turns stat 105 into the effective FCR through the row
// at 0x6e8e3c): AnimData speed x min(100 + effective FCR, 175) / 100, clamped
// to 0..0x7fff.
int cast_speed(int rate, int fcr);

// Client ticks a plain cast (a mode with no sequence) lasts.
int cast_ticks(int frames, int rate, int fcr);

// Client ticks a cast sequence lasts (anim SQ with seqtrans SC: Lightning, Chain
// Lightning).
int cast_sequence_ticks(int steps, int rate, int fcr);

// The tick of a cast mode's action frame, counted from its start.
int cast_action_ticks(int frame, int rate, int fcr);

// Open Wounds (item_openwounds, stat 135; its item event is FUN_005bfe60): a hit that rolls it puts state 0x3e on the struck
// monster for 200 frames with a negative life regeneration (stat 0x4a, 256ths a frame): a bracket of the attacker's level
// (FUN_005bfda0 over 9, 18, 27, 36, 45: 9 a level to 15, then 18 to 30, 27 to 45, 36 to 60, 45 above) plus 40, and half of
// that on a champion, a unique or a superunique (FUN_005a0180 over the monster's data word +0x16 & 12). tools/emu/open_wounds.py
// runs the handler on game.exe.
inline constexpr int kOpenWoundsFrames = 200;
int open_wounds_fine(int clvl, bool special);

// A record field (256ths) under the pair share FUN_0057c060 gives: MulDiv(field, pct, 100) when over 0.
int pair_fine(int field, int pct);

// A monster being struck: its life now and max, defense, level, block
// chance (0 unless it can block), resistances (physical, magic, fire,
// lightning, cold, poison %), Drain (the % of leech that works on it),
// Crushing Blow's life divisor (FUN_005bffc0: Monster::crush_divisor).
struct Target {
    int hit_points = 1, max_hp = 1, armor_class = 0, level = 1, block = 0;
    std::array<int, 6> res{};
    int drain = 100;
    int crush_divisor = 4;
    bool undead = false;                            // MonStats lUndead or hUndead (FUN_0063e990)
    bool demon = false;                             // MonStats demon (FUN_0063e940)
    // The leech's two inputs from the game (FUN_0057c6c0 0x57c7f8, FUN_0057c420): the target's life in 256ths (the
    // physical is cut to it before the leech; -1: hit_points x 256) and the difficulty's LifeStealDivisor /
    // ManaStealDivisor (DifficultyLevels, 1 / 2 / 3), which divide a PLAYER's steal.
    int life_fine = -1;
    int life_steal_divisor = 1, mana_steal_divisor = 1;
    // FUN_0057c060's pair percent on each damage field above 0, before the
    // resistances (FUN_0057c1e0): a hireling's blow on a MonStats boss takes
    // DifficultyLevels HireableBossDamagePercent (row +0x38). 100 none.
    int pair_pct = 100;
    bool special = false;                           // a champion, unique or superunique (monster data +0x16 & 12, FUN_005a0180): Open Wounds takes half
    // For target_defense: the unit type (0 a player, 1 a monster, -1 none), a MonStats boss (+0xc & 0x40,
    // FUN_0063e9f0), a superunique (data +0x16 & 2) and a hireling class (FUN_0063ee90).
    int unit_type = 1;
    bool boss = false, superunique = false, hireling = false;
    // A player struck (unit_type 0, player_target): FUN_0057ec10's to-hit takes its defense plus stat 33
    // (melee) or 32 (missiles) and lands a swing on it in mode 3 (RN) unrolled; FUN_0057dfb0 / FUN_0057dd60
    // then roll its block (a third while it runs), Weapon Block standing, and dodge (a swing, standing),
    // avoid (a missile) or evade (moving); FUN_0057bf80 takes stat 34 off the physical and stat 35 off
    // fire, lightning, cold and magic before their percents, a field left under 0 summed into the total.
    int def_melee = 0, def_missile = 0, weapon_block = 0, dodge = 0, avoid = 0, evade = 0;
    int dr_flat = 0, mdr = 0;                       // whole points
    // Its gear's absorb (stats 142..149) by element (fire, lightning, cold, -, magic): FUN_0057c1e0 -> FUN_0057bf10
    // takes it off each field after the resistance, whatever struck it (Fighter::absorb_pct / absorb_flat).
    std::array<int, 5> absorb_pct{}, absorb_flat{};
    bool moving = false, running = false;
    bool cannot_freeze = false, half_freeze = false;   // a player's stats 153 / 118 (FUN_0057c140): its cold lengths none / halved
    bool takes_blow = true;                         // false: no blow lands on it (Monster::takes_blow), so strike_hooks draws nothing
    [[nodiscard]] std::int64_t paired(std::int64_t field) const { return pair_fine(int(field), pair_pct); }   // MulDiv, FUN_0057c1e0 0x57c2d4
};
// A player as a player's blow strikes it (FUN_00554200's pair, relation 8): its defense, block, dodges,
// reductions and resistances (physical: its damage reduction %), at `level` with `life_fine` (256ths),
// moving / running as its mode is. FUN_0057c060 makes the pair 17 % (a player, hireling or pet on a
// player) and FUN_005bffc0's Crushing Blow divides its life by 10 (type 0, 0x5c003c).
[[nodiscard]] Target player_target(const Fighter& defender, int level, std::int64_t life_fine, bool moving, bool running);
// The target as a blow with `bypass` (Fighter::bypass) strikes it: on an undead (0x100), a demon (0x200), a monster
// that's neither or a player (0x400), each element's resistance only below 0 (FUN_0057c1e0 -> FUN_0057bf80).
[[nodiscard]] Target bypassed(const Target& target, int bypass);
// A player's attack rating (before its %) and the target's defense as the gear changes them: ignore target's
// defense, -n% target defense, attack rating against demons and the undead.
void target_defense(const Fighter& fighter, const Target& target, int& attack, int& defense);
// The attack rating and the defense a player's to-hit roll compares: target_defense, then the rating's % on top.
std::pair<int, int> player_to_hit(const Fighter& fighter, const Target& target, int swing_ar_pct);
// What one player hit does: the instant damage (physical after resistance,
// fire / lightning / cold / magic, crushing blow), leeched life and mana,
// poison (total and ticks), chill ticks, and whether it bled, knocked back.
struct Blow {
    bool hit = false, blocked = false, crushing = false, deadly = false, bleed = false, knockback = false;
    bool monster_crit = false;           // a pet's or a hireling's critical hit doubled it (crit_mark)
    int bleed_fine = 0;                  // Open Wounds' life regeneration if `bleed`, 256ths a frame, for kOpenWoundsFrames (open_wounds_fine)
    int slow = 0;                        // the striker's item_slow when it landed (gear's event 19, FUN_005c0310): Fight::land slows the target
    int item_freeze = 0, item_howl = 0;  // the striker's item_freeze / item_howl when it landed (Fighter's): Fight::land rolls them
    std::vector<HookOutcome> hook_rolls; // what Fighter::hook_order's hooks drew, in its order: the freeze, Howl and skill on hit are taken from here
    bool missile = false;                // a missile's record: its striker's events are 6 (domissiledamage), not 5
    bool weapon = false;                 // hit flag 0x20: a weapon's record (player_blow), what a kill's skill on kill asks
    bool striker_events = false;         // its striker's event 5 / 6 runs on it (FUN_0057c6c0): a weapon's, not a fan's side
    int damage = 0, poison = 0, poison_ticks = 0, chill_ticks = 0;
    int life = 0, mana = 0;              // leeched life and mana in 256ths (FUN_0057c420), what the attacker gains
    int phys = 0;                        // the physical rolled, before resistance (Dragon Tail's fire is a share of it)
    std::int64_t rolled = -1;            // the physical's draw itself (256ths, before any %): what a burst hands its other units
    bool no_get_hit = false;             // the record's result flags lack 4: no get-hit is rolled (record_gets_hit)
    bool soft = false;                   // result flag 0x4000: the struck monster's event 4, as a soft hit (FUN_0057cee0)
    int phys_fine = 0;                   // the physical after resistance, in 256ths (the record's +8 field)
    int phys_raw_fine = -1;              // a blow on a player: the record's +8 before FUN_0057bf80's reduction (after the pair's 17 %), 256ths; -1 not kept
    // A missile's blow on a player: each element's field (fire, lightning, cold, poison, magic) before the reduction (after
    // the pair), 256ths, -1 not kept; and what it came to (MDR, then the resistance; under 0 kept), so a skill row's roll
    // of that element joins the field before its one reduction.
    std::array<int, 5> elem_raw_fine{ -1, -1, -1, -1, -1 };
    std::array<int, 5> elem_fine{};
    std::array<int, 5> elem_took{};      // a blow on a player: what its gear's absorb took off each field (elemental_took), 256ths
    int crush_fine = 0;                  // the Crushing Blow's share of `damage` and `frac`, 256ths: not in the record's total (+0x4c), so not in the get-hit's size
    std::optional<int> sum;              // a blow on a player: the record's total (+0x4c) in 256ths before the clamp, the crush not in it
    int frac = 0;                        // 256ths of a point the physical (a blow's fine value after resistance) and a missile's element dealt beyond `damage`; may pass 255 (game.exe keeps life in 256ths)
    int stun_ticks = 0, freeze_ticks = 0;   // freeze_ticks: the record's freeze length (+0x34) by a missile's damage function
    int hit_class = 0;                   // what the struck unit's impact sound is (sound_ids::impact)
    bool elemental = false;              // fire, lightning, cold or poison got through (not magic): the get-hit divides by 16 (get_hit)
    bool prevent_heal = false;           // the to-hit roll passed with stat 117 (FUN_0057d9b0 -> FUN_0057d810), blocked or not
};
inline int resisted(int dmg, int res) { return res >= 100 ? 0 : dmg * (100 - res) / 100; }
// Energy Shield (FUN_005ca6c0, the state's absorb event 0xb like Bone Armor's): the pool of mana and the two numbers of the
// state, calc1 (the percent of a field it takes; the data caps it at 95) and calc2 (`per16`: 16ths of mana per point absorbed, at least 1).
struct EnergyShield {
    int pct = 0, per16 = 1;
    std::int64_t mana = 0;               // the wearer's mana in 256ths, drained as it absorbs
    std::int64_t absorbed = 0;           // what it took so far, in 256ths of damage
    // One record field (256ths): the percent of it, at most what the mana pays for (MulDiv(mana, 16, calc2)); the mana
    // paid is MulDiv(taken, calc2, 16), not below 0. Returns what it took. A field at or under 0 is left alone.
    int take(int field) {
        if (field <= 0 || pct <= 0) return 0;
        const int mana_in = int(std::clamp<std::int64_t>(mana, 0, 0x7fffffff));
        const int part = std::max(std::min(mul_div(field, pct, 100), mul_div(mana_in, 16, per16)), 0);
        mana = std::max<std::int64_t>(mana - mul_div(part, per16, 16), 0);
        absorbed += part;
        return part;
    }
    // FUN_005ca6c0 (0x5ca83b, 0x5ca8b0) takes the state off when it leaves no mana; a shield of no percent returns first.
    bool spent() const { return pct > 0 && mana < 1; }
};

// Energy Shield on the frame's blows.
void energy_shield_blows(std::span<StruckBlow> blows, EnergyShield& shield);

// Static Field's record on one unit, in 256ths before the resistance, or -1 when it makes none.
int static_field_fine(int life_fine, int max_fine, int pct, int low, int floor_pct, int res);

// Corpse Explosion's blow.
int corpse_life_fine(const Monsters& monsters, int type, int difficulty, int level);
int corpse_blast_fine(int life_fine, int low_pct, int high_pct, Rng& corpse_seed, int corpse_level, int caster_level);
// calc3 % (0..100) of that blow goes to the skill's EType when it has one, the rest stays physical: {physical,
// element}, 256ths.
std::pair<int, int> corpse_blast_split(int fine, int element_pct, bool elemental);
// A monster's blast on one foe as monster_blow takes it: `caster` with only the physical (none past its reach)
// and the element as its A1 fire (MonStats::El type 0), a sure hit.
[[nodiscard]] MonStats corpse_blast_record(const MonStats& caster, int phys_fine, int fire_fine, bool in_reach);
// The walk (FUN_0056b7e0) takes its aurafilter within (aurarange + 1) / 2
// subtiles of the corpse; the physical reaches only aurarange / 2
// (FUN_005c4d10's FUN_006492a0 against its square): {walk, reach}.
inline std::pair<int, int> corpse_blast_reach(int aura_range) { return { (aura_range + 1) / 2, aura_range / 2 }; }

// Life Tap: the striker's life after a hit on the cursed unit, 256ths.
std::int64_t life_tap_life(std::int64_t life_fine, std::int64_t max_fine, int damage_fine, int pct);
// Iron Maiden: the +8 of the hit back on the cursed unit, 256ths; none when it hits nothing.
[[nodiscard]] std::optional<int> iron_maiden_fine(bool monster, bool hireling, bool struck_player, int phys_fine, int calc1, int calc2, int calc3);
// Thorns' percent: the +8 of its record back on the striker, 256ths, before the striker's reduction; none at a percent
// it makes 0. `player_or_hireling`: the striker's.
[[nodiscard]] std::optional<int> thorns_back_fine(int phys_fine, int pct, bool player_or_hireling);

// What a skill's missile carries (FUN_0064b860, the missile's Skill set):
// the skill's physical and elemental damage (with synergies and the
// element's mastery) in 256ths, the element (Skill::etype order: fire,
// lightning, cold, poison, magic, stun) and its length in ticks, and the
// weapon's share (SrcDam as written, 128ths; 0 for spells).
// undead_pct / demon_pct: the missile's pSrvDmgFunc 5 (FUN_005ad2f0, Blessed
// Hammer), dParam1 / dParam2: against an undead (a demon) it adds that % of
// the rolled element (MulDiv, per class, both when a monster is both) to the
// element's field before the resistance.
struct MissileDamage { int phys_lo = 0, phys_hi = 0, etype = -1, elo = 0, ehi = 0, elen = 0, srcdam = 0, undead_pct = 0, demon_pct = 0; };

// The caster's Concentration on Blessed Hammer (FUN_006461d0, called by the
// do FUN_005d0040 at 0x5d011a): the damagepercent of the caster's state 0x2a
// (the aura) times the skill's Param1 over 8, truncated toward 0; the do then
// sets the missile's magic min and max to MulDiv(stat, 100 + influence, 100)
// when it is not 0. `percent` is the state's damagepercent stat, 0 with no
// such state.
inline int aura_influence(int percent, int param1) { return percent * param1 / 8; }
MissileDamage influenced(MissileDamage damage, int influence);

// A burst rolls its record once and hands a copy to every unit it takes in
// (FUN_005a9a70 and FUN_005aa8b0 call FUN_005a8c70 once; each unit resists
// its own copy): the physical and the element roll in 256ths, -1 until the
// first unit's blow draws it.
struct MissileRoll { int phys = -1, element = -1; std::array<int, 5> record{ -1, -1, -1, -1, -1 }; };   // record: missile_record's, by element

// A SrcDamage missile's record (FUN_0064b860): the skill's element in its field, the owner's
// element stats added (FUN_0064a930: whole points << 8, the poison a frame as it is), the whole
// scaled by the SrcDamage / 128 but the poison length (FUN_0064aa60). In 256ths, by element:
// fire, lightning, cold, poison (a frame), magic.
struct MissileRecord { std::array<std::pair<int, int>, 5> fine{}; int cold_len = 0, poison_len = 0, poison_count = 0; };
MissileRecord missile_record(const MissileDamage& skill, const Fighter& owner, int srcdam);

// An aura's stat list on a unit it reaches (FUN_005cedc0): its aurastats' values set in order, a stat
// written twice keeping the later; velocitypercent and attackrate no lower than `cold_floor` (the
// unit's cold effect, FUN_0057af30: -50 for a player), attackrate also as other_animrate.
std::vector<std::pair<int, int>> aura_list(std::span<const int> stats, std::span<const int> values, int cold_floor);

// A skill's missile striking `t` (on top of `b`, the weapon's share when
// it has one): the physical and the element, each rolled between its min
// and max and less the monster's resistance; the element's resistance
// less the attacker's pierce (333 fire, 334 lightning, 335 cold, 336
// poison) unless the monster is immune (100 or more), to -100 at the
// least. Cold chills for the length less the same resist whatever the
// damage came to (FUN_0057c6c0 hands record +0x30 to FUN_0057af80 with no
// test on the cold), poison runs its per-tick damage over it, stun stands it.
// The pierce test is FUN_0057be00's: a monster's resistance takes the
// attacker's pierce stat only while under 100. Stats 0x99 / 0x76
// (FUN_0057c140) aren't read: no MonProp, MonUMod or state row gives them
// to a monster.
Blow missile_blow(const MissileDamage& damage, const Target& target, const std::array<int, 4>& pierce, Rng& rng,
                  const Blow& with = { .hit = true }, MissileRoll* shared = nullptr);

// Hit function 13's chill and stun lengths over a rolled blow's (0 leaves it): the chill cut by the cold
// resist less `cold_pierce`, the stun as it is.
void record_lengths(Blow& blow, int chill, int stun, const Target& target, int cold_pierce);
// A record's cold length (chill +0x30, freeze +0x34) on the struck unit: its protections, then the cold resist less `cold_pierce`.
[[nodiscard]] int struck_cold_length(int length, const Target& target, int cold_pierce);
[[nodiscard]] int cold_protected(int length, const Target& target);   // the protections alone, before a resistance

// A monster's freeze (FUN_0057b230): the length FUN_0057c1e0 left, which
// is cut by the cold resist less pierce as the chill length is (record
// +0x34, row 6 of the table at 0x732980, as row 5 is +0x30); nothing when
// that is 0 or less. A special monster (MonStats boss, FUN_0063e9f0;
// monster data +0x16 & 8, FUN_005a0180: champions, uniques, superuniques;
// a hireling, FUN_0063ee90) is chilled for that length instead
// (FUN_0057af80), never frozen. Any other is frozen only at a negative
// coldeffect (FUN_0057af30), for the length / MonsterFreezeDivisor
// (+0x14), and isn't chilled for it.
struct Freeze { int freeze_ticks = 0, chill_ticks = 0; };
Freeze monster_freeze(int length, const Target& target, int cold_pierce, bool special, int cold_effect, int divisor);

// A missile's damage function on its record (missile_damage.hpp): 1 and 12 move `pct` of the
// physical to the row's EType (`type`, Skill::etype order; -1 none), 2, 4 and 10 freeze.
struct MissileFunction { int func = 0, par1 = 0, pct = 0, type = -1; };

// What a skill adds to a blow (docs/research/re/skills.md, "Melee skills"):
// its attack-rating bonus % (toht) and enhanced damage % (calc1) joining
// the gear's percentages, damage added after the build (calc2), the share
// of weapon damage (SrcDam, 128ths), knockback; a kick's damage comes from
// the boots and the skill's own physical damage (in 256ths) instead of the
// weapon, and isn't doubled by critical / deadly strike (FUN_005d54b0).
struct Swing {
    int ar_pct = 0, ed_pct = 0, flat = 0, srcdam = 128;
    bool kick = false, knockback = false;
    int skill_lo = 0, skill_hi = 0;
    int row_lo = 0, row_hi = 0;           // a missile row's own physical (256ths): in the roll with the weapon's, not scaled by srcdam
    int stun_ticks = 0;                   // EType stun: the target stands this long (FUN_0057aae0)
    int hit_class = 0;                    // the skill's HitClass, OR-ed into the weapon's
    int conv_type = -1, conv_pct = 0;     // calc4 % of the physical becomes this element (Skill::etype order)
    int freeze_len = 0;                   // the record's freeze length (+0x34): Blades of Ice's third charge (charge_bonus)
    bool vengeance = false;               // Vengeance: the %s below are of vengeance_base, not the physical
    int fire_pct = 0, cold_pct = 0, ltng_pct = 0, cold_len = 0;
    // Smite (FUN_005ce9f0): the shield's damage, sure to hit (a block marks the blow but does not stop it), and the record
    // marked built (flags 2), so FUN_0057dbf0 skips FUN_0057b7d0: no crit,
    // gear elements, leech, crushing blow or open wounds.
    bool smite = false;
    // A missile's blow: its record and hit path (missile_physical: FUN_0064b860 + FUN_005a89a0),
    // no SrcDam scale after the crit, and Crushing Blow's divisor doubled (event 6, FUN_005bffc0).
    bool missile = false;
    bool half_2h_src = false;             // the missile row's Half2HSrc: srcdam halved from a two-hander (missile_physical)
    std::optional<bool> crit;             // a missile's crit, rolled as it was made (missile_crit), not at the hit
    std::optional<std::int64_t> rolled;   // a burst's physical as its first unit drew it (Blow::rolled): no draw
    // A missile's record elements (missile_record): the skill's own (etype 0..4) with the owner's, its
    // pierce on the resistances, and a burst's rolls shared (MissileRoll::record).
    MissileDamage element{};
    std::array<int, 4> pierce{};
    MissileRoll* shared = nullptr;
    MissileFunction function{};
    bool stored = false;                  // a record built at a skill's start (FUN_0057dbf0): its hooks wait for strike_hooks
    bool roll_only = false;               // whether it lands, nothing built (Rabies' start, FUN_005c79e0)
    bool sure_hit = false;                // a missile row without ToHit: no to-hit roll (FUN_005adf10 0x5ae04c)
    int hit_poison_len = 0;               // hit function 13's poison length (FUN_005a8f20): the record's, over the owner's and the skill's
};

// A missile's record's crit (FUN_0064b860 -> FUN_0064a850), rolled as it is made on the caster's seed:
// critical strike (always a draw), then deadly strike (a draw when the stat isn't 0), then the weapon
// mastery's crit (a draw when it isn't 0 and the missile takes the weapon's damage).
bool missile_crit(Rng& caster, int critical, int deadly, int mastery);

// Rabies' second blow (FUN_005c7c20): its poison alone (`poison` a frame, 256ths; one draw on the caster's seed), sure to
// land, over 10 frames at least.
Blow disease_blow(std::pair<int, int> poison, int length, const Target& target, Rng& caster);

// A player's leech of a blow, in 256ths.
int leech_fine(int physical_fine, const Target& target, int steal, int divisor);

// The player's melee hit on `t` (hit chance, then the monster's block):
// critical or deadly strike doubles the physical damage; physical resistance cuts it;
// leech is the physical damage dealt x steal % x Drain %; crushing blow
// takes the life left / the target's divisor (less physical resistance). Its rolls are the
// attacker's seed, `rng` (+0x20: the to-hit FUN_0057d9b0, the crits, Crushing Blow, Open Wounds);
// `damage_rng` a missile's own (its physical and elements, FUN_005a89a0); the block the defender's
// (`defender_rng`, FUN_0057dd60). Either missing rolls on `rng`.
Blow player_blow(const Fighter& fighter, const Target& target, int clvl, Rng& rng, const Swing& swing = {}, Rng* damage_rng = nullptr,
                 Rng* defender_rng = nullptr);

// A landed blow's strike hooks (Fighter::hook_order: FUN_0057c6c0 -> FUN_005c0c30), then its leech. player_blow runs them;
// a Swing::stored blow's caller does, once, as the record resolves (FUN_0057d4f0).
void strike_hooks(Blow& blow, const Fighter& fighter, const Target& struck, int clvl, Rng& rng);

// Vengeance's base (FUN_005cfd20): the unit's stats 21 / 22 (23 / 24 two-handed) in 256ths, one draw on `seed`.
int vengeance_base(bool armed, int low_stat, int high_stat, Rng& seed);
// An element's % with its mastery on top (FUN_005cfe10): player_blow takes that % of the base.
int vengeance_pct(int pct, int mastery);
// Vengeance's chill length: ELen, + the gear's cold length x SrcDam / 128 when the record's cold (256ths) is over 0.
int vengeance_chill_length(int elen, int cold_fine, int gear_len, int srcdam);
// The life (256ths) a Paladin player's Raise or Revive takes off himself, unreduced (none in a town); none for anyone else.
[[nodiscard]] std::optional<int> raise_self_hit_fine(bool player, int cls, int max_life_fine);

// A melee blow's record enhanced damage % (FUN_0057b7d0's +0xc before FUN_0057b420): the swing's, + the demons' and
// the undead's against such a monster.
int melee_record_pct(const Fighter& fighter, const Target& target, const Swing& swing);
// A melee blow's physical as it is built (FUN_0057b420), in 256ths: `low` and `high` with `pct` (at least -90), then
// the unit's own stats 18 and 17, one on each end (what armor and jewelry give).
[[nodiscard]] std::pair<std::int64_t, std::int64_t> melee_physical(std::int64_t low, std::int64_t high, std::int64_t pct, int min_pct, int max_pct);
// A missile blow's physical in 256ths (FUN_0064b860's record, FUN_005a89a0's hit): the range the hit rolls
// (low + rand(high - low); both 0 for none), the record's +0x78 percent and the hit's, which scales the roll.
struct MissilePhysical { std::int64_t low = 0, high = 0; int record_pct = 0, hit_pct = 0; };
MissilePhysical missile_physical(const Fighter& fighter, const Target& target, const Swing& swing);
// The owner's gear elements, cold length and leech a SrcDamage missile carries: each scaled by
// the SrcDamage (after Half2HSrc) / 128 toward zero (FUN_0064b860 -> FUN_0064aa60).
Fighter missile_owner_share(const Fighter& fighter, const Swing& swing);
// FUN_005a89a0: a rolled physical plus its `pct` %, toward zero.
std::int64_t missile_scaled(std::int64_t roll, int pct);
// A SrcDamage missile's own physical moved from `damage` into `swing`'s record (FUN_0064b860): one roll with
// the weapon's, before missile_blow adds the element.
void row_into_record(MissileDamage& damage, Swing& swing);

// A monster's attack on the player (`motion`.
// `missile`: a spike rather than a swing): hit chance against defense plus
int chill_length(const Fighter& defender, int len);
// `physical` / `elemental` (fire, lightning, cold): the parts of `damage`
// Bone Armor (22) and Cyclone Armor (25) absorb.
// `frac`: the 256ths of a point the physical carries beyond `damage` (game.exe keeps life in 256ths).
// `raw`: the physical before the reduction, in 256ths (what absorbs take from first, StruckBlow::raw).
// `element_raw` / `element_dealt`: per element type (0 fire, 1 lightning, 2 cold, 4 magic) the rolls summed and what they dealt, whole points.
struct Taken { bool hit = false, blocked = false, dodged = false; int damage = 0, poison = 0, poison_ticks = 0, chill_ticks = 0, physical = 0, elemental = 0, frac = 0, raw = -1;
             int physical_fine = 0;   // the physical after the reduction, 256ths (signed): the record's +8 when no absorb took from it (Frozen Armor's gate, FUN_005cac50 0x5cac80)
             std::array<int, 5> element_raw{}, element_dealt{}, element_fine{}, element_took{};   // element_took: what the gear's absorb took off each field (256ths, signed)
             std::array<int, 5> element_moved{};   // what damage function 1 moved into each field from the physical (256ths)
             int crush_fine = 0;      // a player's Crushing Blow in 256ths: FUN_005bffc0 takes the life itself, no part of `damage` or the record
             // A monster's El drains (record +0x38 life, +0x3c mana, +0x40 stamina; 256ths, the life drain also in `damage`) and its stun (+0x44, frames).
             int life_drain_fine = 0, mana_drain_fine = 0, stamina_drain_fine = 0, stun_ticks = 0;
             // The struck unit's event 1 / 2 runs on it (FUN_0057c6c0 0x57c7a5..0x57c7f3): a melee record that landed; a
             // missile's only with hit flag 0x20 (MissileInfo::weapon_share); an area blast's: not traced, none.
             bool struck_event = true;
             bool monster_crit = false;   // the monster's critical hit doubled it (crit_mark)
             std::optional<int> sum; };   // element_fine: each field after the reduction in 256ths, under 0 kept; sum: the record total before the clamp; `damage` / `frac` are it clamped   // by element type: the rolls before the resistance and what they dealt after it (whole points)
enum class Motion : std::uint8_t { standing, walking, running };
// The defender's rolls on a monster's blow (FUN_0057dfb0 / FUN_0057dd60, on `defence`, its seed):
// its block (a third running; `can_block` false: none), Weapon Block standing, then evade moving,
// else avoid a missile or dodge a swing. `blocked` / `dodged` name the one that took it.
struct Defended { bool blocked = false, dodged = false; [[nodiscard]] bool any() const { return blocked || dodged; } };
Defended defender_rolls(const Fighter& defender, Motion motion, bool missile, bool can_block, Rng& defence);
// `rng` is the attacker's seed (the to-hit, the damage), `defender_rng` the defender's (the block,
// Weapon Block, dodge, avoid, evade: FUN_0057dd60), `damage_rng` a missile's own (its damage rolls,
// FUN_005a89a0); either missing rolls on `rng`.
// A monster's critical hit (FUN_005a5560), last in its record on its own seed: MonStats Crit % doubles every damage
// field. No draw without a Crit.
bool monster_crit(int chance, Rng& attacker_seed);
// Its mark on the record's hit class (FUN_00554650): 0x10, the crack over the impact sound, when no other layer (bits 4..7)
// is there; else false, and the struck unit wears the overlay kDoubleDamage.
inline constexpr int kDoubleDamage = 0x36;   // Overlay.txt row doubledamage1
constexpr bool crit_mark(int& hit_class) {
    if ((hit_class & 0xf0) != 0) return false;
    hit_class |= 0x10;
    return true;
}
Taken monster_blow(const Fighter& defender, int dlvl, Motion motion, const MonStats& attacker, bool second_attack, Rng& rng,
                   bool missile = false, bool sure = false, bool exact = false, Rng* defender_rng = nullptr, Rng* damage_rng = nullptr);
// Physical + optional single-element death blast (FUN_005a2620 Fire Enchanted,
// FUN_005a3ef0 Suicide Minion) through FUN_0057c1e0: flat DR before % DR, MDR
// before elemental resist and gear absorb, signed cross-field sum clamped once
// at 0, and chill_length on chill_frames (FUN_0057c140 + FUN_0057bf80).
Taken blast_damage(const Fighter& defender, int phys_fine, int elem_type, int elem_fine, int chill_frames = 0, bool prime_evil = false);


// A kill's experience by the level difference, in 256ths.
std::int64_t kill_exp(int exp, int clvl, int mlvl);

// A kill award's ExpRatio step.
// `shift` 1..31 or at 0 or less; otherwise (award >> shift) x ratio when
std::int64_t exp_ratio_apply(std::int64_t award, int ratio, int shift);

// What a kill gives a unit of level `clvl`.
std::int64_t kill_award(int exp, int clvl, int mlvl, int add_pct, std::span<const int> ratios, int shift, int max_level);

// A kill's experience shared by the party members who share it, by their character levels.
std::vector<std::int64_t> party_shares(int exp, std::span<const int> levels);

// The experience after an award: a 32-bit add, at most `cap` (Experience.txt's row MaxLvl - 1) compared unsigned.
std::uint32_t exp_after_award(std::uint32_t exp, std::int32_t award, std::uint32_t cap);

// Experience.txt's threshold for `level` (exp_next[level]), -1 past the table.
std::int64_t exp_of_level(const std::vector<std::int64_t>& exp_next, int level);
// The level `exp` makes: the thresholds from level 0 it reaches, compared unsigned, at most `max_level`.
int level_of_exp(const std::vector<std::int64_t>& exp_next, int max_level, std::uint32_t exp);
// Experience.txt rows a table leaves out (-1) below its last one take the row before (0 for level 0), as game.exe's
// bin has no gaps; level_of_exp then walks past them.
void fill_exp_gaps(std::vector<std::int64_t>& exp_next);

// Adds experience (exp_after_award, capped at exp_next[max_level - 1]) and
// stores the signed 32-bit gain in stat 29; every level reached
// (exp_next[level] = experience for level + 1) gives
// StatPerLevel stat points, a skill point and the class's life/stamina/mana
// per level (quarter points, 8.8 fixed stats), and fills all three. Returns
// the levels gained.
int gain_exp(d2d::d2s::Stats& stats, std::int64_t exp, const std::vector<std::int64_t>& exp_next, const ClassGains& gains,
             int max_level = 99);

// The Rite of Passage's experience (FUN_0058c5c0): `award` at most the next level's span, then each step that reaches
// the level's end sets the experience to it, stat 29 to the step's need and levels up as gain_exp does; a smaller rest
// is added without stat 29. Returns the levels gained.
int rite_award(d2d::d2s::Stats& stats, std::int64_t award, const std::vector<std::int64_t>& exp_next, const ClassGains& gains,
               int max_level = 99);

// Stamina a running frame costs outside town.
int stamina_drain(int run_drain, int armor_speed, int slower_pct);

// A frame's stamina regen.
std::int64_t stamina_regen(std::int64_t cur, std::int64_t max, int mode, int bonus);

}  // namespace d2d::rules
