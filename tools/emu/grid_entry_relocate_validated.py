# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00650ca0 (grid_entry_relocate_validated) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python grid_entry_relocate_validated.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00650ca0

FUN_00650ca0 relocates a record onto a new spot and reports whether it placed. Five
stack dwords, RET 0x14; XrefsTo for the entry came back empty (measured 2026-12-10).
Arg1 is a record o — word fields +2/+6 hold coordinates, +0x1c an owner pointer, +0x34
flags, +0x48/+0x4c/+0x50 room records — and args 4/5 are two more coordinates. Arg2 is
a pointer whose first dword must be 0 or 1: a null pointer or any other word value
raises the assert id 0x50d through FUN_00408a60 before anything else runs; arg3 gets no
check and is compared against [o+0x1c] further down.

With the guard held, o goes into FUN_0064ef10 (the grid occupancy helper): ECX =
[o+0x1c], EDX the zero-extended word at +2, and the stack carries word[o+6], arg3,
args 4/5, then the three room records at +0x48/+0x4c/+0x50 — seven dwords cleaned at
the callee. A nonzero answer ends the run with zero straight away; nothing else runs.
On zero the record's +0x34 flag takes bit 0 when [o+0x1c] differs from arg3, then
FUN_0064fb90 gets the shifted pair ((arg4<<16)+0x8000, (arg5<<16)+0x8000) with arg3
below it — the dynamic-pair setter chat.md documents. FUN_00463740 asks whether arg3's
room accepts the spot from args 5/4; a zero answer raises assert id 0x524. Only then
does FUN_006507b0 end the record on its own spot (missiles.md) and one comes back.

## The oracle

The four callees are hooked with their real stack cleanups (7, 3, 1 and 0 dwords), each
recording its call tuple and answer from a per-case table; the assert path is watched by
hooking FUN_00408a60 inert and raising on FUN_00681e09 with the id FUN_00408090 noted.
Checks are the return dword, each recorded tuple in order, the +0x34 flag read back from
memory and — on the early-exit path — that only the occupancy call ran and no byte of
the record moved. Mutants `early_return_zero`, `flag_or_dropped`, `relocate_skipped` and
`always_one` plant a follow-through past an occupied entry, a dropped flag bit, a
skipped dynamic-pair call and a forced one; each is caught at the default count and at
`--count 1`. Guard cases cover a null arg2 and an out-of-range first word; they must
raise 0x50d. A case with FUN_00463740 answering zero must raise 0x524.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x650CA0
GRID_MOVE = 0x64EF10
SET_PAIR = 0x64FB90
ACCEPTS = 0x463740
END_ON_SPOT = 0x6507B0
NOTE_ID = 0x408090            # the assert-id loader; 0x408a60 stays inert under it
PRINT_FATAL = 0x408A60
EXIT_HERE = 0x681E09
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached the assert path instead of returning."""

    def __init__(self, code):
        self.code = code


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []       # (address, tuple) in order
        self.answers = {}     # address -> stub return value
        self.ids = []         # assert ids seen through FUN_00408090

    def install(self):
        m = self.machine

        def rec(addr):
            def handler(e):
                if addr == GRID_MOVE:
                    tup = (_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                           _u32(e.mu.reg_read(UC_X86_REG_EDX))) + \
                          tuple(_u32(e.arg(i)) for i in range(7))
                elif addr == SET_PAIR:
                    tup = (_u32(e.mu.reg_read(UC_X86_REG_ECX)),) + \
                          tuple(_u32(e.arg(i)) for i in range(3))
                elif addr == ACCEPTS:
                    tup = (_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                           _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                           _u32(e.arg(0)))
                else:                                    # END_ON_SPOT reads ESI as the record
                    tup = (_u32(e.mu.reg_read(UC_X86_REG_ESI)),)
                self.calls.append((addr, tup))
                return self.answers.get(addr, 0)
            return handler

        m.hook(GRID_MOVE, rec(GRID_MOVE), 7)
        m.hook(SET_PAIR, rec(SET_PAIR), 3)
        m.hook(ACCEPTS, rec(ACCEPTS), 1)
        m.hook(END_ON_SPOT, rec(END_ON_SPOT), 0)

        def note_id(e):
            self.ids.append(_u32(e.arg(0)))
            return 0

        m.hook(NOTE_ID, note_id, 0)
        m.hook(PRINT_FATAL, lambda e: 0, 0)              # inert: the id is already noted

        def die(e):                                      # FUN_00681e09 ends the run in the oracle
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 0)


def build(machine, seed, rig):
    """One record; the mode picked from the seed drives which path runs."""
    rng = random.Random(seed)
    mode = seed % 6
    o = _u32(machine.alloc(0x58))
    owner_a = _u32(machine.alloc(8))                     # [o+0x1c] candidate pointer
    arg3 = _u32(machine.alloc(8)) if rng.randrange(2) else _u32(owner_a + 4)
    x_word = rng.randrange(1 << 16)                      # the word at +2 (EDX on GRID_MOVE entry)
    y_word = rng.randrange(1 << 16)                      # the word at +6 (arg 0 of GRID_MOVE)
    machine.w32(o + 2, x_word)
    machine.w32(o + 6, y_word)
    same_owner = mode == 2                                # equality branch of the flag test
    machine.w32(o + 0x1c, _u32(arg3 if same_owner else owner_a))
    machine.w32(o + 0x34, rng.choice((0, 2, 8)))         # bit 0 starts clear on the hit paths' tests
    for off in (0x48, 0x4c, 0x50):
        machine.w32(o + off, _u32(machine.alloc(8)))
    guard = _u32(machine.alloc(8))
    a4 = rng.randrange(1 << 16)
    a5 = rng.randrange(1 << 16)

    rig.answers.clear()                                   # one case's answers at a time
    fatal_want = None
    if mode == 0:                                         # occupied entry: early zero, nothing else runs
        rig.answers[GRID_MOVE] = rng.choice((1, 2, 0x80))
        arg2 = _u32(guard)
    elif mode == 4:                                       # null arg2
        fatal_want = 0x50d
        arg2 = 0
    else:                                                 # modes 1-3 and 5 keep a valid guard word
        machine.w32(guard, rng.choice((0, 1)))
        arg2 = _u32(guard)
        if mode == 1:                                     # clean placement with the flag bit taken
            rig.answers.update({GRID_MOVE: 0, ACCEPTS: 1})
        elif mode == 2:                                   # clean placement, owner already equal
            rig.answers.update({GRID_MOVE: 0, ACCEPTS: 1})
        elif mode == 3:                                   # subtile rejected by arg3's room
            rig.answers.update({GRID_MOVE: 0, ACCEPTS: 0})
            fatal_want = 0x524
        else:                                             # out-of-range first word in the guard cell
            machine.w32(guard, rng.choice((2, 5)))
            fatal_want = 0x50d

    return dict(o=o, arg2=arg2, arg3=_u32(arg3), a4=a4, a5=a5, x_word=x_word, y_word=y_word,
                same_owner=same_owner, fatal_want=fatal_want)


def verify(machine, rig, cfg, claim=None):
    rig.calls.clear()
    rig.ids.clear()
    o = _u32(cfg["o"])
    before = machine.read(o, 0x58)

    def run():
        return machine.call(FUNC, o, _u32(cfg["arg2"]), _u32(cfg["arg3"]),
                            _u32(cfg["a4"]), _u32(cfg["a5"]), limit=CALL_LIMIT)

    if cfg["fatal_want"] is not None:
        try:
            got = run()
        except Fatal as err:
            if err.code != cfg["fatal_want"]:
                raise CaseFailure(f"raised 0x{err.code:x} want 0x{cfg['fatal_want']:x}") from None
            return
        raise CaseFailure(f"case returned 0x{got:08x} instead of the assert path")

    got = run()
    occupied = rig.answers.get(GRID_MOVE, 0) != 0
    want_early = occupied and claim != "early_return_zero"
    a4, a5, arg3 = _u32(cfg["a4"]), _u32(cfg["a5"]), _u32(cfg["arg3"])
    takes_bit = not cfg["same_owner"]

    # --- which calls must have run, in order ---
    exp_calls = [GRID_MOVE] if want_early else [GRID_MOVE, SET_PAIR, ACCEPTS, END_ON_SPOT]
    if claim == "relocate_skipped" and not want_early:   # plant a port that skips the dynamic pair
        exp_calls.remove(SET_PAIR)
    got_addrs = [addr for addr, _ in rig.calls]
    if got_addrs != exp_calls:
        raise CaseFailure(f"calls {[hex(a) for a in got_addrs]} want {[hex(a) for a in exp_calls]}")

    # --- the flag bit ---
    now = _u32(machine.r32(o + 0x34))
    if not want_early or claim == "early_return_zero":   # `early_return_zero` plants a follow-through
        want_bit = takes_bit and claim != "flag_or_dropped"
        if (now & 1) != (1 if want_bit else 0):
            raise CaseFailure(f"+0x34 flag 0x{now:08x} bit 0 want {want_bit}")
    elif machine.read(o, 0x58) != before:
        raise CaseFailure("early exit moved record bytes")

    # --- the return dword ---
    want_ret = 1 if claim == "always_one" else (0 if want_early else 1)
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want {want_ret}")

    # --- the call tuples ---
    owner_now = _u32(machine.r32(o + 0x1c))
    want_tups = [
        (GRID_MOVE, (owner_now, cfg["x_word"], cfg["y_word"], arg3, a4, a5,
                     _u32(machine.r32(o + 0x48)), _u32(machine.r32(o + 0x4c)),
                     _u32(machine.r32(o + 0x50)))),
        (SET_PAIR, (_u32((a5 << 16) + 0x8000), _u32((a4 << 16) + 0x8000),
                    _u32((a5 << 16) + 0x8000), arg3)),
        (ACCEPTS, (arg3, a4, a5)),
        (END_ON_SPOT, (o,)),
    ]
    if want_early:
        want_tups = want_tups[:1]
    if claim == "relocate_skipped":
        want_tups = [t for t in want_tups if t[0] != SET_PAIR]
    got_tups = list(rig.calls)
    if got_tups != want_tups:
        raise CaseFailure(f"tuples {got_tups} want {want_tups}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261237)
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
        cfg = build(machine, seed + made, rig)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00650ca0 grid_entry_relocate_validated")

    if args.mutation_check:
        claims = ("early_return_zero", "flag_or_dropped", "relocate_skipped", "always_one")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = build(machine, args.seed + 9000 + probe, rig)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00650ca0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()