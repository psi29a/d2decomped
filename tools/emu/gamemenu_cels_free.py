# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047dfd0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python gamemenu_cels_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047dfd0

`gamemenu_cels_free` releases the game menu's sprite tables and three menu
pointers (0x47dfd0..0x47e08e, `PUSH ESI` / `XOR ESI,ESI` / `POP ESI` / bare
`RET`, no stack words):

    XOR ESI,ESI
    MOV EDX,0x715cc8 ; MOV ECX,0x714224
    MOV [0x7bc93c],ESI ; MOV [0x7bc940],ESI   ; the two page globals to zero
    CALL 0x0047df00                ; (ECX the count word, EDX the record base)
    MOV EDX,0x714238 ; MOV ECX,0x714210 ; CALL 0x0047df00
    MOV EDX,0x713220 ; MOV ECX,0x713044 ; CALL 0x0047df00
    CALL 0x00408f20                ; the expansion check (D2CheckExpansionGame)
    TEST EAX,EAX ; JZ plain
      (expansion)  MOV EDX,0x71aca0 ; MOV ECX,0x71875c ; CALL 0x0047df00
                   MOV EDX,0x71f728 ; MOV ECX,0x71d734 ; CALL 0x0047df00
      (plain)      MOV EDX,0x718770 ; MOV ECX,0x718748 ; CALL 0x0047df00
                   MOV EDX,0x71d748 ; MOV ECX,0x71d720 ; CALL 0x0047df00
    then for each of 0x7bc950, 0x7bc954, 0x7bc958:
      a non-zero word goes to 0x00478a00 in ECX (the block free) and the word
      is reset to zero; a zero word is left alone

So five `0x47df00` runs happen five times (the count words hold 8, 5, 3 and then
8, 7 with the expansion or 7, 6 without) and up to three `0x478a00` frees.
`EAX` at the `ret` is whatever the last callee left: the last free's answer
when a free ran, else the last table run's answer. The only caller carried is
`FUN_00456d80`.

The three callees are hooked (`machine.hook`, no stack words): the table hook
(0x47df00) records its ECX/EDX pair and leaves a per-call answer; the free
hook (0x478a00) records ECX and leaves a per-call answer; the expansion hook
(0x408f20) records the call and leaves the per-case answer.

The observables of a case are `EAX`, the ordered call trace and the 0x20 bytes
at 0x7bc93c after the run (the pre-call pattern except the five words the
function resets). The fixed cases pair the expansion and plain arms with the
menu words zero and non-zero; `--mutation-check` plants one defect at a time
in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x47DFD0                 # gamemenu_cels_free
TABLE = 0x47DF00                # (ECX count word, EDX record base), pops none
FREE = 0x478A00                 # (ECX the block), pops none
EXPANSION = 0x408F20            # D2CheckExpansionGame, pops none
GLOBALS = 0x7BC93C              # the five menu words live in 0x7bc93c..0x7bc958
GSZ = 0x20                      # bytes watched (eight dwords)
OFF_PAGE0, OFF_PAGE1 = 0x0, 0x4        # 0x7bc93c, 0x7bc940: reset on entry
OFF_M0, OFF_M1, OFF_M2 = 0x14, 0x18, 0x1C   # 0x7bc950, 0x7bc954, 0x7bc958
PAIRS = ((0x714224, 0x715CC8), (0x714210, 0x714238), (0x713044, 0x713220))
EXP_PAIRS = ((0x71875C, 0x71ACA0), (0x71D734, 0x71F728))
PLAIN_PAIRS = ((0x718748, 0x718770), (0x71D720, 0x71D748))
TABLE_ANSWER = 0x6100001        # per-table-call answer, +1 per call
FREE_ANSWER = 0x6200001         # per-free answer, +1 per free
CALL_LIMIT = 100000
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the five menu words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(TABLE, self.on_table, 0)
        self.machine.hook(FREE, self.on_free, 0)
        self.machine.hook(EXPANSION, self.on_expansion, 0)
        self.calls = None
        self.cels_n = self.free_n = 0

    def on_table(self, e):
        """The table hook: record the ECX/EDX pair, leave a per-call answer."""
        self.calls.append(("cels", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        answer = (TABLE_ANSWER + self.cels_n) & MASK
        self.cels_n += 1
        return answer

    def on_free(self, e):
        """The free hook: record ECX, leave a per-free answer."""
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX)))
        answer = (FREE_ANSWER + self.free_n) & MASK
        self.free_n += 1
        return answer

    def on_expansion(self, e):
        """The expansion hook: record the call, leave the case answer."""
        self.calls.append(("expansion",))
        return self.expansion

    def run(self, func, case):
        """(expansion, m0, m1, m2, seed): refill the globals, call the
        function and return what it did and left behind."""
        (expansion, m0, m1, m2, seed) = case
        machine = self.machine
        self.calls, self.expansion = [], expansion
        self.cels_n = self.free_n = 0
        fill = bytearray(pattern(GSZ, (seed + 1) & 0x7F))
        for offset, value in ((OFF_M0, m0), (OFF_M1, m1), (OFF_M2, m2)):
            fill[offset:offset + 4] = struct.pack("<I", value & MASK)
        machine.mu.mem_write(GLOBALS, bytes(fill))
        machine.call(func, limit=CALL_LIMIT)
        return {
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "calls": list(self.calls),
            "globals": bytes(machine.read(GLOBALS, GSZ)),
        }


def fixed_cases():
    """(expansion, m0, m1, m2, seed): the two arms with the menu words zeroed
    zero, the expansion arm with one set, the plain arm with two set, the
    plain arm with the three set, and an expansion answer above one."""
    return [
        (1, 0, 0, 0, 0),
        (0, 0, 0, 0, 1),
        (1, 0x5000001, 0, 0, 2),
        (0, 0x5000002, 0, 0x5000003, 3),
        (0, 0x5000004, 0x5000005, 0x5000006, 4),
        (0x7FFFFFFF, 0, 0x5000007, 0, 5),
    ]


def random_case(rng):
    """A case with a random expansion answer and menu words that are zero or
    random non-zero."""
    def word():
        return 0 if rng.randrange(2) == 0 else (rng.getrandbits(32) or 1)
    return (rng.choice([0, 1, rng.getrandbits(32)]), word(), word(), word(),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (expansion, m0, m1, m2, seed) = case
    fill = bytearray(pattern(GSZ, (seed + 1) & 0x7F))
    struct.pack_into("<I", fill, OFF_M0, m0 & MASK)
    struct.pack_into("<I", fill, OFF_M1, m1 & MASK)
    struct.pack_into("<I", fill, OFF_M2, m2 & MASK)
    calls = []
    tail = PLAIN_PAIRS
    if expansion:
        tail = EXP_PAIRS
    if mutation == "expansion_check_dropped":
        tail = EXP_PAIRS
    elif mutation == "expansion_test_inverted":
        tail = PLAIN_PAIRS if expansion else EXP_PAIRS
    elif mutation == "nonexp_pair_wrong":
        tail = ((PLAIN_PAIRS[0][0], EXP_PAIRS[0][1]), PLAIN_PAIRS[1])
    pairs = list(PAIRS)
    if mutation == "pair_order_swapped":
        pairs[0], pairs[1] = pairs[1], pairs[0]
    for index, (ecx, edx) in enumerate(pairs):
        if mutation == "third_pair_skipped" and index == 2:
            continue
        if mutation == "pair_args_swapped" and index == 0:
            ecx, edx = edx, ecx
        calls.append(("cels", ecx, edx))
    calls.append(("expansion",))
    for index, (ecx, edx) in enumerate(tail):
        if mutation == "last_pair_skipped" and index == 1:
            continue
        calls.append(("cels", ecx, edx))
    cels = sum(1 for entry in calls if entry[0] == "cels")
    eax = (TABLE_ANSWER + cels - 1) & MASK if cels else 0
    if mutation == "first_zero_missing":
        struct.pack_into("<I", fill, OFF_PAGE0, 0)   # only the first word reset
    else:
        struct.pack_into("<I", fill, OFF_PAGE0, 0)
        struct.pack_into("<I", fill, OFF_PAGE1, 0)
    frees = 0
    for offset, value in ((OFF_M0, m0), (OFF_M1, m1), (OFF_M2, m2)):
        free_it = (value != 0)
        if mutation == "free3_test_inverted":
            free_it = (value == 0)
        if free_it and mutation != "free3_not_called":
            calls.append(("free", value))
            frees += 1
            if mutation != "free3_global_not_cleared":
                struct.pack_into("<I", fill, offset, 0)
    if frees:
        eax = (FREE_ANSWER + frees - 1) & MASK
    if mutation == "eax_zero":
        eax = 0
    return {"eax": eax, "calls": calls, "globals": bytes(fill)}


MUTATIONS = ("first_zero_missing", "expansion_check_dropped",
             "expansion_test_inverted", "third_pair_skipped",
             "pair_order_swapped", "pair_args_swapped",
             "last_pair_skipped", "nonexp_pair_wrong",
             "free3_not_called", "free3_test_inverted",
             "free3_global_not_cleared", "eax_zero")

OBSERVABLES = ("eax", "calls", "globals")


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(FUNC, case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} gamemenu_cels_free")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()