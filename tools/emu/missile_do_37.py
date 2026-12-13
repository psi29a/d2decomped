# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_005b0aa0 (missile do 37) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_do_37.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b0aa0

FUN_005b0aa0 is one of the Missiles.txt srvDoFunc handlers: game-calls.tsv holds a data
reference from 0x73c7fc into the table at 0x73c768 (entry 37), and no call site exists — the
table dispatches to it, so XrefsTo stays empty. It takes a fastcall context in ECX and a holder
in EDX; the holder's signed +4 selects a row of the table at DAT_00744304 (base +0xb64, count
+0xb6c, entry stride 0x1a4). A null holder, a negative id, an id at or past the count and a zero
row answers 2 without touching anything else. Past the guards three blocks run over the row
fields +0x18/+0x1a/+0x1c against the compare dwords +0x38/+0x3c/+0x40: a block fires when its
field word is positive and FUN_0064a3b0(holder) equals that dword. Each fired block collects
FUN_0045ae20/df0 results (holder kind accessors), the sign-extended field word, the live
FUN_0064a210/FUN_0064a280 values over the holder's +0x20 sub-record and hands FUN_00552fd0 the
pair (context, holder); its answer becomes the second argument of FUN_0056ede0, which also takes
the five leftover stack slots (velocity difference result last pushed first). After the blocks a
tail jmp enters the do-1 handler FUN_005ae1f0 with the same pair and its answer is the return.

Stack note for a port: each fired block pushes eight dwords and consumes exactly eight — three
accessor calls clean one argument each and FUN_0056ede0 (RET 0x14) takes the other five as fastcall
tail parameters, so nothing leaks between blocks even though no instruction pops them by hand.

## The oracle

Cases build a holder (type word 3, an id into a prepared table block and a +0x20 sub-record with
known words) plus a context, point DAT_00744304 at a fresh block and preset what FUN_00552fd0,
FUN_0056ede0 and the tail handler answer. The three accessors over the holder's sub-record run
for real; the two kind accessors are hooked with controlled answers so blocks can distinguish
them from the field words. The log records each hook call in order with its registers and stack
arguments; the model recomputes each block's five-slot argument tuple from the same live values.
Modes cover a null holder, a negative id, an over-range id, a zero row, the three blocks firing,
no block firing (guards plus tail only) and a mixed run where the second block misses its compare
and the third field word is negative so it skips too. Mutants `tail_returns_2`,
`block_c_field_ignored`, `first_block_gates_all` and `stack_slot_order_swap` plant a fixed 2 from
the tail, an unsigned read of the field words, a cascade where the first block gates the rest and
swapped e/d slots in the five-tuple; each is caught when a generated case shows the mutant's
expectation disagreeing with the real run.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B0AA0
ID_TABLE_PTR = 0x744304   # base at +0xb64, count at +0xb6c, entry stride 0x1a4 (same block as T332)
ENTRY_STRIDE = 0x1A4
A1 = 0x45AE20             # kind accessor a: hooked, controlled answer
A2 = 0x45ADF0             # kind accessor b: hooked, controlled answer
F552 = 0x552FD0           # fastcall(context, holder): hooked, preset answer
F56E = 0x56EDE0           # fastcall + five stack slots (RET 0x14): hooked
TAIL = 0x5AE1F0           # the do-1 handler: tail jmp; hooked, its answer is the return
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def u32(v):
    return v & 0xFFFFFFFF


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []             # (name, payload) in real call order
        self.a_ans = (0, 0)       # the two kind accessors' answers
        self.res = 0              # what FUN_00552fd0 answers next
        self.final = 0            # what the tail handler answers

    def install(self):
        m = self.machine

        def a1(e):
            self.log.append(("A1", u32(m.mu.reg_read(UC_X86_REG_ECX))))
            return u32(self.a_ans[0])

        def a2(e):
            self.log.append(("A2", u32(m.mu.reg_read(UC_X86_REG_ECX))))
            return u32(self.a_ans[1])

        m.hook(A1, a1, 0)
        m.hook(A2, a2, 0)

        def f552(e):
            self.log.append(("552", (u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                    u32(m.mu.reg_read(UC_X86_REG_EDX)))))
            return u32(self.res)

        m.hook(F552, f552, 0)

        def f56e(e):
            args = (u32(m.mu.reg_read(UC_X86_REG_ECX)), u32(m.mu.reg_read(UC_X86_REG_EDX))) + \
                   tuple(u32(e.arg(i)) for i in range(5))
            self.log.append(("56E", args))
            return 0

        m.hook(F56E, f56e, 5)

        def tail(e):
            self.log.append(("TAIL", (u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                      u32(m.mu.reg_read(UC_X86_REG_EDX)))))
            return u32(self.final)

        m.hook(TAIL, tail, 0)


def build(machine, seed, rig):
    """One case: holder + context + table block; returns the observable contract."""
    rng = random.Random(seed)
    mode = seed % 7

    # the holder: type 3 so the live accessors read its sub-record
    y = u32(machine.alloc(0x60))
    machine.w32(y, 3)
    s = u32(machine.alloc(0x14))                         # +0x10 word must stay inside this block
    words = (rng.randrange(-9, 9), rng.randrange(-9, 9), rng.randrange(-9, 9), rng.randrange(-9, 9))
    for off, w in zip((0xa, 0xc, 0xe, 0x10), words, strict=False):     # +0xa e-live, +0xc d-live, velocity pair
        machine.mu.mem_write(s + off, struct.pack("<H", w & 0xFFFF))
    machine.w32(y + 0x14, s)                             # param_1[5] of the accessors is [Y+0x14]

    x = u32(machine.alloc(16))                           # the fastcall context
    if mode == 1:
        row_id = -rng.randrange(1, 4)                    # a negative id dies at the guard
    elif mode in (4, 5, 6):
        row_id = rng.randrange(0, 2)                     # play modes stay inside the two-slot block
    else:
        row_id = rng.randrange(0, 4)
    machine.w32(y + 4, row_id & 0xFFFFFFFF)

    # the ID table block: modes 0..3 break one guard, the rest use a real second row
    blk = u32(machine.alloc(ENTRY_STRIDE * 2, zero=True))
    count = 0 if mode == 2 else 2                        # mode 2 puts each id past the count
    if mode == 3:
        base = u32(-row_id * ENTRY_STRIDE)               # base + id*stride lands on 0
    else:
        base = blk                                       # row i is slot i inside this block
    machine.w32(blk + 0xB64, base & 0xFFFFFFFF)
    machine.w32(blk + 0xB6C, count & 0xFFFFFFFF)
    machine.mu.mem_write(ID_TABLE_PTR, struct.pack("<I", blk))

    vel = s16(words[2]) - s16(words[3])                  # FUN_0064a3b0 over the live record
    d_live, e_live = s16(words[1]), s16(words[0])        # FUN_0064a210/64a280
    rig.a_ans = (rng.randrange(1, 0x100), rng.randrange(1, 0x100))
    rig.res = rng.randrange(3, 0x7FFFFFFF)
    rig.final = rng.randrange(3, 0x7FFFFFFF)            # kept clear of the guard answer 2

    fires = [False, False, False]                        # which blocks run on this seed
    call_y = 0 if mode == 0 else y                       # mode 0 hands in a null holder
    outcome = ("ret", u32(rig.final))
    if mode in (0, 1, 2, 3):                             # the guards answer 2 with nothing called
        cfg = dict(machine=machine, x=x, y=y, call_y=call_y, vel=u32(vel), want=[],
                   outcome=("ret", u32(2)), fires=fires, mode=mode)
        return cfg

    entry = blk + row_id * ENTRY_STRIDE                  # row 0 or the second slot for this seed
    machine.w32(entry, 7)                                # filler; only five fields matter below
    field_words = [rng.randrange(1, 6)] * 3
    if mode == 5:                                        # negative words gate each block off
        field_words = [-1] * 3
    elif mode == 6:                                      # A fires; B misses its compare; C's word is negative
        field_words[2] = -2
    for i, w in enumerate(field_words):
        machine.mu.mem_write(entry + (0x18, 0x1a, 0x1c)[i], struct.pack("<H", w & 0xFFFF))
    cmps = [u32(vel), u32(vel) if mode == 4 else u32(vel + 1), u32(vel)]
    if mode == 6:
        cmps[1] = u32(vel + 1)                           # B's compare misses by design
    for i, c in enumerate(cmps):
        machine.w32(entry + (0x38, 0x3c, 0x40)[i], c)

    for i in range(3):                                   # the real code's own gate on the words just written
        fires[i] = field_words[i] > 0 and cmps[i] == u32(vel)

    groups = []
    for i in range(3):                                   # each block's four recorded calls, fired or not
        five = (u32(e_live), u32(d_live), field_words[i] & 0xFFFF, rig.a_ans[1], rig.a_ans[0])
        groups.append([("A1", y), ("A2", y), ("552", (x, y)), ("56E", (x, rig.res) + five)])
    want = []
    for i, on in enumerate(fires):                       # A1, A2, 552, then the five-slot 56E per block
        if on:
            want += groups[i]
    want.append(("TAIL", (x, y)))                        # the tail jmp runs past the guards

    cfg = dict(machine=machine, x=x, y=y, call_y=y, vel=u32(vel), want=want, outcome=outcome,
               fires=fires, groups=groups, mode=mode)
    return cfg


def verify(machine, rig, cfg, claim=None):
    """Base: the real run must match the built contract. With a mutant claim: report whether
    this case shows the mutant's expectation disagreeing with what really happened."""
    rig.log.clear()

    got = u32(machine.call(FUNC, ecx=cfg["x"], edx=cfg["call_y"], limit=CALL_LIMIT))
    outcome = ("ret", got)

    true_outcome = cfg["outcome"]
    if claim is None:
        want = cfg["want"]
        if outcome != true_outcome or rig.log != want:
            raise CaseFailure(
                f"run gave {outcome} log={rig.log}, contract says {true_outcome} "
                f"log={want}") from None
        return False

    # the mutant's predictions; anything outside their modes keeps the real answer
    if claim == "tail_returns_2":                       # the tail handler would answer 2
        pred = ("ret", u32(2))
        return outcome != pred and cfg["mode"] in (4, 5, 6)
    def log_for(fires):
        """The hook log a run with these block decisions must produce."""
        out = [entry for i, on in enumerate(fires) if on for entry in cfg["groups"][i]]
        out.append(("TAIL", (cfg["x"], cfg["y"])))
        return out

    def stock_ok():
        """The fixture must show the faithful contract before a mutant mismatch counts."""
        return outcome == cfg["outcome"] and rig.log == cfg["want"]

    if claim == "block_c_field_ignored":                # C fires whenever its compare matches
        mutant_fires = [cfg["fires"][0], cfg["fires"][1], True]   # compare-only gate for C
        return (cfg["mode"] == 6 and stock_ok()
                and rig.log != log_for(mutant_fires))
    if claim == "first_block_gates_all":                # a cascade from the first block
        mutant_fires = [cfg["fires"][0]] * 3
        return (cfg["mode"] in (4, 5, 6) and stock_ok()
                and rig.log != log_for(mutant_fires))
    if claim == "stack_slot_order_swap":                # e and d traded inside the five-slot tuple
        want = cfg["want"]
        swapped = []
        for name, payload in want:
            if name == "56E":
                x2, res, e_, d_ = payload[:4]
                swapped.append(("56E", (x2, res, d_, e_) + payload[4:]))
            else:
                swapped.append((name, payload))
        return rig.log != swapped and any(n == "56E" for n, _ in want)
    raise ValueError(f"unknown claim {claim!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261411)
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
            raise SystemExit(f"base case failed (seed {seed + made}, mode {(seed+made)%7}): "
                             f"{err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b0aa0 missile_do_37")

    if args.mutation_check:
        claims = ("tail_returns_2", "block_c_field_ignored", "first_block_gates_all",
                  "stack_slot_order_swap")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 42:       # each mode recurs within seven seeds
                cfg = build(machine, args.seed + 9100 + probe, rig)
                try:
                    caught = verify(machine, rig, cfg, claim=claim)
                except CaseFailure as err:
                    raise SystemExit(f"mutant {claim} broke the harness on seed "
                                     f"{args.seed + 9100 + probe}: {err}") from None
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b0aa0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()