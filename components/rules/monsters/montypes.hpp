// SPDX-License-Identifier: GPL-3.0-or-later
// MonStats / MonStats2 / MonLvl / Levels.txt monster rows as the rules
// read them (split from monsters.hpp so uniques.hpp can use them too).
#pragma once


#include <algorithm>
#include <array>
#include <cctype>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::rules {

// The MonStats / MonStats2 columns spawning and fighting read, per row.
// The El types with no damage field of their own (ElemTypes 6..9: life, mana, stam, stun): FUN_005a4f50 puts them in
// stats 0x3c / 0x3d, 0x3e / 0x3f, 0x40 / 0x41 and 0x42 (the length) for the mode's swing.
inline constexpr int kElLifeDrain = 5, kElManaDrain = 6, kElStaminaDrain = 7, kElStun = 8;
// A Skills.txt EType (stun 5) as a MonStats El type: a skill's or missile's element in a monster's hit.
constexpr int el_type_of_skill(int etype) { return etype == 5 ? kElStun : etype; }

struct MonType {
    MonType();
    MonType(const MonType&);
    MonType(MonType&&) noexcept;
    MonType& operator=(const MonType&);
    MonType& operator=(MonType&&) noexcept;
    ~MonType();

    std::string id, code, name_key, ai_name;         // Id, Code, NameStr, AI
    std::string montype;                        // MonType (MonUMod exclusions)
    std::string desc_key;                       // DescStr (+8): the hover bar's label word after Demon / Undead
    std::array<std::string, 3> tc_champion, tc_unique;   // TreasureClass2 / 3 by difficulty
    std::array<std::string, 3> tc_quest;        // TreasureClass4: while quest TCQuestId isn't done (flags 15, 1, TCQuestCP)
    int tc_quest_id = 0, tc_quest_cp = 0;
    bool tc_fixed = false;                      // noRatio or boss (MonStats +0xc & 0x44): its TC never moves on by level
    bool boss_column = false;                   // boss (+0xc & 0x40, FUN_0063e9f0): can't be stunned (FUN_0057aae0)
    int crit = 0;                               // Crit (+0xa6)
    bool prime_evil = false;                    // primeevil (+0xc & 0x80, FUN_0063edc0)
    bool no_ratio = false;                      // noRatio (+0xc & 4): stats as written, not MonLvl percentages (FUN_006538a0)
    int base = -1;                              // BaseId row (19: fallen1, 91: scarab1)
    int next_in_class = -1;                     // NextInClass row (MonStats +4): the family's next, -1 none
    int min_grp = 0, max_grp = 0, party_min = 0, party_max = 0, sparse = 0, rarity = 0;
    std::array<int, 2> minion{ -1, -1 };        // minion1/2 rows
    std::array<int, 3> level{};                 // Level, Level(N), Level(H)
    int velocity = 0, run = 0;
    bool spawnable = false, killable = false, melee = false, open_doors = false;   // isSpawn (MonStats flag bit 0), killable, isMelee, opendoors
    bool generic_spawn = false;                 // genericSpawn (MonStats flag 0x200000): a generic spawner's to take
    bool set_boss = false, boss_xfer = false;   // SetBoss, BossXfer (MonStats flags 0x10, 0x20): a party's leader
    bool no_multishot = false;                  // nomultishot (MonStats +0xe bit 1): FUN_005a03e0 refuses the Multiple Shots mod
    int align = 0;                                // Align (MonStats +0x4c): 1 good, 2 neutral
    bool ranged = false;                        // rangedtype
    bool undead = false, demon = false;         // hUndead / lUndead, demon (Holy Bolt, FoH, Blessed Hammer)
    bool low_undead = false;                    // lUndead (MonStats flag byte +0xd & 8: what a Greater Mummy raises)
    bool zoo = false;                           // zoo (MonStats flag bit 0x16): a critter's own think (FUN_0046d660; no shipped critter has it)
    std::string miss_a1, miss_a2, miss_s1, miss_c;               // MissA1 / MissA2: what an A1 / A2 attack fires (sk_archer1: skbowarrow1, quillrat1: spike1)
    std::array<std::string, 8> skill;           // Skill1..8 (Skills.txt names; "" none): the MonAI thinks' skills
    std::array<std::string, 8> sk_mode;         // Sk1mode..8: a mode token, or a MonSeq sequence (seq_nestlay)
    std::array<int, 8> sk_lvl{};                // Sk1lvl..8 (record +0x198)
    int trans_lvl = 0;                          // TransLvl (record byte +0x4b, FUN_006510c0): which of a skill missile's variants (shafire1..5)
    std::string spawn, spawn_mode;              // spawn / spawnmode: what Nest lays (crownest1: foulcrow1, NU)
    int spawn_x = 0, spawn_y = 0;               // spawnx / spawny: where, off the layer (subtiles)
    int place_spawn = -1;                       // with placespawn, the spawn row a population pick becomes 80 % of the time (FUN_005bde80)
    std::string sound;                          // MonSound: its MonSounds.txt row
    std::string usound;                         // UMonSound: a boss's or minion's (rules::boss_sound)
    // El1..3 Mode ("A1", "A2", ...) and Type (0 fire, 1 light, 2 cold, 3 poison, 4 magic, the El kinds below, -2 another,
    // -3 rand, -1 none).
    std::array<std::string, 3> el_mode;
    std::array<int, 3> el_type{ -1, -1, -1 };
    // MonProp.txt, its row by MonStats MonProp (record +0x1a, FUN_00573470):
    // per difficulty prop1..6 up to the first empty one, as Properties.txt
    // codes with their chance (0: always), what FUN_00573cb0 ends on.
    struct Prop { std::string code, param; int min = 0, max = 0, chance = 0; };
    std::array<std::vector<Prop>, 3> props;
    bool can_block = false;                     // MonStats2 mBL: the block animation mode exists; not the chance (see no_shield_block)
    bool no_shield_block = false;               // MonStats NoShldBlock (record +0xc bit 26): blocks without a shield (FUN_00622720's gate A)
    bool can_walk = false, can_swing = false;   // MonStats2 mWL / mA1 (+0xf0 bits 2 / 4): fPick 3 / 1 (FUN_005a03e0)
    bool can_get_hit = false;                   // MonStats2 mGH (bit 3): its get-hit roll (FUN_0057cb00)
    bool can_knock_back = false;                // MonStats2 mKB (bit 13): with mGH, a knockback (LAB_005a77d0)
    int height = 0;                             // MonStats2 Height (+0xb): 0 for critters and most NPCs (a warping shrine passes them, FUN_00582750)
    bool al_sel = false, no_sel = false;        // MonStats2 alSel / noSel (flags +4 bits 4 / 5, FUN_004638a0): the cursor outside town
    bool shift_sel = false;                     // MonStats2 shiftSel (bit 6): a shift-click's SearchEnemyXY takes it (FUN_00467660)
    bool never_count = false;                   // neverCount (+0xe & 4): the Den's count leaves it out (FUN_00547d90)
    bool death_dmg = false;                     // deathDmg (+0xe & 0x10): its death hurts who is by it, or frees its rider (FUN_005a6ff0)
    bool corpse_sel = false;                    // MonStats2 corpseSel (flag 7): Nihlathak's Corpse Explosion can target it (FUN_00645680)
    bool soft = false;                          // MonStats2 soft (flags +4 bit 12, FUN_00621f60): select procs 4 and 6 take its corpse (0x464280, 0x464290)
    bool revive = false;                        // MonStats2 revive (flag 8): Revive can raise it (FUN_005c3300)
    bool critter = false;                       // MonStats2 critter (flags bit 13): struck, no impact sound (FUN_004ca560)
    bool small = false, large = false;          // MonStats2 small / large (flags bits 10 / 11): MonProp knock's chance (FUN_005bf960)
    bool is_att = false;                        // MonStats2 isAtt (flags bit 9, +5 & 2): a state put takes it (FUN_0056e970 0x56e9f6..0x56ea08)
    bool inert = false;                         // MonStats2 inert (flags bit 17, +6 & 2; read off game.exe's records): no chance-to-be-hit hover (FUN_00466de0)
    int walk_base = 0, run_base = 0;            // MonStats +0x36 / +0x38: the moving modes' animation base (FUN_00650f00, rules::monster_walk_base)
    int hit_class = 0;                          // MonStats2 HitClass (FUN_00623c20): the impact on what it strikes
    int threat = 0;                             // threat (record +0x4e, FUN_005dc920): a mode 5 search's primary at 2 or more
    int damage_regen = 0;                       // DamageRegen (+0x1a0): stat 0x4a's 4096ths of max life a frame (FUN_00573cb0)
    bool switch_ai = false;                     // SwitchAI (flags +0xe & 1, FUN_00573040): Confuse / Attract can set its target
    bool interact = false;                      // interact (flag 9, +0xd & 2): the curse thinks don't swing (FUN_00457490)
    bool no_aura = false;                       // noaura (flag 0x1b, FUN_00651210 at 0x651994): an area walk told to passes it (FUN_0056b7e0, 0x56b979)
    // Percentages of the MonLvl row (1.10+ style), per difficulty.
    struct Diff {
        int min_hp = 0, max_hp = 0, armor_class = 0, exp = 0;
        int a1_min = 0, a1_max = 0, a1_th = 0, a2_min = 0, a2_max = 0, a2_th = 0;
        int aidel = 0, aidist = 0;
        std::array<int, 8> aip{};
        std::string treasure_class;                          // TreasureClass1
        std::array<int, 6> res{};                // ResDm, ResMa, ResFi, ResLi, ResCo, ResPo (%)
        int to_block = 0, drain = 100, cold_effect = 0;   // ToBlock, Drain (leech %), coldeffect (speed % while chilled)
        struct El { int pct = 0, min = 0, max = 0, dur = 0; };
        std::array<El, 3> elements{};                  // El1..3 Pct / MinD / MaxD (MonLvl %) / Dur (ticks)
        int s1_min = 0, s1_max = 0, s1_th = 0;  // S1MinD / S1MaxD / S1TH: a skill's hit (FUN_005a4f50 mode 7 / 8)
    };
    std::array<Diff, 3> diff{};
    // MonStats2.
    int size = 2, melee_rng = 0;                // SizeX (at least 1), MeleeRng (in melee: unit_distance within it + 1)
    bool footprint = true;                      // SizeX above 0: it stamps the collision grid (FUN_0064ea90)
    std::string base_w;                         // BaseW
    std::array<std::vector<std::string>, 16> parts;   // HDv..S8v components, per layer present
    std::array<std::uint8_t, 16> choices{};     // HDv..S8v list lengths, every layer (MonStats2 +0x15)
    int inferno_len = 0;                        // InfernoLen (MonStats2 +0x108): a breath's end to its mode's
    int pieces = 0;                             // TotalPieces (MonStats2 +0xec)
    int spawn_col = 0;                          // spawnCol (MonStats2 +10): FUN_005b2a00's collision mask
};

// MonLvl.txt, by level: the base values MonStats' percentages apply to.
struct MonLvl { std::array<int, 3> armor_class{}, to_hit{}, hit_points{}, damage{}, experience{}; };

struct Monsters {
    std::vector<MonType> types;                 // MonStats rows
    std::unordered_map<std::string, int> by_id;
    std::vector<MonLvl> lvl;                    // by level
    // By Id, any case (Skills.txt's summon says ClayGolem for claygolem).
    [[nodiscard]] int row(std::string id) const {
        if (const auto found = by_id.find(id); found != by_id.end()) return found->second;
        for (auto& letter : id) letter = char(std::tolower(static_cast<unsigned char>(letter)));
        for (const auto& [key, row_index] : by_id)
            if (key.size() == id.size() && std::ranges::equal(key, id, [](char left, char right) { return std::tolower(static_cast<unsigned char>(left)) == right; })) return row_index;
        return -1;
    }
};

// Levels.txt monster columns for one level.
struct LevelMon {
    std::array<int, 3> density{};               // MonDen, (N), (H): chance in 100000 per 3x3 subtiles
    std::array<int, 3> umin{}, umax{};          // MonUMin/Max (FUN_005479c0: Levels +0x28 / +0x2b + difficulty)
    bool wander = false;                        // MonWndr
    int spc_walk = 0;                           // MonSpcWalk (+0x2f): a melee walker's leash (FUN_005b13e0)
    int num_mon = 0;                            // NumMon
    bool ranged_first = false;                  // rangedspawn (level def +0x31)
    std::vector<int> mon, nmon;                 // mon1.., nmon1.. rows (normal / NM+hell)
    std::vector<int> umon;                      // umon1..: normal's unique picks (FUN_005bde80)
    // Random object groups per room (FUN_00552610, objects.md): each ObjGrp
    // is an objgroup.txt row (Offset), rolled with the matching ObjPrb
    // (0..100) on the room1 seed.
    std::array<std::uint8_t, 8> obj_group{}, obj_prob{};
};

// One objgroup.txt row (Offset key, 0..132 in 1.14d): 8 slots of {object
// id, density (PopulateFn param), weight}. A row picks one slot on the
// room seed, weights taken as cumulative probabilities that sum to 100.
struct ObjGroup {
    std::array<int, 8> id{};
    std::array<std::uint8_t, 8> density{};
    std::array<std::uint8_t, 8> weight{};
};

}  // namespace d2d::rules
