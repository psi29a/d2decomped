# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b1b70 (ten slot targets free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ten_slot_targets_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b1b70

FUN_005b1b70 is fastcall on one structure whose first argument word sits at +0x10f8,
the same field targets_free (FUN_005b1a20) indexes with a unit's +0xd0. With a null
argument it returns at once; otherwise it walks ten consecutive dwords from +0x10f8
and for each slot calls FUN_005b1a20(arg, dword_at_node) when the slot word and the
node's first dword are both nonzero. It stores nothing itself and its answer is the
last word it loaded: after the tenth call slot one dword past the ten slots, at
+0x1120, gets read once more and dropped on the floor. XrefsTo for the entry came back
empty (measured 2026-12-10): no recorded call site and no data reference.

The oracle hooks targets_free as a fastcall callee that records (ECX, EDX) and hands
back a synthetic answer, then checks each tuple plus the returned dword against the
model below; mutants cover the null-slot gate, which word becomes the unit, the game
argument, the ten iteration limit, the slot order and the trailing read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B1B70
TARGETS_FREE = 0x5B1A20
BASE_OFF = 0x10F8
SLOTS = 10
TAIL_OFF = BASE_OFF + 4 * SLOTS  # the word read once more after slot ten
CALL_LIMIT = 600


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def make_case(machine, seed):
    rng = random.Random(seed)
    cfg = dict(null_arg=(seed % 8 == 0), slots=[], tail=0)
    arg = _u32(machine.alloc(TAIL_OFF + 16))
    cfg["arg"] = arg
    for _ in range(SLOTS):
        if rng.randrange(1, 100) < 70:
            node = _u32(machine.alloc(8))       # pointer stored in the slot
            unit = 0 if rng.randrange(1, 100) < 30 else rng.randrange(1, 999)
            machine.w32(node, unit)             # the node's first dword
            cfg["slots"].append((node, unit))
        else:
            cfg["slots"].append(None)
    for i, entry in enumerate(cfg["slots"]):
        machine.w32(arg + BASE_OFF + 4 * i, _u32(entry[0]) if entry else 0)
    marker = rng.randrange(1, 0x7FFFFFFF)
    while any(e and e[0] == marker for e in cfg["slots"]) or not cfg["slots"]:
        marker = rng.randrange(1, 0x7FFFFFFF)
    machine.w32(arg + TAIL_OFF, marker)
    cfg["tail"] = marker
    return cfg


def expected(cfg, claim=None):
    if cfg["null_arg"]:
        return [], 0
    arg = _u32(cfg["arg"])
    full = []
    for i, entry in enumerate(cfg["slots"]):
        if entry is None:
            continue
        slot, unit_word = entry
        used = slot if claim == "slot_word_used_as_unit" else _u32(unit_word)
        if not used and claim != "unit_word_ignored":
            continue
        full.append((i, (0x1120 if claim == "game_arg_wrong" else arg, used)))
    calls = [(a, u) for i, (a, u) in full
             if not (claim == "count_nine" and i == SLOTS - 1)]
    if claim == "order_reversed":
        calls.reverse()
    last = cfg["slots"][SLOTS - 1]
    if claim == "tail_read_skipped":
        ret = _u32(last[0]) if last else 0
    else:
        ret = _u32(cfg["tail"])
    return calls, ret


def verify(machine, rig, cfg, claim=None):
    want_calls, want_ret = expected(cfg, claim)
    rig.calls.clear()
    got = machine.call(FUNC, ecx=_u32(0 if cfg["null_arg"] else _u32(cfg["arg"])),
                       limit=CALL_LIMIT)
    if list(rig.calls) != [(a, u) for a, u in want_calls]:
        raise CaseFailure(f"targets_free calls {list(rig.calls)} "
                          f"want {[(a, u) for a, u in want_calls]}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []

    def install(self):
        m = self.machine

        def on_targets_free(e):
            self.calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                               _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return 0x1234

        m.hook(TARGETS_FREE, on_targets_free, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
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
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b1b70 ten_slot_targets_free")

    if args.mutation_check:
        claims = ("unit_word_ignored", "slot_word_used_as_unit", "game_arg_wrong",
                  "count_nine", "order_reversed", "tail_read_skipped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b1b70.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()