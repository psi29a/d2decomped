// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A calc's compiled bytes, as game.exe's VM reads them (FUN_006c0bc0's ops by its jump table at 0x6c1164:
// an operand of an unsigned byte, a signed word or a dword; a constant of a signed byte, a signed word or
// a dword; 0, 2 and 3 end it), decode to the ops d2d's compiler makes of the same text (rules::decode_calc),
// and compile_calc takes them as "#" and their hex: an item calc's function 3 is stat, a Missiles.txt
// calc's ("#m") operands go from misscalc.txt's codes to skillcalc.txt's. Runs without game files.
#include <skills.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using d2d::rules::Calc;

namespace {

bool same(const Calc& left, const Calc& right) {
    if (left.code.size() != right.code.size()) return false;
    for (std::size_t index = 0; index < left.code.size(); ++index)
        if (left.code[index].opcode != right.code[index].opcode || left.code[index].operand1 != right.code[index].operand1) return false;
    return true;
}

}  // namespace

int main() try {
    d2d::rules::CalcNames names;
    names.operands = { "ln12", "dm12", "lvl", "par1" };
    names.miss_operands = { "par1", "lvl", "dl12" };

    // lvl*2 (lvl the operand of row 2), then the end byte and junk after it.
    const std::vector<std::uint8_t> twice{ 0x04, 0x02, 0x07, 0x02, 0x12, 0x00, 0x04, 0x01 };
    assert(same(d2d::rules::decode_calc(twice), d2d::rules::compile_calc("lvl*2", names)));
    assert(same(d2d::rules::compile_calc("#0402070212", names), d2d::rules::compile_calc("lvl*2", names)));

    // Widths and signs: a byte constant 0xff is -1, a word 0x8000 is -32768, a dword as it is; a word
    // operand 0x0102.
    const auto wide = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x07, 0xff, 0x08, 0x00, 0x80, 0x09, 0x78, 0x56, 0x34, 0x12, 0x05, 0x02, 0x01 });
    assert(wide.code.size() == 4);
    assert(wide.code[0].opcode == Calc::Const && wide.code[0].operand1 == -1);
    assert(wide.code[1].opcode == Calc::Const && wide.code[1].operand1 == -32768);
    assert(wide.code[2].opcode == Calc::Const && wide.code[2].operand1 == 0x12345678);
    assert(wide.code[3].opcode == Calc::Operand && wide.code[3].operand1 == 0x0102);

    // A call: min(par1, 5) in skills' numbering; an item calc's function 3 is stat (d2d's kCalcStat).
    const auto least = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x04, 0x03, 0x07, 0x05, 0x01, 0x00 });
    assert(least.code.size() == 3 && least.code[2].opcode == Calc::Call && least.code[2].operand1 == d2d::rules::kCalcMin);
    const auto item = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x07, 0x07, 0x07, 0x01, 0x01, 0x03 }, true);
    assert(item.code.size() == 3 && item.code[2].opcode == Calc::Call && item.code[2].operand1 == d2d::rules::kCalcStat);

    // A missile calc: misscalc's lvl (1) is skillcalc's lvl (2); dl12, no skillcalc code, reads 0.
    const auto missile = d2d::rules::compile_calc("#m0401040210", names);
    assert(missile.code.size() == 3);
    assert(missile.code[0].opcode == Calc::Operand && missile.code[0].operand1 == 2);
    assert(missile.code[1].opcode == Calc::Const && missile.code[1].operand1 == 0);

    // DmgCalc1, decoded as the loader decodes it (misscalc's names on both sides): one operand, its row,
    // whichever width holds it (gamedata_load.cpp).
    d2d::rules::CalcNames by_misscalc;
    by_misscalc.operands = names.miss_operands;
    by_misscalc.miss_operands = names.miss_operands;
    const auto operand_of = [&](const char* text) {
        const auto decoded = d2d::rules::compile_calc(text, by_misscalc);
        return decoded.code.size() == 1 && decoded.code[0].opcode == Calc::Operand ? decoded.code[0].operand1 : -1;
    };
    assert(operand_of("#m0401") == 1);
    assert(operand_of("#m050100") == 1);                  // the same row as a word
    assert(operand_of("#m0402") == 2);

    // FUN_006c0bc0 (0x6c0d0c..0x6c0d25): an out-of-range Call pushes 0 without popping operands.
    d2d::rules::SkillTables tables;
    d2d::rules::Skill row;
    row.id = 0;
    tables.rows.push_back(std::move(row));
    const d2d::rules::CalcEnv env;
    const auto skill_bad = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x07, 0x05, 0x07, 0x09, 0x01, 0x07, 0x10, 0x00 });
    assert(d2d::rules::eval_calc(tables, skill_bad, env, 0, 1) == 9);      // [5, 9, 0] -> 9 + 0 = 9
    const auto item_oob4 = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x07, 0x05, 0x07, 0x09, 0x01, 0x04, 0x10, 0x00 }, true);
    assert(d2d::rules::eval_item_calc(tables, item_oob4, env) == 9);       // [5, 9, 0] -> 9 + 0 = 9
    // Raw function 5 in item mode must not alias kCalcStat (5).
    const auto item_oob5 = d2d::rules::decode_calc(std::vector<std::uint8_t>{ 0x07, 0x05, 0x07, 0x09, 0x01, 0x05, 0x10, 0x00 }, true);
    assert(d2d::rules::eval_item_calc(tables, item_oob5, env) == 9);       // [5, 9, 0] -> 9 + 0 = 9
    std::puts("OK: a calc's bytes decode as the VM reads them");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_calc_decode: %s\n", error.what());
    return 1;
}
