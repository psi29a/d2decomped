// SPDX-License-Identifier: GPL-3.0-or-later
// Shrines and chests (objects.txt InitFn 1 / OperateFn 2 and OperateFn 4),
// from game.exe 1.14d. docs/research/re/objects.md.
#pragma once

#include "object_ids.hpp"
#include "object_sounds.hpp"
#include "points.hpp"
#include "rules.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <functional>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::rules {

// A Shrines.txt row (its index is the shrine's id).
struct ShrineRow { int code = 0, arg0 = 0, arg1 = 0, duration = 0, reset = 0, effectclass = 0, level_min = 0; };

// FUN_0054f9d0: which shrine an objects.txt shrine is, on the game's
// object seed (`rgn`, as every InitFn: FUN_0054f5d0 hands them
// FUN_00546fa0's). The exchanges become boosts (5 -> 3, 4 -> 2), Enirhs
// a gem shrine.
int roll_shrine(const std::vector<ShrineRow>& rows, int parm0, int level_id, Rng& rgn);

// A preset shrine 574..579 (FUN_0054f0d0, its row of the table at
// 0x6e1080: object 136, low, high): made as object 136 (its InitFn's
// roll_shrine first), then its kind low + rand(high - low) on the
// unit's own seed (+0x20, FUN_0045c3e0), so high never; 4 and 5 become
// 2. -1: not one.
int preset_shrine(int id, Rng& unit_seed);

// A booster's stats (FUN_00583b30 through the table at 0x6e1850: Arg0 on
// its stat; combat FUN_005839b0: Arg0 % of the attack rating as tohit (19)
// and Arg1 damagepercent (25); stamina FUN_00583a70: its stamina filled,
// staminarecoverybonus (28) 1000), by Code. `ar`: the player's rating.
// The rating is shrine_rating's, not the panel's.
std::vector<std::pair<int, int>> shrine_boost(const ShrineRow& shrine, int attack_rating);

// The attack rating a combat shrine takes its percent of: the rating's base
// (dexterity, the class's ToHitFactor and the flat stats), 0 with a throwing
// potion in hand, `percent` more, and the ToHitFactor once more.
int shrine_rating(int base, int percent, int to_hit_factor, bool potion);

// FUN_0056e970 (0x56ea17..0x56ea3a): a curse state's duration (States.txt
// curse = 1: booster shrines 6..15 and monster curses) against
// curse_resistance (stat 109): >= 100 refuses the state (nullopt), else
// length - mul_div(length, curse_resistance, 100) (FUN_00483360).
inline std::optional<int> curse_duration(int frames, int curse_resistance) {
    if (curse_resistance >= 100) return std::nullopt;
    if (curse_resistance != 0) frames = int(std::uint32_t(frames) - std::uint32_t(mul_div(frames, curse_resistance, 100)));
    return std::max(frames, 0);
}

// The recharges (FUN_005828e0 .. FUN_005829a0) on life / mana / their
// maxima, any fixed point: 1 both set to max, 2 life, 3 mana (set, not
// raised: over-max life comes down), 4 life
// down Arg0 %, mana up Arg1 % of that; 5 the other way round.
// (4 and 5 aren't rolled — roll_shrine turns them into 2 and 3.)
void shrine_recharge(const ShrineRow& shrine, std::int64_t& life, std::int64_t max_life, std::int64_t& mana, std::int64_t max_mana);

// By Code, the client's table at 0x6da8c0 (20-byte rows {fnA, fnB,
// overlays, sound}): the Sounds.txt sound object event 0x15 plays
// (FUN_004bd550), and the States.txt state the boosters give (the server's
// table at 0x6e1850 {fn, stat, state}: 128..137, all curse = 1, so a new
// one ends the old, FUN_0056e970). Their overlays are the state's.
inline constexpr std::array<const char*, 23> kShrineSound = {
    "", "shrine_refill", "shrine_refill", "shrine_recharge", "shrine_exchange", "shrine_exchange",
    "shrine_armorboost", "shrine_combatboost", "shrine_resistfire", "shrine_resistcold", "shrine_resistlightning",
    "shrine_resistpoison", "shrine_skill", "shrine_recharge", "shrine_recharge", "shrine_experience",
    "shrine_ofenirhs", "shrine_portal", "shrine_gemupgrade", "shrine_storm", "shrine_portal",
    "shrine_exploding", "shrine_poison" };
inline constexpr std::array<const char*, 10> kShrineState = {
    "shrine_armor", "shrine_combat", "shrine_resist_fire", "shrine_resist_cold", "shrine_resist_lightning",
    "shrine_resist_poison", "shrine_skill", "shrine_mana_regen", "shrine_stamina", "shrine_experience" };
inline std::string_view shrine_sound(int code) { return code >= 0 && code < int(kShrineSound.size()) ? kShrineSound[std::size_t(code)] : ""; }
inline std::string_view shrine_state(int code) { return code >= 6 && code <= 15 ? kShrineState[std::size_t(code - 6)] : ""; }
// FUN_00583c70: a shrine with a Reset comes back Reset x 1200 + 1 frames
// on (timer 5), not minutes.
inline std::uint32_t shrine_reset_frames(int reset) { return reset > 0 ? std::uint32_t(reset) * 1200u + 1 : 0; }

// The gem shrine (FUN_00582c40): the gem it drops at the player's feet, and which item goes for it (none for
// a chipped one). `place` puts a code on the ground, false with no spot.
struct GemDrop { std::string code; std::optional<std::size_t> taken; };
GemDrop gem_shrine(const Tables& tables, const std::vector<d2s::Item>& items, Rng& seed, const std::function<bool(const std::string&)>& place);

// FUN_00585b90: a chest's treasure class, "Act %d%s Chest %s" (FUN_0065a2c0:
// "", " (N)", " (H)"; A..C).
std::string chest_tc(int act, int difficulty, int alvl, int lo_alvl, int hi_alvl);
// A chest as its init makes it (InitFn 3, FUN_0054fcb0, on the game's
// object seed): first the trap (FUN_0054fbb0: rand(100) < MonLvl1 / 8 + 5, then
// a type 1..8, FUN_004bc500), then objects.txt Lockable chests lock at
// rand(100) < MonLvl1 / 2 + 8 (flag 0x80); one more step. MonLvl1: the
// classic normal column (Levels +0x10), whatever the difficulty.
// The trap alone is InitFn 2 (beds, bookshelves, rat nests, guard corpses).
inline int roll_trap(int mlvl1, Rng& seed) { return seed(100) < mlvl1 / 8 + 5 ? seed.range(1, 8) : 0; }
// The chest's InitFn then re-seeds it (FUN_00650e40): unit seed {that
// step % 0xfffe + 1, 666}, over the one FUN_00555230 gave it.
struct ChestInit { int trap = 0; bool locked = false; std::uint32_t seed = 1; };
ChestInit roll_chest(int mlvl1, bool lockable, Rng& seed);
// Opening a container (`op` its OperateFn) on the game's object seed
// (`objects`, ctx +0xc): `round(forced)` is one chest round (FUN_00585b90,
// off the object's unit seed) returning its first item's quality as made
// (made_quality; 0 none), magic and better (FUN_0062a0f0: 4..9) counting.
// The extra items (FUN_00585970: gld, hp3, mp3 at the area level) and
// whether it opened come back.
// Chest (4, FUN_00585f60): a locked one (the caller took its key) two
// rounds, else one; a sparkling one (unit +0x78, InitFn 57) forces 6 in
// 5 % of opens, else 4, every round. Under 25 in 100 a plain chest stays
// empty; a sparkling one with no magic item tries 10 more rounds for one.
// Objects.txt 397 rolls rand(10000) for its own table instead.
// Casket (1, FUN_00586410): its round; nothing, it stays shut. Then a step
// (% 10000 & ~0x1fff: undead). Urn (3, FUN_005866c0): 21 in 100 a round.
// Barrel (5, FUN_005868a0): the undead step, then 21 in 100 a round.
// Corpse (14, FUN_005867a0): a round. Bookshelf (26, FUN_00584060): 13 in
// 20 a scroll, else a tome, of identify (odd step) or town portal.
struct Opened { bool opened = true, undead = false; std::vector<std::string> extra; };
template <class Round>
Opened open_container(int operate, int object_id, bool locked, bool sparkle, Rng& objects, Round&& round) {
    Opened out;
    auto undead = [&] { out.undead = (objects.next() % 10000 & 0xffffe000u) != 0; };
    auto magic = [](int quality) { return quality >= 4; };
    if (operate == operate_fn::kCasket) {
        if (!round(0)) out.opened = false;
        else undead();
    } else if (operate == operate_fn::kUrn) {
        if (objects(100) < 21) round(0);
    } else if (operate == operate_fn::kBarrel) {
        undead();
        if (objects(100) < 21) round(0);
    } else if (operate == operate_fn::kCorpse) {
        round(0);
    } else if (operate == operate_fn::kBookshelf) {
        const bool scroll = objects(20) < 13;
        out.extra.push_back(std::string(objects.next() & 1 ? "i" : "t") + (scroll ? "sc" : "bk"));
    } else if (operate == operate_fn::kChest && object_id != object_ids::kSparklyChest) {
        const int forced = sparkle ? objects(100) < 5 ? 6 : 4 : 0;   // drawn for 397 too, unused
        if (objects(100) >= 25 || sparkle || locked) {
            int magics = 0;
            for (int i = locked ? 2 : 1; i > 0; --i) magics += magic(round(forced));
            for (int i = 0; sparkle && magics == 0 && i < 10; ++i) if (magic(round(forced))) break;
        }
    } else if (operate == operate_fn::kChest) {                              // 397: 2 % two tries for a unique, 4 % a set, 6 % a rare, ...
        auto extra = [&](const char* code, int count) { for (; count > 0; --count) out.extra.emplace_back(code); };
        auto fallback = [&] {                          // 10 tries for a magic item, at least 4 rounds, gold and potions
            int plain = 0;
            for (int i = 0; i < 10; ++i)
                if (const int quality = round(4)) { if (magic(quality)) break; ++plain; }
            for (int i = plain; i < 4; ++i) round(0);
            extra("gld", 5); extra("hp3", 2); extra("mp3", 2);
        };
        if (sparkle) objects.next();
        const int roll = objects(10000);
        if (roll < 1200) {
            const int forced = roll < 200 ? 7 : roll < 600 ? 5 : 6;
            const int first = round(forced);
            if (first && (magic(first) || magic(round(forced)))) return out;
            fallback();
        } else if (roll < 3200) {                      // up to 10 rounds of magic, 3 magic items enough
            int magics = 0, made = 0;
            for (int i = 0; i < 10 && magics < 3; ++i)
                if (const int quality = round(4)) { magics += magic(quality); ++made; }
            if (!made) fallback();
        } else if (roll < 6200) {                      // 2 magic items enough; gold up to 7 drops
            int plain = 0, magics = 0;
            for (int i = 0; i < 10 && magics < 2; ++i)
                if (const int quality = round(4)) { if (magic(quality)) ++magics; else ++plain; }
            if (plain == 0) { if (round(0)) plain = 1; }
            else if (plain >= 7) return out;
            extra("gld", 7 - plain);
        } else {
            fallback();
        }
    }
    return out;
}
// A door operated (OperateFn 8, FUN_00581d40; its modes NU OP ON S1..S4 are
// 0..6), at least 500 ms after its last change (unit +0xd4): closed (0)
// opens (2); open, or stuck (5), it closes (0) when no one stands in it
// (FUN_0064d800, mask 0x8180), else it sticks at 5, or goes to 4 when what
// stands in it is an 0x8000 object (`blocker`: SubClass & 4, Npc::stamp).
// -1: no change; 4 never changes again.
int door_mode(int mode, bool occupied, bool blocker = false, bool key = false);
// The client under the cursor's door (C->S 0x3d): whether it sends now; a send stamps `last_ms`.
bool door_hover_sends(bool door, int mode, std::uint32_t now_ms, std::uint32_t& last_ms);
// The host's answer to C->S 0x3d: the door's new mode, -1 none. `taken`: anyone or anything in its doorway.
int door_hover_mode(int mode, bool taken);
// C->S range gate: (target_x, target_y), their low words, within `range` of (unit_x, unit_y) on both axes.
bool in_square_reach(std::uint32_t unit_x, std::uint32_t unit_y, std::uint32_t target_x, std::uint32_t target_y, std::int32_t range);
// Whether a unit with collision pattern `pattern` at subtile (unit_x, unit_y) stands in a door's doorway, the
// size_x x size_y rect centred on (door_x, door_y).
bool in_doorway(int pattern, int unit_x, int unit_y, int door_x, int door_y, int size_x, int size_y);
// An armor stand's armor or a weapon rack's weapon at item level `ilvl` (the area level, less one above 1), on
// its room's seed.
std::string stand_item(const Tables& tables, bool weapon, int ilvl, Rng& room);
// A well's drink: life (Parm3 & 2) and mana (& 1) up Parm1 / 256 of their maxima, stamina always; false when
// none was short (the well keeps its charge).
bool well_drink(std::int64_t& life, std::int64_t max_life, std::int64_t& mana, std::int64_t max_mana, std::int64_t& stamina, std::int64_t max_stamina);

// What a trap springs (the table at 0x732cec): 1..4 and 6 a trap monster
// at the chest (FUN_00582420) that acts once (its Trap-* AI, aip2 1) and
// dies: 1 trap-lightning's MissA1 chainlightning, 2 / 6 trap-firebolt's
// trapfirebolt, 3 trap-poisoncloud's Skill1 PrimePoisonNova (two rings of
// primepoisoncloud), 4 trap-nova's Skill1 Trap Nova (a nova of trapnova);
// 5 / 7 fires (FUN_00582380), 8 undead (FUN_005822f0).
// The missiles a unique's mods fire (uniques.hpp): loaded with the rest.
// The looks of a death (Fight::death_look) too.
inline constexpr std::array<const char*, 8> kBossMissile{ "lightunique", "coldunique", "monstercorpseexplode",
                                                          "suicidecorpseexplode", "suicidefireexplode", "suicideiceexplode",
                                                          "fireexplosion", "pain worm appear" };
inline constexpr std::array<const char*, 9> kTrapMissile{ "", "chainlightning", "trapfirebolt", "primepoisoncloud", "trapnova",
                                                          "", "trapfirebolt", "", "" };
// The trap a chest's event 4 springs on level `level_id`.
int trap_on_level(int trap, int level_id);
// An object's blast on a unit: the gas / exploding traps, the trap object (30) and the exploding barrel.
int object_blast(std::int64_t life, int level, int dexterity, int defense, Rng& seed);
// What a physical blast's damage comes to (FUN_0057c1e0 -> FUN_0057bf80, the
// resist table at 0x732980): less the flat reduction (stat 34 << 8), then
// scaled by (100 - clamp(res, -100, 100)) / 100 via 64-bit MulDiv (FUN_00483360).
inline int blast_taken(int damage, int flat, int res) {
    const int after_flat = std::max(damage - flat * 256, 0);
    return after_flat > 0 ? mul_div(after_flat, 100 - std::clamp(res, -100, 100), 100) : 0;
}
// The trap's missile level: DifficultyLevels MonsterSkillBonus (+0x10:
// 0 / 3 / 7) + 1 — a mode's missile (FUN_005a6d50) and a monster's skills
// (FUN_00573cb0, Sk1lvl 1) alike.
inline constexpr std::array<int, 3> kTrapLevel{ 1, 4, 8 };
// PrimePoisonNova (do 99, FUN_005ccd10): the offsets at 0x6e31e8 / 0x6e31a8;
// even ones at Param1 << 6, the odd ones between at Param2 << 6 (calc2 2).
inline constexpr std::array<std::pair<int, int>, 16> kPoisonNova{ { { 0, 2 }, { 1, 2 }, { 2, 2 }, { 2, 1 }, { 2, 0 }, { 2, -1 }, { 2, -2 }, { 1, -2 },
                                                                    { 0, -2 }, { -1, -2 }, { -2, -2 }, { -2, -1 }, { -2, 0 }, { -2, 1 }, { -2, 2 }, { -1, 2 } } };
// Trap 8's family.
int trap_undead(const std::vector<int>& region, int act);

// A level's act (Levels.txt Act, FUN_006427f0): its id range.
inline int level_act(int id) { return id >= 109 ? 4 : id >= 103 ? 3 : id >= 75 ? 2 : id >= 40 ? 1 : 0; }
// The marker levels by act (0x6e1988): FUN_00585b90 takes the container's
// level's act's pair.
inline constexpr std::array<std::pair<int, int>, 5> kChestLevels{ { { 2, 37 }, { 41, 73 }, { 76, 102 }, { 104, 108 }, { 109, 136 } } };

}  // namespace d2d::rules
