# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051763c (node_drain) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_drain.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051763c

FUN_0051763c is a thiscall drain over a list head in ECX (no stack argument,
plain `ret`). With n = the signed dword at [S+8], it loops while n > 0; inside
the loop it pushes n and calls FUN_005175f1, which takes p = list_node_ptr(S,n)
(`*S + n`, since n is never zero there) and removes that node through
FUN_005174e2: with q = [p], when q is zero nothing happens; otherwise r =
~[p+4] when [p+4] is negative (signed), else r = [p+4] + (p - [[p]+4]), then
*r = q, [q+4] = [p+4], and finally [p] = 0 and [p+4] = 0. The head's count
field is re-read every pass; nothing else in the loop touches S, so a drain
started with n > 0 only ends when a removal zeroes [S+8] (a node at S+4 is
removed) or redirects *S so the next address differs. EAX is zero on every
return path (the exit block XORs it).

The two direct callers FUN_00517658 and FUN_005176d3 are identical wrappers
({ECX=S; call this function; tail-call FUN_005174e2 with S+4}) and themselves
have no callers (XrefsTo 0, measured 2026-12-04); a dword scan of the image
for their addresses finds none. A short code stub at 0x6cb401 loads the static
address 0x72fa14 and calls this function - an unreachable fragment in .text
next to 0xCC padding; no data reference points at it.

A removal whose node has [p] == 0 is a no-op: FUN_005174e2 tests [p], jumps to its
exit block and returns before writing either dword at p (measured in the image at
0x5174e8..0x517506). A drain that reaches such a node would loop forever, so the
drain fixtures below never do; the no-op is pinned instead by a direct call
(`zero_link_case`), which is what makes the model's early exit testable. Every
drain fixture ends
deterministically (a removal lands on S+4 and zeroes the count there, or a
removal's link write redirects *S and the next pass lands on S+4). The oracle
builds those fixtures inside one arena - every pointer field stays inside it -
calls the function, and requires every dword of the arena plus both guard rings
to match an independent model simulated from the initial arena alone.
`--mutation-check` plants one defect at a time in the model; each must be
caught (a mutant that makes the loop run away is caught by the instruction
budget or by the model's own iteration cap).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x51763C
M32 = 0xFFFFFFFF

ARENA = 1024                  # bytes the drain may touch
GUARD = 64                    # patterned guard ring on each side, must survive
LIMIT = 200_000               # instruction budget per case
MODEL_MAX_ITERS = 4096        # cap for the model simulation
ZERO_LINK = 0x5174E2          # FUN_005174e2; ECX a node, q = [node] == 0 returns untouched

PATTERN = bytes((i * 7 + 5) & 0xFF for i in range(ARENA))
GUARD_PATTERN = bytes((i * 13 + 3) & 0xFF for i in range(GUARD))


def s32(v):
    v &= M32
    return v - (1 << 32) if v >> 31 else v


class FixtureError(Exception):
    pass


class Slots:
    """Non-overlapping arena reservations."""

    def __init__(self, rng):
        self.rng = rng
        self.spans = []

    def reserve(self, off, size):
        if off < 0 or off + size > ARENA:
            raise FixtureError("slot outside the arena")
        for s, e in self.spans:
            if off < e and s < off + size:
                raise FixtureError(f"slot overlap at {off:#x}")
        self.spans.append((off, off + size))

    def free(self, size, low=16):
        for _ in range(400):
            off = self.rng.randrange(low, ARENA - size - 8, 4)
            if not any(off < e and s < off + size for s, e in self.spans):
                self.reserve(off, size)
                return off
        raise FixtureError("arena too crowded")


class Fixture:
    """A list head plus its nodes; builds the initial arena image."""

    def __init__(self, base, rng):
        self.base = base            # absolute address of the arena
        self.rng = rng
        self.slots = Slots(rng)
        self.img = bytearray(PATTERN)
        self.S = None               # absolute address of the head

    def w(self, off, val):
        struct.pack_into("<I", self.img, off, val & M32)

    # ---- families ------------------------------------------------------
    def empty(self, n):
        """Count exits at once; nothing anywhere may be written."""
        so = self.slots.free(16)
        s = self.base + so
        self.S = s
        self.w(so + 8, n)
        self.w(so, 0x12345678)          # unread on this path
        self.w(so + 4, 0x9abcdef0)

    def single(self, n):
        """One removal that lands on S+4 and zeroes the count there."""
        so = self.slots.free(16)
        s = self.base + so
        self.S = s
        qo = self.slots.free(12)        # node at [S+4]; the link write hits qo+4
        to = self.slots.free(8)         # scratch target of *r
        t = self.base + to
        self.w(so, (s + 4 - n) & M32)   # *S so that p = *S + n = S+4
        self.w(so + 4, self.base + qo)  # [S+4] = q, the node address
        self.w(so + 8, n)               # the count the loop reads each pass
        self.w(qo, 0x2468ace1)          # q's own field; only extra-write mutants touch it
        self.w(qo + 4, (n + (s + 4) - t) & M32)   # prep: r = n + ((S+4) - prep) = T

    def neg_link(self):
        """A removal whose link write leaves a negative count in [S+8]."""
        so = self.slots.free(16)
        s = self.base + so
        self.S = s
        po = self.slots.free(12)        # the removed node P
        ro = self.slots.free(8)         # scratch target R of *r
        r = self.base + ro
        nxt = (~r) & M32                # negative, so list_pos returns ~nxt = R
        n = 4
        self.w(so, (self.base + po - n) & M32)   # *S so that p = *S + n = P
        self.w(so + 4, 0x9abcdef0)
        self.w(so + 8, n)               # initial count; the link write replaces it
        self.w(po, s + 4)               # q = S+4, so [q+4] = [S+8] <- nxt
        self.w(po + 4, nxt)

    def redirect(self, n):
        """Two passes: the first redirects *S, the second lands on S+4."""
        if not 24 <= n <= 40:
            raise FixtureError("redirect needs 24 <= n <= 40")
        so = self.rng.randrange(96, ARENA - 192, 4)
        self.slots.reserve(so, 16)
        s = self.base + so
        self.S = s
        do = so + 4 - n                 # node D at S+4-n: below the head, far enough
        self.slots.reserve(do, 12)
        p1o = self.slots.free(12)       # first removed node P1 (p1 = C + n)
        q2o = self.slots.free(12)       # node at [S+4] for the second pass
        t2o = self.slots.free(8)        # scratch target of the second *r
        p1, q2, t2 = self.base + p1o, self.base + q2o, self.base + t2o
        nxt = self.rng.choice([0, 1, 7, 255])
        c = (p1 - n) & M32              # initial *S; never dereferenced
        self.w(so, c)
        self.w(so + 4, q2)
        self.w(so + 8, n)
        self.w(p1o, s + 4 - n)          # [P1] = D, so the redirect stores D in *S
        self.w(p1o + 4, nxt)            # nonnegative -> positive list_pos path
        self.w(do + 4, (p1 + nxt - s) & M32)    # prep: r = nxt + (P1 - prep) = S
        self.w(q2o + 4, (n + (s + 4) - t2) & M32)  # second-pass prep: r2 = T2

    def build(self, spec):
        family, *arg = spec
        getattr(self, family)(*arg)


def simulate(fx, mutation=None):
    """Expected arena after the call, from the fixture's initial image alone."""
    exp = bytearray(fx.img)
    base, s = fx.base, fx.S

    def rd(addr):
        off = addr - base
        if not 0 <= off <= ARENA - 4:
            raise FixtureError(f"read at {addr:#x} outside the arena")
        return struct.unpack_from("<I", exp, off)[0]

    def wr(addr, val):
        off = addr - base
        if not 0 <= off <= ARENA - 4:
            raise FixtureError(f"write at {addr:#x} outside the arena")
        struct.pack_into("<I", exp, off, val & M32)

    iters = 0
    while True:
        cnt = rd(s + 8)
        run = cnt != 0 if mutation == "loop_unsigned" else s32(cnt) > 0
        if not run:
            break
        iters += 1
        if iters > MODEL_MAX_ITERS:
            raise FixtureError("model did not terminate")
        p = (rd(s) + cnt) & M32                     # list_node_ptr(S, n), n != 0
        q = rd(p)
        if q == 0:                                   # FUN_005174e2 returns before any store
            break
        if q != 0:
            nxt = rd(p + 4)
            neg = s32(nxt) < 0
            if neg and mutation == "neg_next_not_complemented":
                r = (nxt + (p - rd(q + 4))) & M32    # bug: positive formula on a negative link
            elif neg:
                r = (~nxt) & M32
            else:
                r = (nxt + (p - rd(q + 4))) & M32
            if mutation != "head_link_dropped":      # *r = q: the old-head link
                wr(r, q)
            if mutation != "next_field_not_copied":
                wr(q + 4, nxt)
        if mutation != "head_not_zeroed":
            wr(p, 0)
        if mutation != "count_not_zeroed":
            wr(p + 4, 0)
        if mutation == "q_extra_zeroed" and q:
            wr(q, 0)
        if mutation == "terminates_after_first_removal":
            break
    return exp


MUTATIONS = [
    "head_link_dropped",
    "next_field_not_copied",
    "head_not_zeroed",
    "count_not_zeroed",
    "q_extra_zeroed",
    "neg_next_not_complemented",
    "loop_unsigned",
    "terminates_after_first_removal",
    "zero_link_zeroed_anyway",   # the q == 0 early exit would clear p
]

FIXED_SPECS = [
    ("empty", 0),                 # count zero: the loop never runs
    ("empty", -1),                # signed-negative count exits too
    ("empty", -(1 << 31)),        # INT_MIN: kills an unsigned reading of the test
    ("single", 2),                # removal lands on S+4, positive list_pos path
    ("neg_link",),                # negative [p+4]: ~next link write ends the loop
    ("redirect", 24),             # two passes; *S redirected, then S+4
    ("redirect", 33),
]


def random_spec(rng):
    pick = rng.random()
    if pick < 0.35:
        return ("single", rng.randrange(1, 65))
    if pick < 0.65:
        return ("redirect", rng.randrange(24, 41))
    if pick < 0.85:
        return ("neg_link",)
    return ("empty", rng.choice([0, -1, -(1 << 31), -7]))


class CaseFailure(Exception):
    pass


def zero_link_case(machine, base, mutation=None):
    """Pin the q == 0 path of FUN_005174e2 with a direct call: no store at all."""
    img = bytearray(PATTERN)
    p_off = 0x100
    struct.pack_into("<II", img, p_off, 0, 0x12345678)
    machine.mu.mem_write(base, bytes(img))
    machine.call(ZERO_LINK, ecx=base + p_off, limit=LIMIT)
    got = bytes(machine.read(base, ARENA))
    want = bytearray(img)
    if mutation == "zero_link_zeroed_anyway":        # bent: the no-op path still clears p
        struct.pack_into("<II", want, p_off, 0, 0)
    return None if got == bytes(want) else "the q == 0 path wrote through p"


def run_case(machine, base, rng, spec, mutation=None):
    fx = Fixture(base, rng)
    fx.build(spec)
    machine.mu.mem_write(base - GUARD, GUARD_PATTERN)
    machine.mu.mem_write(base, bytes(fx.img))
    machine.mu.mem_write(base + ARENA, GUARD_PATTERN)
    eax = machine.call(ADDR, ecx=fx.S, limit=LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    if eax != 0:
        raise CaseFailure(f"EAX is {eax:#x}; the exit path zeroes it")
    got = machine.read(base, ARENA)
    want = bytes(simulate(fx, mutation))
    for i in range(0, ARENA, 4):
        if got[i:i + 4] != want[i:i + 4]:
            raise CaseFailure(
                f"arena differs at +{i:#x} (word {i // 4}): "
                f"got {got[i:i + 4].hex()} want {want[i:i + 4].hex()}")
    if machine.read(base - GUARD, GUARD) != GUARD_PATTERN:
        raise CaseFailure("leading guard ring modified")
    if machine.read(base + ARENA, GUARD) != GUARD_PATTERN:
        raise CaseFailure("trailing guard ring modified")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    buf = machine.alloc(ARENA + 2 * GUARD)
    base = buf + GUARD
    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(FIXED_SPECS))
    specs = list(FIXED_SPECS) + [random_spec(rng) for _ in range(n_random)]

    failures = 0
    for index, spec in enumerate(specs):
        try:
            run_case(machine, base, rng, spec)
        except (CaseFailure, FixtureError, RuntimeError) as e:
            failures += 1
            print(f"case {index} {spec}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    zero_link = zero_link_case(machine, base)
    if zero_link:
        raise SystemExit(f"q == 0 direct call: {zero_link}")
    print(f"{len(specs)} cases ok, q == 0 no-op pinned")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, spec in enumerate(specs):
                try:
                    run_case(machine, base, rng, spec, mutation=mutation)
                except (CaseFailure, FixtureError, RuntimeError):
                    caught_at = f"case {index} {spec}"
                    break
            if caught_at is None and mutation == "zero_link_zeroed_anyway" \
                    and zero_link_case(machine, base, mutation) is not None:
                caught_at = "the q == 0 direct call"
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            else:
                print(f"mutant {mutation}: caught by {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()