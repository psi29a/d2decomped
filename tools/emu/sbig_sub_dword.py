# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00422fc0 (sbig_sub_dword) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_sub_dword.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00422fc0

1. FUN_00422fc0 (0x422fc0..0x4230f3, 307 bytes, `RET 4`) takes one stack word,
   the number `a`, and writes its result into the number carried in `ESI`.
   `sbig_dec` (`FUN_00423800`) calls it with `EAX` = 1 and the `sbig_pow_mod`
   core `FUN_004255e0` calls it with `EAX` = 1 and 2 (source-sbig-api.md); a
   number keeps its capacity at `+0`, its used count at `+4`, its dword buffer
   at `+8`, its grow step at `+0xc` and its first digit's index at `+0x10`
   (source-sbig-arrays.md).
2. The running word starts at −`EAX`: `NOT EAX; ADD EAX,1` gives its low word
   and `NOT EBX` (0xFFFFFFFF) plus that carry gives its high word, the sign of
   `EAX`. Over `a`'s digits, read from `a +0x10` while that index stays below
   `a +4`, each round adds a digit to the running word and stores the sum's low
   word into the result buffer at `ESI +0x10` + i. The running word for the
   next round is the carry word kept as its sign, 0 or −1, so the borrow keeps
   walking while the digits below it are zero and stops at the first non-zero
   one; the last carry word is dropped.
3. A slot whose index sits at or above the result's used count grows the result
   first: the slot count `i + 1` becomes the new `+4`, `sbig_resize` takes it
   rounded up to a multiple of `+0xc` (or of `sbig_grow_step`, which keeps 0x40
   at `+0xc` from 0x40 on) when that count is above the entry count `+0`, and
   the new part is zero-filled by the memset `FUN_0041d300`.
4. After the loop the used count becomes `ESI +0x10` + the digit count, grown
   the same way when both `+4` and `+0` sit below it and without the zero
   fill. A number with no digits left (`a +0x10` at or above `a +4`) skips the
   loop and leaves the result without digits. The body leaves `ESI` on the
   result; the core `FUN_00425350` reloads it at 0x425451 (`MOV ESI,[EBP-0x14]`)
   and `FUN_004255e0` at 0x425694 (`MOV ESI,[EBP+0x10]`) and 0x4256c9 (`MOV ESI,EBX`).

## The oracle

The two numbers are records the oracle lays out in the heap, with the source's
digits at their own indices and both buffers filled with a per-slot pattern.
`sbig_resize` is hooked as a recorder, so the growth is checked by its size
argument while `+0` and `+8` stay put, and `sbig_grow_step` runs as game.exe
wrote it, which the oracle checks against its own rule first. The zero fill
runs on the oracle's buffer, so the model predicts those words as zero. Each
case compares the ordered events, the five fields of the result record, its
whole buffer and the untouched source, against a Python model. The fixed cases
cover a plain subtraction, a borrow that walks through zero digits, a borrow
that leaves the top digit, a subtract of 0, a source without digits, a result
already holding digits, a step of 0 that `sbig_grow_step` replaces, a step kept
at 0x40 and a source whose digits start above its first index. Sixteen planted
bugs are checked: the running word dropped, its borrow chain dropped and its
sign flipped, the two first-digit indices dropped, the empty source treated as
a no-op, the used count left or set one high, the growth condition off by one
in both blocks, both capacity checks dropped, the resize dropped in both
blocks, the zero fill dropped and sized wrong, the rounding dropped and the
step kept at `+0xc` ignored.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x422FC0
NAME = "sbig_sub_dword"

GROW_STEP = 0x4210A0        # sbig_grow_step(count): ECX the number, the answer in EAX
RESIZE = 0x4216E0           # sbig_resize(number, size): one stack word, ECX the number
MEMSET0 = 0x41D300          # memset(ptr, 0, size)
M32 = 0xFFFFFFFF
STEP_FLOOR = 0x40           # from this count on, the step is kept at +0xc
CAP, USED, BUF, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10
BUF_WORDS = 96              # the dwords each buffer of the oracle holds
LIMIT = 0x400
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & M32


def fill_word(index):
    """The pattern a buffer starts with, distinct for every slot."""
    return 0x5A5A0000 | (index & 0xFFFF)


def packed(words):
    return struct.pack("<%dI" % len(words), *words)


def grow_answer(count):
    """sbig_grow_step: below 0x40 the highest power of two not above the count
    (0 gives 1); from 0x40 on 0x40, which the helper keeps at +0xc."""
    if count >= STEP_FLOOR:
        return STEP_FLOOR, True
    step = 1
    while step * 2 <= count:
        step *= 2
    return step if count else 1, False


def round_up(count, step):
    """count rounded up to a multiple of the unsigned step (DIV wraps like the game)."""
    return count if count % step == 0 else (step - count % step) + count


class Rig:
    """One emulator for many runs; the growth is recorded, the fill runs here."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []

    def install(self):
        m = self.machine
        rig = self

        def resize(e):
            rig.trace.append(("resize", _u32(e.arg(0))))
            return 0

        def memset0(e):
            ptr, size = _u32(e.arg(0)), _u32(e.arg(1))
            rig.trace.append(("memset0", ptr, size))
            m.mu.mem_write(ptr, b"\0" * size)
            return 0

        m.hook(RESIZE, resize, 1)
        m.hook(MEMSET0, memset0, 2)

    def run(self, cfg):
        m = self.machine
        del self.trace[:]
        m.call(FUNC, cfg["src"], regs={"eax": cfg["eax"], "esi": cfg["dst"]},
               limit=CALL_LIMIT)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        # the body's RET 4 pops its one stack word, so the stack ends where the
        # call started it
        want = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} "
                             f"(want {want:08x})")
        return list(self.trace)


def self_check(machine):
    """The grow-step rule the model uses, against game.exe's own."""
    record = machine.alloc(0x20)
    for count in (0, 1, 2, 3, 4, 5, 7, 8, 0x3F, STEP_FLOOR, STEP_FLOOR + 1, 0x100):
        machine.w32(record + STEP, 0x7)
        got = machine.call(GROW_STEP, count, ecx=record, limit=CALL_LIMIT)
        want, kept = grow_answer(count)
        if got != want or machine.r32(record + STEP) != (STEP_FLOOR if kept else 0x7):
            raise SystemExit(f"the grow-step model is wrong for {count}")


def build(machine, seed, **overrides):
    """Two number records in the heap, both buffers filled slot by slot."""
    rng = random.Random(seed)

    def word():
        return rng.choice((0, 1, 2, 3, 0x7FFFFFFF, 0x80000000, M32,
                           rng.randint(0, 0x40), rng.randint(0, M32)))

    src_first = rng.choice((0, 0, 1, 2, 4))
    src_count = rng.choice((0, 1, 1, 2, 3, 6, 12))
    dst_first = rng.choice((0, 0, 0, 1, 2, 6))
    cfg = dict(src_cap=rng.choice((0, 4, 16)), src_used=src_first + src_count,
               src_first=src_first, src_step=rng.choice((0, 8, STEP_FLOOR)),
               src_digits=[word() for _ in range(src_count)],
               dst_cap=rng.choice((0, 8, 24, BUF_WORDS)),
               dst_used=rng.choice((0, 0, 1, 4, 12, 20)), dst_first=dst_first,
               dst_step=rng.choice((0, 0, 4, 8, STEP_FLOOR)), eax=word())
    cfg.update(overrides)
    cfg["src_used"] = _u32(cfg["src_used"])

    cfg["src"] = machine.alloc(0x20)
    cfg["src_buf"] = machine.alloc(BUF_WORDS * 4 + 8)
    machine.w32(cfg["src"] + CAP, cfg["src_cap"])
    machine.w32(cfg["src"] + USED, cfg["src_used"])
    machine.w32(cfg["src"] + BUF, cfg["src_buf"])
    machine.w32(cfg["src"] + STEP, cfg["src_step"])
    machine.w32(cfg["src"] + FIRST, cfg["src_first"])
    left = [fill_word(index) for index in range(BUF_WORDS)]
    for index, digit in enumerate(cfg["src_digits"]):
        left[cfg["src_first"] + index] = digit
    machine.mu.mem_write(cfg["src_buf"], packed(left))
    cfg["src_left"] = packed(left)

    cfg["dst"] = machine.alloc(0x20)
    cfg["dst_buf"] = machine.alloc(BUF_WORDS * 4 + 8)
    machine.w32(cfg["dst"] + CAP, cfg["dst_cap"])
    machine.w32(cfg["dst"] + USED, cfg["dst_used"])
    machine.w32(cfg["dst"] + BUF, cfg["dst_buf"])
    machine.w32(cfg["dst"] + STEP, cfg["dst_step"])
    machine.w32(cfg["dst"] + FIRST, cfg["dst_first"])
    machine.mu.mem_write(cfg["dst_buf"], packed([fill_word(i) for i in range(BUF_WORDS)]))
    return cfg


def model(cfg, machine, claim=None):
    """The events and the result the run should leave; a claim plants one wrong
    rule the real code has to break."""
    events = []
    cap, used = cfg["dst_cap"], cfg["dst_used"]
    step = cfg["dst_step"]
    first = 0 if claim == "first_index_dropped" else cfg["dst_first"]
    buf = [fill_word(index) for index in range(BUF_WORDS)]
    # the running word: the low half of -EAX, with the sign of EAX above it
    low = 0 if claim == "borrow_dropped" else _u32(-cfg["eax"])
    high = M32 if cfg["eax"] else 0
    digits = cfg["src_digits"] if claim != "source_first_dropped" else \
        [fill_word(index) for index in range(len(cfg["src_digits"]))]
    count = 0 if claim == "empty_source_noop" else len(digits)

    def grow(want):
        """The size sbig_resize is asked for, and the step +0xc keeps."""
        nonlocal step
        if step == 0:
            answer, kept = grow_answer(want)
            if kept:
                step = STEP_FLOOR if claim != "step_store_ignored" else 0
            if claim == "rounding_dropped":
                return want
            return round_up(want, answer)
        if claim == "rounding_dropped":
            return want
        return round_up(want, step)

    for index, digit in enumerate(digits):
        pos = first + index
        if (used < pos if claim == "grow_condition_off" else used <= pos):
            want = pos + 1
            size = grow(want)
            if want > cap or claim == "cap_check_dropped":
                if claim != "resize_dropped":
                    events.append(("resize", size))
            if claim != "memset_dropped":
                reach = pos - used + (0 if claim == "memset_size_wrong" else 1)
                events.append(("memset0", _u32(cfg["dst_buf"] + used * 4), reach * 4))
                for slot in range(used, pos + 1):
                    buf[slot] = 0
            used = want
        value = _u32(low + digit)
        buf[pos] = value
        carry = 1 if low + digit > M32 else 0
        word = _u32(high + carry)          # what the frame slot keeps for the next round
        sign = M32 if word >= 0x80000000 else 0
        low, high = word, sign
        if claim == "chain_dropped":
            low = 0
        elif claim == "sign_flipped":
            low, high = word, (0 if word >= 0x80000000 else M32)

    pos = first + count
    if used < pos and (cap < pos or claim == "final_cap_check_dropped"):
        if claim != "final_resize_dropped":
            events.append(("resize", grow(pos)))
    if claim != "count_not_written":
        used = pos
    return (events, (cap, used, cfg["dst_buf"], step, cfg["dst_first"]),
            packed(buf))


def verify(rig, cfg, machine, claim=None):
    events, want_fields, want_buf = model(cfg, machine, claim)
    got = rig.run(cfg)
    if got != events:
        raise CaseFailure(f"events {got!r} want {events!r}")
    labels = (CAP, USED, BUF, STEP, FIRST)
    for offset, want in zip(labels, want_fields, strict=True):
        got_field = machine.r32(cfg["dst"] + offset)
        if got_field != want:
            raise CaseFailure(f"the result record +{offset:#x}: "
                              f"{got_field:#x} want {want:#x}")
    left = bytes(machine.read(cfg["dst_buf"], BUF_WORDS * 4))
    if left != want_buf:
        raise CaseFailure(f"the result buffer: {left.hex()} want {want_buf.hex()}")
    for offset, want in ((CAP, cfg["src_cap"]), (USED, cfg["src_used"]),
                         (BUF, cfg["src_buf"]), (STEP, cfg["src_step"]),
                         (FIRST, cfg["src_first"])):
        got_field = machine.r32(cfg["src"] + offset)
        if got_field != want:
            raise CaseFailure(f"the source record +{offset:#x}: "
                              f"{got_field:#x} want {want:#x}")
    if bytes(machine.read(cfg["src_buf"], BUF_WORDS * 4)) != cfg["src_left"]:
        raise CaseFailure("the body wrote into the source buffer")


FIXED = (
    ("plain", dict(eax=1, src_first=0, src_used=3, src_digits=[9, 7, 5],
                   dst_first=0, dst_used=0, dst_cap=0, dst_step=0)),
    ("borrow_walks", dict(eax=1, src_first=0, src_used=4, src_digits=[0, 0, 0, 8],
                          dst_first=0, dst_used=0, dst_cap=4, dst_step=8)),
    ("borrow_leaves", dict(eax=3, src_first=0, src_used=3, src_digits=[1, 0, 0],
                           dst_first=0, dst_used=0, dst_cap=16, dst_step=8)),
    ("subtract_zero", dict(eax=0, src_first=0, src_used=3, src_digits=[1, 2, 3],
                           dst_first=0, dst_used=0, dst_cap=8, dst_step=4)),
    ("no_source_digits", dict(eax=2, src_first=4, src_used=4, src_digits=[],
                              dst_first=0, dst_used=6, dst_cap=8, dst_step=0)),
    ("source_index_high", dict(eax=1, src_first=2, src_used=5, src_digits=[4, 3, 2],
                               dst_first=1, dst_used=0, dst_cap=8, dst_step=0)),
    ("empty_source_grows", dict(eax=1, src_first=2, src_used=2, src_digits=[],
                                dst_first=8, dst_used=0, dst_cap=0, dst_step=0)),
    ("result_holds_digits", dict(eax=1, src_first=0, src_used=3, src_digits=[0, 0, 1],
                                 dst_first=2, dst_used=9, dst_cap=16, dst_step=0)),
    ("step_replaced", dict(eax=1, src_first=0, src_used=6, src_digits=[0] * 6,
                           dst_first=0, dst_used=0, dst_cap=0, dst_step=0)),
    ("step_kept", dict(eax=1, src_first=0, src_used=3, src_digits=[0, 0, 0],
                       dst_first=0x40, dst_used=0, dst_cap=0, dst_step=0)),
    ("grow_already_roomy", dict(eax=1, src_first=0, src_used=3, src_digits=[5, 5, 5],
                                dst_first=0, dst_used=12, dst_cap=24, dst_step=8)),
    ("wide_result", dict(eax=1, src_first=0, src_used=2, src_digits=[0, 1],
                         dst_first=0x30, dst_used=0, dst_cap=BUF_WORDS, dst_step=0)),
    ("big_subtrahend", dict(eax=0x80000000, src_first=0, src_used=2,
                            src_digits=[0, 0x80000000], dst_first=0, dst_used=0,
                            dst_cap=8, dst_step=0)),
    ("top_digit_zero", dict(eax=M32, src_first=0, src_used=3, src_digits=[0, 0, 0],
                            dst_first=0, dst_used=0, dst_cap=8, dst_step=0)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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
    self_check(machine)
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("borrow_dropped", "chain_dropped", "sign_flipped",
                  "first_index_dropped", "source_first_dropped", "empty_source_noop",
                  "count_not_written", "grow_condition_off", "cap_check_dropped",
                  "final_cap_check_dropped", "resize_dropped", "final_resize_dropped",
                  "memset_dropped", "memset_size_wrong", "rounding_dropped",
                  "step_store_ignored")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()