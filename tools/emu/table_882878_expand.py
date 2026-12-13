# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00524780 (table_882878_expand) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python table_882878_expand.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00524780

FUN_00524780 takes ECX the record index, EDX a selector and one stack word
(`ret 4`), the stack word a pointer to four dwords. Behind the /GS cookie it
copies those four dwords into a local at [EBP-0x14] and branches on EDX. With EDX
above 0 it calls `copy_and_expand_words` (0x524360, names.tsv) with that local as
its source and `0x882878 + ECX * 0x68` as its destination, the record
`table_882878_clear` (0x524740) zeroes three entries of and that
`table_882878_forward` (0x524760) scales onto. With EDX 0 it expands into a
0x7c-byte local instead and then calls `FUN_005243e0`, the reader
frontier-ring.md names for
`inverse_mod_65537`'s six call sites, with that local as its source and the same
`0x882878 + ECX * 0x68` record as its destination. ECX picks the record on both
paths while EDX only picks the path.

Both paths end at `__security_check_cookie` (0x681a48) with the cookie global
itself: the frame stores `[0x749de0] ^ EBP` and the check xors EBP back in, so the
word handed over reads as the plain global. The answer is EAX as that leaves it.
The one caller is `FUN_00522c30` at 0x522dd6 (XrefsTo, measured 2026-12-13).

The oracle hooks the expander, the reader and the cookie check, and compares the
call log with the source pointer, the four words read out of it and the pointers
handed over, the cookie word, and the answer. The cookie hook keeps EAX, so the answer the
oracle checks is the value the last callee left; the real cookie check's EAX is
not part of what the disassembly promises.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x524780
EXPAND = 0x524360            # copy_and_expand_words(source ECX, destination EDX)
READ = 0x5243E0              # FUN_005243e0(source ECX, destination EDX)
COOKIE_CHECK = 0x681A48      # __security_check_cookie(ECX)
COOKIE = 0x749DE0            # the /GS cookie global
TABLE = 0x882878             # the record table
STRIDE = 0x68
WORDS = 4                    # the dwords the stack word's struct holds
LIMIT = 200_000

# emu.call leaves RET_MAGIC plus the one argument on the stack, so the frame's EBP
# is that base less the call's return address and the PUSH EBP
FRAME = emu.STACK + emu.STACK_SIZE - 0x1000 - 12
LOCAL = FRAME - 0x14         # the four dwords copied in
TEMP = FRAME - 0x7C          # the buffer the EDX-0 path expands into

MUTATIONS = (
    "index_zero_branch_flipped",  # the EDX-0 path runs for a selector above 0
    "branch_on_record_index",     # ECX picks the path instead of EDX
    "stride_wrong",               # the index scales by 0x64 instead of 0x68
    "table_base_wrong",           # the record base is four bytes off
    "words_rotated",              # the log reports the source's words turned once
    "local_address_wrong",        # the source is not [EBP-0x14]
    "temp_address_wrong",         # the EDX-0 buffer is not [EBP-0x7c]
    "decode_missed",              # the EDX-0 path stops after the expansion
    "decode_args_swapped",        # the reader's source and destination traded
    "cookie_check_missed",        # the frame leaves without the cookie check
    "cookie_word_xor_frame",      # the cookie word keeps the frame's xor
    "answer_from_first_call",     # the EDX-0 path answers with the first call's
    "answer_zero",                # the answer is 0 whatever the callees left
)

Case = namedtuple("Case", "words selector index first second")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.source = machine.alloc(4 * WORDS, zero=False)
        machine.hook(EXPAND, self.on_expand, 0)
        machine.hook(READ, self.on_read, 0)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)

    def on_expand(self, current):
        src = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("expand", src,
                            tuple(current.r32(src + 4 * k) for k in range(WORDS)),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return self.state.first

    def on_read(self, current):
        self.events.append(("read",
                            current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return self.state.second

    def on_cookie(self, current):
        self.events.append(("cookie", current.mu.reg_read(UC_X86_REG_ECX)))
        return current.mu.reg_read(UC_X86_REG_EAX)

    def run(self, case):
        machine = self.machine
        for k, word in enumerate(case.words):
            machine.w32(self.source + 4 * k, word)
        self.events = []
        self.state = case
        answer = machine.call(ADDR, self.source, ecx=case.index, edx=case.selector, limit=LIMIT)
        return answer, list(self.events)


def record_ptr(case, mutation):
    """The record ECX picks, with the planted defects in the base and the stride."""
    base = TABLE + 4 if mutation == "table_base_wrong" else TABLE
    step = 0x64 if mutation == "stride_wrong" else STRIDE
    return (base + case.index * step) & 0xFFFFFFFF


def model(case, mutation):
    """What the call leaves, from the case's inputs alone. Returns (answer, log)."""
    words = tuple(case.words)
    if mutation == "words_rotated":
        words = words[1:] + words[:1]
    local = LOCAL + 4 if mutation == "local_address_wrong" else LOCAL
    zero = case.selector == 0
    if mutation == "branch_on_record_index":
        zero = case.index == 0
    if mutation == "index_zero_branch_flipped":
        zero = not zero
    record = record_ptr(case, mutation)
    if zero:
        temp = TEMP + 4 if mutation == "temp_address_wrong" else TEMP
        log = [("expand", local, words, temp)]
        if mutation != "decode_missed":
            log.append(("read", record, temp) if mutation == "decode_args_swapped"
                       else ("read", temp, record))
        answer = case.first if mutation == "answer_from_first_call" else case.second
    else:
        log = [("expand", local, words, record)]
        answer = case.first
    if mutation != "cookie_check_missed":
        word = model.machine.r32(COOKIE)
        log.append(("cookie", word ^ FRAME if mutation == "cookie_word_xor_frame" else word))
    if mutation == "answer_zero":
        answer = 0
    return answer, log


def compare(number, case, got, want):
    """got is (answer, log) from the real code, want the model's. Raises on a difference."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number} selector={case.selector} index={case.index}: "
                         f"call log {got[1]}, want {want[1]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number} selector={case.selector} index={case.index}: "
                         f"answer {got[0]:#x}, want {want[0]:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        # a selector above 0 with a record index above 0: the expansion alone
        Case((0x11111111, 0x22222222, 0x33333333, 0x44444444), 1, 3, 0x7A7A7A7A, 0x5B5B5B5B),
        # the selector 0 with a record index above 0: the expansion then the reader
        Case((0xDEADBEEF, 0, 1, 0xFFFFFFFF), 0, 3, 0x7A7A7A7A, 0x5B5B5B5B),
        # both at 0: the first record, and the two answers apart
        Case((0, 0, 0, 0), 0, 0, 0x12345678, 0x9ABCDEF0),
        # a selector above 0 with the record at 0 tells the two registers apart
        Case((1, 2, 3, 4), 2, 0, 0x5A5A5A5A, 0xA5A5A5A5),
        Case((0xFFFFFFFF,) * 4, 5, 9, 0, 0),
    ]


def random_cases(rng, n):
    """Random words, selectors and record indices. The index stays below 0x40 in
    three cases in four so the record pointer stays near the table the clear
    covers; the rest run wider."""
    return [Case(tuple(rng.getrandbits(32) for _ in range(WORDS)),
                 rng.choice((0, 0, 1, 2, 3, 7, rng.getrandbits(16))),
                 rng.choice((0, 1, 2, 3, 5, 9, 0x3F, rng.getrandbits(16))),
                 rng.getrandbits(32), rng.getrandbits(32))
            for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    model.machine = rig.machine
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        got = rig.run(case)
        want = model(case, mutation)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (table_882878_expand)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()