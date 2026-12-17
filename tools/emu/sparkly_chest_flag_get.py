#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005540d0 (sparkly_chest_flag_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sparkly_chest_flag_get.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005540d0

FUN_005540d0 is the getter collision.md documents as the sparkly-chest flag
(batch 29): ECX a unit, and the function answers with the byte at `unit+0x78`
through `MOV AL,[ECX+0x78]` — only AL, so the upper bits of an incoming EAX
survive. A null unit runs the internal-error path on line 0xa50: the diagnostic
helper is handed the empty string at DAT_006cc837 and the call site after the
line constant, then `exit(-1)` follows as a fatal tail (the sibling setter's
oracle tools/emu/necro_pet_id_set.py records the same tail on its line 0xa32).
Its two callers per XrefsTo of 2026-12-17 are FUN_00585f60 at 0x586024 (the
chest opening, drops.md "open_container") and FUN_005433f0 at 0x543473; the
doc also lists the necro-pet clear/summon site 0056d869.

The oracle builds a pattern-filled fake unit (no zero byte anywhere, so a read
from a wrong offset or a write-back shows), hooks the diagnostic and the exit,
and stops the run there on the fatal path. It compares which path happened, the
diagnostic's text/site/line tuple, the exit code, EAX including its untouched
upper bits, ESP and EIP, and the whole unit block afterwards. Fixed cases walk
a flagged unit, a null unit, an unflagged unit with non-zero neighbours and a
0xFF flag; random units draw the 256 flag values. Mutants plant a wrong
byte offset, a word-wide read, a cleared EAX upper half, the sibling's assert
line and a gate that also exits for real units.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5540D0
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
SITE = 0x5540DE                            # what FUN_00408090 hands back after this call
LINE = 0xA50                               # the line constant of this entry
SIBLING_LINE = 0xA3C                       # the getter twin's line, collision.md batch 29
UNIT_SIZE = 0xB0
FIELD = 0x78                               # the flag byte inside the unit
NEIGHBOUR = 0x74                           # a byte before it, mutants may read here instead
WORD_AFTER = 0x79                          # the byte after it, a word read would take it
ENTRY_EAX = 0xBEEFCACE                    # an incoming EAX whose upper bits must survive
SENTINEL = 0xCAFEF00D                      # what FIELD holds before each call


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so a wrong-offset read or write shows."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class World:
    """One machine plus what the hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.fatals = []                   # (text, site, line) of each diagnostic
        self.exited = False
        self.exit_code = None              # the code word FUN_00681e09 was called with
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)

    def _report(self, e):
        self.fatals.append((e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _exit(self, e):
        self.exit_code = e.arg(0)
        self.exited = True
        e.mu.emu_stop()
        return 0


def initial_block(seed):
    """The pattern-filled unit block with the sentinel dword over the flag byte."""
    block = bytearray(pattern(UNIT_SIZE, seed))
    block[FIELD:FIELD + 4] = SENTINEL.to_bytes(4, "little")
    return block


def build_case(machine, flag, seed):
    """A fresh unit block; the context a model predicts from."""
    unit = machine.alloc(UNIT_SIZE)
    block = initial_block(seed)
    if flag != "null":                     # a real unit carries its flag byte
        block[FIELD] = flag & 0xFF
    machine.mu.mem_write(unit, bytes(block))
    return {"unit": unit, "null": flag == "null", "flag": flag, "seed": seed}


def observe(world, ctx):
    """The facts the model is scored against."""
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = world.machine.call(ADDR, ecx=ctx["unit"] if not ctx["null"] else 0,
                             limit=200, regs={"EAX": ENTRY_EAX})
    mu = world.machine.mu
    returned = mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    return {"exited": world.exited, "line": world.fatals[0][2] if world.fatals else None,
            "text": world.fatals[0][0] if world.fatals else None,
            "site": world.fatals[0][1] if world.fatals else None,
            "code": world.exit_code, "eax": eax if returned else None,
            "esp": mu.reg_read(UC_X86_REG_ESP), "block": bytes(world.machine.read(ctx["unit"], UNIT_SIZE))}


def predict(ctx, mutation):
    """What a model of this entry says the observations are; `mutation` bends one part."""
    expected = initial_block(ctx["seed"])
    flag_byte = 0 if ctx["null"] else ctx["flag"] & 0xFF
    if not ctx["null"]:
        expected[FIELD] = flag_byte          # the block keeps the flag it carried in
    want_eax = (ENTRY_EAX & 0xFFFFFF00) | flag_byte
    if ctx["null"]:
        line = SIBLING_LINE if mutation == "fatal_line_is_sibling" else LINE
        return {"exited": True, "line": line, "text": TEXT, "site": SITE,
                "code": 0xFFFFFFFF, "eax": None, "esp": None, "block": bytes(expected)}
    if mutation == "gate_exits_also_for_units":
        return {"exited": True, "line": LINE, "text": TEXT, "site": SITE,
                "code": 0xFFFFFFFF, "eax": None, "esp": None, "block": bytes(expected)}
    if mutation == "byte_read_from_plus_0x74":
        want_eax = (ENTRY_EAX & 0xFFFFFF00) | expected[NEIGHBOUR]
    elif mutation == "word_read_at_plus_0x78":
        want_eax = (ENTRY_EAX & 0xFFFFFF00) | flag_byte | ((expected[WORD_AFTER] << 8) & 0xFF00)
    elif mutation == "eax_upper_cleared":
        want_eax = flag_byte
    return {"exited": False, "line": None, "text": None, "site": None,
            "code": None, "eax": want_eax,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "block": bytes(expected)}


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    got = observe(world, ctx)
    diffs = []
    if got["exited"] != want["exited"]:
        diffs.append(f"exited: got {got['exited']}, model says {want['exited']}")
    for key in ("text", "site", "line"):
        if want[key] is not None and got[key] != want[key]:
            diffs.append(f"{key}: got {got[key]}, model says {want[key]}")
    if want["code"] is not None and got["code"] != want["code"]:
        diffs.append(f"code: got {got['code']}, model says {want['code']:#x}")
    if want["eax"] is not None and got["eax"] != want["eax"] & 0xFFFFFFFF:
        diffs.append(f"eax: got {got['eax']:#x}, model says {want['eax'] & 0xFFFFFFFF:#x}")
    if want["esp"] is not None and got["esp"] != want["esp"]:
        diffs.append(f"esp: got {got['esp']:#x}, model says {want['esp']:#x}")
    if got["block"] != want["block"]:
        for index in range(UNIT_SIZE):
            if got["block"][index] != want["block"][index]:
                diffs.append(f"the unit block changed at +{index:#x}: it holds "
                             f"{got['block'][index]:#02x}, the model wants {want['block'][index]:#02x}")
    if mutation is None:
        for text, site, _line in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: a flagged unit, the null unit, an unflagged one and 0xFF.
FIXED_FLAGS = [0x5C, "null", 0x00, 0xFF]

MUTATIONS = [
    ("byte_read_from_plus_0x74", "the byte comes from +0x74 instead of +0x78"),
    ("word_read_at_plus_0x78", "a word is read at +0x78, taking the byte after it"),
    ("eax_upper_cleared", "EAX answers zero-extended, losing its incoming upper half"),
    ("fatal_line_is_sibling", "the null-unit assert is the sibling getter's line 0xa3c"),
    ("gate_exits_also_for_units", "the assert gate exits for real units too"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    fixed = [(flag,) for flag in FIXED_FLAGS]
    cases = list(fixed)
    cases += [(rng.randrange(256),) if rng.randrange(5) else ("null",)
              for _ in range(max(0, args.count - len(cases)))]

    for case_index, (flag,) in enumerate(cases):
        ctx = build_case(machine, flag, 0x1000 * (case_index + 1))
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return
    uncaught = []
    for name, _why in MUTATIONS:
        caught_at = None
        for case_index, (flag,) in enumerate(fixed):
            ctx = build_case(machine, flag, 0x1000 * (case_index + 1))
            ctx["seed"] = 0x1000 * (case_index + 1)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()