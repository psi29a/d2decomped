# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056a470 (d2s_load_npc_flags) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2s_load_npc_flags.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056a470

FUN_0056a470 (`0x56a470..0x56a4ee`, 110 bytes, three stack dwords at
[EBP+8]/[EBP+C] plus a unit in ECX, `ret 0xc`) is the .d2s loader's npc-flag
half; the old save's counterpart is `oldsave_npc_flags` (player-frontier.md),
same tag 0x7701 and same two helpers. Control flow:

1. P = `[arg0]`. The record needs `P + 0x34 <= arg1` unsigned and the word at
   `[P]` to be 0x7701; either failure returns 0x11 with nothing else done.
2. Otherwise player_data (FUN_006221a0, names.tsv) runs on the unit's class
   record and the loop reads three pointer dwords from its `+0x60..+0x68` —
   the per-difficulty npc-flag records `player_npc_flags_alloc` allocates
   (names.tsv). For each of the three, FUN_00572540 copies the eight bytes at
   `P + 4 + i*8` into a node, then FUN_00572550 takes the ones at
   `P + 0x1c + i*8` through the pointer's `+0x4`. Both callees are hooked;
   their own bodies (node indirections) are separate concerns.
3. On success `[arg0] = P + 0x34` — the cursor skips the record — and the
   return is 0. The sole caller is FUN_0056b180 at 0x56b249 (the d2s loader,
   which treats a nonzero return as its error path).

## The oracle

The fixed list covers the two gates separately, the exact-boundary limit
`P + 0x34 == arg1` that the unsigned `JBE` accepts, the full success path and
a second cursor to show state is per call. Random cases vary tag bytes around
the magic and near-boundary limits. Expectations are computed from the inputs
before the call; memory and the hook log are compared afterwards.

`--mutation-check` flips one expectation per defect: `limit_gate_strict`,
`tag_check_skipped`, `error_code_wrong`, `cursor_advance_wrong`,
`loop_count_off`, `pair_order_swapped`, `pd_base_off_by_four`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56A470
PLAYER_DATA = 0x6221A0      # class record of the unit; hooked with a fake one
COPY_HELPERS = 0x572540     # copies eight bytes into a node; hooked, records args
LINK_HELPER = 0x572550      # same through the pointer's +0x4; hooked, records args
TAG = 0x7701
RECORD_BYTES = 0x34         # what the cursor advances by and the limit must cover
PD_BASE = 0x60              # three npc-flag record pointers start here
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.pd_calls = []               # ECX seen by PLAYER_DATA
        self.log = []                    # ("copy"|"link", pointer, source) pairs

    def install(self):
        m = self.machine

        def player_data(e):
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            self.pd_calls.append(ecx)
            return _u32(self.script["pd"])

        def regs(e):
            return (_u32(e.mu.reg_read(emu.UC_X86_REG_ECX)), _u32(e.mu.reg_read(emu.UC_X86_REG_EDX)))

        def copy(e):
            self.log.append(("copy", *regs(e)))   # fastcall: ECX the record, EDX the source
            return 0

        def link(e):
            self.log.append(("link", *regs(e)))
            return 0

        m.hook(PLAYER_DATA, player_data, 0)
        m.hook(COPY_HELPERS, copy, 0)
        m.hook(LINK_HELPER, link, 0)


def build(machine, seed, tag=TAG, over=None):
    """One fake save record P, its cursor struct and a fake class record."""
    rng = random.Random(seed)
    unit = machine.alloc(0x40)
    machine.w32(unit, _u32(rng.choice((0, 1, 5))))     # player_data only asserts non-zero types
    pd = machine.alloc(0x80)
    for i in range(3):
        machine.w32(pd + PD_BASE + 4 * i, _u32(machine.alloc(0x10)))
    p = machine.alloc(0x40)
    machine.mu.mem_write(p, struct.pack("<H", tag & 0xFFFF))
    slot = machine.alloc(0x10)
    machine.w32(slot, p)
    return {"unit": unit, "pd": pd, "p": p, "slot": slot}


def verify(machine, rig, cfg, limit, claim=None):
    rig.pd_calls.clear()
    rig.log.clear()
    rig.script = {"pd": cfg["pd"]}

    p = cfg["p"]
    machine.w32(cfg["slot"], p)              # every call starts from the record itself
    tag_ok = machine.r16(p) == TAG
    end = _u32(p + RECORD_BYTES)
    # the real gate is unsigned <=; the mutant models a strict < that also drops equality
    fits = _u32(end) < _u32(limit) if claim == "limit_gate_strict" else _u32(end) <= _u32(limit)
    if claim == "tag_check_skipped":
        tag_ok = True
    aborted = not fits or not tag_ok

    machine.call(FUNC, cfg["slot"], _u32(limit), 0, ecx=cfg["unit"], limit=CALL_LIMIT)
    eax = _u32(machine.mu.reg_read(emu.UC_X86_REG_EAX))

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    if aborted:
        code = 0x12 if claim == "error_code_wrong" else 0x11
        require("return", eax, _u32(code))
        require("no player_data", rig.pd_calls, [])
        require("no helper calls", rig.log, [])
        require("cursor unchanged", machine.r32(cfg["slot"]), p)
        return

    require("return", eax, 0)
    require("player_data on the unit", rig.pd_calls, [cfg["unit"]])

    base = PD_BASE if claim != "pd_base_off_by_four" else PD_BASE - 4   # bug: records read one word early
    count = 3 if claim != "loop_count_off" else 2                        # bug: one difficulty short
    want = []
    for i in range(count):
        ptr = _u32(machine.r32(cfg["pd"] + base + 4 * i))
        src_a = _u32(p + 4 + 8 * i)
        src_b = _u32(p + 0x1C + 8 * i)
        if claim == "pair_order_swapped":
            want += [("link", ptr, src_a), ("copy", ptr, src_b)]         # bug: the two calls swap
        else:
            want += [("copy", ptr, src_a), ("link", ptr, src_b)]
    require("helper calls", rig.log, want)

    advanced = p if claim == "cursor_advance_wrong" else _u32(p + RECORD_BYTES)
    require("cursor", machine.r32(cfg["slot"]), _u32(advanced))


def run_case(machine, rig, cfg, limit, claim=None):
    try:
        verify(machine, rig, cfg, limit, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (p {cfg['p']}): {err}") from None


FIXED = (
    ("limit_short", {"tag": TAG}, "short"),         # P + 0x34 does not fit in arg1
    ("bad_tag", {"tag": 0x6667}, "wide"),           # the old save's stats tag instead
    ("boundary_ok", {"tag": TAG}, "exact"),         # the unsigned JBE accepts equality
    ("success", {"tag": TAG}, "wide"),
    ("second_cursor", {"tag": TAG}, "wide"),        # a fresh record; state is per call
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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

    def limit_for(mode, p):
        if mode == "exact":
            return _u32(p + RECORD_BYTES)           # the boundary itself
        if mode == "wide":
            return _u32(p + 0x1000)                 # well past the record
        return _u32(p + RECORD_BYTES - 4)           # just under the record's end

    made = 0
    cases = []
    for index, (name, over, mode) in enumerate(FIXED):
        cfg = build(machine, 9_000_201 + index * 101, tag=over["tag"])
        if name == "second_cursor":                 # same shape, fresh allocations
            cfg = build(machine, 8_000_301 + index, tag=over["tag"])
        cases.append((name, cfg, limit_for(mode, cfg["p"])))

    for _name, cfg, limit in cases:
        run_case(machine, rig, cfg, limit)
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        pick = rng.randrange(4)
        tag = TAG if pick in (0, 1) else 0x7701 ^ (rng.randrange(1 << 16))
        cfg = build(machine, args.seed + made, tag=tag)
        p = cfg["p"]
        delta = rng.choice((-8, -4, 0, 4, 8))       # around the boundary too
        limit = _u32(p + RECORD_BYTES + delta)
        run_case(machine, rig, cfg, limit)
        made += 1
    print(f"ok: {made} cases for FUN_0056a470 d2s_load_npc_flags")

    if args.mutation_check:
        claims = ("limit_gate_strict", "tag_check_skipped", "error_code_wrong",
                  "cursor_advance_wrong", "loop_count_off", "pair_order_swapped",
                  "pd_base_off_by_four")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(cases):
                    name, cfg, limit = cases[probe]
                else:
                    rng2 = random.Random(args.seed + 4000 + probe)
                    pick = rng2.randrange(3)
                    cfg = build(machine, args.seed + 5000 + probe, tag=TAG if pick else 0x6667)
                    p = cfg["p"]
                    delta = rng2.choice((-4, 0, 4))
                    limit = _u32(p + RECORD_BYTES + delta)
                try:
                    verify(machine, rig, cfg, limit, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0056a470.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()