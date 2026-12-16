# SPDX-License-Identifier: GPL-3.0-or-later
"""The pool block grow on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python pool_grow_block.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0040a1f0

FUN_0040a1f0 (`0x40a1f0..0x40a384`, ECX a pool, EDX a pointer, three stack
words, `RET 0xc`) is the pool-aware core of the growing allocator: runtime-support.md
records FUN_004098b0 as the helper it calls that "resizes a big block" under the
pool's lock, and exceptions.md shows its two callers FUN_0040b3f0/FUN_0040b4b0
passing their pool (masked by DAT_00708000 at the call site) plus file/line dwords.

With a zero ECX it takes the default pool at 0x74f104 first. A null pointer runs
the allocation helper FUN_0040a080 (ECX the original argument, EDX the first
stack word) and returns its answer when non-zero. Then it looks the pointer up in
the pool's sorted block list through FUN_004099d0; a miss resizes the block with
FUN_004098b0 (pool, pointer, the three stack words). A hit compares the pointer
against the block's first word: below it resizes again; at or above it divides
the offset by the divisor at [sub+0x18] (sub = [handle+0x14]) and tests the
truncated quotient against the bound at [sub+0x1c]. In range, it enters the
critical section at sub, reads a table word through [handle+4], masks the
quotient with 0x1f and tests that bit of the in-use bitmap based at 0x6ce268
(the same masks pool_free_block clears, per src-frontier.md). A set bit with the
divisor at or above the first stack word returns the pointer; below it the
section is left and the function allocates through FUN_0040a080 again, hands the
pair to FUN_006829c0 (an unnamed range-check helper) and frees the old block
through `pool_free_block`. Each failure runs the diagnostic triad — FUN_00408090
with a line number, FUN_00408a60 against the empty string at 0x6cc837, -1 into
the exit thunk FUN_00681e09 — and then falls back into the lookup step, so a run
can pass that point more than once; the scripted returns decide where each one
ends.

## The oracle

Each callee is hooked: the triad (with the nstacks taken from the call sites'
cleanups), FUN_0040a080 (nstack 2), FUN_004099d0 (nstack 1), FUN_004098b0
(nstack 3, matching its `RET 0xc`), FUN_006829c0 (nstack 0 — the caller's
`ADD ESP, 0xc` performs that cleanup) and `pool_free_block` (nstack 2).
EnterCS/LeaveCS install through the stub slot table by name, each popping the
word its call site pushed. Each hook logs its stack words (and the registers at
the two allocation sites); the return values come from per-run scripts consumed
in order, so a case can miss the lookup once and hit on the second pass — the
model consumes the same lists. "H" inside a script stands for the fake handle
the rig allocates for that run.

The target writes no globals; the observable is the ordered hook log plus the
return value. The fake handle, its sub-structure and table are written into
scratch memory per case, and the 64-word bitmap window around 0x6ce268 is
rewritten before each run so both sides test identical bits.

Six mutants are planted in the model: `report_answer_wrong`, `size_gate_signed`,
`bitmap_test_inverted`, `quotient_mask_dropped`, `free_block_skipped` and
`gpath_returns_stride`.

d2d has no counterpart of this function (Storm's pools belong to the launcher;
not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40A1F0
DEFAULT_POOL = 0x74F104
EMPTY_STRING = 0x6CC837
ANSWER = 0xCAFEBABE               # what the caller-address check hands back under the hook
FATAL_RETURN = 0xF00DBEEF
EXIT_THUNK = 0x681E09
ASSERT_LOG = 0x408090
REPORT = 0x408A60
ALLOC_BIG = 0x40A080              # the pool allocation helper (unnamed in names.tsv)
LOOKUP = 0x4099D0                 # sorted block list lookup by pointer
RESIZE_BIG = 0x4098B0             # runtime-support.md: resizes a big block under the lock
CHECK_RANGE = 0x6829C0            # unnamed range-check helper
FREE_BLOCK = 0x409AB0             # pool_free_block
BITMAP_BASE = 0x6CE268            # in-use bitmap masks (src-frontier.md)
BMP_WORDS = 64                    # the window the rig rewrites before each run
M32 = 0xFFFFFFFF


def u32(v):
    return v & M32


def s32(v):
    v &= M32
    return v - (1 << 32) if v & 0x80000000 else v


def idiv_trunc(numerator, divisor):
    """The C truncation-toward-zero quotient the IDIV pair produces."""
    q = abs(numerator) // divisor
    return -q if numerator < 0 else q


class Rig:
    """Runs FUN_0040a1f0 on game.exe with each callee scripted."""

    WORDS = {"lookup": 1, "alloc_big": 2, "resize_big": 3, "check_range": 3}

    def import_stub(self, name, handler, nstack):
        slots = self.machine.slots
        match = [a for a, (n, _) in slots.items() if n == name]
        if len(match) != 1:
            raise SystemExit(f"expected one import stub named {name!r}, found {len(match)}")
        slots[match[0]] = (name, lambda e: (handler(e), nstack))

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.case = {}
        self.scripts = {}         # hook name -> remaining return values
        for addr, name, nstack in ((ALLOC_BIG, "alloc_big", 2), (LOOKUP, "lookup", 1),
                                   (RESIZE_BIG, "resize_big", 3), (CHECK_RANGE, "check_range", 0)):
            self.machine.hook(addr, lambda e, n=name: self.site(e, n), nstack)
        self.machine.hook(FREE_BLOCK, self.free_block, 2)
        self.machine.hook(EXIT_THUNK, self.fatal, 1)
        self.machine.hook(ASSERT_LOG, self.assert_address, 0)
        self.machine.hook(REPORT, self.report, 0)
        self.import_stub("EnterCriticalSection", self.enter_cs, 1)
        self.import_stub("LeaveCriticalSection", self.leave_cs, 1)

    def site(self, e, name):
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        words = [u32(e.r32(esp + 4 + 4 * i)) for i in range(self.WORDS[name])]
        if name == "lookup":
            self.events.append((name, *words))               # the registers here carry no new claim
        else:
            ecx = u32(e.mu.reg_read(UC_X86_REG_ECX))
            edx = u32(e.mu.reg_read(UC_X86_REG_EDX))
            self.events.append((name, ecx, edx, *words))
        queue = self.scripts.get(name)
        if not queue:
            raise SystemExit(f"script for {name} exhausted")
        return queue.pop(0)

    def fatal(self, e):
        self.events.append(("fatal", u32(e.arg(0))))
        return FATAL_RETURN

    def assert_address(self, e):
        self.events.append(("assert", u32(e.arg(0))))
        return ANSWER

    def report(self, e):
        # two words were pushed for this call; the third is this triad's line word,
        # still sitting below on the stack after the check's frame was left up
        self.events.append(("report", u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2))))
        return 0

    def enter_cs(self, e):
        self.events.append(("enter_cs", u32(e.arg(0))))
        return 0

    def leave_cs(self, e):
        self.events.append(("leave_cs", u32(e.arg(0))))
        return 0

    def free_block(self, e):
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        edx = u32(e.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("free_block", u32(e.mu.reg_read(UC_X86_REG_ECX)), u32(e.r32(edx)),
                            u32(e.r32(esp + 4)), u32(e.r32(esp + 8))))
        return 0

    def run_case(self, case):
        m = self.machine
        self.case = case
        self.events.clear()
        h, q, t = m.alloc(24), m.alloc(32), m.alloc(4 * len(case["table"]))
        for off, value in enumerate(case["handle"]):
            m.w32(h + 4 * off, u32(value))
        for off, value in enumerate(case["sub"]):
            m.w32(q + 4 * off, u32(value))
        for off, value in enumerate(case["table"]):
            m.w32(t + 4 * off, u32(value))
        m.w32(h + 4, t)                # the table pointer and sub-structure override what the case passed
        m.w32(h + 0x14, q)
        for i in range(BMP_WORDS):
            m.w32(BITMAP_BASE + 4 * i, u32(case["bmp"][i]))
        self.scripts = {}
        for name, values in case["scripts"].items():
            self.scripts[name] = [h if v == "H" else v for v in values]
        result = m.call(FUNC, case["s1"], case["s2"], case["s3"],
                        ecx=case["ecx"], edx=case["edx"], limit=400_000)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        case["_q_addr"] = q
        return list(self.events), result


def make_case(ecx, edx, s1, s2, s3, key, sub, table, scripts, bmp):
    return {"ecx": ecx, "edx": edx, "s1": s1, "s2": s2, "s3": s3,
            "handle": [key, 0, 0], "sub": sub, "table": table,
            "scripts": scripts, "bmp": bmp}


def bmp_with(index, word):
    bitmap = [0] * BMP_WORDS
    if index >= 0:
        bitmap[index & (BMP_WORDS - 1)] = u32(word)
    return bitmap


def fixed_cases():
    p_in, stride, word = 0x150, 0x10, 0x3      # d=0x50 -> q=5: bit 5 of the bitmap, table word 0
    return [
        # a hit below the block key: the resize answers and its value goes out
        make_case(0x1234_0000, 0x200, 0xA, 0xB, 0xC, 0x400, [0]*6 + [stride, 0x40], [word],
                  {"lookup": ["H"], "resize_big": [0x5678]}, bmp_with(0, 0)),
        # at or above the key, in range, bit set, divisor >= first stack word: back it comes
        make_case(0x1234_0000, p_in, 0x8, 0xB, 0xC, 0x100, [0]*6 + [stride, 0x40], [word],
                  {"lookup": ["H"]}, bmp_with(5, word)),
        # a wide quotient: index 55 masks to 23 for the real test, not to itself
        make_case(0x1234_0000, 0x100 + 55 * stride, 0x8, 0xB, 0xC, 0x100, [0]*6 + [stride, 0x40],
                  [0, word], {"lookup": ["H", 0], "resize_big": [0x9999]}, bmp_with(23, word)),
        # in range but the size is wider than the divisor: allocate, range-check, free the old
        make_case(0x1234_0000, p_in, 0x20, 0xB, 0xC, 0x100, [0]*6 + [stride, 0x40], [word],
                  {"lookup": ["H"], "alloc_big": [0x9ABC], "check_range": [0]}, bmp_with(5, word)),
        # a miss: the resize answers straight away
        make_case(0x1234_0000, 0x200, 0xA, 0xB, 0xC, 0x400, [0]*6 + [stride, 0x40], [word],
                  {"lookup": [0], "resize_big": [0x7777]}, bmp_with(0, 0)),
        # a miss runs the triad and comes back to the lookup, which now hits below the key
        make_case(0x1234_0000, 0x200, 0xA, 0xB, 0xC, 0x400, [0]*6 + [stride, 0x40], [word],
                  {"lookup": [0, "H"], "resize_big": [0, 0x7777]}, bmp_with(0, 0)),
        # the bit clear: leave, triad line 0x6a0, then a miss the resize answers
        make_case(0x1234_0000, p_in, 0x8, 0xB, 0xC, 0x100, [0]*6 + [stride, 0x40], [word],
                  {"lookup": ["H", 0], "resize_big": [0x8899]}, bmp_with(5, 0)),
        # a null pointer: the allocation helper answers at once
        make_case(0x1234_0000, 0, 0xA, 0xB, 0xC, 0, [0]*6 + [stride, 0x40], [word],
                  {"alloc_big": [0xAAAA]}, bmp_with(0, 0)),
        # its failure: triad line 0x62d, then a miss the resize answers
        make_case(0x1234_0000, 0, 0xA, 0xB, 0xC, 0, [0]*6 + [stride, 0x40], [word],
                  {"alloc_big": [0], "lookup": [0], "resize_big": [0xBBBB]}, bmp_with(0, 0)),
        # the wide path's allocation fails: triad line 0x68b, then a miss answers
        make_case(0x1234_0000, p_in, 0x20, 0xB, 0xC, 0x100, [0]*6 + [stride, 0x40], [word],
                  {"lookup": ["H", 0], "alloc_big": [0], "resize_big": [0xCCCC]}, bmp_with(5, word)),
        # the split case: unsigned sends this to the divisor path, a signed comparison would not;
        # quotient 21 keeps the table word at index 0 (55 * stride once pushed index past it)
        # a resize script rides along so the signed-gate mutant has an answer to take
        make_case(0x1234_0000, 0x8000_0050, 0x8, 0xB, 0xC, 0x7FFF_FF00, [0]*6 + [stride, 0x40],
                  [word], {"lookup": ["H"], "resize_big": [0x7777]}, bmp_with(21, word)),
    ]


def random_case(rng):
    shape = rng.choice(("hit_return", "hit_wide", "miss", "loop_back"))
    key = rng.randint(0x100, 0x4000)
    stride = rng.randint(8, 16)
    q0 = rng.randint(1, 24)
    p = key + q0 * stride                      # keeps the quotient small and non-negative
    word = rng.randrange(1, 0x100)
    table = [word] + [rng.randrange(0, 0x100) for _ in range(3)]
    sub = [0]*6 + [stride, q0 + rng.randint(2, 8)]
    # s1 stays below the divisor so only the hit_wide shape opens the wide path;
    # its scripts carry no allocation there otherwise
    s1, s2, s3 = rng.randint(0, stride - 1), rng.randint(-0x40, 0x40), rng.randint(-0x40, 0x40)
    ecx = rng.choice((0, rng.randrange(0x1000, 0x7FFF_FFFF)))
    if shape == "miss":
        scripts = {"lookup": [0], "resize_big": [rng.randrange(0x1000, 0x7FFF_FFFF)]}
        bmp = bmp_with(q0 & 31, 0)
    elif shape == "loop_back":
        which = rng.choice(("miss_then_hit", "clear_bit"))
        terminal = rng.randrange(0x1000, 0x7FFF_FFFF)
        if which == "miss_then_hit":
            scripts = {"lookup": [0, "H"], "resize_big": [0, terminal]}
            bmp = bmp_with(q0 & 31, word)   # the returning hit needs its bit set
        else:
            scripts = {"lookup": ["H", 0], "resize_big": [terminal]}
            bmp = bmp_with(q0 & 31, 0)
    elif shape == "hit_wide":
        s1 = 0x20 + rng.randint(0, 0x40)       # wider than the divisor: the wide path runs
        scripts = {"lookup": ["H"], "alloc_big": [rng.randrange(0x1000, 0x7FFF_FFFF)],
                   "check_range": [0]}
        bmp = bmp_with(q0 & 31, word)
    else:
        scripts = {"lookup": ["H"]}
        bmp = bmp_with(q0 & 31, word)
    return make_case(ecx, p, s1, s2, s3, key, sub, table, scripts, bmp)


def simulate(case, mutation=None):
    """The expected hook log and return value for one case."""
    events = []
    scripts = {name: list(values) for name, values in case["scripts"].items()}

    def take(name):
        if not scripts[name]:
            raise SystemExit(f"script for {name} exhausted")
        return scripts[name].pop(0)

    def triad(line):
        events.append(("assert", line))
        answer = 0x1BADB002 if mutation == "report_answer_wrong" else ANSWER
        events.append(("report", EMPTY_STRING, answer, line))
        events.append(("fatal", u32(-1)))

    ecx_in = u32(case["ecx"])
    p = u32(case["edx"])
    s1, s2, s3 = u32(case["s1"]), u32(case["s2"]), u32(case["s3"])
    pool = DEFAULT_POOL if ecx_in == 0 else ecx_in
    key = u32(case["handle"][0])
    stride = u32(case["sub"][6])
    bound = s32(u32(case["sub"][7]))
    q_addr = case.get("_q_addr", 0)

    if p == 0:
        events.append(("alloc_big", ecx_in, s1, s2, s3))
        r = take("alloc_big")
        if r:
            return events, r
        triad(0x62D)

    guard = 0
    # ESI carries the "pool" argument of the lookup-miss and below-key resizes,
    # but the target overwrites it: [handle+0x14] on an at-or-above-key pass, and
    # the third stack word once the wide path is taken. Track it step by step.
    esi = pool
    while True:
        guard += 1
        if guard > 8:
            raise SystemExit("the modelled run loops past the guard")
        handle = take("lookup")
        events.append(("lookup", p))
        if not handle:
            events.append(("resize_big", esi, p, s1, s2, s3))
            r = take("resize_big")
            if r:
                return events, u32(r)
            triad(0x635)
            continue

        below = (s32(p) < s32(key)) if mutation == "size_gate_signed" else (p < key)
        if not below:
            esi = q_addr       # mov esi,[eax+0x14] on the at-or-above-key side
        if below:
            events.append(("resize_big", esi, p, s1, s2, s3))
            r = take("resize_big")
            if r:
                return events, u32(r)
            triad(0x63C)
            continue

        quotient = idiv_trunc(s32(u32(p - key)), stride)
        if not quotient < bound:
            events.append(("resize_big", pool, p, s1, s2, s3))
            r = take("resize_big")
            if r:
                return events, u32(r)
            triad(0x648)
            continue

        events.append(("enter_cs", q_addr))
        index = quotient & 0x1F if mutation != "quotient_mask_dropped" else s32(quotient * 1) & M32
        word_index = (quotient >> 5) if quotient >= 0 else -((-quotient) >> 5)   # SAR semantics
        word = u32(case["table"][word_index]) if 0 <= word_index < len(case["table"]) else 0
        bitmap_word = u32(case["bmp"][index & (BMP_WORDS - 1)])
        set_bit = (bitmap_word & word) != 0
        if mutation == "bitmap_test_inverted":
            set_bit = not set_bit
        if not set_bit:
            events.append(("leave_cs", q_addr))
            triad(0x6A0)
            continue

        if stride < s32(s1):
            esi = u32(s3)          # mov esi,[ebp+0x10] before the allocation call
            events.append(("leave_cs", q_addr))
            events.append(("alloc_big", ecx_in, u32(s1), s2, s3))
            r = take("alloc_big")
            if not r:
                triad(0x68B)
                continue
            returned = s32(s1) if mutation == "gpath_returns_stride" else u32(r)
            events.append(("check_range", u32(ecx_in), u32(stride), u32(r), p, stride))
            if mutation != "free_block_skipped":
                events.append(("free_block", ecx_in, p, s2, s3))
            return events, returned

        events.append(("leave_cs", q_addr))
        return events, p


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng)
        events, value = rig.run_case(case)       # fills case["_q_addr"] before the model runs
        try:
            want_events, want_value = simulate(case, mutation)
        except SystemExit as e:
            # a mutant can steer the model onto a path its scripts do not cover;
            # that divergence is itself a catch
            return f"case {number}: model gave up ({e}) while game.exe returned {events[-1]}"
        if events != want_events:
            return f"case {number}: calls {events} != expected {want_events}"
        if u32(value) != u32(want_value):
            return f"case {number}: EAX = {u32(value):#x} != expected {u32(want_value):#x}"
    return None


MUTATIONS = [
    "report_answer_wrong",     # the report's second word is not the check's answer
    "size_gate_signed",        # the pointer/key split compares signed instead of unsigned
    "bitmap_test_inverted",    # a set in-use bit takes the failure branch
    "quotient_mask_dropped",   # the bitmap index skips its 0x1f mask
    "free_block_skipped",      # the model drops the pool_free_block call on the wide path
    "gpath_returns_stride",    # the wide-size path returns the first stack word instead
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    total = max(args.count, len(fixed_cases()))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} runs of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()