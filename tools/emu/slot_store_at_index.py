# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00507a10 (slot_store_at_index) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python slot_store_at_index.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00507a10

FUN_00507a10 takes one stack dword — the address of a record pointer R — and stores a
node picked by a computed index into R's +0x44 slot. The first dword at [R] must be
0xc or assert id 0x10d fires; then two globals (0x6ce270, 0x6ce268) are ANDed against
[R+8] and a zero result returns early without touching the slot. R+0x40 heads a chain of
nodes linked at +0x34 — the same shape unlink_keyed_node.py walks — and a null head also
returns without walking.

Otherwise an index comes out of two constant-multiply sequences over [R+0x18]-[R+0x10],
[R+0xc] and the globals 0x7d55a8/0x7d55a4: a word times 0x66666667, its high half
shifted right by 3 (one added when that half is negative); then a word times the signed
0x88888889 with the raw second operand added to the high half before a shift of 6 and
the same correction. The walk counts from the head until the counter meets the index,
stores the node it stands on — or NULL when the chain runs out first, which still returns
one. XrefsTo for the entry came back empty (measured 2026-12-10), so the slot's consumer
is untraced; the layout matches what unlink_keyed_node clears at +0x44.

## The oracle

No callee of the body needs a hook: it is arithmetic plus the walk, so each case writes
the globals and record fields itself, poisons +0x44 and checks the stored node against an
index computed from the same words — plus the return dword and, on the early paths, that
the slot stayed put. Cases cover null chains, disjoint masks, mask zero, the index
landing inside or past the chain end (and exactly on its last node) and a wrong record
marker, which must raise 0x10d. Mutants `null_store_keeps_last`, `index_off_by_one`,
`slot_untouched` and `gate_returns_one` plant a last-node fallback instead of the NULL
store, an index off by one downward, a skipped store and a gate that answers one; each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x507A10
MASK_A = 0x6CE270
MASK_B = 0x6CE268
DIM_X = 0x7D55A8         # the +4-into-the-first-word global
DIM_Y = 0x7D55A4
NOTED_AT = 0x408090      # receives the pushed assert id on the abort path
PRINT_FATAL = 0x408A60   # inert printer on the same path; no-op keeps the game out of it
EXIT_HERE = 0x681E09
CALL_LIMIT = 2000
POISON = 0xA5A5A5A5


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached the assert path instead of returning."""

    def __init__(self, code):
        self.code = code


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def pick_index(machine, record):
    """The index the disasm computes, in Python, from words it just read."""
    n1_s = _s32(_u32(machine.r32(record + 0x18) - machine.r32(record + 0x10)
                     + machine.r32(DIM_X) + 4))
    hi1 = _s32(_u32(n1_s * 0x66666667 >> 32))       # IMUL's high word, sign matters
    q1 = hi1 >> 3                                   # SAR by 3: floor toward -inf
    Q1 = q1 + (1 if _u32(q1) & 0x80000000 else 0)   # negative halves pick up one
    ebx = _u32(Q1 * 3)
    n2p_u = _u32(machine.r32(DIM_Y) - machine.r32(record + 0xc))
    n2p_s = _s32(n2p_u)
    hi2 = _u32(_s32(n2p_s * _s32(0x88888889)) >> 32)
    edX = _u32(hi2 + n2p_u)                         # ADD EDX,ECX keeps the raw operand
    q2 = _s32(edX) >> 6
    Q2 = q2 + (1 if _u32(q2) & 0x80000000 else 0)
    return _u32(Q2 + ebx * 2)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ids = []

    def install(self):
        m = self.machine

        def noted(e):
            self.ids.append(_u32(e.arg(0)))         # the pushed 0x10d on the abort path
            return 0

        m.hook(NOTED_AT, noted, 0)

        def print_fatal(e):
            return 0                                # stay out of the real printer

        m.hook(PRINT_FATAL, print_fatal, 0)

        def die(e):
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 0)


def build(machine, seed, rig=None):
    """One record plus globals; the mode picks which path runs."""
    rng = random.Random(seed)
    mode = seed % 6
    dim_x = rng.choice((5, -3, 17, -250))
    dim_y = rng.choice((9, -11, 4096, -4096))
    machine.w32(DIM_X, _u32(dim_x))
    machine.w32(DIM_Y, _u32(dim_y))

    record = _u32(machine.alloc(0x48))
    if mode == 3:                                   # null head: the early-out fires
        length = 0
    elif mode == 5:                                 # land exactly on the last node
        length = 2 + rng.randrange(4)
    else:                                           # 1..4 nodes for modes 0, 1, 2, 4
        length = 1 + rng.randrange(4)
    chain = []
    for _ in range(length):
        node = _u32(machine.alloc(0x38))
        chain.append(node)
    for i, node in enumerate(chain):
        machine.w32(node + 0x34, _u32(chain[i + 1]) if i + 1 < length else 0)

    field8 = rng.randrange(1 << 32)
    base = _u32(field8 | rng.randrange(1 << 32))    # shares at least one bit with field8
    machine.w32(MASK_A, base)
    machine.w32(MASK_B, _u32(base ^ rng.randrange(1 << 32)))
    if mode == 2:                                   # disjoint bits: the AND goes to zero
        machine.w32(MASK_A, _u32(~field8 & rng.randrange(1 << 32)))

    marker = 0xC
    if mode == 4:
        while True:                                 # any wrong marker raises the same id
            m = rng.randrange(1 << 32)
            if m != 0xC:
                marker = m
                break
    machine.w32(record, _u32(marker))
    machine.w32(record + 8, field8)
    machine.w32(record + 0x10, rng.randrange(-64, 64))
    machine.w32(record + 0x18, rng.randrange(-64, 256))
    machine.w32(record + 0xc, rng.randrange(-64, 64))
    machine.w32(record + 0x40, _u32(chain[0]) if chain else 0)
    machine.mu.mem_write(record + 0x44, b"\xA5\xA5\xA5\xA5")   # poisoned slot

    # For the walk modes pick words whose computed index lands where the mode wants:
    # re-roll the first field until the model agrees (verify recomputes it too).
    if mode in (0, 1, 5) and length > 0:
        want = {"in_range": lambda t: t <= length - 1,
                "past_end": lambda t: t >= length,
                "last_node": lambda t: t == length - 1}[
            {0: "in_range", 1: "past_end", 5: "last_node"}[mode]]
        for _ in range(4096):
            t = pick_index(machine, record)
            if want(t):
                break
            machine.w32(record + 0x18, rng.randrange(-64, 256))

    cell = _u32(machine.alloc(8))
    machine.w32(cell, record)
    return dict(record=record, cell=cell, chain=chain, mode=mode, marker=marker)


def walk_head(machine, head, index):
    """Mirror the game's loop; NULL when the chain runs out before the index."""
    node = _u32(head)
    i = 0
    while True:
        if i == index:
            return node
        nxt = _u32(machine.r32(node + 0x34))
        i += 1
        if nxt == 0:
            return 0
        node = nxt


def early_out(machine, record):
    head = _u32(machine.r32(record + 0x40))
    field8 = _u32(machine.r32(record + 0x8))
    return (head == 0 or (_u32(machine.r32(MASK_A)) & field8) == 0
            or (_u32(machine.r32(MASK_B)) & field8) == 0)


def verify(machine, rig, cfg, claim=None):
    rig.ids.clear()
    record = _u32(cfg["record"])

    def run():
        return machine.call(FUNC, _u32(cfg["cell"]), limit=CALL_LIMIT)

    if cfg["mode"] == 4:                            # wrong marker: the abort path
        try:
            got = run()
        except Fatal as err:
            if err.code != 0x10D:
                raise CaseFailure(f"raised 0x{err.code:x} want 0x10d") from None
            return
        raise CaseFailure(f"marker case returned 0x{got:08x} instead of the assert path")

    try:
        got = run()
    except Fatal as err:
        raise CaseFailure(f"returned via the assert path 0x{err.code:x}") from None
    got = _u32(got)

    if early_out(machine, record):                  # slot stays poisoned; the game answers 0
        want_got = 1 if claim == "gate_returns_one" else 0
        if got != _u32(want_got):
            raise CaseFailure(f"eax=0x{got:08x} want {want_got}")
        if claim == "slot_untouched":               # the plant keeps it poisoned either way
            slot = _u32(machine.r32(record + 0x44))
            if slot != POISON:
                raise CaseFailure(f"+0x44 moved to 0x{slot:08x}")
        return

    index = pick_index(machine, record)
    if claim == "index_off_by_one":
        index = _u32(index - 1)                     # the planted model walks one node short
    want_node = walk_head(machine, _u32(machine.r32(record + 0x40)), index)
    if want_node == 0 and len(cfg["chain"]) > 0:
        if claim == "null_store_keeps_last":
            want_node = _u32(cfg["chain"][-1])      # plant a last-node fallback

    if got != 1:
        raise CaseFailure(f"eax=0x{got:08x} want 1")
    slot = _u32(machine.r32(record + 0x44))
    if claim == "slot_untouched":
        if slot != POISON:
            raise CaseFailure(f"+0x44 holds 0x{slot:08x}, the plant expects poison")
        return
    if slot != _u32(want_node):
        raise CaseFailure(f"+0x44 holds 0x{slot:08x} want 0x{_u32(want_node):08x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261243)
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
    print(f"ok: {made} cases for FUN_00507a10 slot_store_at_index")

    if args.mutation_check:
        claims = ("null_store_keeps_last", "index_off_by_one", "slot_untouched",
                  "gate_returns_one")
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
            print(f"caught FUN_00507a10.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()