# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00423100 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python sbig_sub_core.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423100

`sbig_sub_core` (0x423100..0x423247, stdcall RET 8, stack arguments a and
b, destination block passed implicitly in ESI by sbig_sub FUN_00423ac0)
subtracts b from a digit-wise into the destination SBig block, writing
words at destination index +0x10 onward. The blocks share the SBig layout
(+0 capacity in dwords, +4 used count, +8 buffer pointer, +0xc grow step,
+0x10 first-digit index).

Per iteration i (from 0), with A = a[+0x10] + i and B = b[+0x10] + i:

    the iteration stops only when A >= a's used count AND B >= b's
    used count; while a still has digits, b's missing digits read as 0
    (and the mirror holds), so the count is max(a-remainder,
    b-remainder, 0).
    A_in = a's digit at A when A is below a's count, else 0; B_in the
    same for b.
    diff = A_in - B_in (mod 2^32), borrow = (A_in < B_in) unsigned.
    lo = L1 + diff (mod 2^32), carry = the overflow of that add.
    hi = L2 - borrow + carry (mod 2^32); lo goes to the destination
    buffer at index wd + i.
    the accumulator rotates: L1 <- hi; L2 <- 0xFFFFFFFF when hi has its
    top bit set, else 0. (The JA at 0x42317d reads flags left by
    XOR EAX,EAX and is dead; the live test is CMP EDX,0x80000000 / JC.)

Before writing a word, when wd + i >= the destination's used count:
    n1 = wd + i + 1; when n1 > capacity, round n1 up to a multiple of
    the grow step (step 0 at +0xc first asks sbig_grow_step FUN_004210a0
    with n1) and call sbig_resize FUN_004216e0 with that size; then
    FUN_0041d300 (zero fill, RET 8) gets buffer + used*4 and
    (wd + i - used)*4 + 4, and the used count becomes n1.
On the stop path (0x423206): n2 = wd + i; when n2 is above both the used
count and the capacity, the same round-up and resize run with n2 (no
+1); the used count then becomes n2 unconditionally. EAX on return is
the leftover accumulator and is not observed.

Fixtures per case: a and b blocks with seeded digit buffers, and a
destination block whose buffer is seeded with decoy words (the zero fill
is hooked, so untouched buffer words keep their decoys). The three
callees are hooked as recorders; the grow step query answers a scripted
value of at least 1 (a 0 answer would fault the DIV at 0x4231b7). The
observables are the logged call list, the destination block fields and
the destination buffer words after the run.

The fixed cases take the plain subtract, the borrow chain, the a-longer
and b-longer remainder paths, both grow gates (step 0 and step set), the
exit grow, the capacity boundary n1 == cap, digit offsets wd/ra/rb, the
empty operands and the sign-fill rotation. `--mutation-check` plants one
defect per run; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x423100                  # sbig_sub_core
FN_GROW_STEP = 0x4210A0          # FUN_004210a0 sbig_grow_step (ret 4)
FN_RESIZE = 0x4216E0             # FUN_004216e0 sbig_resize (ret 4)
FN_ZERO_FILL = 0x41D300          # FUN_0041d300 zero fill (ret 8)
DECOY = 0x5A5A5A5A
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 100000


def model(case, mutation=None):
    """What the function should do, from the case spec."""
    events = []
    dst = case["dst"]
    dbuf = case["dbuf"]
    na, ra = case["na"], case["ra"]
    nb, rb = case["nb"], case["rb"]
    a_words, b_words = case["a_words"], case["b_words"]
    cap, used, step = case["cap"], case["used"], case["step"]
    wd = case["wd"]
    grow = case["grow_step"]
    words = list(case["dst_seed"])
    count = used
    l1 = 0
    l2 = 0
    i = 0
    while True:
        a_ok = ra + i < na
        b_ok = rb + i < nb
        if mutation == "loop_or_terminate":
            if not a_ok or not b_ok:
                break
        elif not a_ok and not b_ok:
            break
        a_in = a_words[ra + i] if a_ok else 0
        b_in = b_words[rb + i] if b_ok else 0
        if mutation == "diff_swapped":
            diff = (b_in - a_in) & MASK32
            borrow = 1 if b_in < a_in else 0
        else:
            diff = (a_in - b_in) & MASK32
            borrow = 1 if a_in < b_in else 0
        lo = (l1 + diff) & MASK32
        carry = 1 if l1 + diff > MASK32 else 0
        if mutation == "carry_dropped":
            hi = (l2 - borrow) & MASK32
        elif mutation == "borrow_dropped":
            hi = (l2 + carry) & MASK32
        else:
            hi = (l2 - borrow + carry) & MASK32
        l1 = hi
        if mutation == "sign_fill_zero":
            l2 = 0
        else:
            l2 = 0xFFFFFFFF if hi >= 0x80000000 else 0
        w = wd + i
        gate = w > count if mutation == "inloop_gate_used" else w >= count
        if gate:
            n1 = w + 1
            cap_gate = n1 >= cap if mutation == "grow_gate_cap" else n1 > cap
            if cap_gate:
                st = step
                if st == 0:
                    if mutation == "step_zero_no_call":
                        st = 1
                    else:
                        events.append(("4210a0", dst, n1))
                        st = grow
                if mutation == "roundup_exact":
                    size = n1 - n1 % st
                else:
                    rem = n1 % st
                    size = n1 if rem == 0 else n1 + st - rem
                events.append(("4216e0", dst, size))
            if mutation == "zerofill_bytes_off":
                nbytes = (w - count) * 4
            else:
                nbytes = (w - count) * 4 + 4
            if mutation == "zerofill_ptr_off":
                zptr = dbuf
            else:
                zptr = dbuf + count * 4
            events.append(("41d300", zptr, nbytes))
            count = w if mutation == "count_update_i" else n1
        widx = i if mutation == "write_index_i" else w
        words[widx] = lo
        i += 1
    n2 = wd + i
    over = n2 >= count if mutation == "exit_gate_used" else n2 > count
    if over and n2 > cap:
        gn = n2 + 1 if mutation == "exit_plus_one" else n2
        st = step
        if st == 0:
            events.append(("4210a0", dst, gn))
            st = grow
        rem = gn % st
        size = gn if rem == 0 else gn + st - rem
        events.append(("4216e0", dst, size))
    count = n2
    return {"events": events,
            "dst_fields": (cap, count, dbuf, step, wd),
            "dbuf_words": words}


MUTATIONS = ("loop_or_terminate", "diff_swapped", "carry_dropped",
             "borrow_dropped", "sign_fill_zero", "inloop_gate_used",
             "grow_gate_cap", "step_zero_no_call", "roundup_exact",
             "zerofill_bytes_off", "zerofill_ptr_off", "count_update_i",
             "write_index_i", "exit_gate_used", "exit_plus_one")

OBSERVABLES = ("events", "dst_fields", "dbuf_words")


class Rig:
    """One emulator; each case seeds the a, b and destination blocks and
    hooks the three callees so they log the call and answer from the case
    spec (the grow step query answers the scripted value, at least 1)."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        m = self.machine
        m.hook(FN_GROW_STEP, self.on_grow_step, 1)
        m.hook(FN_RESIZE, self.on_resize, 1)
        m.hook(FN_ZERO_FILL, self.on_zero_fill, 2)

    def on_grow_step(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("4210a0", ecx, e.arg(0)))
        return self.answers["grow"]

    def on_resize(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("4216e0", ecx, e.arg(0)))
        return 0

    def on_zero_fill(self, e):
        self.events.append(("41d300", e.arg(0), e.arg(1)))
        return 0

    def setup(self, spec):
        """A spec: the two operand blocks (offsets, counts, digit words)
        and the destination block geometry. The digit buffers are seeded
        from the word lists; the destination buffer gets decoy words."""
        m = self.machine
        self.events = []
        na, nb = spec["na"], spec["nb"]
        ra, rb = spec["ra"], spec["rb"]
        wd = spec["wd"]
        n = max(na - ra, nb - rb, 0)
        dw = wd + n + 4
        a = m.alloc(0x20)
        b = m.alloc(0x20)
        dst = m.alloc(0x20)
        abuf = m.alloc(4 * max(na, 1))
        bbuf = m.alloc(4 * max(nb, 1))
        dbuf = m.alloc(4 * dw)
        for k, word in enumerate(spec["a_words"]):
            m.w32(abuf + 4 * k, word)
        for k, word in enumerate(spec["b_words"]):
            m.w32(bbuf + 4 * k, word)
        for k, word in enumerate(spec["dst_seed"]):
            m.w32(dbuf + 4 * k, word)
        m.w32(a + 0x4, na)
        m.w32(a + 0x8, abuf)
        m.w32(a + 0x10, ra)
        m.w32(b + 0x4, nb)
        m.w32(b + 0x8, bbuf)
        m.w32(b + 0x10, rb)
        m.w32(dst + 0x0, spec["cap"])
        m.w32(dst + 0x4, spec["used"])
        m.w32(dst + 0x8, dbuf)
        m.w32(dst + 0xc, spec["step"])
        m.w32(dst + 0x10, wd)
        self.answers = {"grow": spec["grow_step"]}
        return dict(spec, a=a, b=b, dst=dst, dbuf=dbuf, dbuf_words=dw)

    def run(self, case):
        m = self.machine
        m.call(FUNC, case["a"], case["b"], regs={"esi": case["dst"]},
               limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        m = self.machine
        dst = case["dst"]
        dbuf = case["dbuf"]
        return {"events": list(self.events),
                "dst_fields": (m.r32(dst), m.r32(dst + 4), m.r32(dst + 8),
                               m.r32(dst + 0xC), m.r32(dst + 0x10)),
                "dbuf_words": [m.r32(dbuf + 4 * k)
                               for k in range(case["dbuf_words"])]}


def case(ra=0, na=1, rb=0, nb=1, a_words=(5,), b_words=(3,), wd=0,
         used=0, cap=4, step=2, grow_step=2, dst_seed=None):
    n = max(na - ra, nb - rb, 0)
    dw = wd + n + 4
    if dst_seed is None:
        dst_seed = [DECOY + k for k in range(dw)]
    return {"ra": ra, "na": na, "rb": rb, "nb": nb, "a_words": list(a_words),
            "b_words": list(b_words), "wd": wd, "used": used, "cap": cap,
            "step": step, "grow_step": grow_step, "dst_seed": dst_seed}


def fixed_cases():
    """The plain subtract, both remainder paths, the grow gates (step 0 and
    step set, and the n1 == cap boundary), the exit grow, the digit
    offsets, the empty operands, the sign-fill rotation and the add carry."""
    return [
        case(na=1, a_words=(5,), nb=1, b_words=(3,)),
        # f2: a longer than b, borrow chain through the zero-padded tail
        case(na=3, a_words=(0, 0xFFFFFFFF, 0x12345678), nb=1, b_words=(1,),
             cap=8, step=4),
        # f3: b longer than a; a's missing digits read as 0
        case(na=1, a_words=(0x10,), nb=3, b_words=(0x20, 0, 0), cap=8),
        # f4: grow per word with step 0 -> grow_step answers 2
        case(na=2, a_words=(7, 9), nb=2, b_words=(3, 4),
             cap=0, used=0, step=0, grow_step=2),
        # f5: grow with step 2, and the n1 == cap no-grow boundary
        case(na=3, a_words=(9, 8, 7), nb=3, b_words=(1, 1, 1),
             cap=1, step=2),
        # f6: in-loop gate skipped (used 2), exit grow with step 1
        case(na=3, a_words=(0x30, 0x20, 0x10), nb=3, b_words=(1, 1, 1),
             used=2, cap=1, step=1),
        # f7: destination offset wd 2 with used 3 (zero-fill probe)
        case(na=2, a_words=(6, 4), nb=2, b_words=(1, 1), wd=2, used=3,
             cap=8),
        # f8: the sign-fill rotation, seen through the word after next
        case(na=3, a_words=(1, 0, 0x11110000), nb=3, b_words=(2, 0, 0),
             cap=8),
        # f9: a exhausted at i 0, b still has digits
        case(ra=1, na=1, nb=1, b_words=(5,), cap=4),
        # f10: both operands empty; the count shrinks to wd
        case(ra=0, na=0, rb=0, nb=0, wd=2, used=5, cap=5),
        # f11: used = cap = 0 with step 4: resize size 4 each word
        case(na=2, a_words=(3, 1), nb=2, b_words=(1, 1),
             cap=0, used=0, step=4),
        # f12: the add carry feeding the next word
        case(na=3, a_words=(0xFFFFFFFF, 0, 0x10), nb=3, b_words=(0, 0, 0),
             cap=8),
        # f13: grow_step 5 answers the round-up (rem 2 of 2)
        case(na=2, a_words=(8, 6), nb=1, b_words=(2,),
             cap=1, step=0, grow_step=5),
        # f14: the capacity boundary at the exit path, no grow happens
        case(na=2, a_words=(4, 2), nb=2, b_words=(1, 1), cap=2, step=2),
        # f15: step 0 grow with offset wd 1 and grow_step 3
        case(ra=0, na=2, rb=0, nb=1, a_words=(0x80000000, 0x20),
             b_words=(1,), wd=1, used=0, cap=0, step=0, grow_step=3),
        # f16: empty operands with wd above used and cap: the exit grow.
        # With any digit written the in-loop gate leaves the count at
        # wd + i, so the stop-path grow only runs for the empty pair.
        case(ra=0, na=0, rb=0, nb=0, wd=3, used=2, cap=1, step=0,
             grow_step=2),
    ]


def random_case(rng):
    """Small operands with random offsets, counts and digit words (the
    interesting values mixed in), random destination geometry; the grow
    step answer stays at least 1."""
    na = rng.randrange(0, 5)
    ra = rng.randrange(0, na + 2)
    nb = rng.randrange(0, 5)
    rb = rng.randrange(0, nb + 2)

    def words(count):
        return [rng.choice([rng.getrandbits(32), 0, 1, 0xFFFFFFFF,
                            0x80000000, 0x7FFFFFFF, rng.getrandbits(16)])
                for _ in range(count)]

    n = max(na - ra, nb - rb, 0)
    wd = rng.randrange(0, 4)
    return case(ra=ra, na=na, rb=rb, nb=nb, a_words=words(na),
                b_words=words(nb), wd=wd,
                used=rng.randrange(0, 7), cap=rng.randrange(0, 9),
                step=rng.choice([0, 1, 2, 3, 4, 5, 0x40]),
                grow_step=rng.choice([1, 2, 3, 4, 5, 0x40]),
                dst_seed=[DECOY + k for k in range(wd + n + 4)])


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_sub_core")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()