# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0057eb10 (exp_to_level_target) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python exp_to_level_target.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0057eb10

FUN_0057eb10 (0x57eb10..0x57ec01, 244 bytes; ECX the game, EDX the unit, the
stack word [EBP+8] a level target, `RET 4`, no return value) raises a unit's
experience up to a level target. A player (type 0) below the target gets the
shortfall between the experience at the target (FUN_00611800) and its stat
0xd, through the experience add FUN_0057e510. A monster (type 1) with a
type-0 owner, below FUN_00611830(0), gets the difference between the
Hireling experience at the target (FUN_00663790 over the row FUN_006562f0
returns) and its stat 0xd, through the merc experience FUN_0057e860.
stats.md:88 has unit_start_stats (FUN_005706d0) call it with the table word
DAT_0x6e1520[n] ({1,15,20,26,32}, the level targets); clamped-table-value-
forward.md:24-25 read the player side on 2026-12-09 and left the monster
side untraced; char-panel.md:340 traces the player side's add on to the
level-up server FUN_00570880.

    param ECX = game; EDX = unit; [EBP+8] = level target

The body, seen in the disassembly of 0x57eb10..0x57ec01 (Ghidra headless
Disasm on 2026-12-18):

    unit null -> done
    unit type +0 not 0 or 1 -> done
    level = FUN_006253b0(unit, 0xc, 0);  target <= level (signed) -> done
    type 0: class = unit +4; exp = FUN_006253b0(unit, 0xd, 0)
            need = FUN_00611800(class, target)          (the experience table)
            need <= exp (unsigned) -> done
            FUN_0057e510(game, level, need - exp), ESI = unit
    type 1: owner = FUN_0058f0d0(unit); null -> done
            owner +0 != 0 -> done
            level >= FUN_00611830(0) (signed) -> done
            record = FUN_00574bd0(owner, unit +0xc); null -> done
            row = FUN_006562f0([game +0x70], record +8, level); null -> done
            exp = FUN_006253b0(unit, 0xd, 0)
            value = FUN_00663790(target, row +0x20)     (real: (L+1)*L*L*per)
            FUN_0057e860(game, owner, level), EAX = value - exp, EDI = unit

The oracle plants the unit, the game, the owner, a Hireling record and a
Hireling row as synthetic blocks, plants an Experience table at [0x96c8a8]
(row 0 the MaxLvl per class, row L+1 the experience of level L, 8 dwords a
row) and runs game.exe's own code. FUN_00611800, FUN_00611830 and FUN_00663790
are leaves and run for real; the stat getter FUN_006253b0 (RET 0xc), the
owner lookup FUN_0058f0d0 (RET 0), the Hireling record lookup FUN_00574bd0
(RET 0, thiscall) and the row lookup FUN_006562f0 (RET 0xc) are hooked to
answer from the case, and the two adds FUN_0057e510 (RET 0xc) and FUN_0057e860
(RET 0xc) are hooked to log their words (the unit rides ESI and EDI). The
observable is the ordered call log. A mutant plants one wrong rule in the
model; each is caught when the run disagrees on a case. Checks game.exe only;
d2d has no counterpart here (not ported).
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

FUNC = 0x57EB10
NAME = "exp_to_level_target"
STAT_GET = 0x6253B0              # (unit, stat, 0), RET 0xc: answers a planted stat
REQ_EXP = 0x611800               # (class, target), RET 8: the experience table (real)
EXP_ADD = 0x57E510               # (game, level, award), RET 0xc, ESI the unit
OWNER = 0x58F0D0                 # ECX the unit, RET 0: the owner lookup
MAX_LEVEL = 0x611830             # (class), RET 4: the experience table (real)
HIRELING_REC = 0x574BD0          # thiscall (owner, unit id), RET 0: the record
HIRELING_ROW = 0x6562F0          # (expansion, hid, level), RET 0xc: the row
EXP_AT = 0x663790                # (level, per), RET 8: (L+1)*L*L*per (real)
MERC_EXP = 0x57E860              # (game, owner, level), EAX the diff, EDI the unit
EXPERIENCE = 0x96C8A8            # the dword pointer to the experience table
ROWS = 102                       # table rows: row 0 the MaxLvl, row L+1 level L
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 8   # RET_MAGIC and one argument


def _s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def _exp_for(level, column):
    """The planted experience of `level` in a class `column`."""
    return (level * level * 37 + column) & 0xFFFFFFFF


def _exp_at(level, per):
    """FUN_00663790's answer, (L + 1) x L x L x per in 32 bits (merc_levelup.py)."""
    return ((level + 1) * level * level * per) & 0xFFFFFFFF


def fixed_cases():
    """Specs of the planted blocks; each also drives at least one mutant to disagree."""
    def case(**over):
        base = {"unit_null": False, "kind": 0, "target": 6, "level": 3, "exp": 100,
                "cls": 1, "max_level": 50, "unit_id": 0x2A, "owner_null": False,
                "owner_type": 0, "record_null": False, "hid": 7, "row_null": False,
                "per": 25, "expansion": 100}
        return {**base, **over}

    return [
        # the plain player award: below the target, exp under the target's need.
        case(),
        # target == level: the signed gate leaves before the second stat read.
        case(target=3, level=3),
        # target below level: the same gate.
        case(target=2, level=3),
        # need <= exp: the unsigned gate leaves with nothing added.
        case(target=1, level=0, exp=100),
        # need == exp: JBE leaves on the equal case too.
        case(target=1, level=0, exp=_exp_for(1, 1)),
        # exp with its high bit set: unsigned it covers the need, signed it does not.
        case(target=1, level=0, exp=0xFFFF0000),
        # level == target with exp under the target's need: the off-by-one mutant awards.
        case(target=5, level=5, exp=0),
        # a negative level: the gate stays signed and the award goes through.
        case(target=5, level=-3, exp=0),
        # a null unit: the first test leaves before any stat read.
        case(unit_null=True),
        # a unit type outside 0 and 1: the first gate leaves before any stat read.
        case(kind=2),
        # a monster without an owner: the lookup answers 0.
        case(kind=1, owner_null=True),
        # a monster whose owner is not a player: owner +0 must be 0.
        case(kind=1, owner_type=1),
        # a monster at the cap: level == max_level leaves (JGE is signed).
        case(kind=1, level=50, target=51, max_level=50),
        # no Hireling record for the owner: the lookup answers 0.
        case(kind=1, record_null=True),
        # no Hireling row at that level: the lookup answers 0.
        case(kind=1, row_null=True),
        # the plain monster award: the diff of the target's exp and stat 0xd.
        case(kind=1, level=3, target=7, per=25, exp=10),
        # the monster diff below zero: exp above the target's exp wraps.
        case(kind=1, level=3, target=7, per=1, exp=1000),
    ]


def random_case(rng):
    """A draw over the same fields."""
    return {"unit_null": rng.random() < 0.05,
            "kind": rng.choice((0, 0, 0, 1, 1, 1, 2)),
            "target": rng.randrange(0, 101),
            "level": rng.choice((rng.randrange(0, 101), -rng.randrange(1, 10))),
            "exp": rng.choice((0, 1, rng.randrange(0, 1 << 20), rng.randrange(1 << 32),
                               0x7FFFFFFF, 0x80000000, 0xFFFF0000, 0xFFFFFFFF)),
            "cls": rng.choice((0, 1, 2, 3, 4, 5, 6, -1, 7, 100)),
            "max_level": rng.randrange(1, 101),
            "unit_id": rng.randrange(0, 0x10000),
            "owner_null": rng.random() < 0.15,
            "owner_type": rng.choice((0, 0, 0, 1, 2)),
            "record_null": rng.random() < 0.15,
            "hid": rng.randrange(0, 0x100),
            "row_null": rng.random() < 0.15,
            "per": rng.choice((0, 1, rng.randrange(1, 1000))),
            "expansion": rng.choice((1, 100, rng.randrange(1 << 32)))}


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    log = []
    if case["unit_null"]:
        return {"log": log}
    kind = case["kind"]
    if kind == 2:
        if mutation == "type_gate_ignored":
            kind = 0
        else:
            return {"log": log}
    log.append(("stat_get", 0xC))
    bail = _s32(case["target"]) <= _s32(case["level"])
    if mutation == "level_gate_off_by_one":
        bail = _s32(case["target"]) < _s32(case["level"])
    if mutation == "level_gate_unsigned":
        bail = (case["target"] & 0xFFFFFFFF) <= (case["level"] & 0xFFFFFFFF)
    if bail:
        return {"log": log}
    if kind == 0:
        log.append(("stat_get", 0xD))           # the read precedes the need lookup
        column = case["cls"] if 0 <= case["cls"] < 7 else 0
        need = _exp_for(case["target"], column)
        exp = case["exp"] & 0xFFFFFFFF
        if mutation == "exp_compare_signed":
            done = _s32(need) <= _s32(exp)
        else:
            done = need <= exp
        if done:
            return {"log": log}
        award = (need - exp) & 0xFFFFFFFF
        if mutation == "shortfall_swapped":
            award = (exp - need) & 0xFFFFFFFF
        log.append(("exp_add", case["level"] & 0xFFFFFFFF, award))
        return {"log": log}
    log.append(("owner_get",))
    if case["owner_null"]:
        return {"log": log}
    if case["owner_type"] != 0 and mutation != "owner_type_ignored":
        return {"log": log}
    bail = _s32(case["level"]) >= _s32(case["max_level"])
    if mutation == "monster_level_gate_off":
        bail = _s32(case["level"]) > _s32(case["max_level"])
    if bail:
        return {"log": log}
    log.append(("hireling_rec", case["unit_id"]))
    if case["record_null"]:
        return {"log": log}
    hid = 0x5A5A if mutation == "hireling_id_offset" else case["hid"]
    log.append(("hireling_row", case["expansion"], hid, case["level"] & 0xFFFFFFFF))
    if case["row_null"]:
        return {"log": log}
    per = 0x1111 if mutation == "row_field_offset" else case["per"]
    at_level = case["target"]
    if mutation == "exp_at_uses_level":
        at_level = case["level"]
    diff = _s32((_exp_at(at_level, per) - (case["exp"] & 0xFFFFFFFF)) & 0xFFFFFFFF)
    log.append(("stat_get", 0xD))
    log.append(("merc_exp", case["level"] & 0xFFFFFFFF, diff))
    return {"log": log}


OBSERVABLES = ("log",)

MUTATIONS = ("type_gate_ignored", "level_gate_off_by_one", "exp_compare_signed",
             "shortfall_swapped", "owner_type_ignored", "monster_level_gate_off",
             "hireling_id_offset", "row_field_offset", "exp_at_uses_level",
             "level_gate_unsigned")


def describe(key, got, want_value):
    return f"got={got} want={want_value}"


class Rig:
    """One emulator; each case builds fresh blocks around the fixed addresses."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.stats = {}
        self.owner_answer = 0
        self.record_answer = 0
        self.row_answer = 0
        m = self.machine
        self.game = m.alloc(0x100)
        self.unit = m.alloc(0x100)
        self.owner = m.alloc(0x40)
        self.record = m.alloc(0x40)
        self.row = m.alloc(0x80)
        m.hook(STAT_GET, self._stat, 3)
        m.hook(EXP_ADD, self._exp_add, 3)
        m.hook(OWNER, self._owner, 0)
        m.hook(HIRELING_REC, self._record, 0)
        m.hook(HIRELING_ROW, self._row, 3)
        m.hook(MERC_EXP, self._merc_exp, 3)

    def _stat(self, e):
        unit, stat, third = e.arg(0), e.arg(1), e.arg(2)
        if unit != self.unit or third != 0 or stat not in (0xC, 0xD):
            sys.exit(f"FUN_006253b0({unit:#x}, {stat:#x}, {third}) is not a planted stat of the unit")
        self.log.append(("stat_get", stat))
        return self.stats.get(stat, 0)

    def _exp_add(self, e):
        if e.arg(0) != self.game or e.mu.reg_read(UC_X86_REG_ESI) != self.unit:
            sys.exit("FUN_0057e510 is not given the game and the unit")
        self.log.append(("exp_add", e.arg(1), e.arg(2)))
        return 0

    def _owner(self, e):
        if e.mu.reg_read(UC_X86_REG_ECX) != self.unit:
            sys.exit("FUN_0058f0d0 is not given the unit")
        self.log.append(("owner_get",))
        return self.owner_answer

    def _record(self, e):
        unit_id = e.r32(self.unit + 0xC)
        if e.mu.reg_read(UC_X86_REG_ECX) != self.owner or e.mu.reg_read(UC_X86_REG_EDX) != unit_id:
            sys.exit("FUN_00574bd0 is not given the owner and the unit id")
        self.log.append(("hireling_rec", unit_id))
        return self.record_answer

    def _row(self, e):
        expansion, hid, level = e.arg(0), e.arg(1), e.arg(2)
        if expansion != e.r32(self.game + 0x70) or hid != e.r32(self.record + 8) \
                or level != self.stats.get(0xC, 0):
            sys.exit("FUN_006562f0 is not given the expansion, the record id and the level")
        self.log.append(("hireling_row", expansion, hid, level))
        return self.row_answer

    def _merc_exp(self, e):
        if e.arg(0) != self.game or e.arg(1) != self.owner \
                or e.mu.reg_read(UC_X86_REG_EDI) != self.unit \
                or e.arg(2) != self.stats.get(0xC, 0):
            sys.exit("FUN_0057e860 is not given the game, the owner, the level and the unit")
        self.log.append(("merc_exp", e.arg(2), _s32(e.mu.reg_read(UC_X86_REG_EAX))))
        return 0

    def run(self, case):
        m = self.machine
        self.log = []
        self.stats = {0xC: case["level"] & 0xFFFFFFFF, 0xD: case["exp"] & 0xFFFFFFFF}
        self.owner_answer = 0 if case["owner_null"] else self.owner
        self.record_answer = 0 if case["record_null"] else self.record
        self.row_answer = 0 if case["row_null"] else self.row

        m.w32(self.unit, 0 if case["unit_null"] else case["kind"])
        m.w32(self.unit + 4, case["cls"])
        m.w32(self.unit + 0xC, case["unit_id"])
        m.w32(self.game + 0x70, case["expansion"])
        m.w32(self.owner, case["owner_type"])
        m.w32(self.record + 4, 0x5A5A)          # the decoy the id-offset mutant reads
        m.w32(self.record + 8, case["hid"])
        m.w32(self.row + 0x1C, 0x1111)          # the decoy the field-offset mutant reads
        m.w32(self.row + 0x20, case["per"])
        table = m.alloc(8 * 4 * ROWS)
        rows = [0] * (8 * ROWS)
        for column in range(7):
            rows[column] = case["max_level"]
            for lvl in range(ROWS - 1):
                rows[8 * (lvl + 1) + column] = _exp_for(lvl, column)
        m.mu.mem_write(table, b"".join(v.to_bytes(4, "little") for v in rows))
        m.w32(EXPERIENCE, table)

        m.call(FUNC, case["target"], ecx=self.game,
               edx=0 if case["unit_null"] else self.unit, limit=1_000_000)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        return {"log": list(self.log), "eip": eip, "esp": esp}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        if (got["eip"], got["esp"]) != (emu.RET_MAGIC, ENTRY_ESP + 8):
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} did not return cleanly: "
                    f"eip={got['eip']:#x} esp={got['esp']:#x}")
        for key in OBSERVABLES:
            g = got[key]
            w = expected[key]
            if g != w:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: {describe(key, g, w)}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()