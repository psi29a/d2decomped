# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005234d0 (loader_slot_strings) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python loader_slot_strings.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005234d0

FUN_005234d0 (0x5234d0..0x5239b8) takes no argument and fills three registered
slot pairs: a size word and a buffer pointer for each of three names.

    if (DAT_0x882744 != 0 || DAT_0x882750 != 0) -> the internal-error path
    FUN_006823fd(buf, "%s\%s.gid", "font", "font")
    DAT_0x882744 = FUN_00523480(&DAT_0x882740, buf)
    when that answers zero, load the permuted key table into
    DAT_0x882740 / DAT_0x882744
    FUN_006823fd(buf, "%s\%s.clh", "font", "font")
    load buf into DAT_0x882748 / DAT_0x882750, and when that answers zero load
    the permuted key table a second time
    if (FUN_0051bec0()) copy the 26 bytes at DAT_0x6e020c and load the permuted
    copy into DAT_0x882754 / DAT_0x88274c
    DAT_0x730190 = 0

The key table is the 20 bytes at DAT_0x6e0234 and the third source the 26 bytes
at DAT_0x6e020c. A name comes out of a table by walking an index list: the first
index is 4, each next index is the list entry at the position just written, and
the walk stops on the entry that reaches the limit (0x13 for the key table,
0x1a for the third source). With the shipped tables the three names are
"data\global\sfx\cursor\wavindx.wav", "data\global\sfx\cursor\curindx.wav" and
"data\global\chars\am\cof\amblxbow.cof".

Every load goes through FUN_0041b650 (the Storm file loader, `ret 0x14`) and
every answer goes through the same keep-or-free tail: a zero buffer or a zero
size stores zero, a nonzero answer from FUN_005232b0 keeps the buffer, and
otherwise FUN_00416710 frees it (`ret 4`).

The oracle hooks the path builder, FUN_00523480, the loader, the terminator
helper, the expansion test, the free and the internal-error pair, and feeds each
case its own key table, third source and answer sequence. Fixed cases cover the
happy path, the first name already registered, a failed first load with a zero
expansion test, a busy slot on either side, keeps answered zero, loads with a
zero size and a held second name. The planted bugs drop the two guards, invert
the guard test, hand the path builder the other format, drop or mis-write the
first answer, move the permutation start or its limit, swap the index list, swap
the key dwords, invert the keep test, drop or mis-point the free, drop the
expansion test, drop the loader-word clear and take the second slot's fallback
after a good answer.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5234D0
PATH_BUILD = 0x6823FD           # the path builder (buffer, format, ...), cdecl
FIRST_LOAD = 0x523480           # (&size word, name) -> a buffer or 0
FILE_LOAD = 0x41B650            # Storm load (name, out, size word, 1, 0), ret 0x14
TERMINATE = 0x5232B0            # ends the buffer it is handed; nonzero keeps it
EXPANSION = 0x51BEC0            # the expansion test
BUFFER_FREE = 0x416710          # frees a registered buffer, ret 4
REPORT = 0x408A60               # the internal-error report
EXIT = 0x681E09                 # exit(-1)

SIZE_A = 0x882740               # the three size words
PTR_A = 0x882744
SIZE_B = 0x882748
PTR_B = 0x882750
SIZE_C = 0x882754
PTR_C = 0x88274C
LOADER_WORD = 0x730190          # cleared on the way out
WORDS = (PTR_A, PTR_B, PTR_C, SIZE_A, SIZE_B, SIZE_C, LOADER_WORD)

KEY = 0x6E0234                  # 20 bytes, five dwords
SOURCE = 0x6E020C               # 26 bytes, six dwords and a word
FORMAT_A = 0x6E0248             # "%s\%s.gid"
FORMAT_B = 0x6E0228             # "%s\%s.clh"
NAME = 0x6E0254                 # "font"
REPORT_TEXT = 0x6CC837          # the empty string the report takes
REPORT_ADDRESS = 0x5239A3       # what FUN_00408090 hands back here
REPORT_LINE = 0x213

START = 4                       # the first index of a walk
LIMIT_KEY = 0x13
LIMIT_SOURCE = 0x1A
KEY_PERM = (2, 0x10, 2, 0x11, 0xF, 0xD, 8, 0xE, 2, 0xD, 0x11, 9, 0xC, 3,
            0x11, 0xB, 0xA, 7, 9, 8, 7, 0x11, 1, 2, 0, 6, 5, 4, 3, 0x12, 1,
            2, 0, 0x13)
SECOND_PERM = (2, 0x10, 2, 0x11, 0xF, 0xD, 8, 0xE, 2, 0xD, 0x11, 9, 0xC, 3,
               0x11, 0xB, 0xA, 7, 9, 8, 7, 0x11, 0xB, 0xA, 7, 6, 5, 4, 3,
               0x12, 1, 2, 0, 0x13)
SOURCE_PERM = (2, 0x10, 2, 0x11, 0xF, 0xD, 8, 0xE, 2, 0xD, 0x11, 0xB, 0x17,
               2, 7, 9, 0x11, 2, 0x13, 0x11, 0xB, 8, 0xC, 0x11, 2, 0x13, 0xE,
               0xD, 3, 0xE, 8, 1, 0x12, 0xB, 8, 0xC, 0x27)

FIRST_OK = 0x2B000000           # what FUN_00523480's stand-in answers
LOAD_OK = 0x2A000000            # what a good load answers
SIZE_OK = 0x400
# a load's answer: the buffer and the size word it writes
LOADS = ((0, 0), (LOAD_OK, SIZE_OK), (0, SIZE_OK), (LOAD_OK, 0))
KEEP_FIELD = {SIZE_A: "ka", SIZE_B: "kb", SIZE_C: "kc"}
LIMIT = 400_000

MUTATIONS = (
    "guard_a_dropped",          # a registered first buffer no longer stops the run
    "guard_b_dropped",          # a registered second buffer no longer stops it
    "guard_test_inverted",      # a clear pair takes the internal-error path
    "path_format_wrong",        # the first name is built from the other format
    "first_result_dropped",     # the first answer is stored as zero
    "first_size_dropped",       # FUN_00523480 leaves the first size word alone
    "perm_start_wrong",         # a walk starts at index 5
    "perm_limit_ab_wrong",      # a key walk stops one entry early
    "perm_limit_c_wrong",       # the third walk stops one entry early
    "perm_table_swapped",       # the first name walks the second index list
    "key_order_wrong",          # the first two key dwords land swapped
    "keep_test_inverted",       # a zero answer keeps the buffer
    "free_call_dropped",        # a rejected buffer is not freed
    "free_pointer_wrong",       # the size word is what gets freed
    "expand_test_dropped",      # the third name is built on a zero test
    "loader_word_clear_dropped",  # DAT_0x730190 keeps its value
    "second_gate_inverted",     # the second slot loads again after a good answer
    "load_flag_wrong",          # the loader is handed flags 0
)

Case = namedtuple("Case", "pa pb pc sa sb sc word key source path first "
                          "la lb1 lb2 lc ka kb kc expand")


class Rig:
    """Runs one case against the real code with the callees recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(PATH_BUILD, self.on_path, 0)
        machine.hook(FIRST_LOAD, self.on_first, 0)
        machine.hook(FILE_LOAD, self.on_load, 5)
        machine.hook(TERMINATE, self.on_terminate, 0)
        machine.hook(EXPANSION, self.on_expansion, 0)
        machine.hook(BUFFER_FREE, self.on_free, 1)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        self.case = None
        self.loads = {}
        self.last_size = 0

    @staticmethod
    def text(current, address):
        out = bytearray()
        while (byte := current.mu.mem_read(address + len(out), 1)[0]):
            out.append(byte)
        return bytes(out)

    def on_path(self, current):
        self.events.append(("path", current.arg(1), current.arg(2), current.arg(3)))
        current.mu.mem_write(current.arg(0), self.case.path + b"\0")
        return 0

    def on_first(self, current):
        size = current.mu.reg_read(UC_X86_REG_EAX)
        name = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("first", size, self.text(current, name)))
        current.w32(size, SIZE_OK)
        return self.case.first

    def on_load(self, current):
        size = current.arg(2)
        seen = self.loads.get(size, 0) + 1
        self.loads[size] = seen
        if size == SIZE_A:
            answer = self.case.la
        elif size == SIZE_B:
            answer = self.case.lb1 if seen == 1 else self.case.lb2
        else:
            answer = self.case.lc
        buffer, written = LOADS[answer]
        self.events.append(("load", self.text(current, current.arg(0)), size,
                            current.arg(3), current.arg(4)))
        current.w32(current.arg(1), buffer)
        current.w32(size, written)
        self.last_size = size
        return buffer

    def on_terminate(self, current):
        self.events.append(("terminate", self.last_size))
        return getattr(self.case, KEEP_FIELD[self.last_size])

    def on_expansion(self, current):
        self.events.append(("expansion",))
        return self.case.expand

    def on_free(self, current):
        self.events.append(("free", current.arg(0)))
        return 1

    def on_report(self, current):
        self.events.append(("report", current.arg(0), current.arg(1), current.arg(2)))
        return 0

    def on_exit(self, current):
        self.events.append(("exit",))
        current.mu.emu_stop()
        return 0

    def run(self, case):
        machine = self.machine
        self.case = case
        self.events = []
        self.loads = {}
        self.last_size = 0
        for address, value in zip(WORDS, (case.pa, case.pb, case.pc, case.sa,
                                          case.sb, case.sc, case.word)):
            machine.w32(address, value)
        machine.mu.mem_write(KEY, case.key)
        machine.mu.mem_write(SOURCE, case.source)
        machine.call(ADDR, limit=LIMIT)
        return list(self.events), tuple(machine.r32(a) for a in WORDS)


def walk(table, steps, limit, start):
    """The table read through an index list: `start` first, then the list entry
    at each position written, stopping on the entry that reaches the limit."""
    index = start
    out = bytearray()
    while True:
        out.append(table[index])
        index = steps[len(out) - 1]
        if index >= limit:
            break
    return bytes(out)


def permute(table, steps, limit, mutation):
    start = 5 if mutation == "perm_start_wrong" else START
    if mutation == "perm_limit_ab_wrong" and limit == LIMIT_KEY:
        limit -= 1
    if mutation == "perm_limit_c_wrong" and limit == LIMIT_SOURCE:
        limit = LIMIT_KEY
    if mutation == "perm_table_swapped" and steps is KEY_PERM:
        steps = SECOND_PERM
    return walk(table, steps, limit, start)


def keep_or_free(events, buffer, size, answer, mutation, slot):
    """The tail a load answer goes through."""
    if buffer == 0 or size == 0:
        return 0
    events.append(("terminate", slot))
    if (answer != 0) if mutation != "keep_test_inverted" else (answer == 0):
        return buffer
    if mutation != "free_call_dropped":
        events.append(("free", size if mutation == "free_pointer_wrong" else buffer))
    return 0


def model(case, mutation):
    """The calls and the seven words, from the case's inputs alone."""
    events = []
    words = [case.pa, case.pb, case.pc, case.sa, case.sb, case.sc, case.word]
    busy = case.pa != 0 or case.pb != 0
    if mutation == "guard_a_dropped":
        busy = case.pb != 0
    elif mutation == "guard_b_dropped":
        busy = case.pa != 0
    elif mutation == "guard_test_inverted":
        busy = not busy
    if busy:
        events.append(("report", REPORT_TEXT, REPORT_ADDRESS, REPORT_LINE))
        events.append(("exit",))
        return events, tuple(words)

    flags = 0 if mutation == "load_flag_wrong" else 1
    key = case.key[4:8] + case.key[0:4] + case.key[8:] if mutation == "key_order_wrong" else case.key

    events.append(("path", FORMAT_B if mutation == "path_format_wrong" else FORMAT_A,
                   NAME, NAME))
    events.append(("first", SIZE_A, case.path))
    words[3] = case.sa if mutation == "first_size_dropped" else SIZE_OK
    words[0] = 0 if mutation == "first_result_dropped" else case.first
    if words[0] == 0:
        words[3] = SIZE_OK
        name = permute(key, KEY_PERM, LIMIT_KEY, mutation)
        events.append(("load", name, SIZE_A, flags, 0))
        buffer, size = LOADS[case.la]
        words[3] = size
        words[0] = keep_or_free(events, buffer, size, case.ka, mutation, SIZE_A)

    events.append(("path", FORMAT_B, NAME, NAME))
    words[4] = SIZE_OK
    events.append(("load", case.path, SIZE_B, flags, 0))
    buffer, size = LOADS[case.lb1]
    words[4] = size
    held = keep_or_free(events, buffer, size, case.kb, mutation, SIZE_B)
    words[1] = held
    again = held == 0 if mutation != "second_gate_inverted" else held != 0
    if again:
        words[4] = SIZE_OK
        name = permute(key, SECOND_PERM, LIMIT_KEY, mutation)
        events.append(("load", name, SIZE_B, flags, 0))
        buffer, size = LOADS[case.lb2]
        words[4] = size
        words[1] = keep_or_free(events, buffer, size, case.kb, mutation, SIZE_B)

    events.append(("expansion",))
    if case.expand != 0 or mutation == "expand_test_dropped":
        name = permute(case.source, SOURCE_PERM, LIMIT_SOURCE, mutation)
        words[5] = SIZE_OK
        events.append(("load", name, SIZE_C, flags, 0))
        buffer, size = LOADS[case.lc]
        words[5] = size
        words[2] = keep_or_free(events, buffer, size, case.kc, mutation, SIZE_C)

    if mutation != "loader_word_clear_dropped":
        words[6] = 0
    return events, tuple(words)


def compare(number, case, got, want):
    """got is (events, words) from the real code, want the model's."""
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: call log {got[0]}, want {want[0]}")
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: words {got[1]}, want {want[1]}")


ALPHABET = b"abcdefghijklmnopqrstuvwxyz\\."
SHIPPED_KEY = b"vwaxdnirosucflbgt\\." + b"\0"
SHIPPED_SOURCE = b"vwaxdnirosucflbgt\\.mpyeh" + b"\x38\0"
SHIPPED_PATH = b"font\\font.gid"


def random_table(rng, n):
    return bytes(rng.choice(ALPHABET) for _ in range(n))


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    base = (0xDEAD0000, 0xDEAD0000, 0xDEAD0000, 0x11, SHIPPED_KEY, SHIPPED_SOURCE, SHIPPED_PATH)
    good = (1, 1, 1, 1, 1, 1, 1, 1)      # la lb1 lb2 lc ka kb kc expand
    return [
        Case(0, 0, 0, *base, 0, *good),                        # the happy path
        Case(0, 0, 0, *base, FIRST_OK, *good),                  # the first name is registered
        Case(0, 0, 0, *base, 0, 0, 1, 1, 1, 1, 1, 1, 0),        # a failed first load, no expansion
        Case(LOAD_OK, 0, 0, 0, 0, 0, 0x11, SHIPPED_KEY, SHIPPED_SOURCE, SHIPPED_PATH, 0, *good),
        Case(0, LOAD_OK, 0, 0, 0, 0, 0x11, SHIPPED_KEY, SHIPPED_SOURCE, SHIPPED_PATH, 0, *good),
        Case(0, 0, 0, *base, 0, 1, 1, 1, 1, 0, 0, 0, 1),        # keeps answered zero
        Case(0, 0, 0, *base, 0, 3, 3, 1, 3, 1, 1, 1, 1),        # loads with a zero size
        Case(0, 0, 0, *base, 0, 1, 1, 1, 1, 1, 1, 1, 0),        # a held second name, no expansion
    ]


def random_cases(rng, n):
    """Random tables and answer sequences, one case in eight with a busy slot so
    the guard runs too."""
    cases = []
    for _ in range(n):
        pa = LOAD_OK if rng.random() < 0.08 else 0
        pb = LOAD_OK if rng.random() < 0.08 else 0
        path = bytes(rng.choice(b"abcdefghijklmnopqrstuvwxyz")
                     for _ in range(rng.randrange(1, 12))) + b".gid"
        cases.append(Case(
            pa, pb, rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), random_table(rng, 20), random_table(rng, 26),
            path, FIRST_OK if rng.random() < 0.4 else 0,
            *(rng.randrange(len(LOADS)) for _ in range(4)),
            *(rng.randrange(2) for _ in range(3)),
            rng.randrange(2)))
    return cases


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
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (loader_slot_strings)")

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