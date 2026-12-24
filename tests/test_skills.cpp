// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Skills over hand-made rows: the calc compiler on expressions from
// Skills.txt, ln / dm, the level brackets, elemental damage with a synergy,
// mana cost, item skill bonuses.
#include <combat.hpp>
#include <d2s_items.hpp>
#include <sequences.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::rules;

int main() try {
    SkillTables skill_tables;
    skill_tables.names.operands = { "ln12", "dm12", "ln34", "dm34", "ln56", "dm56", "ln78", "dm78", "par1", "par2", "par3", "par4",
                         "par5", "par6", "par7", "par8", "lvl", "edmn", "edmx", "edln", "toht", "mana", "mps" };
    skill_tables.names.operands.resize(73);
    skill_tables.names.operands[40] = "ulvl";
    skill_tables.names.operands[41] = "blvl";
    skill_tables.names.operands[55] = "clc1";
    skill_tables.names.stats = { { "passive_fire_mastery", 329 } };
    Skill bash;
    bash.id = 0; bash.name = "Bash"; bash.cls = "bar"; bash.page = 2;
    bash.par = { 50, 5, 1, 1, 0, 0, 5, 5 };
    bash.mana = 2; bash.manashift = 8; bash.minmana = 1;
    Skill stun;
    stun.id = 1; stun.name = "Stun";
    Skill bolt;                                             // Fire Bolt's damage columns
    bolt.id = 2; bolt.name = "Fire Bolt"; bolt.cls = "sor"; bolt.hitshift = 8; bolt.par[7] = 16;
    bolt.emin = 3; bolt.emax = 6; bolt.emin_lev = { 1, 2, 3, 4, 5 }; bolt.emax_lev = { 1, 2, 3, 4, 5 };
    bolt.mana = 5; bolt.lvlmana = 1; bolt.manashift = 7;
    skill_tables.rows = { bash, stun, bolt };
    for (const auto& skill : skill_tables.rows) skill_tables.names.skills[skill.name] = skill.id, skill_tables.by_name[skill.name] = skill.id;

    std::string err;
    auto compile = [&](std::string_view expression) { err.clear(); return compile_calc(expression, skill_tables.names, &err); };
    int stun_blvl = 3;
    CalcEnv env{ .base_level = [&](int skill_id) { return skill_id == 1 ? stun_blvl : 4; },
                 .level = [&](int skill_id) { return skill_id == 1 ? stun_blvl + 1 : 5; },
                 .stat = [](int stat) { return stat == 329 ? 40 : 0; }, .clvl = 30 };
    auto evaluate = [&](std::string_view expression, int skill, int lvl) {
        const auto calc = compile(expression);
        if (!err.empty()) std::printf("calc error: %s in %.*s\n", err.c_str(), int(expression.size()), expression.data());
        assert(err.empty());
        return eval_calc(skill_tables, calc, env, skill, lvl);
    };
    // Bash calc1: ln12 + skill('Stun'.blvl) * par8 = 50 + 5 x 3 + 3 x 5.
    assert(evaluate("ln12+skill('Stun'.blvl)*par8", 0, 4) == 50 + 15 + 15);
    assert(evaluate("15+lvl*5+skill('Stun'.blvl)*par7", 0, 2) == 15 + 10 + 15);
    // Ternaries, comparisons, precedence, min / max / unary minus, division by 0.
    assert(evaluate("(lvl < 4) ?lvl:(2+lvl/3)", 0, 3) == 3 && evaluate("(lvl < 4) ?lvl:(2+lvl/3)", 0, 9) == 5);
    assert(evaluate("(lvl < 5) ? lvl : min(12,5+(lvl-5)/3)", 0, 40) == 12);
    assert(evaluate("((lvl < 4) ? 0 : ((lvl-3)*par3))", 0, 10) == 7);
    assert(evaluate("-par1+2*3", 0, 1) == -44 && evaluate("max(1,0-2)", 0, 1) == 1 && compile("max(1,-2)").empty() && evaluate("par1/0", 0, 1) == 0);
    assert(evaluate("stat('passive_fire_mastery'.accr)", 0, 1) == 40 && evaluate("ulvl", 0, 1) == 30);
    assert(evaluate("blvl", 0, 7) == 4 && evaluate("clc1", 0, 1) == 0);
    // game.exe's compiler (FUN_006c1ae0) on odd text: names by their first
    // four characters, unknown ones 0, `?` below the comparisons, `^`, an
    // open "(" ends the program; too few operands stores no calc.
    assert(evaluate("zzzz+5", 0, 1) == 5 && evaluate("2^3", 0, 1) == 8 && evaluate("(1)2", 0, 1) == 2);
    assert(evaluate("lvl<4?1:2", 0, 3) == 0 && evaluate("(lvl<4)?1:2", 0, 3) == 1);
    assert(evaluate("1+(2", 0, 1) == 2 && evaluate("lvl#2", 0, 7) == 7 && evaluate("Min(lvl,3)", 0, 7) == 3);
    assert(compile("1+").empty() && !err.empty() && compile("min(lvl,-1)").empty() && compile("lvl)").empty());
    assert(evaluate("\"min(par1,par2)\"", 0, 1) == 5);                      // quoted cells
    assert(evaluate("(par1*2+par2", 0, 1) == 105);                          // Fire Wall's missing ")"
    // Bone Wall's calc2 "par34" (a Skills.txt typo) reads par3: 8 at every level.
    Skill bone_wall;
    bone_wall.id = 3; bone_wall.name = "Bone Wall"; bone_wall.par = { 25, 600, 8, 0, 0, 0, 0, 10 };
    skill_tables.rows.push_back(std::move(bone_wall));
    for (const int level : { 1, 10, 20 }) assert(evaluate("par34", 3, level) == 8);
    skill_tables.rows.pop_back();

    // ln / dm (FUN_004e6ca0 / FUN_00645b20) and the brackets (FUN_00644b70).
    assert(calc_ln(50, 5, 4) == 65 && calc_ln(50, 5, 0) == 0);
    assert(calc_dm(25, 75, 1) == 25 + 15 * 50 / 100 && calc_dm(0, 100, 1000) == 100);
    const std::array<int, 5> lev{ 1, 2, 3, 4, 5 };
    assert(level_bonus(lev, 1) == 0 && level_bonus(lev, 8) == 7 && level_bonus(lev, 9) == 7 + 2);
    assert(level_bonus(lev, 17) == 7 + 16 + 3 && level_bonus(lev, 23) == 7 + 16 + 18 + 4);
    assert(level_bonus(lev, 30) == 7 + 16 + 18 + 24 + 10);
    // Elemental damage: (EMin + brackets) << HitShift, + the synergy %.
    skill_tables.rows[2].edmg_sym = compile("skill('Bash'.blvl)*par8");     // 4 x 16 = +64%
    const auto& fire_bolt = skill_tables.rows[2];
    assert(elem_damage(skill_tables, fire_bolt, CalcEnv{}, 1, false) == 3 * 256);
    assert(elem_damage(skill_tables, fire_bolt, env, 3, true) == (6 + 2) * 256 * 164 / 100);
    assert(evaluate("edmn", 2, 1) == 3 * 256 * 164 / 100 >> 8);
    // Physical: (MinDam + brackets + DmgSymPerCalc %) << HitShift.
    skill_tables.rows[0].mindam = 2; skill_tables.rows[0].mindam_lev = { 1, 1, 1, 1, 1 }; skill_tables.rows[0].dmg_sym = compile("par8*10");
    assert(skill_phys(skill_tables, skill_tables.rows[0], env, 3, false) == (4 + 4 * 50 / 100) << 8);
    // Mana cost: (mana + lvlmana x (lvl - 1)) << manashift, at least minmana.
    assert(mana_cost(fire_bolt, 1) == 5 << 7 && mana_cost(fire_bolt, 5) == 9 << 7);
    assert(mana_cost(skill_tables.rows[0], 1) == 512 && mana_cost(skill_tables.rows[0], 0) == 0);
    Skill cheap = skill_tables.rows[0];
    cheap.mana = 0;
    assert(mana_cost(cheap, 3) == 256);                     // minmana 1
    // The check has no floor, the payment takes the floor only from enough mana and nothing for a row with no mana and no lvlmana.
    assert(mana_formula(cheap, 3) == 0 && mana_formula(fire_bolt, 5) == 9 << 7 && mana_formula(fire_bolt, 0) == 0);
    assert(mana_paid(cheap, 3, 4096) == 0);                   // no mana, no lvlmana: nothing, whatever minmana says
    Skill pays = fire_bolt;
    pays.minmana = 4;
    assert(mana_paid(pays, 1, 1024) == 1024 && mana_paid(pays, 1, 1023) == 0 && mana_paid(pays, 1, 5 << 7) == 0);

    // Item bonuses (FUN_00644180): all skills, class skills, the skill's tab, single skills.
    using P = d2d::d2s::ItemProp;
    const std::vector<P> props{ { .stat = 127, .value = 1 }, { .stat = 83, .param = 4, .value = 2 },
                                { .stat = 188, .param = 4 * 8 + 1, .value = 3 }, { .stat = 107, .param = 0, .value = 1 },
                                { .stat = 83, .param = 1, .value = 5 }, { .stat = 97, .param = 2, .value = 2 } };
    assert(item_skill_bonus(skill_tables.rows[0], 4, props) == 1 + 2 + 3 + 1);   // Bash, barbarian, page 2 = tab 1
    assert(item_skill_bonus(skill_tables.rows[2], 4, props) == 1 + 2);            // Fire Bolt for a barbarian: +all skills and the oskill
    // Granted with no points (FUN_0055b800): an oskill for anyone, +single skill for its own class only.
    const std::vector<P> single{ { .stat = 107, .param = 2, .value = 1 } };
    assert(item_grants_skill(skill_tables.rows[2], 4, props) && item_grants_skill(skill_tables.rows[2], 1, single) && !item_grants_skill(skill_tables.rows[2], 4, single));
    // A sorceress's own Fire Bolt: oskills cap at 3, +fire skills (126, game.exe's EType 1) count.
    Skill fire_typed = skill_tables.rows[2];
    fire_typed.etype = 0;
    const std::vector<P> sorc{ { .stat = 97, .param = 2, .value = 5 }, { .stat = 126, .param = 1, .value = 2 }, { .stat = 126, .param = 4, .value = 7 } };
    assert(item_skill_bonus(fire_typed, 1, sorc) == 3 + 2);

    // Charge-ups: Tiger Strike's calc1 x charges ED, Cobra Strike's ln12
    // steal (life, then mana too, then both doubled), prgdam 4's element.
    Skill tiger;
    tiger.id = 3; tiger.prgdam = 1; tiger.par = { 100, 20 }; tiger.calc[0] = compile("ln12");
    skill_tables.rows.push_back(tiger);                                // calcs read their params by skill id
    assert(charge_bonus(skill_tables, tiger, env, 3, 2).ed_pct == 140 * 2);
    assert(charge_bonus(skill_tables, tiger, env, 3, 5).ed_pct == 140 * 3);        // at most 3
    tiger.par = { 100, 20, 375, 50 };
    tiger.aurastat[1] = 325; tiger.aura_calc[1] = compile("par4");
    skill_tables.rows.back() = tiger;
    assert(charge_bonus(skill_tables, tiger, env, 3, 2).ar_pct == 50 * 2);         // progressive_tohit: par4 a charge
    Skill cobra;
    cobra.prgdam = 2; cobra.par = { 40, 5 };
    const auto charge1 = charge_bonus(skill_tables, cobra, env, 1, 1), charge2 = charge_bonus(skill_tables, cobra, env, 1, 2), charge3 = charge_bonus(skill_tables, cobra, env, 1, 3);
    assert(charge1.life_steal == 40 && charge1.mana_steal == 0 && charge2.mana_steal == 40 && charge3.life_steal == 80 && charge3.mana_steal == 80);
    Skill fists = bolt;
    fists.prgdam = 4;
    const auto fists_charge = charge_bonus(skill_tables, fists, CalcEnv{}, 1, 1);
    assert(fists_charge.etype == bolt.etype && fists_charge.elem_lo == 3 && charge_bonus(skill_tables, fists, CalcEnv{}, 1, 0).etype == -1);
    assert(fists_charge.conv_pct == 0 && fists_charge.freeze_len == 0);
    // FUN_005d3970: calc1 % of the physical to the element (Fists of Fire's
    // lvl*3); cold at 3 charges adds its length / Param5 to the freeze.
    fists.calc[0] = compile("lvl*3");
    assert(charge_bonus(skill_tables, fists, CalcEnv{}, 4, 1).conv_pct == 12);
    Skill blades = std::move(bolt);
    blades.prgdam = 4; blades.etype = 2; blades.elen = 50; blades.par[4] = 1;
    assert(charge_bonus(skill_tables, blades, CalcEnv{}, 1, 2).freeze_len == 0);
    assert(charge_bonus(skill_tables, blades, CalcEnv{}, 1, 3).freeze_len == 50 && charge_bonus(skill_tables, blades, CalcEnv{}, 1, 3).elem_len == 50);
    blades.par[4] = 2;
    assert(charge_bonus(skill_tables, blades, CalcEnv{}, 1, 3).freeze_len == 25);
    blades.par[4] = 0;
    assert(charge_bonus(skill_tables, blades, CalcEnv{}, 1, 3).freeze_len == 0);

    // Sequences (0x7483b8): Jab with a spear, 21 frames, three hits; the
    // claws' seq 16 with two claws hits in A2 then S4; none for a bow.
    const auto jab = sequence(1, "2ht");
    assert(jab.size() == 21 && std::ranges::count(jab, 1, &SeqFrame::event) == 3 && jab[0].mode == 7 && jab[0].frame == 2);
    const auto claws = sequence(16, "ht2");
    assert(claws.size() == 16 && claws[6].event == 1 && claws[6].mode == 8 && claws[10].event == 1 && claws[10].mode == 16);
    assert(seq_row(9, 8, 0) == 7 && seq_row(9, 8, kWholeLoop) == 1 && seq_row(6, 8, kWhirlLoop) == 6 && seq_row(7, 8, kWhirlLoop) == 3);
    assert(sequence(1, "bow").empty() && sequence(23, "hth").size() == 19);
    // Whirlwind's hit gap (FUN_005d9320's brackets).
    assert(whirlwind_gap(11) == 4 && whirlwind_gap(12) == 6 && whirlwind_gap(19) == 10 && whirlwind_gap(25) == 14 && whirlwind_gap(26) == 16);
    // A missile's elemental damage with the mastery (FUN_00644c90): % of
    // the damage after the synergy. Fire Bolt, stat 329 = 40.
    {
        Skill fire = skill_tables.rows[2];
        fire.etype = 0;
        assert(elem_damage(skill_tables, fire, env, 1, false, 0, true) == elem_damage(skill_tables, fire, env, 1, false) * 140 / 100);
    }
    // Passives (FUN_00646d60): each passivestat at the skill's level, on its
    // passiveitype's layer; skills with no level give nothing.
    {
        SkillTables passive_tables = skill_tables;
        Skill mastery;
        mastery.id = int(passive_tables.rows.size()); mastery.name = "Sword Mastery"; mastery.passive = true;
        mastery.passive_state = "swordmastery"; mastery.passive_itype = "swor";
        mastery.par = { 28, 7, 30, 5, 1, 1, 0, 0 };
        mastery.passive_stat = { 342, 343, -1, 344, -1 };             // stops at the first empty one
        mastery.passive_calc[0] = compile_calc("ln12", passive_tables.names); mastery.passive_calc[1] = compile_calc("ln34", passive_tables.names);
        Skill idle = mastery;
        idle.id = mastery.id + 1; idle.passive_itype.clear();
        passive_tables.rows.push_back(mastery); passive_tables.rows.push_back(idle);
        CalcEnv passive_env{ .level = [&](int skill_id) { return skill_id == mastery.id ? 3 : 0; } };
        const auto passives = passive_stats(passive_tables, passive_env);
        assert(passives.size() == 2 && passives[0].stat == 342 && passives[0].value == 28 + 14 && passives[0].itype == "swor");
        assert(passives[1].stat == 343 && passives[1].value == 30 + 10);
        // An aura without passivestate (Holy Fire / Freeze / Shock, Fanaticism): FUN_00646d60
        // skips it while off; its passivestats apply only while active (FUN_005cf010 / 005cf3a0 / 005d0920).
        Skill fire_aura = idle;
        fire_aura.id = int(passive_tables.rows.size()); fire_aura.passive = false; fire_aura.aura = true;
        fire_aura.passive_state.clear();
        passive_tables.rows.push_back(fire_aura);
        CalcEnv aura_env{ .level = [&](int skill_id) { return skill_id == fire_aura.id ? 2 : 0; } };
        assert(passive_stats(passive_tables, aura_env).empty());
        // An aura WITH passivestate (Resist Fire / Blessed Aim): active while aurastate is off,
        // suppressed by FUN_00646d60 (0x646dd4..0x646e19) while aurastate is on.
        Skill resist_aura = std::move(idle);
        resist_aura.id = int(passive_tables.rows.size()); resist_aura.passive = false; resist_aura.aura = true;
        resist_aura.aurastate = "resistfire"; resist_aura.passive_state = "passive_resistfire";
        passive_tables.rows.push_back(resist_aura);
        CalcEnv resist_env{ .level = [&](int skill_id) { return skill_id == resist_aura.id ? 2 : 0; } };
        assert(passive_stats(passive_tables, resist_env).size() == 2);
        assert(passive_stats(passive_tables, resist_env, [](std::string_view state) { return state == "resistfire"; }).empty());
        // A summoner's passive stats are its pet's (Raise Skeleton's maxhp
        // from Skeleton Mastery, Revive's speed; no passivestate): none on the player.
        Skill raise = fire_aura;
        raise.id = int(passive_tables.rows.size()); raise.aura = false; raise.summon = "necroskeleton";
        Skill revive = std::move(fire_aura);
        revive.id = raise.id + 1; revive.aura = false; revive.srvdofunc = ServerDoFunction::kRevive;
        passive_tables.rows.push_back(raise); passive_tables.rows.push_back(revive);
        CalcEnv summoner_env{ .level = [&](int skill_id) { return skill_id == raise.id || skill_id == revive.id ? 5 : 0; } };
        assert(passive_stats(passive_tables, summoner_env).empty());
    }
    // A skill-less missile row's own element (FUN_0064b100 ..): brackets,
    // HitShift, length brackets. Claws of Thunder's nova at level 9.
    {
        const auto damage = row_damage(1, 1, 30, { 0, 0, 0, 0, 0 }, { 15, 25, 0, 0, 0 }, 8, 10, { 2, 1, 0 }, 9);
        assert(damage.etype == 1 && damage.elo == 1 << 8 && damage.ehi == (30 + 15 * 7 + 25) << 8 && damage.elen == 10 + 14 + 1);
    }
    // enms / exms (52 / 53): the elemental damage with the mastery, 256ths.
    {
        SkillTables element_tables = skill_tables;
        element_tables.names.operands[52] = "enms";
        Skill fire = element_tables.rows[2];
        fire.etype = 0;
        fire.passive_calc[0] = compile_calc("enms*6/256", element_tables.names);
        element_tables.rows[2] = fire;
        assert(eval_calc(element_tables, fire.passive_calc[0], env, 2, 1) == elem_damage(element_tables, fire, env, 1, false, 0, true) * 6 / 256);
    }
    // The char panel's attack block (FUN_004ed570): Bash's descdam 7 /
    // descatt 1 over a 3-7 weapon at +30 %, fire 2-4, attack rating 100 at
    // +20 % (5 of it the mastery).
    {
        Fighter fighter;
        fighter.phys_lo = 3 << 8; fighter.phys_hi = 7 << 8; fighter.phys_pct = 30; fighter.stat_lo = 3; fighter.stat_hi = 7;
        fighter.ar_base = 100; fighter.ar_pct = 20; fighter.ar_base_bare = 100;
        fighter.elem[0] = { 2, 4 };
        Skill weapon_skill = skill_tables.rows[0];
        weapon_skill.descdam = 7; weapon_skill.descatt = 1; weapon_skill.srcdam_raw = 128; weapon_skill.mindam = weapon_skill.maxdam = 0; weapon_skill.mindam_lev = weapon_skill.maxdam_lev = {};
        weapon_skill.ddam_calc1 = compile("par1"); weapon_skill.ddam_calc2 = compile("5");
        weapon_skill.tohit = 20; weapon_skill.levtohit = 5;
        auto line = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5);
        // (3 x 256 x 180 % >> 8) + 5 + 2, (7 x 256 x 180 % >> 8) + 5 + 4; 100 x (20 + 40) %.
        assert(line.damage && line.min == 5 + 5 + 2 && line.max == 12 + 5 + 4 && line.damage_colour == 1);
        assert(line.attack_rating == 160);                  // descatt 1 (0x4e9000): the mastery stays in, as 2's
        {   // FUN_004e86f0: the unit's own stat 18 / 17 in the %, the weapon's stat 111 after it.
            Fighter gear = fighter;
            gear.unit_min_pct = 20; gear.unit_max_pct = 40; gear.item_normal = 4;
            const auto more = attack_line(skill_tables, weapon_skill, env, 5, gear, 5);
            assert(more.min == 3 * (100 + 20 + 30 + 50) / 100 + 4 + 5 + 2 && more.max == 7 * (100 + 40 + 30 + 50) / 100 + 4 + 5 + 4);
        }
        weapon_skill.descatt = 5;                           // FUN_004e9040: the mastery out
        assert(attack_line(skill_tables, weapon_skill, env, 5, fighter, 5).attack_rating == 155);
        weapon_skill.descatt = 1;
        PanelUnit bare_hands;                               // no weapon: + the strength (50) to the % (FUN_004e86f0)
        bare_hands.armed = false; bare_hands.str = 50;
        line = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5, 0, 0, 0, bare_hands);
        assert(line.min == (3 + 1) * 230 / 100 + 5 + 2 && line.max == (7 + 2) * 230 / 100 + 5 + 4);   // bare: stats 21 / 22 + 1 / + 2
        line = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5);
        weapon_skill.descdam = 18;                          // Royal Strike (FUN_004ec040): 7's line
        assert(attack_line(skill_tables, weapon_skill, env, 5, fighter, 5).min == line.min && attack_line(skill_tables, weapon_skill, env, 5, fighter, 5).max == line.max);
        weapon_skill.descdam = 7;
        weapon_skill.srcdam_raw = 96;                       // Strafe's: the weapon part x 96 / 128 (FUN_004ea010 at 0x4ea0cf)
        line = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5);
        assert(line.min == (5 + 5 + 2) * 96 / 128 && line.max == (12 + 5 + 4) * 96 / 128);
        weapon_skill.srcdam_raw = 128;
        weapon_skill.descatt = 2;                           // the mastery stays in
        assert(attack_line(skill_tables, weapon_skill, env, 5, fighter, 5).attack_rating == 160);
        fighter.ar_base += 5;                               // a dexterity point: 5 rating before the %
        assert(attack_line(skill_tables, weapon_skill, env, 5, fighter, 5).attack_rating == 168);
        Skill spell = skill_tables.rows[2];                 // Fire Bolt: descdam 5, its own damage, fire's red, no rating
        spell.descdam = 5; spell.etype = 0;
        line = attack_line(skill_tables, spell, env, 5, fighter, 5);
        assert(line.damage && line.min == elem_damage(skill_tables, spell, env, 5, false, 0, true) >> 8 && line.damage_colour == 1);
        assert(line.attack_rating == 0);
        // descdam 24 (Blade Fury, FUN_004eae70) sums as 5. With SrcDam the
        // weapon's share (FUN_004e9660) takes its fire's colour over the
        // skill's cold, and damred over both.
        Skill fury = skill_tables.rows[0];
        fury.descdam = 24; fury.etype = 2; fury.srcdam_raw = 64;
        fury.mindam = fury.maxdam = 0; fury.mindam_lev = fury.maxdam_lev = {};
        fury.emin = fury.emax = 0; fury.emin_lev = fury.emax_lev = {}; fury.edmg_sym = {};
        line = attack_line(skill_tables, fury, env, 5, fighter, 5);
        // (3 x 130 % + 2) x 64 / 128, (7 x 130 % + 4) x 64 / 128.
        assert(line.damage && line.min == 2 && line.max == 6 && line.damage_colour == 1);
        assert(attack_line(skill_tables, fury, env, 5, fighter, 5, 0, kPanelDamage).damage_colour == 1);
        fighter.elem[0] = {};
        assert(attack_line(skill_tables, fury, env, 5, fighter, 5).damage_colour == 3);
        assert(attack_line(skill_tables, fury, env, 5, fighter, 5, kPanelDamage).damage_colour == 3);
        fighter.elem[0] = { 2, 4 };
        // Poison x ELen (FUN_00644f20), a length of 0 too: no floor at 1.
        Skill venom = std::move(fury);
        venom.descdam = 5; venom.etype = 3; venom.srcdam_raw = 0; venom.emin = venom.emax = 40; venom.hitshift = 8; venom.elen = 0; venom.elen_lev = {};
        venom.elen_sym = {};
        line = attack_line(skill_tables, venom, env, 1, fighter, 5);
        assert(line.damage && line.min == 0 && line.max == 0 && line.damage_colour == 2);
        venom.elen = 25;
        line = attack_line(skill_tables, venom, env, 1, fighter, 5);
        assert(line.min == 40 * 25 && line.max == 40 * 25);
        // descdam 9 (Fire Wall, FUN_004eb390): (MinDam << HitShift + EMin
        // with mastery) x 75 >> 8, no level brackets; EType's colour (magic:
        // no mastery).
        Skill wall = std::move(venom);
        wall.descdam = 9; wall.etype = 4; wall.hitshift = 4; wall.mindam = 2; wall.maxdam = 3; wall.mindam_lev = { 9, 9, 9, 9, 9 };
        wall.emin = 10; wall.emax = 20;
        line = attack_line(skill_tables, wall, env, 5, fighter, 5);
        assert(line.damage && line.min == ((2 << 4) + (10 << 4)) * 75 / 256 && line.max == ((3 << 4) + (20 << 4)) * 75 / 256);
        assert(line.damage_colour == 3);
        // descdam 8 (Inferno, FUN_004eb290): EMin / EMax x ddam calc1 x 25 /
        // ddam calc2 >> 8, a calc of 0 taken as 1; no weapon share.
        Skill inferno = std::move(wall);
        inferno.descdam = 8; inferno.srcdam_raw = 128; inferno.hitshift = 8; inferno.ddam_calc1 = {}; inferno.ddam_calc2 = compile("3");
        line = attack_line(skill_tables, inferno, env, 5, fighter, 5);
        assert(line.damage && line.min == (10 << 8) * 25 / 3 >> 8 && line.max == (20 << 8) * 25 / 3 >> 8 && line.damage_colour == 3);
        // descdam 12 (Blessed Hammer, FUN_004eb830): its magic 10-20 and blue, + Concentration's share
        // in an expansion game, + damagepercent (at least -90) in a classic one; truncated.
        Skill hammer = std::move(inferno);
        hammer.descdam = 12;
        line = attack_line(skill_tables, hammer, env, 5, fighter, 5, 0, 0, 0, { true, 50 });
        assert(line.damage && line.min == 15 && line.max == 30 && line.damage_colour == 3);
        CalcEnv weak = env;
        weak.stat = [](int stat) { return stat == d2d::d2s::kDamagePercent ? -95 : 0; };
        line = attack_line(skill_tables, hammer, weak, 5, fighter, 5, 0, 0, 0, { false, 50 });
        assert(line.min == 1 && line.max == 2);
        // descdam 11 (Vengeance, FUN_004eb640): calc1..3 % of stats 21 / 22 (at least 1 / 2), each with
        // its mastery; no element or weapon share here, so white turns blue.
        Skill vengeance = std::move(hammer);
        vengeance.descdam = 11; vengeance.etype = -1; vengeance.srcdam_raw = 0;
        vengeance.calc = { compile("70"), compile("30"), compile("0"), {} };
        Fighter bare = fighter;
        bare.stat_lo = 0; bare.stat_hi = 10;
        CalcEnv cold = env;
        cold.stat = [](int stat) { return stat == d2d::d2s::kPassiveColdMastery ? 50 : 0; };
        line = attack_line(skill_tables, vengeance, cold, 5, bare, 5);
        // 1 x 70 % + 1 x 45 %, 10 x 70 % + 10 x 45 %.
        assert(line.damage && line.min == 0 + 0 && line.max == 7 + 4 && line.damage_colour == 3);
        // descdam 10 (Smite, FUN_004eb460): the shield's 2-4 x (Param3 + Param4 x 2) %, item_mindamage_percent
        // added to the product (0x4eb5ec), not the %; none with no shield.
        Skill smite = std::move(vengeance);
        smite.descdam = 10; smite.par[2] = 15; smite.par[3] = 15;
        PanelUnit holding;
        holding.shield = { true, 2, 4, 0, 0 };
        CalcEnv gear = env;
        gear.stat = [](int) { return 0; };
        Fighter geared = fighter;
        geared.unit_min_pct = 99;                           // the unit's stat 18 (no weapon's own: op 13)
        line = attack_line(skill_tables, smite, gear, 3, geared, 5, 0, 0, 0, holding);
        assert(line.damage && line.min == 2 + (45 * 2 + 99) / 100 && line.max == 4 + 45 * 4 / 100 && line.damage_colour == 0);
        assert(!attack_line(skill_tables, smite, gear, 3, geared, 5).damage);
        // descdam 17 (Charged Strike, FUN_004ebd50): the weapon's as 7's (with its fire, red) over the
        // skill's lightning (yellow); a 0-0 element leaves the weapon alone.
        Skill strike = weapon_skill;
        strike.descdam = 17; strike.etype = 1; strike.hitshift = 8; strike.emin = 1; strike.emax = 40;
        strike.emin_lev = strike.emax_lev = {}; strike.edmg_sym = {};
        line = attack_line(skill_tables, strike, env, 5, fighter, 5);
        assert(line.damage && line.two && line.min == 12 && line.max == 21 && line.damage_colour == 1);
        assert(line.min2 == 1 && line.max2 == 40 && line.colour2 == 9);
        strike.emin = strike.emax = 0;
        line = attack_line(skill_tables, strike, env, 5, fighter, 5);
        assert(!line.two && line.min == 12 && line.max == 21 && line.damage_colour == 1);
        // descdam 14 (Hunger, FUN_004eb940): the weapon part (3-7 at +30 %: 3-9, no ddam calcs) less
        // Param5's 75 % (truncated: 1-3), then its fire 2-4 (red): tools/emu/panel_damage.py.
        Skill hunger = strike;
        hunger.descdam = 14; hunger.par[4] = -75;
        line = attack_line(skill_tables, hunger, env, 5, fighter, 5);
        assert(line.damage && !line.two && line.min == 3 * 130 / 100 + (-75 * (3 * 130 / 100)) / 100 + 2 && line.max == 9 + (-75 * 9) / 100 + 4 && line.damage_colour == 1);
        // descdam 23 (Rabies, FUN_004eaf90): 17's line without its ddam calcs, the weapon's 3-9 + fire
        // 2-4 over the element (poison x ELen in Rabies' row; lightning 1-40 here).
        Skill rabies = std::move(strike);
        rabies.descdam = 23; rabies.emin = 1; rabies.emax = 40;
        line = attack_line(skill_tables, rabies, env, 5, fighter, 5);
        assert(line.damage && line.two && line.min == 3 + 2 && line.max == 9 + 4 && line.damage_colour == 1);
        assert(line.min2 == 1 && line.max2 == 40 && line.colour2 == 9);
        // descdam 15 (Dragon Talon, FUN_004eba30): the kick 10-20 at its 30 % + ln12 (5 + 7 x 4 = 33 %),
        // + MinDam..MaxDam 4-8 at 33 %, in colour 3: tools/emu/panel_damage.py.
        Skill talon = skill_tables.rows[0];
        talon.descdam = 15; talon.par[0] = 5; talon.par[1] = 7; talon.hitshift = 8; talon.mindam = 4; talon.maxdam = 8;
        talon.mindam_lev = talon.maxdam_lev = {}; talon.dmg_sym = {};
        Fighter booted = fighter;
        booted.kick_lo = 10; booted.kick_hi = 20; booted.kick_pct = 30;
        line = attack_line(skill_tables, talon, env, 5, booted, 5);
        assert(line.damage && !line.two && line.min == 10 + 10 * 63 / 100 + 4 + 4 * 33 / 100 && line.max == 20 + 20 * 63 / 100 + 8 + 8 * 33 / 100);
        assert(line.damage_colour == 3);
        // descdam 16 (Dragon Tail, FUN_004ebb50): the kick 10-20 at its 30 % + MinDam..MaxDam 4-8, x calc1
        // 50 %, then the elements of the unit with its weapon off (cold 1-2 here, not the weapon's fire),
        // in cold's colour: tools/emu/panel_damage.py.
        Skill tail = std::move(talon);
        tail.descdam = 16; tail.etype = 0; tail.calc[0] = compile("50");
        Fighter weapon_off = booted;
        weapon_off.elem = {};
        weapon_off.elem[2] = { 1, 2 };
        PanelUnit tail_unit;
        tail_unit.kick = &weapon_off;
        line = attack_line(skill_tables, tail, env, 5, booted, 5, 0, 0, 0, tail_unit);
        const int tail_low = 10 + 10 * 30 / 100 + 4, tail_high = 20 + 20 * 30 / 100 + 8;
        assert(line.damage && !line.two && line.min == tail_low + tail_low * 50 / 100 + 1 && line.max == tail_high + tail_high * 50 / 100 + 2);
        assert(line.damage_colour == 3);
        {   // The charge-ups (FUN_004e6ff0 / FUN_004e7120): a prgdam-1 row's ln12 at its level x its charges
            // (Tiger Strike's 100 + 20 at level 2, x 3: 360) joins a finisher's weapon % (flag bit 3, colour 3);
            // a described row's p<n>dmmin / max at its charges (2: 3-9 fire) goes on after the clamp.
            SkillTables charged_tables = skill_tables;
            Skill tiger_row = charged_tables.rows[0];
            tiger_row.id = int(charged_tables.rows.size()); tiger_row.prgdam = 1; tiger_row.par[0] = 100; tiger_row.par[1] = 20;
            charged_tables.rows.push_back(tiger_row);
            Skill fists_row = charged_tables.rows[0];
            fists_row.id = int(charged_tables.rows.size()); fists_row.prgdam = 4; fists_row.described = true;
            fists_row.prg_dmg_min[1] = compile("3"); fists_row.prg_dmg_max[1] = compile("9"); fists_row.prg_dmg_elem[1] = 0;
            charged_tables.rows.push_back(fists_row);
            PanelUnit charged;
            charged.charges = { { tiger_row.id, 2, 3 }, { fists_row.id, 4, 2 } };
            Skill attack = weapon_skill;
            attack.descdam = 7; attack.srcdam_raw = 128; attack.ddam_calc1 = {}; attack.ddam_calc2 = {};
            const auto plain = attack_line(charged_tables, attack, env, 5, fighter, 5, 0, 0, 0, charged);   // not a finisher
            const auto unheld = attack_line(charged_tables, attack, env, 5, fighter, 5);
            assert(plain.min == unheld.min && plain.max == unheld.max);
            attack.finishing = true;
            const auto finished = attack_line(charged_tables, attack, env, 5, fighter, 5, 0, 0, 0, charged);
            assert(finished.min - unheld.min == 3 * 490 / 100 - 3 * 130 / 100 + 3 && finished.max - unheld.max == 7 * 490 / 100 - 7 * 130 / 100 + 9);
            assert(finished.damage_colour == 1);
            // A finisher's rating takes stat 325 (FUN_004e8ec0 / FUN_004e9040), colour 3; a throw's doesn't.
            charged.progressive_tohit = 30;
            const auto aimed = attack_line(charged_tables, attack, env, 5, fighter, 5, 0, 0, 0, charged);
            const int base = fighter.ar_base, pct = fighter.ar_pct + skill_tohit(charged_tables, attack, env, 5);
            assert(finished.attack_rating == base * pct / 100 + base && aimed.attack_rating == base * (pct + 30) / 100 + base && aimed.ar_colour == 3);
            attack.descatt = 3;
            assert(attack_line(charged_tables, attack, env, 5, fighter, 5, 0, 0, 0, charged).ar_colour == 0);
        }
        // descdam 6 (Exploding Arrow, FUN_004e9d20): the weapon's SrcDam share over the skill's fire with
        // the gear's own fire (stats 48 / 49) on top.
        Skill arrow = skill_tables.rows[0];
        arrow.mindam = arrow.maxdam = 0; arrow.mindam_lev = arrow.maxdam_lev = {}; arrow.dmg_sym = {};
        arrow.emin_lev = arrow.emax_lev = {}; arrow.edmg_sym = {};
        arrow.descdam = 6; arrow.etype = 0; arrow.srcdam_raw = 128; arrow.hitshift = 8; arrow.emin = 2; arrow.emax = 3;
        CalcEnv burning = env;
        burning.stat = [](int stat) { return stat == 48 ? 4 : stat == 49 ? 6 : 0; };
        line = attack_line(skill_tables, arrow, burning, 1, fighter, 5);
        // the weapon: 3 x 130 % + 2 fire, 7 x 130 % + 4 fire.
        assert(line.damage && line.two && line.min == 5 && line.max == 13 && line.damage_colour == 1);
        assert(line.min2 == 2 + 4 && line.max2 == 3 + 6 && line.colour2 == 1);
        // descdam 21 (Lightning Bolt, FUN_004ea790): the javelin's throw 10-20 at +50 % (its own item %
        // 18 / 17 plus damagepercent) and the throw mastery's 20 %, x SrcDam 64 / 128, then the lightning.
        Skill lightning_bolt = std::move(arrow);
        lightning_bolt.descdam = 21; lightning_bolt.etype = 1; lightning_bolt.srcdam_raw = 64; lightning_bolt.emin = 1; lightning_bolt.emax = 30;
        Fighter javelin = fighter;
        javelin.throw_lo = 10; javelin.throw_hi = 20; javelin.unit_min_pct = javelin.unit_max_pct = 20;
        PanelUnit throwing;
        throwing.thrown = { .held = true, .mastery = 20 };
        CalcEnv sharp = env;
        sharp.stat = [](int stat) { return stat == d2d::d2s::kDamagePercent ? 30 : 0; };
        line = attack_line(skill_tables, lightning_bolt, sharp, 1, javelin, 5, 0, 0, 0, throwing);
        // 10 + 50 % = 15, + 20 % = 18, / 2 = 9; 20 -> 30 -> 36 -> 18; + 1-30 yellow.
        assert(line.damage && !line.two && line.min == 9 + 1 && line.max == 18 + 30 && line.damage_colour == 9);
        assert(!attack_line(skill_tables, lightning_bolt, sharp, 1, javelin, 5, 0, 0, 0, {}).damage);   // nothing throwable: no line
        // descdam 22 (the javelins, FUN_004eaaa0): the same throw with the gear's fire 2-4 on it (red), x SrcDam,
        // over the skill's lightning; nothing throwable leaves the element alone.
        Skill fury_jav = std::move(lightning_bolt);
        fury_jav.descdam = 22;
        line = attack_line(skill_tables, fury_jav, sharp, 1, javelin, 5, 0, 0, 0, throwing);
        // (18 + 2) / 2, (36 + 4) / 2.
        assert(line.two && line.min == 10 && line.max == 20 && line.damage_colour == 1 && line.min2 == 1 && line.max2 == 30 && line.colour2 == 9);
        line = attack_line(skill_tables, fury_jav, sharp, 1, javelin, 5);
        assert(line.damage && !line.two && line.min == 1 && line.max == 30 && line.damage_colour == 9);
        // Two hands (FUN_004e99f0): a Barbarian with two weapons shows the wielded one's (12-21 with its fire,
        // red) over the other's (10-20 at the skill's 50 %, + 5: 20-35, white), each that weapon alone.
        // Without two hands descdam 19 (Frenzy, FUN_004ea310) is the weapon part only.
        Skill frenzy = weapon_skill;
        frenzy.descdam = 19; frenzy.etype = -1;
        Fighter off = Fighter{};
        off.phys_lo = 10 << 8; off.phys_hi = 20 << 8; off.phys_pct = 0; off.stat_lo = 10; off.stat_hi = 20;
        PanelUnit barbarian;
        barbarian.dual_class = true; barbarian.both_hands = true;
        barbarian.main_hand.fighter = &fighter; barbarian.off_hand.fighter = &off;
        CalcEnv plain = env;
        plain.stat = [](int) { return 0; };
        line = attack_line(skill_tables, frenzy, plain, 5, fighter, 5, 0, 0, 0, barbarian);
        assert(line.damage && line.two && line.min == 12 && line.max == 21 && line.damage_colour == 1);
        assert(line.min2 == 20 && line.max2 == 35 && line.colour2 == 0);
        barbarian.off_hand.fighter = nullptr;                  // a shield in the other hand: the wielded one alone
        line = attack_line(skill_tables, frenzy, plain, 5, fighter, 5, 0, 0, 0, barbarian);
        assert(!line.two && line.min == 12 && line.max == 21);
        line = attack_line(skill_tables, frenzy, plain, 5, fighter, 5);
        assert(!line.two && line.min == 12 && line.max == 21);
        Skill attack = frenzy;                                  // descdam 1 takes the same road for a Barbarian
        attack.descdam = 1;
        barbarian.off_hand.fighter = &off;
        assert(attack_line(skill_tables, attack, plain, 5, fighter, 5, 0, 0, 0, barbarian).two);
        // descdam 13 (Double Throw, FUN_004eb240): each hand's throw at calc1 (50) %, with that hand's
        // elements: 10-20 -> 15-30 + fire 2-4, over 4-8 -> 6-12.
        Skill double_throw = frenzy;
        double_throw.descdam = 13; double_throw.calc = { compile("50"), {}, {}, {} };
        Fighter main_throw = fighter, off_throw = off;
        main_throw.throw_lo = 10; main_throw.throw_hi = 20; off_throw.throw_lo = 4; off_throw.throw_hi = 8;
        barbarian.main_hand = { &main_throw, { .held = true } };
        barbarian.off_hand = { &off_throw, { .held = true } };
        line = attack_line(skill_tables, double_throw, plain, 5, fighter, 5, 0, 0, 0, barbarian);
        assert(line.two && line.min == 17 && line.max == 34 && line.damage_colour == 1 && line.min2 == 6 && line.max2 == 12 && line.colour2 == 0);
        off_throw.unit_min_pct = 100;                           // the left weapon's world alone: the right hand's line keeps its 17
        line = attack_line(skill_tables, double_throw, plain, 5, fighter, 5, 0, 0, 0, barbarian);
        assert(line.min == 17 && line.min2 == (4 + 4 * 100 / 100) * 150 / 100);
        off_throw.unit_min_pct = 0;
        // descdam 3 (Throw, FUN_004ea990): the wielded throw (15-30 with its fire 2-4, x SrcDam 128 / 128),
        // then the skill's element; 4 (Left Hand Throw, FUN_004eaa30): the other hand's throw alone.
        Skill throw_skill = frenzy;
        throw_skill.descdam = 3; throw_skill.srcdam_raw = 64;
        PanelUnit thrower = std::move(barbarian);
        thrower.thrown = { .held = true, .mastery = 50 };
        line = attack_line(skill_tables, throw_skill, plain, 5, main_throw, 5, 0, 0, 0, thrower);
        assert(!line.two && line.min == (15 + 2) / 2 && line.max == (30 + 4) / 2 && line.damage_colour == 1);
        throw_skill.descdam = 4;
        line = attack_line(skill_tables, throw_skill, plain, 5, main_throw, 5, 0, 0, 0, thrower);
        assert(line.damage && line.min == 4 && line.max == 8 && line.damage_colour == 0);
        assert(!attack_line(skill_tables, throw_skill, plain, 5, main_throw, 5).damage);   // no other hand: no line
        // Attack ratings: descatt 2 with two hands (FUN_004e9510 -> FUN_004e93a0) the wielded weapon's
        // over the other's, each with its own %; 3 (Throw, FUN_004e9160) the throw mastery's to-hit for
        // the melee one; 4 (FUN_004e95c0) the other hand's alone. Bash's to-hit at 5: 20 + 4 x 5 = 40 %.
        Skill rated = weapon_skill;
        rated.descdam = 0;
        Fighter rated_off = Fighter{};
        rated_off.ar_base = 50; rated_off.ar_pct = 0;
        PanelUnit rated_hands;
        rated_hands.dual_class = rated_hands.both_hands = true;
        rated_hands.main_hand.fighter = &fighter; rated_hands.off_hand.fighter = &rated_off;
        rated.descatt = 2;
        line = attack_line(skill_tables, rated, env, 5, fighter, 5, 0, 0, 0, rated_hands);
        assert(line.attack_rating == fighter.ar_base * 60 / 100 + fighter.ar_base && line.attack_rating2 == 50 * 40 / 100 + 50);
        assert(attack_line(skill_tables, rated, env, 5, fighter, 5).attack_rating2 == 0);   // one hand: one rating
        rated.descatt = 4;
        line = attack_line(skill_tables, rated, env, 5, fighter, 5, 0, 0, 0, rated_hands);
        assert(line.attack_rating == 70 && line.attack_rating2 == 0);
        assert(attack_line(skill_tables, rated, env, 5, fighter, 5).attack_rating == 0);
        rated.descatt = 3;
        PanelUnit rated_throw;
        rated_throw.thrown = { .held = true, .tohit = 30 };
        assert(attack_line(skill_tables, rated, env, 5, fighter, 5, 0, 0, 0, rated_throw).attack_rating == fighter.ar_base * (20 - 5 + 30 + 40) / 100 + fighter.ar_base);
        rated_throw.thrown.potion = true;                           // a throwing potion: no rating
        assert(attack_line(skill_tables, rated, env, 5, fighter, 5, 0, 0, 0, rated_throw).attack_rating == 0);
        // descdam 2 (Kick, FUN_004ea450): MinDam << (HitShift - 8) + the unit's own stat 137, both ends.
        Skill kick = std::move(frenzy);
        kick.descdam = 2; kick.mindam = 3; kick.hitshift = 10;
        PanelUnit kicker;
        kicker.base_kick = 5;
        line = attack_line(skill_tables, kick, plain, 5, fighter, 5, 0, 0, 0, kicker);
        assert(line.damage && line.min == 12 + 5 && line.max == 12 + 5);
        // Usable status (FUN_004d9fc0) 0, 1, 6 or 8 draws the line. Any other
        // status keeps the skill id and leaves the numbers blank. Omitting
        // the status is status 0.
        const auto open = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5);
        for (const int usable : { 0, 1, 6, 8 }) {
            const auto shown = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5, 0, 0, usable);
            assert(shown.skill == open.skill && shown.damage == open.damage && shown.min == open.min && shown.max == open.max);
            assert(shown.damage_colour == open.damage_colour && shown.attack_rating == open.attack_rating && shown.ar_colour == open.ar_colour);
        }
        for (const int usable : { 2, 3, 4, 5, 7 }) {
            const auto hidden = attack_line(skill_tables, weapon_skill, env, 5, fighter, 5, 0, 0, usable);
            assert(hidden.skill == weapon_skill.id && !hidden.damage && hidden.min == 0 && hidden.max == 0);
            assert(hidden.damage_colour == 0 && hidden.attack_rating == 0 && hidden.ar_colour == 0);
        }
    }
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skills: %s\n", error.what());
    return 1;
}
