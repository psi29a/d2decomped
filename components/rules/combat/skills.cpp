// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of skills.hpp's functions; their notes are in the header.
#include "skills.hpp"

#include "combat.hpp"
#include "points.hpp"
#include "rules.hpp"
#include "wear.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <system_error>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::rules {

//   `!` alone) ends the expression there.
// - A name is looked up by its first four characters among the operands
//   (FUN_006119f0), so Bone Wall's calc2 "par34" reads par3; an unknown
//   name is 0. Directly inside skill() / sklvl() a name (quoted or not)
//   is first a skill, inside stat() a stat (then `base` 1, `mod` 2, else
//   0), as constants; `.name` is the same lookup but always a constant,
//   and an unknown one ends the expression.
// - Precedence is the in-stack table at 0x6fc874 against the incoming
//   op's byte: comparisons all one level, then + -, * /, ^ (power), unary
//   minus, then `?`, which only an operator after its third operand pops:
//   `lvl < 4 ? 1 : 2` is lvl < (4 ? 1 : 2); `:` does nothing; `,` only
//   flushes. `-` is unary unless an operand or a function's "(" came
//   last, where a "," or "?" doesn't count.
// - At the end, a "(" still open stops the program there (the VM ends on
//   its mark byte), so "1+(2" is 2; a function left open drops the rest.
// - Too few operands for an op, a ")" with no "(", or more than 64
//   pending ops: game.exe stores no calc (0xffffffff); here an empty
//   calc, which evaluates to 0, and `error` says why.
// Constant folding (literal-only text runs through the VM once) isn't
// done: it doesn't change a value. Checked against game.exe's own
// compiler in tools/emu on every Skills.txt / SkillDesc.txt calc and 4000
// random strings (skills.md).
// - Inside miss() (FUN_006119f0 function 4) a name is first a Missiles.txt
//   row, as a constant, else a misscalc.txt operand by its first four.
// - An item's calc (names.items: misc.txt's calc1..3 and len, FUN_00631530)
//   takes LAB_00631430's functions, min max rand stat (0..3, two arguments
//   each, LAB_00631490), and FUN_006314a0's names: inside stat( an
//   ItemStatCost name (0x96c800) as a constant, else accr 1, mod 2, any
//   other 0; outside it every name is operand 0, which its run reads as 0
//   (LAB_00627b40), so it's written here as the constant 0. Its stat( is
//   written as kCalcStat, the function d2d runs.
// FUN_006c0bc0's ops (its jump table at 0x6c1164, by op - 1): 1 a call, its function an unsigned byte;
// 4 / 5 / 6 an operand, an unsigned byte, a signed word, a dword; 7 / 8 / 9 a constant, a signed byte, a
// signed word, a dword; 0x0a..0x16 the operators; 0, 2, 3 and anything else end the calc.
Calc decode_calc(std::span<const std::uint8_t> code, bool items) {
    Calc out;
    const auto take = [&](std::size_t& cursor, std::size_t bytes) -> std::optional<std::uint32_t> {
        if (cursor + bytes > code.size()) return std::nullopt;
        std::uint32_t value = 0;
        for (std::size_t byte = 0; byte < bytes; ++byte) value |= std::uint32_t(code[cursor + byte]) << (8 * byte);
        cursor += bytes;
        return value;
    };
    for (std::size_t cursor = 0; cursor < code.size();) {
        const std::uint8_t opcode = code[cursor++];
        if (opcode == 1) {
            const auto function = take(cursor, 1);
            if (!function) break;
            // In item mode (0x74465c, fn_count 4), raw 3 is stat (kCalcStat); raw 4..255 are out of range
            // (mapped to -1 so raw 5 cannot alias kCalcStat).
            const int mapped = !items ? int(*function)
                                      : *function == 3 ? int(kCalcStat)
                                      : *function >= 4 ? -1
                                                       : int(*function);
            out.code.push_back({ Calc::Call, mapped });
        } else if (opcode >= 4 && opcode <= 9) {
            const std::size_t bytes = opcode == 4 || opcode == 7 ? 1 : opcode == 5 || opcode == 8 ? 2 : 4;
            const auto value = take(cursor, bytes);
            if (!value) break;
            const int number = opcode == 4 ? int(*value) : bytes == 1 ? int(std::int8_t(*value)) : bytes == 2 ? int(std::int16_t(*value)) : int(*value);
            out.code.push_back({ opcode <= 6 ? Calc::Operand : Calc::Const, number });
        } else if (opcode >= Calc::Lt && opcode <= Calc::Cond) {
            out.code.push_back({ Calc::Op(opcode), 0 });
        } else {
            break;
        }
    }
    return out;
}

Calc compile_calc(std::string_view src, const CalcNames& names, std::string* error) {
    if (src.starts_with('#')) {                            // a .bin's bytes (txtbin::read): no text to compile
        const bool missile = src.starts_with("#m");
        std::vector<std::uint8_t> bytes;
        for (std::size_t cursor = missile ? 2 : 1; cursor + 1 < src.size(); cursor += 2) {
            unsigned value = 0;
            if (std::from_chars(src.data() + cursor, src.data() + cursor + 2, value, 16).ec != std::errc{}) break;
            bytes.push_back(std::uint8_t(value));
        }
        auto calc = decode_calc(bytes, names.items);
        // A Missiles.txt calc's operands are misscalc.txt's (FUN_00661880); d2d compiles that text by
        // skillcalc.txt's names, so each goes to the skillcalc operand of its code, an unknown one to 0.
        if (missile)
            for (auto& ins : calc.code) {
                if (ins.opcode != Calc::Operand) continue;
                const auto code = std::size_t(ins.operand1) < names.miss_operands.size() ? std::string_view(names.miss_operands[std::size_t(ins.operand1)]) : std::string_view{};
                const auto found = code.empty() ? names.operands.end() : std::ranges::find(names.operands, code);
                ins = found == names.operands.end() ? Calc::Ins{ Calc::Const, 0 } : Calc::Ins{ Calc::Operand, int(found - names.operands.begin()) };
            }
        return calc;
    }
    Calc out;
    struct Pending { std::uint8_t kind; int value; };      // kind: 1 a function's "(" (value its tag), 2 a "(", else a Calc::Op
    std::vector<Pending> pending;
    int depth = 0;                                         // values on the VM stack so far
    bool operand_last = false, failed = false;
    auto fail = [&](std::string why) { if (!failed && error) *error = std::move(why); failed = true; };
    auto lower = [](std::string_view text) { std::string folded(text); for (auto& letter : folded) letter = char(std::tolower((unsigned char)letter)); return folded; };
    auto find_name = [&](const std::unordered_map<std::string, int>& table, std::string_view name) {
        if (const auto found = table.find(std::string(name)); found != table.end()) return found->second;
        for (const auto& [key, id] : table) if (lower(key) == lower(name)) return id;
        return -1;
    };
    // 0x6c1820
    auto arity = [](const Pending& entry) { return entry.kind == 1 ? (entry.value == kCalcSkillLevel ? 3 : 2) : entry.kind == Calc::Neg ? 1 : entry.kind == Calc::Cond ? 3 : 2; };
    auto emit_pending = [&](const Pending& entry, bool write = true) {
        if (depth < arity(entry)) { fail("an operator is missing an operand"); return; }
        depth += 1 - arity(entry);
        if (write) out.code.push_back(entry.kind == 1 ? Calc::Ins{ Calc::Call, entry.value } : Calc::Ins{ Calc::Op(entry.kind) });
    };
    auto value = [&](Calc::Op opcode, int operand) {   // 0x6c19c0, 0x6c1a50: a constant, an operand
        if (names.items && opcode == Calc::Operand) out.code.push_back({ Calc::Const, 0 });   // LAB_00627b40: every operand 0
        else out.code.push_back({ opcode, operand });
        ++depth; operand_last = true;
    };
    // FUN_006c18a0: pop while the top's in-stack precedence (0x6fc874) is
    // at least the incoming op's byte, then push it (not "," or ":").
    auto push_op = [&](std::uint8_t incoming) {
        static constexpr std::array<std::uint8_t, 13> kStackPrecedence{ 15, 15, 15, 15, 15, 15, 17, 17, 19, 19, 20, 21, 22 };
        while (!failed && !pending.empty() && pending.back().kind >= Calc::Lt && kStackPrecedence[pending.back().kind - Calc::Lt] >= incoming) {
            emit_pending(pending.back());
            pending.pop_back();
        }
        if (incoming >= Calc::Lt && incoming <= Calc::Cond) {
            if (pending.size() >= 64) fail("too many pending operators");
            pending.push_back({ incoming, 0 });
        }
    };
    // FUN_006119f0: {id, is a constant} or {-1, _} when unknown, by the
    // function whose "(" is on top of the pending stack. An operand matches
    // the name's first four characters, padded with spaces (FUN_00611760).
    auto lookup = [&](std::string_view name) -> std::pair<int, bool> {
        const int function = !pending.empty() && pending.back().kind == 1 ? pending.back().value : -1;
        if (names.items) {
            if (function != kCalcStat) return { 0, false };
            if (const int stat = find_name(names.stats, name); stat >= 0) return { stat, true };
            return { lower(name) == "accr" ? 1 : lower(name) == "mod" ? 2 : 0, false };
        }
        if (function == kCalcSkill || function == kCalcSkillLevel) {
            if (const int skill = find_name(names.skills, name); skill >= 0) return { skill, true };
        } else if (function == kCalcMissile) {
            if (const int missile = find_name(names.missiles, name); missile >= 0) return { missile, true };
            const auto key = name.substr(0, 4);
            for (std::size_t code = 0; code < names.miss_operands.size(); ++code) if (!key.empty() && names.miss_operands[code] == key) return { int(code), false };
            return { -1, false };
        } else if (function == kCalcStat) {
            if (const int stat = find_name(names.stats, name); stat >= 0) return { stat, true };
            return { lower(name) == "base" ? 1 : lower(name) == "mod" ? 2 : 0, false };
        }
        const auto key = name.substr(0, 4);
        for (std::size_t code = 0; code < names.operands.size(); ++code) if (!key.empty() && names.operands[code] == key) return { int(code), false };
        return { -1, false };
    };
    auto is_name_char = [](char letter) { return std::isalnum((unsigned char)letter) != 0; };
    std::size_t offset = 0;
    while (!failed) {
        while (offset < src.size() && (std::isspace((unsigned char)src[offset]) || src[offset] == '"')) ++offset;
        if (offset >= src.size()) break;
        const char letter = src[offset];
        const char next = offset + 1 < src.size() ? src[offset + 1] : '\0';
        if (std::isdigit((unsigned char)letter)) {
            std::uint32_t number = 0;
            while (offset < src.size() && std::isdigit((unsigned char)src[offset])) number = number * 10 + std::uint32_t(src[offset++] - '0');
            value(Calc::Const, int(number));
        } else if (letter == '\'') {
            const auto end_quote = std::min(src.find('\'', offset + 1), src.size());
            const auto [id, constant] = lookup(src.substr(offset + 1, end_quote - offset - 1));
            offset = std::min(end_quote + 1, src.size());
            value(id < 0 || constant ? Calc::Const : Calc::Operand, std::max(id, 0));
        } else if (letter == '.') {
            std::size_t end = offset + 2;
            while (end < src.size() && is_name_char(src[end])) ++end;
            const int id = next == '\0' ? -1 : lookup(src.substr(offset + 1, std::min(end, src.size()) - offset - 1)).first;
            if (id < 0) break;
            offset = end;
            value(Calc::Const, id);
        } else if (std::isalpha((unsigned char)letter)) {
            std::size_t end = offset;
            while (end < src.size() && is_name_char(src[end])) ++end;
            const auto name = src.substr(offset, end - offset);
            offset = end;
            std::size_t paren = end;
            while (paren < src.size() && std::isspace((unsigned char)src[paren])) ++paren;
            static constexpr std::array<std::string_view, 7> kFunctions{ "min", "max", "rand", "skill", "miss", "stat", "sklvl" };   // LAB_00611930
            const auto function = std::ranges::find(kFunctions, lower(name));
            const auto tag = function - kFunctions.begin();
            const bool known = function != kFunctions.end() && (!names.items || tag <= kCalcRand || tag == kCalcStat);   // LAB_00631430's four
            if (paren < src.size() && src[paren] == '(' && known) {
                if (pending.size() >= 64) fail("too many pending operators");
                pending.push_back({ 1, int(function - kFunctions.begin()) });
                offset = paren + 1;
                operand_last = true;
            } else {
                const auto [id, constant] = lookup(name);
                value(id < 0 || constant ? Calc::Const : Calc::Operand, std::max(id, 0));
            }
        } else {
            ++offset;
            const bool two = next == '=';
            switch (letter) {
                case '(': if (pending.size() >= 64) fail("too many pending operators"); pending.push_back({ 2, 0 }); break;
                case ')':
                    while (!failed && !pending.empty() && pending.back().kind != 2 && pending.back().kind != 1) { emit_pending(pending.back()); pending.pop_back(); }
                    if (pending.empty()) { fail("a ) with no ("); break; }
                    if (pending.back().kind == 1) emit_pending(pending.back());
                    pending.pop_back();
                    break;
                case ',': push_op(3); break;
                case '?': push_op(Calc::Cond); break;
                case ':': break;
                case '+': push_op(Calc::Add); operand_last = false; break;
                case '-': push_op(operand_last ? Calc::Sub : Calc::Neg); operand_last = false; break;
                case '*': push_op(Calc::Mul); operand_last = false; break;
                case '/': push_op(Calc::Div); operand_last = false; break;
                case '^': push_op(Calc::Pow); operand_last = false; break;
                case '<': push_op(two ? Calc::Le : Calc::Lt); offset += two; operand_last = false; break;
                case '>': push_op(two ? Calc::Ge : Calc::Gt); offset += two; operand_last = false; break;
                case '=': case '!':
                    if (!two) { offset = src.size(); break; }
                    push_op(letter == '=' ? Calc::Eq : Calc::Ne); ++offset; operand_last = false; break;
                default: offset = src.size(); break;
            }
        }
    }
    // The end: pop down to a function left open. A "(" still open is
    // written as its mark byte, where the VM stops (so "1+(2" is 2), but
    // counts as a value for the ops under it, which are still checked.
    bool open_paren = false;
    while (!failed && !pending.empty() && pending.back().kind != 1) {
        if (pending.back().kind == 2) { open_paren = true; ++depth; }
        else emit_pending(pending.back(), !open_paren);
        pending.pop_back();
    }
    if (!failed && out.code.empty()) {
        if (open_paren) out.code.push_back({ Calc::Const, 0 });   // the VM's empty stack
        else fail("nothing to compute");
    }
    if (failed) out.code.clear();
    return out;
}

int release_ring_hops(int param2, int missile_id, bool second_scan) {
    if (second_scan && missile_id != kReleaseHopMissile) return 0;
    return param2 + 1;
}

// It floors that whole stat at 50, adds Param1, then uses FUN_00483360
// MulDiv on the class's 8.8 RunVelocity.
int charge_velocity(int walk_velocity, int run_velocity, int velocity_percent, bool chilled, int param1) {
    const int run_bonus = walk_velocity > 0 ? run_velocity * 100 / walk_velocity - 100 : 0;
    const int velocity = std::max(100 + velocity_percent + run_bonus + (chilled ? -50 : 0), 50);
    return mul_div(run_velocity << 8, velocity + param1, 100);
}

// The *Lev1..5 brackets (FUN_00644b70): Lev1 for each level 2..8, Lev2
// 9..16, Lev3 17..22, Lev4 23..28, Lev5 from 29.
int level_bonus(const std::array<int, 5>& lev, int lvl) {
    if (lvl < 2) return 0;
    if (lvl > 28) return (lvl - 28) * lev[4] + (lev[3] + lev[2]) * 6 + lev[1] * 8 + lev[0] * 7;
    if (lvl > 22) return (lvl - 22) * lev[3] + lev[2] * 6 + lev[1] * 8 + lev[0] * 7;
    if (lvl > 16) return (lvl - 16) * lev[2] + lev[1] * 8 + lev[0] * 7;
    if (lvl > 8) return (lvl - 8) * lev[1] + lev[0] * 7;
    return (lvl - 1) * lev[0];
}

int calc_dm(int base, int per_level, int lvl) {
    if (lvl < 1) return 0;
    return std::min((110 * lvl / (lvl + 6)) * (per_level - base) / 100 + base, per_level);
}

// What a cast must have in mana, in 256ths (FUN_0056c160, the check):
// (mana + lvlmana x (lvl - 1)) << manashift. No minmana floor here.
int mana_formula(const Skill& skill, int lvl) {
    if (lvl < 1) return 0;
    return (skill.mana + skill.lvlmana * (lvl - 1)) << (skill.manashift & 31);
}

// The cost shown for a skill, and the most a payment takes: the formula, at
// least minmana points (FUN_0056bfe0).
int mana_cost(const Skill& skill, int lvl) {
    if (lvl < 1) return 0;
    return std::max(mana_formula(skill, lvl), skill.minmana * 256);
}

// What the payment takes off `mana` (FUN_0056bfe0): nothing for a row with
// no mana and no lvlmana, nothing when the mana is short of mana_cost (the
// cast has happened by then), else mana_cost.

// A unit in state 0x72 pays through FUN_005d2b60 instead
// (Fight::blood_pay); srvdofunc 116 passes the check at once (not
// modelled).
int mana_paid(const Skill& skill, int lvl, std::int64_t mana) {
    if (skill.mana == 0 && skill.lvlmana == 0) return 0;
    const int cost = mana_cost(skill, lvl);
    return mana < cost ? 0 : cost;
}

// Elemental damage in 256ths (FUN_00644d50 / FUN_00644e40): (EMin + brackets)
// << HitShift, plus EDmgSymPerCalc percent of that (MulDiv); with `mastery`
// (the flag), plus the element's mastery % of the sum (FUN_00644c90: fire
// 329, lightning 330, cold 331, poison 332; env.stat).

// The min takes its synergy only above one point or with an EMinLev1
// (FUN_00644d50 at 0x644db3; the max always): a lightning skill's 1-x stays
// 1 whatever its synergies.
int elem_damage(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, bool max, int depth,
                bool mastery) {
    if (lvl < 1) return 0;
    int damage = ((max ? skill.emax : skill.emin) + level_bonus(max ? skill.emax_lev : skill.emin_lev, lvl)) << (skill.hitshift & 31);
    if (!skill.edmg_sym.empty() && (max || damage > 0x100 || skill.emin_lev[0] != 0))
        damage += mul_div(damage, eval_calc(skill_tables, skill.edmg_sym, env, skill.id, lvl, depth + 1), 100);
    if (mastery && env.stat && skill.etype >= 0 && skill.etype <= 3) damage += mul_div(damage, env.stat(d2d::d2s::kPassiveFireMastery + skill.etype), 100);
    return damage;
}

// Elemental length in ticks (FUN_00644f20): ELen + ELevLen1..3 over levels
// 2..8, 9..16, 17 up, plus ELenSymPerCalc percent.
int length_bonus(const std::array<int, 3>& lengths, int lvl) {
    return lvl < 2 ? 0 : lvl < 9 ? (lvl - 1) * lengths[0] : lvl < 17 ? (lvl - 8) * lengths[1] + lengths[0] * 7
                      : (lvl - 16) * lengths[2] + lengths[1] * 8 + lengths[0] * 7;
}

int elem_length(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, int depth) {
    if (lvl < 1) return 0;
    int length = skill.elen + length_bonus(skill.elen_lev, lvl);
    if (!skill.elen_sym.empty()) length += length * eval_calc(skill_tables, skill.elen_sym, env, skill.id, lvl, depth + 1) / 100;
    return length;
}

// The skill's own physical damage in 256ths (FUN_00647bc0 without the
// weapon share): (MinDam + brackets) plus DmgSymPerCalc percent, << HitShift.
int skill_phys(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, bool max, int depth) {
    // A kick's (0x647bd5): a quarter to a third of strength + dexterity - 20, a monster's of its level x 3, at least 1
    // before the division; no brackets and no synergy. tools/emu/kick_base.py.
    if (skill.kick && (env.stat || env.monster_level > 0)) {
        const int base = env.monster_level > 0 ? env.monster_level * 3 : env.stat(d2d::d2s::kStr) + env.stat(d2d::d2s::kDex) - 20;
        return (std::max(base, 1) / (max ? 3 : 4)) << 8;
    }
    if (lvl < 1) return 0;
    int damage = (max ? skill.maxdam : skill.mindam) + level_bonus(max ? skill.maxdam_lev : skill.mindam_lev, lvl);
    if (!skill.dmg_sym.empty()) damage += damage * eval_calc(skill_tables, skill.dmg_sym, env, skill.id, lvl, depth + 1) / 100;
    return damage << (skill.hitshift & 31);
}

MissileDamage row_damage(int etype, int emin, int emax, const std::array<int, 5>& emin_lev,
                         const std::array<int, 5>& emax_lev, int hitshift, int elen,
                         const std::array<int, 3>& elen_lev, int lvl) {
    MissileDamage damage;
    if (etype < 0 || lvl < 1) return damage;
    damage.etype = etype;
    damage.elo = (emin + level_bonus(emin_lev, lvl)) << (hitshift & 31);
    damage.ehi = std::max((emax + level_bonus(emax_lev, lvl)) << (hitshift & 31), damage.elo);
    damage.elen = elen + length_bonus(elen_lev, lvl);
    return damage;
}

MissileDamage missile_damage(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl) {
    MissileDamage damage;
    damage.phys_lo = skill_phys(skill_tables, skill, env, lvl, false);
    damage.phys_hi = std::max(skill_phys(skill_tables, skill, env, lvl, true), damage.phys_lo);
    damage.etype = skill.etype;
    if (skill.etype >= 0) {
        damage.elo = elem_damage(skill_tables, skill, env, lvl, false, 0, true);
        damage.ehi = std::max(elem_damage(skill_tables, skill, env, lvl, true, 0, true), damage.elo);
        damage.elen = elem_length(skill_tables, skill, env, lvl);
    }
    damage.srcdam = skill.srcdam_raw;
    return damage;
}

// Attack rating bonus % (FUN_006449f0): ToHitCalc, else ToHit + LevToHit x (lvl - 1).
int skill_tohit(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, int depth) {
    if (lvl < 1) return 0;
    if (!skill.tohit_calc.empty()) return eval_calc(skill_tables, skill.tohit_calc, env, skill.id, lvl, depth + 1);
    return skill.tohit + skill.levtohit * (lvl - 1);
}

// Psychic Hammer's do (FUN_005d3140, 0x5d31d9..0x5d3272) and Dragon Talon's
// (FUN_005d5a30, 0x5d5aeb..0x5d5b71) read the target's level twice
// (FUN_00625480 stat 0xc at both), so the level they clamp and ask the calc
// at is the skill's own. The column: record +0x144 (calc4) for a player or
// FUN_0063ee90's hireling classes, +0x140 (calc3) for FUN_0063e9f0 (MonStats
// +0xc & 0x40), +0x13c (calc2) for FUN_005a0180 mask 8 (a champion's 1 | 4 |
// 8, a plain unique's 1 | 8; a superunique is only 2), else +0x138 (calc1),
// where Talon keeps 100. tools/emu/knockback_chance.py.
int knockback_calc(bool player_or_hireling, bool boss, bool champion_or_unique) {
    if (player_or_hireling) return 3;
    if (boss) return 2;
    return champion_or_unique ? 1 : 0;
}

// The chance's draw: inline at 0x5d327d (Psychic Hammer), FUN_0045c390 at
// 0x5d5b85 (Talon), both on the caster's seed (+0x20) and only for a chance
// above 0 (0x5d327b, 0x5d5b7b JLE); below it knocks back.
bool knockback_roll(int chance, Rng& seed) { return chance > 0 && int(seed(100)) < chance; }

// FUN_0056e0c0: the element's min (FUN_00644d50) and max (FUN_00644e40),
// 256ths with the mastery, then min + FUN_0045c3e0(owner +0x20, max - min)
// (0x56e12a..0x56e148). Do 66 (FUN_005cf3a0) and do 81 (FUN_005d0920) call
// it once a pulse, before their walk over the units in range (0x5cf5d5 /
// 0x5cf64e, 0x5d0b5b / 0x5d0bd4), even with none in range. tools/emu/aura_roll.py.
int aura_element_roll(int elo, int ehi, Rng& seed) { return elo + seed(ehi - elo); }

// FUN_005754b0 (PlayerPets.cpp), on the owner's relocation (its calls:
// FUN_00554ea0's new room 0x555057, FUN_0053acc0 0x53aea6, FUN_005773d0 and
// FUN_00579aa0; walking over a level's edge isn't one): for each PetType row from 1,
// the row's flag byte (+4) bit 0 (warp) brings its pets to the owner's spot
// (FUN_00574d90); else bit 1 (range) removes each one further than 0x640
// squared subtiles from the owner (FUN_00575380, the 2D distance
// FUN_006492a0); else every pet of the type is freed (FUN_00574c60).
PetMove relocated_pet(bool warp, bool range, bool same_level, std::int64_t distance_squared) {
    if (warp) return PetMove::follow;
    return range && same_level && distance_squared <= 0x640 ? PetMove::stay : PetMove::drop;
}

// FUN_00575850: while a type's count is over its max, its list's head (the
// oldest, FUN_005747b0) goes (FUN_005750e0(id, 1)).
std::vector<std::size_t> pets_over_caps(std::span<const std::string_view> types, std::span<const std::pair<std::string_view, int>> caps) {
    std::vector<std::size_t> out;
    for (const auto& [type, cap] : caps) {
        const auto count = std::ranges::count(types, type);
        auto over = count - std::max(cap, 0);
        for (std::size_t index = 0; index < types.size() && over > 0; ++index)
            if (types[index] == type) { out.push_back(index); --over; }
    }
    std::ranges::sort(out);
    return out;
}

// FUN_0056e520 (Skills.cpp line 0x12ab): a stat list with flags 4 hung on the
// unit, its attackrate (0x44) the value, then the unit re-rated
// (FUN_00623f50). SetMode (FUN_00624690 -> FUN_006272e0) frees flags-4 lists
// when the mode changes, and the start runs after the mode is set
// (FUN_0057fef0: FUN_00553570, then FUN_0056faf0 -> FUN_0056f640), so the
// value holds for the mode the skill plays. Its callers: srvstfunc 27, Dragon
// Tail (FUN_005d7090), Param4 (+0x154) as it is; srvstfunc 32, the Bash family
// (FUN_005d7ea0), calc3 (+0x140) once a target outside a town is found.
// tools/emu/skill_start_attackrate.py.
int start_attack_rate(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl) {
    if (skill.srvstfunc == ServerStartFunction::kDragonTail) return skill.par[3];
    if (skill.srvstfunc == ServerStartFunction::kBuildHit) return eval_calc(skill_tables, skill.calc[2], env, skill.id, lvl);
    return 0;
}

AttackLine attack_line(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl,
                       const Fighter& fighter, int mastery_tohit, std::uint8_t blue, std::uint8_t red,
                       int usable, const PanelUnit& unit) {
    AttackLine line;
    line.skill = skill.id;
    if (usable != 0 && usable != 1 && usable != 6 && usable != 8) return line;   // FUN_004d9fc0
    constexpr int kElemColour[5] = { 1, 9, 3, 2, 3 };    // Fighter::elem order: fire, lightning, cold, poison, magic
    const auto calc_of = [&](const Calc& calc) { return calc.empty() ? 0 : eval_calc(skill_tables, calc, env, skill.id, lvl); };
    // FUN_004e6ff0: the charge-ups' share of the damage %: each held one whose row is prgdam 1 (+0x44:
    // Tiger Strike), ln12 at its level (stat 0x15f; FUN_004e6ca0 at 0x4e70e4, ECX the id) x its charges.
    int charge_share = 0;
    for (const auto& held : unit.charges)
        if (const auto* row = skill_tables.get(held.skill); row && row->prgdam == 1 && held.count > 0) charge_share += calc_ln(row->par[0], row->par[1], held.level) * held.count;
    // FUN_004e7120: each held one's damage on top, SkillDesc p<n>dmmin / p<n>dmmax (FUN_00646d00) at n = its
    // charges (1..3), p<n>dmelem's colour when set (FUN_004e6fb0); a row without SkillDesc its EMin / EMax
    // with mastery >> 8.
    const auto charge_adds = [&](AttackLine& out) {
        for (const auto& held : unit.charges) {
            const auto* row = skill_tables.get(held.skill);
            if (!row || held.count <= 0 || held.level <= 0) continue;
            if (!row->described) {
                out.min += elem_damage(skill_tables, *row, env, held.level, false, 0, true) >> 8;
                out.max += elem_damage(skill_tables, *row, env, held.level, true, 0, true) >> 8;
                continue;
            }
            const auto slot = std::size_t(std::clamp(held.count, 1, 3) - 1);
            const auto value = [&](const Calc& calc) { return calc.empty() ? 0 : eval_calc(skill_tables, calc, env, row->id, held.level); };
            out.min += value(row->prg_dmg_min[slot]);
            out.max += value(row->prg_dmg_max[slot]);
            if (const int element = row->prg_dmg_elem[slot]; element >= 0 && element < 5) out.damage_colour = kElemColour[element];
        }
    };
    // FUN_004e86f0 + FUN_004e89a0 on one fighter into `out`: its damage x its % + `pct`, + `flat`, its
    // elements on top (each colouring it), held to 1 and min + 1 when there is any.
    // Bare hands (the unit's own fighter, no weapon wielded): + the strength (stat 0) to the %, where a
    // weapon's StrBonus / DexBonus would go (FUN_004e86f0 at its item test, before the -90 floor).
    // FUN_004e89a0: the elements on top, each colouring it, held to 1 and min + 1 when there is any.
    const auto elements_of = [&](const Fighter& hand, AttackLine& out) {
        for (std::size_t elem : { 0u, 1u, 2u, 4u, 3u }) {
            const auto& [low, high] = hand.elem[elem];
            out.min += std::min(low, high); out.max += high;
            if (low != 0 || high != 0) out.damage_colour = kElemColour[elem];
        }
        if (out.max > 0) { out.min = std::max(out.min, 1); out.max = std::max(out.max, out.min + 1); }
        if (skill.finishing) charge_adds(out);                        // after the clamp, a finisher's (FUN_004e89a0)
    };
    // FUN_004e86f0: stats 21 / 22 (23 / 24 two-handed; +1 / +2 bare), at least 1 / 2, x (100 + stat
    // 18 / 17 + the %) / 100, + the weapon's own stat 111 + `flat` (0x4e8873..0x4e88c0); the % is
    // `pct` + damagepercent + the weapon mastery + its Str / DexBonus share (bare hands: the strength),
    // at least -90, with a finisher's charge share (charge_share). Then FUN_004e89a0
    // (tools/emu/panel_damage.py runs FUN_004e86f0 itself).
    const auto weapon_base = [&](const Fighter& hand, int pct, int flat, AttackLine& out) {   // FUN_004e86f0 alone
        const bool bare = &hand == &fighter && !unit.armed;
        const int low = std::max(hand.stat_lo + (bare ? 1 : 0), 1), high = std::max(hand.stat_hi + (bare ? 2 : 0), 2);
        if (skill.finishing && charge_share != 0) { pct += charge_share; out.damage_colour = 3; }   // the share, a finisher's (0x4e8a4b)
        const int total = std::max(hand.phys_pct + pct + (bare ? unit.str : 0), -90);
        out.min = int((std::int64_t(hand.unit_min_pct) + 100 + total) * low / 100) + hand.item_normal + flat;
        out.max = int((std::int64_t(hand.unit_max_pct) + 100 + total) * high / 100) + hand.item_normal + flat;
    };
    const auto weapon_of = [&](const Fighter& hand, int pct, int flat, AttackLine& out) {
        weapon_base(hand, pct, flat, out);
        elements_of(hand, out);
    };
    const auto weapon = [&](int pct, int flat) { weapon_of(fighter, pct, flat, line); };
    const auto state_colour = [&](PanelColour bit, int colour) { return (red & bit) ? 1 : (blue & bit) ? 3 : colour; };
    const int etype_colour = skill.etype >= 0 && skill.etype < 5 ? kElemColour[skill.etype] : 0;   // FUN_004e6fb0
    // FUN_004e9660: SrcDam / 128 of the weapon's damage joins the line; the
    // weapon's elements colour it, then damblue / damred (FUN_004e89a0's end).
    const auto weapon_share = [&] {
        if (skill.srcdam_raw == 0) return;
        const int base_min = line.min, base_max = line.max;
        weapon(0, 0);
        line.min = base_min + line.min * skill.srcdam_raw / 128; line.max = base_max + line.max * skill.srcdam_raw / 128;
        line.damage_colour = state_colour(kPanelDamage, line.damage_colour);
    };
    const auto own_damage = [&](int poison_len) {
        line.min += skill_phys(skill_tables, skill, env, lvl, false) >> 8;
        line.max += skill_phys(skill_tables, skill, env, lvl, true) >> 8;
        line.min += elem_damage(skill_tables, skill, env, lvl, false, 0, true) * poison_len >> 8;
        line.max += elem_damage(skill_tables, skill, env, lvl, true, 0, true) * poison_len >> 8;
    };
    // FUN_004e72d0: the element (EMin / EMax with mastery, poison x ELen) >> 8, coloured by EType.
    const auto element_text = [&] {
        const int length = skill.etype == 3 ? elem_length(skill_tables, skill, env, lvl) : 1;
        line.min += elem_damage(skill_tables, skill, env, lvl, false, 0, true) * length >> 8;
        line.max += elem_damage(skill_tables, skill, env, lvl, true, 0, true) * length >> 8;
        if (skill.etype >= 0 && skill.etype < 5) line.damage_colour = kElemColour[skill.etype];
    };
    const auto stat = [&](int id) { return env.stat ? env.stat(id) : 0; };
    // FUN_004e8d90: the unit's own damage of the skill's element: fire 48 / 49, lightning 50 / 51,
    // magic 52 / 53, cold 54 / 55, poison 57 / 58 x its length >> 8 (stat 101, else 59 / stat 326 held
    // to at least 1).
    const auto gear_element = [&](int& low, int& high) {
        constexpr std::array<int, 5> kOwn{ 48, 50, 54, 57, 52 };     // Skill::etype order: fire, lightning, cold, poison, magic
        if (skill.etype == 3) {
            int length = stat(101);
            if (length < 1) length = stat(59) / std::max(stat(326), 1);
            low += stat(57) * length >> 8;
            high += stat(58) * length >> 8;
        } else if (skill.etype >= 0 && skill.etype < 5) {
            low += stat(kOwn[std::size_t(skill.etype)]);
            high += stat(kOwn[std::size_t(skill.etype)] + 1);
        }
    };
    // A throwable's stats 159 / 160, each end + end x (its own % (18 / 17) + str x StrBonus / 100 +
    // dex x DexBonus / 100 + damagepercent, the last three at least -90) / 100 (FUN_004ea4a0 at
    // 0x4ea5ec..0x4ea6e4, FUN_004ea790 the same), then + MulDiv(end, mastery, 100).
    // `extra`: FUN_004ea4a0's own % on top of the mastery (Double Throw's calc1).
    const auto throw_of = [&](const Fighter& hand, const PanelUnit::Thrown& thrown, int extra, int& low, int& high) {
        int pct = 0;
        if (thrown.str_bonus != 0) pct += unit.str * thrown.str_bonus / 100;
        if (thrown.dex_bonus != 0) pct += unit.dex * thrown.dex_bonus / 100;
        pct = std::max(pct + stat(d2d::d2s::kDamagePercent), -90);
        low = hand.throw_lo + (hand.unit_min_pct + pct) * hand.throw_lo / 100;      // the unit's 18 / 17: the weapon's own stay on it (op 13)
        high = hand.throw_hi + (hand.unit_max_pct + pct) * hand.throw_hi / 100;
        low += mul_div(low, thrown.mastery + extra, 100);
        high += mul_div(high, thrown.mastery + extra, 100);
    };
    const auto throw_base = [&](int& low, int& high) { throw_of(fighter, unit.thrown, 0, low, high); };
    // FUN_004ea4a0 whole on one hand into `out` (its colour from `out`'s): 0-0 with nothing throwable or
    // a throwing potion (its missile isn't here), else the throw with its elements from 0 on top
    // (FUN_004e89a0: clamped, coloured, damblue / damred), max at least min first.
    const auto throw_line = [&](const Fighter& hand, const PanelUnit::Thrown& thrown, int extra, AttackLine& out) {
        out.min = out.max = 0;
        if (!thrown.held || thrown.potion) return;
        throw_of(hand, thrown, extra, out.min, out.max);
        out.max = std::max(out.max, out.min);
        AttackLine elements;
        elements.damage_colour = out.damage_colour;
        elements_of(hand, elements);
        out.min += elements.min;
        out.max += std::max(elements.max, elements.min);
        out.damage_colour = state_colour(kPanelDamage, elements.damage_colour);
    };
    // Two parts: the first (`upper`) over the line's own; one that is 0-0 leaves the other alone
    // (FUN_004e96e0), else both (FUN_004e9870), the upper first.
    const auto two_values = [&](const AttackLine& upper) {
        if (upper.min == 0 && upper.max == 0) return;
        if (line.min == 0 && line.max == 0) { line.min = upper.min; line.max = upper.max; line.damage_colour = upper.damage_colour; return; }
        line.two = true;
        line.min2 = line.min; line.max2 = line.max; line.colour2 = line.damage_colour;
        line.min = upper.min; line.max = upper.max; line.damage_colour = upper.damage_colour;
    };
    // FUN_004e99f0: each hand's part (FUN_004e93a0: none unless a two-handed class; with both hands
    // full the other hand's into the lower value, then the wielded one's; else the unit as it is, one
    // value), coloured from the element's colour; a value whose ends are both non-zero becomes
    // value x SrcDam / 128 (truncated) + the element (FUN_004e72d0, with `with_element`). The wielded
    // one over the other as two_values does (0x4e9afd..0x4e9b3f).
    const auto hands_line = [&](bool with_element, const auto& part) {
        line.min = line.max = line.damage_colour = 0;
        if (with_element) element_text();
        const AttackLine element = line;
        AttackLine first, second;
        first.damage_colour = second.damage_colour = element.damage_colour;
        if (unit.dual_class) {
            if (!unit.both_hands) part(fighter, unit.thrown, first);
            else {
                if (unit.off_hand.fighter) part(*unit.off_hand.fighter, unit.off_hand.thrown, second);
                if (unit.main_hand.fighter) part(*unit.main_hand.fighter, unit.main_hand.thrown, first);
            }
        }
        for (AttackLine* value : { &first, &second })
            if (value->min != 0 && value->max != 0) {
                value->min = value->min * skill.srcdam_raw / 128 + element.min;
                value->max = value->max * skill.srcdam_raw / 128 + element.max;
            }
        line.min = second.min; line.max = second.max; line.damage_colour = second.damage_colour;
        two_values(first);
    };
    // FUN_004e9610: 7's weapon part on one hand (FUN_004e86f0 asks the skill's SrcDam, 128 on every
    // 1.14d row that comes here: Attack, Whirlwind, Double Swing, Frenzy).
    const auto hand_weapon = [&](const Fighter& hand, const PanelUnit::Thrown&, AttackLine& out) {
        weapon_of(hand, calc_of(skill.ddam_calc1), calc_of(skill.ddam_calc2), out);
        out.damage_colour = state_colour(kPanelDamage, out.damage_colour);
    };
    if ((skill.descdam == 1 || skill.descdam == 19 || skill.descdam == 20) && unit.dual_class) {   // FUN_004ea170 / FUN_004ea310 / FUN_004ea240
        line.damage = true;
        hands_line(skill.descdam != 20, hand_weapon);
    } else if (skill.descdam == 19) {                         // FUN_004ea310 without two hands: FUN_004e9610 alone
        line.damage = true;
        hand_weapon(fighter, unit.thrown, line);
    } else if (skill.descdam == 2) {                          // FUN_004ea450 (Kick)
        // MinDam (+0x1a8) << (HitShift - 8) (SHL by CL: the count's low 5 bits), + FUN_00625500's stat
        // 137 (0x89) on both ends, white.
        line.damage = true;
        line.min = line.max = (skill.mindam << ((skill.hitshift - 8) & 31)) + unit.base_kick;
    } else if (skill.descdam == 3) {                          // FUN_004ea990 (Throw)
        // FUN_004ea4a0 on the wielded weapon (white before its elements), x SrcDam / 128 truncated, then
        // the element (0x4eaa07) and its colour.
        line.damage = true;
        throw_line(fighter, unit.thrown, 0, line);
        line.min = line.min * skill.srcdam_raw / 128;
        line.max = line.max * skill.srcdam_raw / 128;
        element_text();
    } else if (skill.descdam == 4) {                          // FUN_004eaa30 (Left Hand Throw)
        // The other hand's weapon (FUN_004e9260) through FUN_004ea4a0, no SrcDam or element; nothing
        // drawn without one.
        if (unit.dual_class && unit.off_hand.fighter) {
            line.damage = true;
            throw_line(*unit.off_hand.fighter, unit.off_hand.thrown, 0, line);
        }
    } else if (skill.descdam == 13) {                         // FUN_004eb240 (Double Throw)
        line.damage = true;
        const int extra = calc_of(skill.calc[0]);
        hands_line(true, [&](const Fighter& hand, const PanelUnit::Thrown& thrown, AttackLine& out) { throw_line(hand, thrown, extra, out); });
    } else if (skill.descdam == 1 || skill.descdam == 7 || skill.descdam == 18 || skill.descdam == 20) {   // 18: FUN_004ec040 forwards
        // FUN_004ea010: a SrcDam other than 128 takes MulDiv(end, SrcDam, 128) of the weapon part before
        // the skill's own (0x4ea0cf..0x4ea0f9; Strafe's 96).
        line.damage = true;
        weapon(calc_of(skill.ddam_calc1), calc_of(skill.ddam_calc2));
        line.damage_colour = state_colour(kPanelDamage, line.damage_colour);
        if (skill.srcdam_raw != 128) {
            line.min = mul_div(line.min, skill.srcdam_raw, 128);
            line.max = mul_div(line.max, skill.srcdam_raw, 128);
        }
        own_damage(1);
    } else if (skill.descdam == 5 || skill.descdam == 24) {   // FUN_004ead60, FUN_004eae70: the same sum in another order
        line.damage = true;
        line.damage_colour = etype_colour;
        weapon_share();
        own_damage(skill.etype == 3 ? elem_length(skill_tables, skill, env, lvl) : 1);   // poison x ELen (FUN_00644f20), 0 too
    } else if (skill.descdam == 9) {                          // FUN_004eb390 (Blaze, Fire Wall, Firestorm)
        line.damage = true;
        const int shift = skill.hitshift & 31;
        line.min = ((skill.mindam << shift) + elem_damage(skill_tables, skill, env, lvl, false, 0, true)) * 75 >> 8;
        line.max = ((skill.maxdam << shift) + elem_damage(skill_tables, skill, env, lvl, true, 0, true)) * 75 >> 8;
        line.damage_colour = etype_colour;
        weapon_share();
    } else if (skill.descdam == 8) {                          // FUN_004eb290 (Inferno, Arctic Blast, Inferno Sentry)
        line.damage = true;
        const int scale = calc_of(skill.ddam_calc1), over = calc_of(skill.ddam_calc2);
        const int times = scale != 0 ? scale : 1, per = over != 0 ? over : 1;
        line.min = elem_damage(skill_tables, skill, env, lvl, false, 0, true) * times * 25 / per >> 8;
        line.max = elem_damage(skill_tables, skill, env, lvl, true, 0, true) * times * 25 / per >> 8;
        line.damage_colour = etype_colour;
    } else if (skill.descdam == 6) {                          // FUN_004e9d20 (Exploding, Immolation, Freezing Arrow)
        // The weapon's SrcDam share (FUN_004e9660, white before its elements and damblue / damred) over
        // the skill's own physical and element >> 8 (no poison length), with the unit's own stats of that
        // element on top (FUN_004e8d90 at 0x4e9dd9): fire 48 / 49, lightning 50 / 51, magic 52 / 53, cold
        // 54 / 55, poison 57 / 58 x its length >> 8 (stat 101, else 59 / stat 326 held to at least 1,
        // 0 or 1 taken as 1), in EType's colour.
        line.damage = true;
        weapon_share();
        const AttackLine upper = line;
        line.min = (skill_phys(skill_tables, skill, env, lvl, false) >> 8) + (elem_damage(skill_tables, skill, env, lvl, false, 0, true) >> 8);
        line.max = (skill_phys(skill_tables, skill, env, lvl, true) >> 8) + (elem_damage(skill_tables, skill, env, lvl, true, 0, true) >> 8);
        gear_element(line.min, line.max);
        line.damage_colour = etype_colour;
        two_values(upper);
    } else if (skill.descdam == 21 && unit.thrown.held) {    // FUN_004ea790 (Lightning Bolt)
        // The throw (a throwing potion too: no tpot test here), the gear's damage of the skill's element
        // (0x4ea91b), max at least min, x SrcDam / 128 (MulDiv), then the element and its colour.
        line.damage = true;
        int low = 0, high = 0;
        throw_base(low, high);
        gear_element(low, high);
        high = std::max(high, low);
        line.min = mul_div(low, skill.srcdam_raw, 128);
        line.max = mul_div(high, skill.srcdam_raw, 128);
        element_text();
    } else if (skill.descdam == 22) {                         // FUN_004eaaa0 (Poison / Plague Javelin, Lightning Fury)
        // FUN_004ea4a0's throw (0 with nothing throwable; a throwing potion's missile isn't here), its
        // elements from 0 (FUN_004e89a0: clamped, coloured, damblue / damred) on top with max at least
        // min, x SrcDam / 128 (MulDiv), over the skill's element (FUN_004e72d0).
        line.damage = true;
        throw_line(fighter, unit.thrown, 0, line);
        line.min = mul_div(line.min, skill.srcdam_raw, 128);
        line.max = mul_div(line.max, skill.srcdam_raw, 128);
        const AttackLine upper = line;
        line.min = line.max = line.damage_colour = 0;
        element_text();
        two_values(upper);
    } else if (skill.descdam == 14) {                         // FUN_004eb940 (Hunger)
        // FUN_004e86f0's weapon part with no ddam calcs, each end + end x Param5 / 100 (Skills +0x158, read
        // through the data tables: Hunger's -75; IMUL by 0x51eb851f, truncated), then FUN_004e89a0's
        // elements, clamp and damblue / damred: one value.
        line.damage = true;
        weapon_base(fighter, 0, 0, line);
        line.min += skill.par[4] * line.min / 100;
        line.max += skill.par[4] * line.max / 100;
        elements_of(fighter, line);
        line.damage_colour = state_colour(kPanelDamage, line.damage_colour);
    } else if (skill.descdam == 15) {                         // FUN_004eba30 (Dragon Talon, Dragon Flight)
        // The skill's % is ln12 (FUN_004e6ca0: Param1 + Param2 x (lvl - 1)) + the charge-ups' share
        // (FUN_004e6ff0), colour 3 when not 0. The kick (FUN_00646280 from 0: stat 137 and the boots, its
        // % on top: the Fighter's kick_lo / kick_hi / kick_pct) + MulDiv(kick, both %s, 100), + MinDam /
        // MaxDam >> 8 (FUN_00647bc0 / FUN_00647d00) + MulDiv(them, the skill's %, 100) (0x4ebab7..0x4ebb00),
        // then the charge-ups' adds (FUN_004e7120); one value, no damblue / damred.
        line.damage = true;
        const int pct = charge_share + calc_ln(skill.par[0], skill.par[1], lvl);
        const int kick_pct = pct + fighter.kick_pct;
        const int own_low = skill_phys(skill_tables, skill, env, lvl, false) >> 8, own_high = skill_phys(skill_tables, skill, env, lvl, true) >> 8;
        line.min = fighter.kick_lo + mul_div(fighter.kick_lo, kick_pct, 100) + own_low + mul_div(own_low, pct, 100);
        line.max = fighter.kick_hi + mul_div(fighter.kick_hi, kick_pct, 100) + own_high + mul_div(own_high, pct, 100);
        line.damage_colour = pct != 0 ? 3 : 0;
        charge_adds(line);
    } else if (skill.descdam == 16) {                         // FUN_004ebb50 (Dragon Tail)
        // EType's colour (FUN_004e6fb0); 15's sum with the charge-ups' share alone as the skill's % (no
        // ln12), MinDam..MaxDam with level arg 0; each end + MulDiv(end, calc1, 100)
        // (FUN_00646ca0 on +0x138: 0x4ebc2f..0x4ebc57); then, the hands' weapons' stats off (FUN_00627910, unit.kick),
        // FUN_004e89a0's elements, clamp and damblue / damred: one value.
        line.damage = true;
        const Fighter& bare = unit.kick ? *unit.kick : fighter;
        const int own_low = skill_phys(skill_tables, skill, env, lvl, false) >> 8, own_high = skill_phys(skill_tables, skill, env, lvl, true) >> 8;
        line.min = fighter.kick_lo + mul_div(fighter.kick_lo, fighter.kick_pct + charge_share, 100) + own_low + mul_div(own_low, charge_share, 100);
        line.max = fighter.kick_hi + mul_div(fighter.kick_hi, fighter.kick_pct + charge_share, 100) + own_high + mul_div(own_high, charge_share, 100);
        const int more = calc_of(skill.calc[0]);
        line.min += mul_div(line.min, more, 100);
        line.max += mul_div(line.max, more, 100);
        line.damage_colour = etype_colour;
        elements_of(bare, line);
        line.damage_colour = state_colour(kPanelDamage, line.damage_colour);
    } else if (skill.descdam == 17 || skill.descdam == 23) {   // FUN_004ebd50 (Charged / Lightning Strike), FUN_004eaf90 (Rabies)
        // The weapon's with ddam calc1 / calc2 (FUN_004e86f0, FUN_004e89a0, as 7's but no SrcDam scale:
        // both push share 0x80, 0x4ebdbc / 0x4eafb5), then the element (0x4ebe07; 23's 0x4eb009: poison x
        // ELen); the weapon 0-0 draws the element (0x4ebe2e), the element 0-0 the weapon (0x4ebe5b).
        // 23 pushes no ddam calcs (0 at 0x4eafbb, EAX 0).
        line.damage = true;
        const bool calcs = skill.descdam == 17;
        weapon(calcs ? calc_of(skill.ddam_calc1) : 0, calcs ? calc_of(skill.ddam_calc2) : 0);
        line.damage_colour = state_colour(kPanelDamage, line.damage_colour);
        const AttackLine upper = line;
        line.min = line.max = line.damage_colour = 0;
        element_text();
        two_values(upper);
    } else if (skill.descdam == 10 && unit.shield.held) {    // FUN_004eb460 (Smite)
        // The shield's mindam / maxdam (+0xfe / +0xff), + Holy Shield's own (skill 0x75 at its level,
        // FUN_00647bc0 / FUN_00647d00 >> 8) while state 0x65 is on; the % is Param3 + (lvl - 1) x Param4
        // (FUN_004cc7c0), + str x StrBonus / 100 + dex x DexBonus / 100 + damagepercent, at least -90.
        // Each end is end + (end x % + stat) / 100, the stat 18 on the min and 17 on the max
        // (0x4eb5e3..0x4eb5ec): added to the product, not to the % (bugs.md). damblue / damred colour it.
        constexpr int kHolyShield = 0x75;
        line.damage = true;
        int low = unit.shield.min, high = unit.shield.max;
        if (const auto* holy = unit.holy_shield > 0 ? skill_tables.get(kHolyShield) : nullptr) {
            low += skill_phys(skill_tables, *holy, env, unit.holy_shield, false) >> 8;
            high += skill_phys(skill_tables, *holy, env, unit.holy_shield, true) >> 8;
        }
        int pct = lvl < 1 ? 0 : skill.par[2] + (lvl - 1) * skill.par[3];
        if (unit.shield.str_bonus != 0) pct += unit.str * unit.shield.str_bonus / 100;
        if (unit.shield.dex_bonus != 0) pct += unit.dex * unit.shield.dex_bonus / 100;
        pct = std::max(pct + stat(d2d::d2s::kDamagePercent), -90);
        line.min = low + (pct * low + fighter.unit_min_pct) / 100;               // the unit's 18 / 17 (op 13 keeps the weapon's own)
        line.max = high + (pct * high + fighter.unit_max_pct) / 100;
        line.damage_colour = state_colour(kPanelDamage, 0);
    } else if (skill.descdam == 11) {                         // FUN_004eb640 (Vengeance)
        // EType's colour, the weapon's share (FUN_004e9660), then for calc1 / calc2 / calc3 (fire, cold,
        // lightning %) with their mastery (329 / 331 / 330: MulDiv(pct, mastery, 100) on top) MulDiv(stat
        // 21 / 22, pct, 100) on each end; 21 at least 1, 22 at least 2 and 21 (0x4eb6db..0x4eb6f6).
        // White turns blue (0x4eb80f).
        line.damage = true;
        line.damage_colour = etype_colour;
        weapon_share();
        const int low = std::max(fighter.stat_lo, 1), high = std::max({ fighter.stat_hi, 2, low });
        constexpr std::array<int, 3> kMastery{ d2d::d2s::kPassiveFireMastery, d2d::d2s::kPassiveColdMastery, d2d::d2s::kPassiveLightningMastery };
        for (std::size_t k = 0; k < kMastery.size(); ++k) {
            int pct = calc_of(skill.calc[k]);
            if (const int mastery = pct != 0 && env.stat ? env.stat(kMastery[k]) : 0; mastery != 0) pct += mul_div(pct, mastery, 100);
            line.min += mul_div(low, pct, 100);
            line.max += mul_div(high, pct, 100);
        }
        if (line.damage_colour == 0) line.damage_colour = 3;
    } else if (skill.descdam == 12) {                         // FUN_004eb830 (Blessed Hammer)
        // FUN_004e72d0, then the share: FUN_006461d0 in an expansion game (0x4eb87c), stat 25 at least
        // -90 in a classic one (0x4eb8d0); each end + end x share / 100, truncated.
        line.damage = true;
        element_text();
        const int share = unit.expansion ? unit.concentration : std::max(env.stat ? env.stat(d2d::d2s::kDamagePercent) : 0, -90);
        line.min += line.min * share / 100;
        line.max += line.max * share / 100;
    }
    // A finisher's (flag +4 & 8) stat 325 joins the % in FUN_004e8ec0 and FUN_004e9040 (colour 3); FUN_004e9160's
    // throw takes none.
    const int progressive = skill.finishing && skill.descatt != 3 ? unit.progressive_tohit : 0;
    const int tohit = skill_tohit(skill_tables, skill, env, lvl) + progressive;
    // 0x4eda80: the hand's skill by its descatt, 0 with none.
    const auto rating = [](const Fighter& hand, int pct) { return int(std::int64_t(hand.ar_base) * pct / 100 + hand.ar_base); };
    // FUN_004e8ec0 on one hand: its rating with its weapon's mastery (342, FUN_00645830 flag 0), 0 for a
    // throwing potion (type 0x26, FUN_0062b400).
    const auto weapon_rating = [&](const Fighter& hand, const PanelUnit::Thrown& thrown) { return thrown.potion ? 0 : rating(hand, hand.ar_pct + tohit); };
    if (skill.descatt == 1) {
        // 0x4e9000: FUN_004e8ec0 on the wielded weapon, its mastery in (the bows, Bash, Jab, Whirlwind).
        line.attack_rating = weapon_rating(fighter, unit.thrown);
    } else if (skill.descatt == 5) {
        // FUN_004e9040 (the Assassin's kicks): FUN_00622560 with the wielded weapon's stats off
        // (FUN_00627910 at 0x4e9091), stat 119 after they're back on (0x4e90cb), no mastery.
        line.attack_rating = rating(Fighter{ .ar_base = fighter.ar_base_bare }, fighter.ar_pct - mastery_tohit + tohit);
    } else if (skill.descatt == 2) {
        // FUN_004e9510: a two-handed class's through FUN_004e93a0 (callback 0x4e8fe0), the wielded one's
        // first; else FUN_004e8ec0 on the unit.
        if (unit.dual_class && unit.both_hands) {
            if (unit.off_hand.fighter) line.attack_rating2 = weapon_rating(*unit.off_hand.fighter, unit.off_hand.thrown);
            if (unit.main_hand.fighter) line.attack_rating = weapon_rating(*unit.main_hand.fighter, unit.main_hand.thrown);
        } else {
            line.attack_rating = weapon_rating(fighter, unit.thrown);
        }
    // 0x4e9590: the descatt entry.
    } else if (skill.descatt == 3) {
        // FUN_004e9160: the throw mastery's to-hit (FUN_00645830 flag 0 under state throwingmastery) for the
        // melee one; 0 for a throwing potion.
        line.attack_rating = unit.thrown.potion ? 0 : rating(fighter, fighter.ar_pct - mastery_tohit + unit.thrown.tohit + tohit - progressive);
    } else if (skill.descatt == 4) {
        // FUN_004e95c0: FUN_004e93a0's second value moved to the first (0x4e95ed..0x4e95ff).
        if (unit.dual_class && unit.both_hands && unit.off_hand.fighter) line.attack_rating = weapon_rating(*unit.off_hand.fighter, unit.off_hand.thrown);
    }
    if (progressive != 0) line.ar_colour = 3;
    line.ar_colour = state_colour(kPanelAttack, line.ar_colour);
    if (line.attack_rating2 != 0) line.ar_colour2 = line.ar_colour;
    return line;
}

// One operand (FUN_00646460, codes in skillcalc.txt order).
// dm12 / dm34 / dm56 are its calls at 0x6464be / 0x6464e0 / 0x646502: FUN_00645b70,
// FUN_00645bc0 and FUN_00645c10, each 0 for a level under 1, else FUN_00645b20 (calc_dm)
// on Param1/2 (+0x148), Param3/4 (+0x150) and Param5/6 (+0x158).
// The missile operands (m1en.., 26..37, 43..48) go to env.desc_missile.

// skpt (+0x170, the skill points calc) reads 0: no 1.14d calc (Skills.txt,
// Missiles.txt) names it.
int calc_operand(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, int code, int depth) {
    const auto& params = skill.par;
    switch (code) {
        case 0: return calc_ln(params[0], params[1], lvl);  case 1: return calc_dm(params[0], params[1], lvl);
        case 2: return calc_ln(params[2], params[3], lvl);  case 3: return calc_dm(params[2], params[3], lvl);
        case 4: return calc_ln(params[4], params[5], lvl);  case 5: return calc_dm(params[4], params[5], lvl);
        case 6: return calc_ln(params[6], params[7], lvl);  case 7: return calc_dm(params[6], params[7], lvl);   // 0x643580
        case 8: case 9: case 10: case 11: case 12: case 13: case 14: case 15: return params[std::size_t(code - 8)];
        case 16: return lvl;
        case 17: return elem_damage(skill_tables, skill, env, lvl, false, depth) >> 8;          // edmn
        case 18: return elem_damage(skill_tables, skill, env, lvl, true, depth) >> 8;           // edmx
        case 19: return elem_length(skill_tables, skill, env, lvl, depth);                      // edln
        case 20: return skill_tohit(skill_tables, skill, env, lvl, depth);                      // toht
        case 21: return mana_cost(skill, lvl) >> 8;                                  // mana
        case 22: return lvl < 1 ? 0 : (((skill.mana + skill.lvlmana * (lvl - 1)) * 25 / 2) << (skill.manashift & 31)) >> 8;   // mps
        case 23: case 24: case 25: {                                             // math / madm / macr
            for (std::size_t k = 0; k < 5; ++k) {   // 0x647e00
                const int stat = skill.passive_stat[k], want = 0x156 + (code - 23);
                if (stat == want || stat == want + 3) return eval_calc(skill_tables, skill.passive_calc[k], env, skill.id, lvl, depth + 1);
            }
            return 0;
        }
        case 26: case 27: case 28: case 29: case 30: case 31: case 32: case 33: case 34: case 35: case 36: case 37:
        case 43: case 44: case 45: case 46: case 47: case 48:
            return env.desc_missile ? env.desc_missile(skill, code, lvl) : 0;
        case 49: return elem_damage(skill_tables, skill, env, lvl, false, depth, true) >> 8;    // enma (FUN_00644d50 flag 1)
        case 50: return elem_damage(skill_tables, skill, env, lvl, true, depth, true) >> 8;     // exma
        case 51: return elem_length(skill_tables, skill, env, lvl, depth);                      // edma (FUN_00644f20 flag 1)
        case 52: return elem_damage(skill_tables, skill, env, lvl, false, depth, true);         // enms
        case 53: return elem_damage(skill_tables, skill, env, lvl, true, depth, true);          // exms
        case 38: return elem_damage(skill_tables, skill, env, lvl, false, depth);               // edns
        case 39: return elem_damage(skill_tables, skill, env, lvl, true, depth);                // edxs
        case 40: return env.clvl;                                                // ulvl
        case 41: return env.base_level ? env.base_level(skill.id) : lvl;             // blvl
        case 42: return lvl < 1 ? 0 : (skill.mana + skill.lvlmana * (lvl - 1)) << (skill.manashift & 31);   // usmc
        case 54: return eval_calc(skill_tables, skill.auralen, env, skill.id, lvl, depth + 1);      // len
        case 59: return eval_calc(skill_tables, skill.aurarange, env, skill.id, lvl, depth + 1);    // rng
        case 71: return eval_calc(skill_tables, skill.petmax, env, skill.id, lvl, depth + 1);       // pets
        case 55: case 56: case 57: case 58: return eval_calc(skill_tables, skill.calc[std::size_t(code - 55)], env, skill.id, lvl, depth + 1);
        case 60: case 61: case 62: case 63: case 64: case 65:
            return eval_calc(skill_tables, skill.aura_calc[std::size_t(code - 60)], env, skill.id, lvl, depth + 1);
        case 66: case 67: case 68: case 69: case 70:
            return eval_calc(skill_tables, skill.passive_calc[std::size_t(code - 66)], env, skill.id, lvl, depth + 1);
        default: return 0;
    }
}

// Every skill with a passivestate (+0x94, FUN_00646d60 0x646d9c..0x646db8) the player has
// a level in (env.level > 0), up to the first empty passivestat (0x646e70..0x646ed5).
// Skills without a passivestate (Holy Fire / Freeze / Shock, Fanaticism, Cloak of Shadows,
// Blade Sentinel, Fade, and summoners) never grant passive stats here: their passivestats
// are written only when active (FUN_005cf010 / FUN_005cf3a0 / FUN_005d0920 / FUN_005d6630 /
// FUN_005c4470). When a skill also has an aurastate (+0x80) that is currently active on the
// unit (Resist Fire / Cold / Lightning, Blessed Aim), FUN_00646d60 (0x646dd4..0x646e19)
// removes its passivestate so the two do not stack.
std::vector<PassiveStat> passive_stats(const SkillTables& skill_tables, const CalcEnv& env,
                                       const std::function<bool(std::string_view)>& has_state) {
    std::vector<PassiveStat> out;
    for (const auto& skill : skill_tables.rows) {
        if (skill.id < 0 || skill.passive_state.empty() || skill.passive_stat[0] < 0 || !env.level) continue;   // 0x643690
        if (!skill.aurastate.empty() && has_state && has_state(skill.aurastate)) continue;
        const int lvl = env.level(skill.id);
        if (lvl < 1) continue;
        for (std::size_t k = 0; k < 5 && skill.passive_stat[k] >= 0; ++k)
            out.push_back({ skill.passive_stat[k], eval_calc(skill_tables, skill.passive_calc[k], env, skill.id, lvl, 0), skill.passive_itype });
    }
    return out;
}

// FUN_005c4430 (Raise's do FUN_005c4b00 at 0x5c4c7a, after the level and
// before the gear): by the pet's class FUN_005c4300 (a skeleton) or
// FUN_005c43d0 (a mage). The row index is 1, or with the owner in state 0x61
// (skel_mastery) that state list's stat 0x15f (FUN_00625d00); d2d_pet_variant
// (FUN_005c4180) clamps it to 10 and copies the row of 0x741940 (nine bytes,
// read from game.exe) into the pet's monster data +4..+8, +0xc, +0xd; a
// skeleton's shield roll (above level 2: the owner's seed % 100 < Param1, the
// skill row +0x148) copies one more byte to +0xb and a skeleton its last to
// +9; a mage steps the owner's seed and puts `low & 3` at +0xf and +0x10.
RaisedLook raised_look(std::array<std::uint8_t, 16> look, bool mage, int mastery, int skill_level, int par1, Rng& owner_seed) {
    static constexpr std::array<std::array<std::uint8_t, 9>, 11> kLookRows{ {
        { 0, 0, 0, 0, 0, 0, 0, 0, 0 }, { 0, 0, 0, 0, 0, 0, 0, 0, 0 }, { 0, 1, 0, 0, 0, 0, 0, 0, 1 }, { 0, 1, 0, 0, 0, 0, 0, 1, 1 },
        { 1, 1, 0, 0, 0, 0, 1, 1, 2 }, { 1, 1, 0, 0, 0, 0, 1, 1, 2 }, { 1, 1, 1, 0, 0, 1, 1, 1, 3 }, { 2, 2, 1, 0, 0, 1, 1, 1, 3 },
        { 2, 2, 1, 0, 0, 1, 1, 2, 4 }, { 2, 3, 1, 0, 0, 1, 2, 2, 4 }, { 2, 3, 1, 0, 0, 1, 2, 2, 4 } } };
    const auto& row = kLookRows[std::size_t(std::clamp(mastery > 0 ? mastery : 1, 0, 10))];
    bool shield = false;
    if (!mage && skill_level > 2) shield = owner_seed.next() % 100 < std::uint32_t(std::max(par1, 0));
    RaisedLook out{ look, 0 };
    // data +4 is layer 0: HD, TR, LG, RA, LA, RH (+9), LH, SH (+0xb), S1 (+0xc), S2, S3, S4 (+0xf), S5.
    out.look[0] = row[0]; out.look[1] = row[2]; out.look[8] = row[3]; out.look[9] = row[4];
    out.look[2] = row[5]; out.look[3] = row[6]; out.look[4] = row[7];
    if (shield) out.look[7] = row[1];
    if (!mage) {
        out.look[5] = row[8];
        return out;
    }
    out.element = int(owner_seed.next() & 3);
    out.look[11] = out.look[12] = std::uint8_t(out.element);
    return out;
}

SummonStats summon_stats(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl) {
    SummonStats out;
    for (std::size_t k = 0; k < 5; ++k)
        if (skill.passive_stat[k] >= 0) out.passive[skill.passive_stat[k]] += eval_calc(skill_tables, skill.passive_calc[k], env, skill.id, lvl);
    for (std::size_t k = 0; k < 6; ++k)
        if (skill.aurastat[k] >= 0) out.aura[skill.aurastat[k]] += eval_calc(skill_tables, skill.aura_calc[k], env, skill.id, lvl);
    return out;
}

// Its max life in 256ths (0x5c4752..0x5c4821): the max with its passives in
// (FUN_00625d10) and calc1 % (`pct`) of it, set as stats 7 and 6; the percent
// is MulDiv (FUN_00483360) inlined, so its 32-bit product wraps as rules::mul_div
// says (bugs.md 123), and so does the sum.
int summon_life(int max_fine, int pct) {
    return int(std::uint32_t(max_fine) + std::uint32_t(mul_div(max_fine, pct, 100)));
}

// FUN_005d6cf0, a Shadow's: Param1 % of its rolled life for each level past the first.
int shadow_life(int max_fine, int param1, int lvl) { return lvl > 1 ? summon_life(max_fine, (lvl - 1) * param1) : max_fine; }

// Its skills (FUN_0056deb0): sumskill k at sumsk calc k, the ones at level 1
// or more, in order, as (skill id, level). A name is looked up as written,
// then ignoring case.
std::vector<std::pair<int, int>> summon_skill_levels(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl) {
    std::vector<std::pair<int, int>> out;
    const auto named = [&](const std::string& name) -> const Skill* {
        if (name.empty()) return nullptr;
        if (const auto found = skill_tables.by_name.find(name); found != skill_tables.by_name.end()) return skill_tables.get(found->second);
        for (const auto& [skill_name, id] : skill_tables.by_name)
            if (std::ranges::equal(skill_name, name, [](char left, char right) { return std::tolower(std::uint8_t(left)) == std::tolower(std::uint8_t(right)); }))
                return skill_tables.get(id);
        return nullptr;
    };
    for (std::size_t k = 0; k < 5; ++k)
        if (const auto* given = named(skill.sumskill[k]))
            if (const int given_level = eval_calc(skill_tables, skill.sumsk_calc[k], env, skill.id, lvl); given_level >= 1) out.emplace_back(given->id, given_level);
    return out;
}

std::vector<std::pair<int, int>> summon_resist(int value, int absorb_fire, int absorb_light, int absorb_cold) {
    std::vector<std::pair<int, int>> out;
    if (value == 0) return out;
    if (absorb_fire <= 0) out.emplace_back(d2d::d2s::kFireResist, value);
    if (absorb_light <= 0) out.emplace_back(d2d::d2s::kLightningResist, value);
    if (absorb_cold <= 0) out.emplace_back(d2d::d2s::kColdResist, value);
    out.emplace_back(d2d::d2s::kPoisonResist, value);
    return out;
}

namespace {

// stat(id, suffix), a skill's calc's (FUN_00643770) and an item's (FUN_00627bb0) alike: stat 0x13 the
// attack rating (FUN_00622560); suffix 1 (a skill's .base, an item's .accr) the unit's stat list's own
// array (FUN_006253b0 -> FUN_00624ed0: +0x24); else the whole (FUN_00625500 / FUN_00625480 ->
// FUN_00624f60: +0x48 on an extended list). An id past ItemStatCost's rows is 0 (the caller's lookup).
int calc_stat(const CalcEnv& env, int stat, int suffix) {
    constexpr int kToHitStat = 0x13;
    if (stat == kToHitStat) return env.attack_rating ? env.attack_rating() : 0;
    if (suffix == 1) return env.base_stat ? env.base_stat(stat) : 0;
    return env.stat ? env.stat(stat) : 0;
}

// The VM (FUN_006c0bc0) over a compiled calc. With no skill row (an item's
// calc, FUN_00627c20) every operand is 0 (LAB_00627b40).
int run_calc(const SkillTables& skill_tables, const Calc& calc, const CalcEnv& env, const Skill* skill_row, int skill, int lvl, int depth) {
    if (calc.empty() || depth > 8) return 0;
    std::vector<int> stack;
    stack.reserve(calc.code.size());
    // 0x6c0b80, 0x6c0ba0: push, pop.
    auto pop = [&] { if (stack.empty()) return 0; const int value = stack.back(); stack.pop_back(); return value; };
    for (const auto& instruction : calc.code) {
        switch (instruction.opcode) {
            case Calc::Const: stack.push_back(instruction.operand1); break;
            case Calc::Operand: stack.push_back(skill_row ? calc_operand(skill_tables, *skill_row, env, lvl, instruction.operand1, depth) : 0); break;
            case Calc::Call: {                         // the function table at 0x745774
                // FUN_006c0bc0 (0x6c0d0c..0x6c0d25): an out-of-range function id pushes 0 without popping.
                const int func = instruction.operand1;
                const bool known = skill_row ? (func >= kCalcMin && func <= kCalcSkillLevel)
                                             : (func == kCalcMin || func == kCalcMax || func == kCalcRand || func == kCalcStat);
                if (!known) {
                    stack.push_back(0);
                    break;
                }
                const int third = func == kCalcSkillLevel ? pop() : 0;
                const int right = pop(), left = pop();
                switch (func) {
                    case kCalcMin: stack.push_back(std::min(left, right)); break;
                    case kCalcMax: stack.push_back(std::max(left, right)); break;
                    // 0x627b70, 0x643700, 0x64b720: rand(a, b), the items', skills' and missiles'.
                    case kCalcRand: stack.push_back(env.rng ? env.rng->range(left, right) : left); break;
                    // 0x646c00, 0x64b760: skill(id, operand), the skills' and missiles'.
                    case kCalcSkill: {                 // skill(id, operand): that skill's operand at the unit's level in it
                        const Skill* other = skill_tables.get(left);
                        const int level = right == 41 ? (env.base_level ? env.base_level(left) : 0) : env.level ? env.level(left) : 0;
                        stack.push_back(other && right != 41 ? calc_operand(skill_tables, *other, env, level, right, depth + 1) : level);
                        break;
                    }
                    case kCalcStat: stack.push_back(calc_stat(env, left, right)); break;
                    case kCalcMissile: stack.push_back(env.missile ? env.missile(skill, left, right, lvl) : 0); break;
                    case kCalcSkillLevel: {            // sklvl(id, at, operand), FUN_00646c60: that skill's operand at this one's `at`
                        const Skill* other = skill_tables.get(left);
                        const int level = skill_row ? calc_operand(skill_tables, *skill_row, env, lvl, right, depth + 1) : 0;
                        stack.push_back(other ? calc_operand(skill_tables, *other, env, level, third, depth + 1) : 0);
                        break;
                    }
                    default: stack.push_back(0); break;
                }
                break;
            }
            case Calc::Neg: stack.push_back(int(0u - std::uint32_t(pop()))); break;
            case Calc::Cond: { const int if_false = pop(), if_true = pop(), condition = pop(); stack.push_back(condition ? if_true : if_false); break; }
            default: {
                const int right = pop(), left = pop();
                const auto left_bits = std::uint32_t(left), right_bits = std::uint32_t(right);
                switch (instruction.opcode) {
                    case Calc::Add: stack.push_back(int(left_bits + right_bits)); break;
                    case Calc::Sub: stack.push_back(int(left_bits - right_bits)); break;
                    case Calc::Mul: stack.push_back(int(left_bits * right_bits)); break;
                    case Calc::Div: stack.push_back(right ? left / right : 0); break;
                    case Calc::Pow: {                  // 1 for a power below 1, else repeated multiplies
                        std::uint32_t power = 1;
                        for (int step = 0; step < right; ++step) power *= left_bits;
                        stack.push_back(int(power));
                        break;
                    }
                    case Calc::Lt: stack.push_back(left < right); break;
                    case Calc::Gt: stack.push_back(left > right); break;
                    case Calc::Le: stack.push_back(left <= right); break;
                    case Calc::Ge: stack.push_back(left >= right); break;
                    case Calc::Eq: stack.push_back(left == right); break;
                    case Calc::Ne: stack.push_back(left != right); break;
                    default: stack.push_back(0); break;
                }
            }
        }
    }
    return stack.empty() ? 0 : stack.back();
}

}  // namespace

int eval_calc(const SkillTables& skill_tables, const Calc& calc, const CalcEnv& env, int skill, int lvl, int depth) {
    const Skill* skill_row = skill_tables.get(skill);
    return skill_row ? run_calc(skill_tables, calc, env, skill_row, skill, lvl, depth) : 0;
}

// FUN_00627c20 runs the calc with LAB_00627b40 (every operand 0) and the
// functions at 0x74463c: min, max, rand (lo, plus FUN_0045c3e0 of hi - lo
// + 1 on the unit's seed when hi is above lo) and stat (calc_stat). A
// misc.txt calc has no skill.
int eval_item_calc(const SkillTables& skill_tables, const Calc& calc, const CalcEnv& env) {
    return run_calc(skill_tables, calc, env, nullptr, -1, 0, 0);
}

// Frames between Whirlwind's hits (FUN_005d9320) by the weapon's attack
// length in frames (FUN_0062a710): under 12 → 4, 15 → 6, 18 → 8, 20 → 10,
// 23 → 12, then 14, and 16 past 25; 10 bare-handed.
int whirlwind_gap(int attack_frames) {
    const int frames = attack_frames;
    return frames < 12 ? 4 : frames < 15 ? 6 : frames < 18 ? 8 : frames < 20 ? 10 : frames < 23 ? 12 : frames > 25 ? 16 : 14;
}

ChargeBonus charge_bonus(const SkillTables& skill_tables, const Skill& skill, const CalcEnv& env, int lvl, int charges) {
    ChargeBonus bonus;
    if (lvl < 1 || charges < 1) return bonus;
    charges = std::min(charges, 3);
    for (std::size_t k = 0; k < skill.aurastat.size(); ++k)
        if (skill.aurastat[k] == 325) bonus.ar_pct += eval_calc(skill_tables, skill.aura_calc[k], env, skill.id, lvl) * charges;
    switch (skill.prgdam) {
        case 1: bonus.ed_pct = eval_calc(skill_tables, skill.calc[0], env, skill.id, lvl) * charges; break;
        case 2: {
            const int steal = calc_ln(skill.par[0], skill.par[1], lvl) * (charges == 3 ? 2 : 1);
            bonus.life_steal = steal;
            bonus.mana_steal = charges >= 2 ? steal : 0;
            break;
        }
        case 4:
            bonus.etype = skill.etype;
            bonus.elem_lo = elem_damage(skill_tables, skill, env, lvl, false) >> 8;
            bonus.elem_hi = elem_damage(skill_tables, skill, env, lvl, true) >> 8;
            bonus.elem_len = elem_length(skill_tables, skill, env, lvl);
            if (skill.etype == 2 && charges == 3 && skill.par[4] != 0) bonus.freeze_len = bonus.elem_len / skill.par[4];
            bonus.conv_pct = std::max(eval_calc(skill_tables, skill.calc[0], env, skill.id, lvl), 0);
            break;
        default: break;
    }
    return bonus;
}

// FUN_005d5220 walks the progressive states by their ids (the data tables' list at +0x16c), not in the order the
// charges were gained. Each charge's level is the higher of the state's (stat 0x15f) and the unit's now; it runs
// srvprgfunc{count}, the ones below it too with prgstack (tools/emu/charge_release.py).
std::vector<ChargeRelease> charge_releases(std::span<const HeldCharge> held) {
    std::vector<HeldCharge> ordered(held.begin(), held.end());
    std::ranges::stable_sort(ordered, {}, &HeldCharge::state);
    std::vector<ChargeRelease> releases;
    for (const auto& charge : ordered) {
        const int level = std::max(charge.stored, charge.current);
        if (level <= 0) continue;
        const int count = std::clamp(charge.count, 1, 3);
        for (int k = charge.prgstack ? 1 : count; k <= count; ++k)
            if (const auto func = charge.funcs[std::size_t(k - 1)]; func != ServerDoFunction::kNone)
                releases.push_back({ .skill = charge.skill, .func = func, .count = k, .level = level });
    }
    return releases;
}

// Item bonuses to one skill (FUN_00644180, a player's), over the item
// properties the character wears (ItemStatCost ids): 127 +all skills (any
// skill it has, its class's or not); for its own class's 83 +class skills
// (param = class), 188 +skill tab (param = class x 8 + tab, tab = SkillDesc
// page - 1) and 97 oskill at most 3, another class's 97 in full; 126
// +elemental skills (param = game.exe's EType: 1 fire, 2 lightning, 3
// magic, 4 cold, 5 poison) and 107 +single skill (param = skill id).

// Its other two terms: the skill record's +0x2c, which only the client
// fills (the bonus the server sends: FUN_004c6140 / FUN_004d88a0 ->
// FUN_00647aa0), and FUN_00644150's 2 under state 0x86 (the skill shrine),
// which d2d adds as stat 127 (World's fight.skill_level, the client's
// skillbar.extra).
int item_skill_bonus(const Skill& skill, int cls, std::span<const d2d::d2s::ItemProp> props) {
    // 0x644300: the bonus of a skill of the unit's own.
    static constexpr std::array<int, 5> kGameEType{ 1, 2, 4, 5, 3 };   // d2d's fire, lightning, cold, poison, magic
    const bool own = !skill.cls.empty() && skill.cls == kClassCode[std::size_t(cls)];
    const int etype = skill.etype >= 0 && skill.etype < 5 ? kGameEType[std::size_t(skill.etype)] : 0;
    int bonus = 0, oskill = 0;
    for (const auto& prop : props) {
        switch (prop.stat) {
            case 127: bonus += prop.value; break;
            case 83: if (own && prop.param == cls) bonus += prop.value; break;
            case 188: if (own && skill.page > 0 && prop.param == cls * 8 + skill.page - 1) bonus += prop.value; break;
            case 97: if (prop.param == skill.id) oskill += prop.value; break;
            case 126: if (etype != 0 && prop.param == etype) bonus += prop.value; break;
            case 107: if (prop.param == skill.id) bonus += prop.value; break;
            default: break;
        }
    }
    return bonus + (own ? std::min(oskill, 3) : oskill);
}

// Whether worn items give the character a skill it has no points in
// (FUN_0055b800, ItemMode.cpp: stat 97 for any skill, 107 for its own
// class's adds the skill at 0 points).
bool item_grants_skill(const Skill& skill, int cls, std::span<const d2d::d2s::ItemProp> props) {
    const bool own = !skill.cls.empty() && skill.cls == kClassCode[std::size_t(cls)];
    return std::ranges::any_of(props, [&](const d2d::d2s::ItemProp& prop) { return prop.param == skill.id && prop.value > 0 && (prop.stat == 97 || (prop.stat == 107 && own)); });
}

std::vector<std::pair<int, int>> monster_curse_stats(int pick, int param7) {
    switch (pick) {
        case 0: return { { 36, -100 } };
        case 1: return { { 25, -50 } };
        case 4: return { { 67, param7 }, { 25, -50 }, { 36, -50 }, { 68, param7 } };
        default: return {};
    }
}


}
