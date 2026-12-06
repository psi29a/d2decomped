# SPDX-License-Identifier: GPL-3.0-or-later
"""The function-id tables (docs/research/re/function-ids.md), read back
from your own game.exe and the 1.14d tables.

    uv run python function_ids.py [--exe PATH] [--inc]

For each table game.exe calls code through by a number from a .txt
column, it prints the slots and the null ones, the bound each column's
dispatcher tests (an immediate read from the instruction at the address
the doc names, or a stored count), and the ids the shipped rows use. It
runs nothing: it reads bytes.

It fails on a bound that isn't the one in TABLES below (the doc's), a
slot that doesn't point into .text, and a shipped id that would run
something it shouldn't: one on a null slot of a dispatcher that doesn't
test for null, one past an unbounded table, or one that halts. A shipped
id past a bound that runs nothing (cltstfunc 82, bugs.md 138) is printed,
not failed. Prints `ok` when nothing failed. It doesn't read the doc:
TABLES holds the doc's bounds, null tests and policies, and the shipped
counts the doc gives are this script's output on 2026-12-06.

--inc checks d2d's copy instead (components/game/gamedata/function_ids.inc,
what its loader reports a mod's ids against): each row's table, slots and
bound are this script's, read from game.exe, and its untested empty slots
are the table's empty slots when the dispatcher doesn't test, none when it
does.
"""
import re
import sys
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from capstone.x86 import X86_OP_IMM, X86_OP_MEM

import emu

TEXT = (0x401000, 0x6cc000)

# table, stride, slots, the bound (("imm" | "count", address), ("none",)),
# the bound the doc gives, whether a null slot is skipped, then the columns
# whose ids go through it, and a note. A column is (table, column), or
# (table, column, its own bound, the doc's) where its dispatcher tests
# another; that bound ("none",) means it reads past the table. PAST says
# what an id at or past a column's bound does.
RUNS_NOTHING, HALTS = "run nothing", "HALTS"
PAST = {("Objects.txt", "ClientFn"): HALTS}
TABLES = [
    (0x7277F0, 4, 19, ("imm", 0x4BDEF2), 19, True, [("Objects.txt", "ClientFn")], "FUN_004bdee0; 19 or more halts"),
    (0x727A90, 4, 70, ("count", 0x727A8C), 70, True, [("Skills.txt", "cltstfunc")], "FUN_004c6140"),
    (0x727BA8, 4, 130, ("count", 0x727DB0), 130, True,
     [("Skills.txt", "cltdofunc"), ("Skills.txt", "cltprgfunc1"), ("Skills.txt", "cltprgfunc2"),
      ("Skills.txt", "cltprgfunc3"), ("Skills.txt", "ItemCltEffect"), ("States.txt", "cltactivefunc")], "FUN_004c6680, FUN_004c6930, FUN_004c6ac0, FUN_004c72f0"),
    (0x72A398, 4, 91, ("count", 0x72A34C), 91, False, [("Missiles.txt", "pCltDoFunc")], "FUN_004d2c70"),
    (0x72A508, 4, 81, ("count", 0x72A504), 81, True, [("Missiles.txt", "pCltHitFunc")], "FUN_004d2d70"),
    (0x72A690, 4, 32, ("imm", 0x4D9ED3), 31, True, [("States.txt", "setfunc")], "FUN_004d9e60"),
    (0x72A710, 4, 30, ("imm", 0x4D9F79), 30, True, [("States.txt", "remfunc")], "FUN_004d9f40"),
    (0x731BC0, 4, 80, ("imm", 0x54F6A0), 80, True, [("Objects.txt", "InitFn")], "FUN_0054f5d0"),
    (0x731D00, 4, 10, ("imm", 0x5527A9), 10, True, [("Objects.txt", "PopulateFn")], "FUN_00552610"),
    (0x732140, 4, 92, ("imm", 0x56F75D), 91, True, [("Skills.txt", "srvstfunc")], "FUN_0056f640"),
    (0x7322B0, 4, 192, ("imm", 0x56F911), 191, True,
     [("Skills.txt", "srvdofunc"),
      ("Skills.txt", "srvprgfunc1", ("count", 0x6E1274), 191), ("Skills.txt", "srvprgfunc2", ("count", 0x6E1274), 191),
      ("Skills.txt", "srvprgfunc3", ("count", 0x6E1274), 191), ("Skills.txt", "ItemEffect", ("none",), None),
      ("States.txt", "srvactivefunc", ("imm", 0x56D7E8), 191)],
     "FUN_0056f7f0 (ItemEffect unbounded), FUN_0056d790, FUN_005d5220"),
    (0x7325B0, 4, 50, ("imm", 0x56E746), 50, True,
     [("Skills.txt", "auraeventfunc1"), ("Skills.txt", "auraeventfunc2"), ("Skills.txt", "auraeventfunc3"),
      ("ItemStatCost.txt", "itemeventfunc1"), ("ItemStatCost.txt", "itemeventfunc2")], "FUN_0056e740; bound is id <= 0x31"),
    (0x732D18, 4, 101, ("none",), None, True, [("Objects.txt", "OperateFn")], "FUN_00584420; a byte, no bound"),
    (0x73C768, 4, 53, ("count", 0x73C71C), 53, False, [("Missiles.txt", "pSrvDoFunc")], "FUN_005adbb0"),
    (0x73C840, 4, 71, ("count", 0x73C83C), 71, False, [("Missiles.txt", "pSrvHitFunc")], "FUN_005ad9d0, FUN_005adf10, FUN_005b01f0"),
    (0x73C960, 4, 31, ("count", 0x73C95C), 31, False, [("Missiles.txt", "pSrvDmgFunc")], "FUN_005adf10"),
    (0x73CA18, 16, 148, ("imm", 0x5B1628), 148, True, [], "FUN_005b15d0: MonStats AI (a MonAI.txt row) x 16"),
    (0x741790, 8, 31, ("count", 0x74178C), 31, True, [("Misc.txt", "pSpell")], "FUN_005bf240"),
    (0x7462F8, 4, 37, ("count", 0x745B54), 37, True,
     [("Properties.txt", f"func{k}") for k in range(1, 8)], "FUN_0065fd70"),
]


def bound_of(exe, md, how):
    if how[0] == "none":
        return None
    if how[0] == "count":
        return int.from_bytes(exe.read(how[1], 4), "little")
    ins = next(md.disasm(exe.read(how[1], 16), how[1]))
    imm = [op.imm for op in ins.operands if op.type == X86_OP_IMM]
    if ins.mnemonic != "cmp" or not imm or any(op.type == X86_OP_MEM for op in ins.operands):
        raise SystemExit(f"{how[1]:#x}: expected cmp reg, imm, got {ins.mnemonic} {ins.op_str}")
    # `cmp ax, 0x31; ja` (FUN_0056e740) bounds id <= imm; the rest jge / jnc / jc: id < imm.
    nxt = next(md.disasm(exe.read(how[1] + ins.size, 16), how[1] + ins.size))
    return imm[0] + 1 if nxt.mnemonic == "ja" else imm[0]


def shipped(cache, table, column):
    lines = cache.read("data\\global\\excel\\" + table).decode("latin-1").split("\r\n")
    head = lines[0].split("\t")
    at = head.index(column)
    rows = [line.split("\t") for line in lines[1:] if line and not line.startswith("Expansion")]
    return sorted({int(row[at]) for row in rows if at < len(row) and row[at].isdigit() and row[at] != "0"})


INC = Path(__file__).resolve().parents[2] / "components" / "game" / "gamedata" / "function_ids.inc"


def slot_list(text):
    out = set()
    for token in text.split():
        first, _, last = token.partition("-")
        out.update(range(int(first), int(last or first) + 1))
    return out


def check_inc(exe, md):
    text = INC.read_text()
    rows = re.findall(r'\{ "([^"]+)", "([^"]+)", 0x([0-9a-f]+), (\d+), (\d+), PastBound::(\w+), "([^"]*)" \}', text)
    bad = 0
    declared = len(re.findall(r'^\s*\{ "', text, re.M))
    if declared != len(rows):
        print(f"{declared - len(rows)} rows the check can't read")
        bad += 1
    for file, column in sorted({(name, col) for entry in TABLES for name, col, *_ in entry[6]} - {(row[0], row[1]) for row in rows}):
        print(f"{file} {column}: no row")
        bad += 1
    for file, column, table, slots, bound, past, untested in rows:
        table, slots, bound = int(table, 16), int(slots), int(bound)
        found = [(entry, own) for entry in TABLES for name, col, *own in entry[6] if (name, col) == (file, column)]
        if not found:
            print(f"{file} {column}: not in TABLES")
            bad += 1
            continue
        (address, stride, real_slots, how, _, null_tested, _, _), own = found[0]
        real_bound = bound_of(exe, md, own[0] if own else how)
        entries = [int.from_bytes(exe.read(address + stride * k, 4), "little") for k in range(real_slots)]
        empty = set() if null_tested else {k for k in range(1, real_slots) if entries[k] == 0}
        want_past = "halts_client" if PAST.get((file, column)) == HALTS else "runs_nothing"
        problems = []
        if (table, slots) != (address, real_slots):
            problems.append(f"table {address:#x}, {real_slots} slots")
        if bound != (real_bound or 0):
            problems.append(f"bound {real_bound}")
        if past != want_past:
            problems.append(f"past the bound: {want_past}")
        if slot_list(untested) != empty:
            problems.append(f"untested empty slots {sorted(empty)}")
        if problems:
            print(f"{file} {column}: {'; '.join(problems)}")
            bad += 1
    print("ok" if not bad else f"{bad} of {len(rows)} rows failed")
    return 1 if bad else 0


def main():
    args = sys.argv[1:]
    exe_path = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 == len(args):
            sys.exit(__doc__)
        exe_path = args[at + 1]
    exe = emu.Emu(exe_path)
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    if "--inc" in args:
        return check_inc(exe, md)
    cache = emu.mpq_cache()
    bad = 0
    for table, stride, slots, how, doc_bound, null_tested, columns, note in TABLES:
        entries = [int.from_bytes(exe.read(table + stride * k + (8 if stride == 16 else 0), 4), "little") for k in range(slots)]
        null = [k for k, value in enumerate(entries) if value == 0]
        stray = [k for k, value in enumerate(entries) if value and not TEXT[0] <= value < TEXT[1]]
        bound = bound_of(exe, md, how)
        line = f"{table:#08x}  {slots:3} slots ({len(null)} null)  bound {bound if bound is not None else 'none'}  {note}"
        if bound != doc_bound or stray:
            line += f"  MISMATCH (doc {doc_bound}, non-code {stray[:4]})"
            bad += 1
        print(line)
        for name, column, *own in columns:
            column_bound = bound
            flag = ""
            if own:
                column_bound = bound_of(exe, md, own[0])
                flag += f"  bound {column_bound if column_bound is not None else 'none'}"
                if column_bound != own[1]:
                    flag += f"  MISMATCH (doc {own[1]})"
                    bad += 1
            ids = shipped(cache, name, column)
            past = [i for i in ids if column_bound is not None and i >= column_bound]
            off_table = [i for i in ids if column_bound is None and i >= slots]
            on_null = [i for i in ids if i < slots and i in null and not null_tested and i not in past]
            if on_null:
                flag += f"  ON A NULL SLOT, UNTESTED {on_null}"
                bad += 1
            if off_table:
                flag += f"  PAST THE TABLE, UNBOUNDED {off_table}"
                bad += 1
            if past:
                what = PAST.get((name, column), RUNS_NOTHING)
                flag += f"  past the bound, {what} {past}"
                bad += what != RUNS_NOTHING
            print(f"    {name} {column}: {len(ids)} ids, max {max(ids) if ids else '-'}{flag}")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
