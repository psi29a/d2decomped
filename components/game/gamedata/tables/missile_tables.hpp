// SPDX-License-Identifier: GPL-3.0-or-later
// Missiles.txt.
#pragma once

#include <light_colour.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

struct MissileTables {
    // Missiles.txt rows monsters and skills fire: velocity (units like
    // MonStats Velocity), range in ticks (+ LevRange a skill level),
    // SrcDamage (128 = all the attack's damage), its own damage, animation
    // (AnimSpeed/16 frames a tick over AnimLen; its CelFile DCC, 32
    // directions, is in missile_cels); for a skill's: the Skill whose damage it carries
    // (FUN_0064b860), ToHit (rolls the attack rating), CollideKill (spent on
    // its first hit; else flies through), Pierce (may fly on, stat 328 %),
    // pSrvHitFunc (+0x0e, table 0x73c840) and its sHitPar1 (+0x4c).
    struct MissileInfo { std::string name, cel_file; int id = -1; int vel = 0, range = 0, src_damage = 0, min = 0, max = 0, anim_speed = 16, anim_len = 1;
                         int vel_lev = 0, max_vel = 0, accel = 0, activate = 0;   // its flight (rules::MissileFlight)
                         std::string skill; int lev_range = 0, hit_func = 0, hit_par1 = 0;
                         int hit_class = 0;                                     // HitClass, a number (+0x94, FUN_00661b20 type 4): its impact sound
                         int result_flags = 0;                                  // ResultFlags (+0xac, FUN_00661b20 type 3): a hit 1 area's record lands only with them
                         int travel_sound = 0, hit_sound = 0, prog_sound = 0;   // TravelSound (+0x12), HitSound (+0x14), ProgSound (+0x34)
                         std::string prog_overlay;                              // ProgOverlay (+0x36): hit function 7's overlay on the unit it heals
                         bool to_hit = false, collide_kill = true, pierce = false;
                         bool half_2h_src = false;                              // Half2HSrc (+4 bit 14): SrcDamage halved from a two-hander (FUN_0064b860)
                         bool return_fire = false;   // ReturnFire (record flag bit 9, +5 & 2): Chilling Armor answers it (FUN_005cab40)
                         bool no_multishot = false;     // NoMultiShot (+5 bit 4)
                         bool collide_friend = false;   // CollideFriend (+0x187): it strikes its owner's friends too (FUN_005a8730)
                         int src_miss_dmg = 0;          // SrcMissDmg (+0x12e): a SrcDamage-0 row's share of its parent missile's physical, of 128
                         bool can_slow = false;         // CanSlow (+4 bit 8): its owner's Slow Missiles slows it (FUN_0059fa30)
                         bool client_col = false;       // ClientCol (+0x185): the client tests units along its path (FUN_004d30c0), so each one it meets goes off (FUN_004d2d70)
                         // Its own element (a row with no Skill: FUN_0064b100 / 0064b1d0 /
                         // 0064b2a0 by level): Skill::etype order, frze as cold.
                         int etype = -1, emin = 0, emax = 0, hitshift = 8, elen = 0;
                         int elem_code = 0;   // EType as ElemTypes.txt numbers it (+0xe4, FUN_0064b0c0): 0 none .. 12 frze
                         std::array<int, 5> emin_lev{}, emax_lev{}; std::array<int, 3> elen_lev{};
                         std::array<int, 5> min_lev{}, max_lev{};   // MinLevDam1..5 / MaxLevDam1..5: the physical part's level brackets (FUN_00644b70 via FUN_0064af20 / FUN_0064aff0)
                         std::string dmg_sym_text; d2d::rules::Calc dmg_sym;     // DmgSymPerCalc (+0xe0), compiled with the skills
                         bool apply_mastery = false;             // ApplyMastery (+5 bit 0): the owner's element mastery on its own element (Fight::row_damage)
                         std::string edmg_sym_text; d2d::rules::Calc edmg_sym;   // EDmgSymPerCalc (+0x118), compiled with the skills
                         std::string hit_calc_text; d2d::rules::Calc hit_calc;   // SHitCalc1 (+0x88): Immolation Arrow's fire length
                         std::string srv_calc_text; d2d::rules::Calc srv_calc;   // SrvCalc1 (+0x80): do 2's, over 0 its trail loops (FUN_005ae400)
                         std::string clt_calc_text; d2d::rules::Calc clt_calc;   // CltCalc1 (+0x84): the same for client do 3 (0x4d3460)
                         // Its server functions' inputs: pSrvDoFunc (table 0x73c768), Param1..,
                         // sHitPar2, the rows it spawns (SubMissile1, HitSubMissile1).
                         int clt_do = 0;   // pCltDoFunc (the client's, table 0x72a398 + 4 x n)
                         int clt_hit = 0;  // pCltHitFunc (table 0x72a508 + 4 x n)
                         int srv_do = 0, param1 = 0, param2 = 0, param3 = 0, param4 = 0, hit_par2 = 0;
                         int hit_par3 = 0;      // sHitPar3: hit 2's sub-missiles' sub loops (FUN_005a9d80 -> FUN_005a9370's [0xd])
                         // Param5 (+0x48), CltParam1..5 (+0x58..+0x68), cHitPar1..3 (+0x6c..+0x74):
                         // what misscalc reads of them (FUN_0064b340, skill_text::miss_operand).
                         int param5 = 0; std::array<int, 5> clt_params{}; std::array<int, 3> clt_hit_pars{};
                         // SubLoop, SubStart, SubStop (+0x180..+0x182): made with create flag 8, its Range runs on by
                         // (SubStop - SubStart) x [0xd] when SubLoop (FUN_0059fa30). LoopAnim (+0x137): the client's
                         // SubStart..SubStop wrap needs it with SubLoop (FUN_004d30c0).
                         int sub_loop = 0, sub_start = 0, sub_stop = 0, loop_anim = 0;
                         [[nodiscard]] int loop_frames(int loops) const { return sub_loop && loops > 0 ? std::max((sub_stop - sub_start) * loops, 0) : 0; }
                         int damage_rate = 0;   // DamageRate (+0x19c, stat 327 damage_framerate on the missile): a burner's flat DR / MDR x it / 1024 (rules::frame_rate_flat)
                         int dmg_func = 0, dmg_par1 = 0, dmg_par2 = 0;   // pSrvDmgFunc (rules::MissileDamageFunction; 5: Blessed Hammer's bonus, FUN_005ad2f0), dParam1 (undead %) and dParam2 (demon %)
                         std::string dmg_calc_text; int dmg_calc = -1;   // DmgCalc1 (+0x90): its misscalc operand, -1 none (each shipped row is one operand)
                         bool next_hit = false; int next_delay = 0;   // NextHit: its hit puts state 0x56 on the unit for NextDelay frames
                         bool last_collide = false;                   // LastCollide (+4 bit 0): it passes the unit it last struck by
                         // FUN_0064b860's weapon share for a row that isn't MissileSkill: its SrcDamage (+0x12d) with no Skill
                         // (+0x194), else that Skill's SrcDam (+0x1a5) unless its own SrcDamage is -1. Over 0 the damage block
                         // has flag 1, the missile flag 1 (FUN_0064ac60), its hits hit flag 0x20 (0x5ad893): the owner's
                         // event 6 and the struck unit's event 2 run (FUN_0057c6c0 0x57c7b7..0x57c7bb). load_skills sets it.
                         int weapon_share = 0;
                         bool missile_skill = false;                  // MissileSkill (+5 bit 7): its damage is the missile's own skill's, over 0 (Fight::damage_skill)
                         // The one-unit-a-frame, skip-the-last-unit rule (FUN_005ae1f0, FUN_005a8730) for a srvdofunc 1 or 3 row (3: the standing
                         // clouds, FUN_005ae480 -> FUN_005ae1f0; tools/emu/standing_rehit.py) with LastCollide and not NextHit, Pierce rows
                         // too: FUN_005a8730 doesn't test the Pierce flag (+4 bit 2), and every Pierce row has LastCollide.
                         bool last_unit_rule() const { return last_collide && !next_hit && (srv_do == 1 || srv_do == 3); }
                         std::string sub, sub2, hit_sub;
                         std::array<const MissileInfo*, 2> subs{}; const MissileInfo* hit_sub_info = nullptr;   // those rows, loaded
                         // The client's: CltSubMissile1 (+0x1e) and InitSteps (+0x135), the row client do 8 lays
                         // and from what age (FUN_004d38d0; game.exe's column table FUN_00661b20).
                         std::string clt_sub; const MissileInfo* clt_sub_info = nullptr; int init_steps = 0;
                         std::array<std::string, 4> clt_hit_sub_names;   // CltHitSubMissile1..4 (+0x2c..+0x32): the client hit's rows
                         std::array<const MissileInfo*, 4> clt_hit_subs{};
                         std::string clt_sub2; const MissileInfo* clt_sub2_info = nullptr;   // CltSubMissile2 (+0x20): client do 26's second
                         std::string clt_sub3; const MissileInfo* clt_sub3_info = nullptr;   // CltSubMissile3 (+0x22): a fire maker's third look
                         std::vector<const MissileInfo*> clt_rows;   // the rows its client function takes by number (client_rows, gamedata_load.cpp)
                         int rand_start = 0;   // RandStart (+0x17c): how far into its animation a client disc may start it
                         // The rows by Id from CltSubMissile1 to CltSubMissile2, client do 13's pick: the first
                         // alone when the second isn't past it; nullptr for an Id no row has.
                         std::vector<const MissileInfo*> clt_sub_rows;
                         // ExplosionMissile (+0x16): played where it hits a unit or a wall,
                         // and at its range's end too when AlwaysExplode (+0x18c) (FUN_004d2d70).
                         std::string explosion_name; const MissileInfo* explosion = nullptr; bool always_explode = false;
                         int light = 0;   // Light: its light radius, subtiles
                         d2d::rules::LightColour light_colour;   // Red, Green, Blue
                         int flicker = 0; // Flicker: how much more it may be, a draw a frame
                         int size = 0;    // Size: its unit collision shape (rules::missile_touches; 0 strikes none)
                         int trans = 0;   // Trans (record +0x18d): 1 additive, 2 multiply (FUN_004720xx: draw modes 3 / 4)
                       };
    std::unordered_map<std::string, MissileInfo> missiles;
};

}  // namespace d2d::game
