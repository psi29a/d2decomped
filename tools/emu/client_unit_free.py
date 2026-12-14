# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004aed30 (client_unit_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_unit_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004aed30

FUN_004aed30 (`0x4aed30..0x4aedc6`, fastcall ECX a client unit, plain `RET`)
releases every client-side resource of one unit; the only caller is
`FUN_00465870` (the CUnit.cpp free-any path) at `0x465903`. In order, on a
non-null unit:

* `FUN_0046ec10` (gfx_record_free) with the unit, then `FUN_00466cb0` with the
  unit and 1;
* the inventory word `[unit+0x60]` goes through `FUN_0063ac40` (inv_free) on
  its own pushed stack word, and `[unit+0x60]` is zeroed;
* while the act pointer at `0x7a0634` is set: `FUN_00649f50`, then
  `FUN_0064c370`, both on one pushed copy of the unit, then `FUN_00464930`
  (unit_free_lightmap) with the unit;
* `[unit+0x2c]`, the path, goes through `FUN_00648460` with the words 0 and it,
  then `[unit+0x2c]` is zeroed before `FUN_00643a00` (skill_list_swap_light)
  runs on the unit and 0; a non-null answer frees that block through
  `FUN_004743d0`;
* last, for a type word of 1 at `[unit+0]` whose monster data pointer at
  `[unit+0x14]` holds a nonzero dword at `+0x2c`: `FUN_0040b3c0` with the line
  `0x66`, the string `.\UNIT\Monster.cpp` at `0x6da5c8` in `EDX` and one zero
  word, then that dword is zeroed.

## The oracle

The unit, its monster data block and the act pointer are real memory the rig
writes per case; every callee is hooked with a stub that records its arguments,
so the call log is compared against what the disassembly orders, plus the
three words the teardown leaves behind (the zeroed inventory and path slots,
the untouched type word and monster pointer, and the monster block's dword). A
null unit must produce no call at all.

`--mutation-check` flips one formula per defect: `act_gate_inverted`,
`inv_word_kept`, `sound_free_unconditional`, `err_line_off_by_one` and
`path_args_swapped`.

d2d has no counterpart of this client unit teardown (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AED30            # the teardown itself; fastcall ECX unit, plain RET
GFX = 0x46EC10             # gfx_record_free: ECX the unit, no stack words
TICK = 0x466CB0            # unnamed: ECX the unit, EDX always 1
INV_FREE = 0x63AC40        # inv_free: one pushed word (the inventory), callee self-cleans
GATE_A = 0x649F50          # unnamed: one pushed copy of the unit, only while the act is set
GATE_B = 0x64C370          # unnamed: ditto
LIGHTMAP = 0x464930        # unit_free_lightmap: ECX the unit
PATH_FREE = 0x648460       # unnamed: words 0 and the path, both pushed
SWAP_LIGHT = 0x643A00      # skill_list_swap_light: words unit and 0; its answer drives the next step
SFX_FREE = 0x4743D0        # unnamed: ECX whatever the light map swap answered with
ERR = 0x40B3C0             # line report on the monster-data path: line word, one zero word, file string in EDX
ACT_ADDR = 0x7A0634        # the act pointer gate reads through this address
FILE_STR = b".\\UNIT\\Monster.cpp"   # what EDX points at on the monster-data path (DumpBytes 2026-12-14)
ERR_LINE = 0x66            # the line word passed to FUN_0040b3c0
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004aed30 on game.exe with a rigged unit and every callee stubbed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per call of this case
        self.map_block = 0         # a scratch block the light map swap hands back

    def install(self):
        m = self.machine

        def ecx_label(label):
            def handler(e):
                self.events.append((label, _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
                return 0
            return handler

        def tick(e):
            self.events.append(("FUN_00466cb0", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                                _u32(e.mu.reg_read(emu.UC_X86_REG_EDX))))
            return 0

        def path_free(e):
            esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
            self.events.append(("FUN_00648460", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return 0

        def inv_free(e):
            esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
            self.events.append(("inv_free", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX)), _u32(e.r32(esp + 4))))
            return 0

        def gate(label):
            def handler(e):
                esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
                self.events.append((label, _u32(e.r32(esp + 4))))
                return 0
            return handler

        def swap(e):
            esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
            self.events.append(("skill_list_swap_light", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return self.map_block if self.sound_free else 0

        def err(e):
            esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
            tag = bytes(e.mu.mem_read(e.mu.reg_read(emu.UC_X86_REG_EDX), len(FILE_STR)))
            if tag != FILE_STR:
                raise SystemExit(f"error string {tag!r} is not {FILE_STR!r}")
            self.events.append(("FUN_0040b3c0", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return 0

        m.hook(GFX, ecx_label("gfx_record_free"), 0)
        m.hook(TICK, tick, 0)
        m.hook(INV_FREE, inv_free, 1)
        m.hook(GATE_A, gate("FUN_00649f50"), 1)
        m.hook(GATE_B, gate("FUN_0064c370"), 1)
        m.hook(LIGHTMAP, ecx_label("unit_free_lightmap"), 0)
        m.hook(PATH_FREE, path_free, 2)
        m.hook(SWAP_LIGHT, swap, 2)
        m.hook(SFX_FREE, ecx_label("FUN_004743d0"), 0)
        m.hook(ERR, err, 2)
        self.map_block = m.alloc(0x20)

    def run_case(self, case):
        """Write the inputs, call the function and hand back the log plus the words it touched."""
        m = self.machine
        self.events.clear()
        self.sound_free = case["swap_free"]
        unit = 0 if case["unit_null"] else m.alloc(0x80)
        mon = 0 if case["mon_null"] else m.alloc(0x40)
        if unit:
            for off in range(0, 0x80, 4):          # dirty it so a missing store shows up
                m.w32(unit + off, 0xDEADBEEF)
            m.w32(unit, case["type_word"])
            m.w32(unit + 0x14, mon)
            m.w32(unit + 0x60, _u32(case["inv_word"]))
            m.w32(unit + 0x2c, _u32(case["path_word"]))
        if mon:
            for off in range(0, 0x40, 4):
                m.w32(mon + off, 0xDEADBEEF)
            m.w32(mon + 0x2c, _u32(case["mon_block_word"]))
        m.w32(ACT_ADDR, _u32(case["act_word"]))
        m.call(FUNC, regs={"ecx": unit}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        after = {
            "unit": unit,
            "mon": mon,
            "words": None if not unit else [
                _u32(m.r32(unit + 0)), _u32(m.r32(unit + 0x14)),
                _u32(m.r32(unit + 0x2c)), _u32(m.r32(unit + 0x60))],
            "mon_block": None if not mon else _u32(m.r32(mon + 0x2c)),
        }
        return list(self.events), after


def build_expected(case, unit, map_block, mutation=None):
    """The event log a correct run produces, in the disassembly's order."""
    events = []
    if case["unit_null"]:
        return events                                # a null unit is answered with no call at all
    u = _u32(unit)
    gate_set = bool(case["act_word"]) if mutation != "act_gate_inverted" else not case["act_word"]
    events.append(("gfx_record_free", u))
    events.append(("FUN_00466cb0", u, 1))
    events.append(("inv_free", u, _u32(case["inv_word"])))
    if gate_set:
        events += [("FUN_00649f50", u), ("FUN_0064c370", u), ("unit_free_lightmap", u)]
    path = _u32(case["path_word"])
    if mutation == "path_args_swapped":
        events.append(("FUN_00648460", path, 0))
    else:
        events.append(("FUN_00648460", 0, path))
    events.append(("skill_list_swap_light", u, 0))
    if case["swap_free"] or mutation == "sound_free_unconditional":
        events.append(("FUN_004743d0", _u32(map_block)))
    if (case["type_word"] == 1 and not case["mon_null"] and _u32(case["mon_block_word"])):
        line = ERR_LINE + 1 if mutation == "err_line_off_by_one" else ERR_LINE
        events.append(("FUN_0040b3c0", line, 0))
    return events


def expected_words(after, case, mutation=None):
    """The unit words and the monster block word after the run; None when there is no unit."""
    if not after["unit"]:
        return None, None
    want_inv = _u32(case["inv_word"]) if mutation == "inv_word_kept" else 0
    # +0x00 type and +0x14 monster pointer are read only; +0x2c path and +0x60 inventory are zeroed.
    words = [case["type_word"], _u32(after["mon"]), 0, want_inv]
    ran = case["type_word"] == 1 and not case["mon_null"] and _u32(case["mon_block_word"]) != 0
    block = None if case["mon_null"] else (_u32(case["mon_block_word"]) if not ran else 0)
    return words, block


FIXED_CASES = [
    {"unit_null": True, "type_word": 1, "mon_null": False, "mon_block_word": 7, "act_word": 1,
     "swap_free": True, "inv_word": 3, "path_word": 5},                              # null: no call at all
    {"unit_null": False, "type_word": 0, "mon_null": True, "mon_block_word": 0, "act_word": 0,
     "swap_free": False, "inv_word": 9, "path_word": 11},                             # short path, no gate
    {"unit_null": False, "type_word": 2, "mon_null": True, "mon_block_word": 0, "act_word": 1,
     "swap_free": True, "inv_word": 4, "path_word": 6},                               # gate runs, sound freed
    {"unit_null": False, "type_word": 1, "mon_null": False, "mon_block_word": 8, "act_word": 0,
     "swap_free": True, "inv_word": 2, "path_word": 12},                              # monster block reported
    {"unit_null": False, "type_word": 1, "mon_null": False, "mon_block_word": 0, "act_word": 1,
     "swap_free": False, "inv_word": 6, "path_word": 14},                             # block already clear
    {"unit_null": False, "type_word": 3, "mon_null": False, "mon_block_word": 9, "act_word": 1,
     "swap_free": True, "inv_word": 0, "path_word": 16},                              # type mismatch skips report
]


def make_case(rng):
    mon = rng.randrange(2) == 0
    return {
        "unit_null": False,
        "type_word": rng.choice((0, 1, 1, 2, 3)),
        "mon_null": mon,
        "mon_block_word": 0 if mon else rng.choice((0, rng.randrange(1, 0x100))),
        "act_word": rng.choice((0, 0, 1, rng.randrange(1, 8))),
        "swap_free": rng.randrange(2) == 0,
        "inv_word": rng.randrange(0, 0x40),
        "path_word": rng.randrange(1, 0x40),
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES)) + 20
    for number in range(total):
        case = FIXED_CASES[number] if number < len(FIXED_CASES) else make_case(rng)
        events, after = rig.run_case(case)
        want_events = build_expected(case, after["unit"], rig.map_block, mutation)
        want_words, want_block = expected_words(after, case, mutation)
        problems = []
        if events != want_events:
            problems.append(f"events {events} != expected {want_events}")
        if want_words is not None:
            names = ("type word", "monster pointer", "path word", "inventory word")
            for name, got, want in zip(names, after["words"], want_words):
                if got != want:
                    problems.append(f"{name} {got:#x} != expected {want:#x}")
        if want_block is not None and after["mon_block"] != want_block:
            problems.append(f"monster block word {after['mon_block']:#x} != expected {want_block:#x}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "act_gate_inverted",         # the act gate would open on zero instead of set
    "inv_word_kept",             # the inventory slot keeps its word after inv_free
    "sound_free_unconditional",  # the swapped light map block is freed even on a null answer
    "err_line_off_by_one",       # the monster report carries line 0x67 instead of 0x66
    "path_args_swapped",         # FUN_00648460 gets the path and 0 in the wrong words
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES)) + 20} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()