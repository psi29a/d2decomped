# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0043b9f0 (bnet_message_box) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_message_box.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043b9f0

FUN_0043b9f0 (0x43b9f0..0x43becf) takes one register argument, ECX pointing at
a {code, text} pair, and raises one Battle.net message box for that code.

    index = code - 1
    if (index > 0x1a) title, text, third = 0x1480, 0x1445, 0x1446
    switch (index) 27 cases, four of them shared by two codes:
      code 6 and 10 build the user's text with FUN_00403040 + narrow_to_wide
        (a null text is the internal-error path at line 0x2ad, then exit(-1))
        and raise the three-text box FUN_004332b0
      code 14 compares DAT_0x77abf4 with DAT_0x7795d4 + 0x8d, keeps a count in
        DAT_0x70cc4c and picks its text by that count
      code 27 copies the text with FUN_00526e40 and returns without the tail
    the tail loads the text, the third text (when the case gave one) and the
    title through FUN_00524a30 into three 0x400-byte stack buffers, raises the
    box the mode picked, and when the case left the flag set runs FUN_00449ad0
    and the client's +0x10 slot.

Each case leaves a mode: 1 raises FUN_00433130 (title and text), 2 raises
FUN_004331c0 (title, text, third text). The callback differs by group:
0x4336c0 by default, 0x435330 for codes 13..15, 0x4301a0 for codes 19..26, and
those two groups also clear the flag. Codes 3, 4, 6 and their twins 7, 8, 10
take their ids through the `(code == base) ? 0 : mask` idiom, so 0x1442/0x144f
become 0x2aa0/0x2aa1 and 0x1450 becomes 0x2aa2.

The oracle hooks the array constructor, the TBL lookup, the three copy helpers,
the three boxes, the compare pair, the count setter, the clear, the internal
-error pair and exit, and presets the count, the compare base and the client
object. Fixed cases cover the default box, one code per shape, both texts of
code 6, both compare outcomes at four counts, the callback groups and code 27.
The planted bugs move the switch bound, shift the index, drop the sign idiom,
drop the title or the third text, swap the two buffers, raise the wrong box for
mode 2, take the wrong callback or flag, drop the clear or the client call,
move the count threshold or drop its two writes, drop the null-text guard, drop
code 27's early return, change code 6's second id and move the wide conversion.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x43B9F0
CTOR = 0x403040                # (buffer, 2, 0x200, 0x42f530), ret 0x10
TBL = 0x524A30                 # the TBL string of an id, ret 0
COPY = 0x526790                # (destination, text, count), ret 4
N2W = 0x526F20                 # narrow_to_wide (destination, text, count), ret 4
UTF8 = 0x526E40                # (destination, text, count), ret 4
BOX2 = 0x433130                # title, text, callback, ret 4
BOX3 = 0x4331C0                # title, text, second, callback, ret 8
BOX4 = 0x4332B0                # title, text, second, third, callback, ret 0xc
BACK = 0x433450                # frontend_back, ret 0
COMPARE = 0x413550             # str_ncmp, ret 0xc
COPY_BOUNDED = 0x4135D0        # a bounded copy, ret 0xc
SET_WORD = 0x42FF10            # DAT_0x779980 = ECX, ret 0
CLEAR = 0x449AD0               # ret 0
ASSERT = 0x408090              # ret 0
REPORT = 0x408A60              # ret 0
EXIT = 0x681E09                # exit, ret 4

# the four stack buffers, by their offset below EBP
BUFFER_OFFSETS = {0x40C: "A", 0x80C: "B", 0xC0C: "C", 0x100C: "R"}
COUNTER = 0x70CC4C             # code 14's count
COMPARE_BASE = 0x7795D4        # code 14 compares this + 0x8d
COMPARE_TARGET = 0x77ABF4      # the text code 14 compares against
CLIENT = 0x77ABF0              # the client object; its +0x10 slot is called
VIRTUAL_OFFSET = 0x10

SKIP = -1                      # a case with no third text
LIMIT_INDEX = 0x1A
CALLBACK_DEFAULT = 0x4336C0
CALLBACK_GROUP = 0x435330
CALLBACK_ALT = 0x4301A0
REPORT_TEXT = 0x6CC837
REPORT_LINE = 0x2AD
WIDE_MARK = 0x42F530
CTOR_COUNT = 2
CAPACITY = 0x200
LIMIT = 400_000

# code -> (title, text, third, mode, callback, flag); codes 6, 10, 14 and 27 run
# their own block, and code 12 joins the default's text and third with its own title
SIMPLE = {
    0: (0x1480, 0x1445, 0x1446, 2, CALLBACK_DEFAULT, 1),
    1: (0x147D, 0x1443, 0x1444, 2, CALLBACK_DEFAULT, 1),
    2: (0x147E, 0x143F, SKIP, 1, CALLBACK_DEFAULT, 1),
    3: (0x147F, 0x1442, 0x144A, 2, CALLBACK_DEFAULT, 1),
    4: (0x147F, 0x144F, SKIP, 1, CALLBACK_DEFAULT, 1),
    5: (0x147F, 0x1452, SKIP, 1, CALLBACK_DEFAULT, 1),
    7: (0x147F, 0x2AA0, 0x144A, 2, CALLBACK_DEFAULT, 1),
    8: (0x147F, 0x2AA1, SKIP, 1, CALLBACK_DEFAULT, 1),
    9: (0x147F, 0x1452, SKIP, 1, CALLBACK_DEFAULT, 1),
    11: (0x147F, 0x14EC, SKIP, 1, CALLBACK_DEFAULT, 1),
    12: (0x147F, 0x1445, 0x1446, 2, CALLBACK_DEFAULT, 1),
    13: (0x147C, 0x1458, SKIP, 1, CALLBACK_GROUP, 0),
    15: (0x147C, 0x1459, SKIP, 1, CALLBACK_GROUP, 0),
    16: (0x1480, 0x14E5, SKIP, 1, CALLBACK_DEFAULT, 1),
    17: (0x1480, 0x14EA, SKIP, 1, CALLBACK_DEFAULT, 1),
    18: (0x1480, 0x14E3, SKIP, 1, CALLBACK_DEFAULT, 1),
    19: (0x1481, 0x146F, SKIP, 1, CALLBACK_ALT, 0),
    20: (0x1481, 0x1470, SKIP, 1, CALLBACK_ALT, 0),
    21: (0x1481, 0x1471, SKIP, 1, CALLBACK_ALT, 0),
    22: (0x1481, 0x1477, SKIP, 1, CALLBACK_ALT, 0),
    23: (0x1481, 0x1472, SKIP, 1, CALLBACK_ALT, 0),
    24: (0x1481, 0x1473, SKIP, 1, CALLBACK_ALT, 0),
    25: (0x1481, 0x1474, SKIP, 1, CALLBACK_ALT, 0),
    26: (0x1481, 0x1475, SKIP, 1, CALLBACK_ALT, 0),
}
TWIN = {7: 3, 8: 4}            # the code whose ids the sign idiom picks
SECOND_BASE = {6: 0x1450, 10: 0x2AA2}
COMPARE_COUNT = 2

MUTATIONS = (
    "top_code_default",         # the last case falls through to the default box
    "code_shifted",             # the switch reads the code itself
    "sign_ignored",             # codes 7 and 8 keep their twin's ids
    "third_dropped",            # the third text is never loaded
    "title_dropped",            # the title copy is skipped
    "buffers_swapped",          # the title and the text trade buffers
    "mode_two_box_two",         # mode 2 raises the two-text box
    "callback_group_wrong",     # the 0x4301a0 group keeps the default callback
    "flag_kept",                # the two groups still run the client call
    "clear_dropped",            # FUN_00449ad0 is skipped
    "virtual_dropped",          # the client's +0x10 slot is skipped
    "counter_threshold",        # code 14 compares its count against 3
    "counter_step_dropped",     # a matched compare leaves the count alone
    "counter_reset_dropped",    # a mismatched compare leaves the count alone
    "text_guard_dropped",       # code 6 with no text carries on
    "early_return_dropped",     # code 27 runs the shared tail
    "id_base_wrong",            # code 6's second text comes from 0x1451
    "wide_after_copy",          # the wide conversion runs after the copies
)

Case = namedtuple("Case", "code text compare count")


class Rig:
    """Runs one case against the real code with the callees recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(CTOR, self.on_ctor, 4)
        machine.hook(TBL, self.on_tbl, 0)
        machine.hook(COPY, self.on_copy, 1)
        machine.hook(N2W, self.on_n2w, 1)
        machine.hook(UTF8, self.on_utf8, 1)
        machine.hook(BOX2, self.on_box2, 1)
        machine.hook(BOX3, self.on_box3, 2)
        machine.hook(BOX4, self.on_box4, 3)
        machine.hook(BACK, self.on_back, 0)
        machine.hook(COMPARE, self.on_compare, 3)
        machine.hook(COPY_BOUNDED, self.on_copy_bounded, 3)
        machine.hook(SET_WORD, self.on_set_word, 0)
        machine.hook(CLEAR, self.on_clear, 0)
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        self.case = None
        self.strings = {}
        self.install_client()

    def install_client(self):
        """A stand-in for the client object: its +0x10 slot is the call the tail makes."""
        machine = self.machine
        slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[slot] = ("client_slot", lambda e: (self.on_virtual(e), 0))
        self.client = machine.alloc(0x20)
        machine.w32(self.client + VIRTUAL_OFFSET, slot)

    @staticmethod
    def slot_name(current, address):
        base = current.mu.reg_read(UC_X86_REG_EBP)
        return BUFFER_OFFSETS.get(base - address, hex(address))

    @staticmethod
    def text(current, address):
        out = bytearray()
        while (byte := current.mu.mem_read(address + len(out), 1)[0]):
            out.append(byte)
        return bytes(out)

    def marked(self, current, number):
        """One stand-in string per id, so a repeated id reads the same."""
        if number not in self.strings:
            self.strings[number] = current.put(f"#{number:x}".encode())
        return self.strings[number]

    def on_ctor(self, current):
        self.events.append(("ctor", self.slot_name(current, current.arg(0)),
                            current.arg(1), current.arg(2), current.arg(3)))
        return 0

    def on_tbl(self, current):
        number = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("tbl", number))
        return self.marked(current, number)

    def on_copy(self, current):
        destination = current.mu.reg_read(UC_X86_REG_ECX)
        body = self.text(current, current.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("copy", self.slot_name(current, destination), body, current.arg(0)))
        current.mu.mem_write(destination, body + b"\0")
        return 0

    def on_n2w(self, current):
        source = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("n2w", self.slot_name(current, current.mu.reg_read(UC_X86_REG_ECX)),
                            source, current.arg(0)))
        current.mu.mem_write(current.mu.reg_read(UC_X86_REG_ECX), f"#{source:x}".encode() + b"\0")
        return 0

    def on_utf8(self, current):
        source = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("utf8", self.slot_name(current, current.mu.reg_read(UC_X86_REG_ECX)),
                            source, current.arg(0)))
        current.mu.mem_write(current.mu.reg_read(UC_X86_REG_ECX), f"#{source:x}".encode() + b"\0")
        return 0

    def on_box2(self, current):
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        edx = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("box2", self.text(current, ecx), self.text(current, edx), current.arg(0)))
        return 0

    def on_box3(self, current):
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        edx = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("box3", self.text(current, ecx), self.text(current, edx),
                            self.text(current, current.arg(0)), current.arg(1)))
        return 0

    def on_box4(self, current):
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        edx = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("box4", self.text(current, ecx), self.text(current, edx),
                            self.text(current, current.arg(0)), self.text(current, current.arg(1)),
                            current.arg(2)))
        return 0

    def on_back(self, current):
        self.events.append(("back", self.text(current, current.mu.reg_read(UC_X86_REG_ECX)),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_compare(self, current):
        self.events.append(("compare", current.arg(0), current.arg(1), current.arg(2)))
        return self.case.compare

    def on_copy_bounded(self, current):
        self.events.append(("copy_bounded", current.arg(0), current.arg(1), current.arg(2)))
        return 0

    def on_set_word(self, current):
        self.events.append(("set_word", current.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_clear(self, current):
        self.events.append(("clear",))
        return 0

    def on_virtual(self, current):
        self.events.append(("virtual",))
        return 0

    def on_assert(self, current):
        self.events.append(("assert", current.arg(0)))
        return COMPARE_TARGET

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
        self.strings = {}
        machine.w32(COUNTER, case.count)
        machine.w32(COMPARE_BASE, 0x779000)
        machine.w32(CLIENT, self.client)
        pair = machine.alloc(8)
        machine.w32(pair, case.code)
        machine.w32(pair + 4, case.text)
        answer = machine.call(ADDR, ecx=pair, limit=LIMIT)
        return list(self.events), machine.r32(COUNTER), answer


def mark(number):
    """The stand-in string a TBL id reads as."""
    return f"#{number:x}".encode()


def tail(events, title, text, third, mode, callback, flag, mutation):
    """The three loads and the box, shared by the cases that reach 0x43be0e."""
    first, second = "B", "A"
    if mutation == "buffers_swapped":
        first, second = "A", "B"
    events.append(("tbl", text))
    events.append(("copy", second, mark(text), CAPACITY))
    if third != SKIP and mutation != "third_dropped":
        events.append(("tbl", third))
        events.append(("copy", "C", mark(third), CAPACITY))
    if title != SKIP and mutation != "title_dropped":
        events.append(("tbl", title))
        events.append(("copy", first, mark(title), CAPACITY))
    if mode == 0:
        events.append(("back", mark(text), callback))
    elif mode == 1 or mutation == "mode_two_box_two" and mode == 2:
        events.append(("box2", mark(title), mark(text), callback))
    else:
        events.append(("box3", mark(title), mark(text), b"" if third == SKIP else mark(third),
                       callback))
    if flag:
        if mutation != "clear_dropped":
            events.append(("clear",))
        if mutation != "virtual_dropped":
            events.append(("virtual",))


def wide_box(events, case, mutation):
    """Codes 6 and 10: the user's text, then the three-text box."""
    events.append(("ctor", "R", CTOR_COUNT, CAPACITY, WIDE_MARK))
    if case.text == 0 and mutation != "text_guard_dropped":
        events.append(("assert", REPORT_LINE))
        events.append(("report", REPORT_TEXT, COMPARE_TARGET, REPORT_LINE))
        events.append(("exit",))
        return
    second = SECOND_BASE[6 if mutation == "sign_ignored" else case.code]
    if mutation == "id_base_wrong":
        second = 0x1451
    wide = ("n2w", "R", case.text, CAPACITY)
    copies = [("tbl", 0x147F), ("copy", "B", mark(0x147F), CAPACITY),
              ("tbl", second), ("copy", "A", mark(second), CAPACITY),
              ("tbl", 0x1451), ("copy", "C", mark(0x1451), CAPACITY)]
    events.extend(copies + [wide] if mutation == "wide_after_copy" else [wide] + copies)
    events.append(("box4", mark(0x147F), mark(second), f"#{case.text:x}".encode(),
                   mark(0x1451), CALLBACK_DEFAULT))


def compare_box(events, case, mutation):
    """Code 14: the compare, the count and the text it picks."""
    events.append(("compare", COMPARE_TARGET, 0x77908D, 0x7FFFFFFF))
    count = case.count
    if case.compare == 0:
        count += 0 if mutation == "counter_step_dropped" else 1
    else:
        events.append(("copy_bounded", COMPARE_TARGET, 0x77908D, 0x10))
        if mutation != "counter_reset_dropped":
            count = 1
    threshold = 3 if mutation == "counter_threshold" else COMPARE_COUNT
    if count >= threshold:
        events.append(("set_word", 1))
        text = 0x2B63
    else:
        text = 0x1457
    tail(events, 0x147C, text, SKIP, 1, CALLBACK_GROUP, 0, mutation)
    return count


def quick_box(events, case, mutation):
    """Code 27: the text copied as UTF-8, a two-text box and an early return."""
    events.append(("utf8", "A", case.text, CAPACITY))
    events.append(("tbl", 0x147C))
    events.append(("copy", "B", mark(0x147C), CAPACITY))
    events.append(("box2", mark(0x147C), f"#{case.text:x}".encode(), CALLBACK_GROUP))
    if mutation == "early_return_dropped":
        tail(events, 0x147C, 0x1457, SKIP, 1, CALLBACK_GROUP, 0, mutation)
    return case.count


def model(case, mutation):
    """The calls, the count and the answer, from the case's inputs alone."""
    events = []
    index = case.code if mutation == "code_shifted" else (case.code - 1) & 0xFFFFFFFF
    bound = LIMIT_INDEX - 1 if mutation == "top_code_default" else LIMIT_INDEX
    if index > bound:
        tail(events, 0x1480, 0x1445, 0x1446, 2, CALLBACK_DEFAULT, 1, mutation)
        return events, case.count, 0
    if case.code in (6, 10):
        wide_box(events, case, mutation)
        return events, case.count, 0
    if case.code == 14:
        return events, compare_box(events, case, mutation), 0
    if case.code == 27:
        return events, quick_box(events, case, mutation), 0
    code = TWIN[case.code] if mutation == "sign_ignored" and case.code in TWIN else case.code
    title, text, third, mode, callback, flag = SIMPLE[code]
    if mutation == "callback_group_wrong" and callback == CALLBACK_ALT:
        callback = CALLBACK_DEFAULT
    if mutation == "flag_kept":
        flag = 1
    tail(events, title, text, third, mode, callback, flag, mutation)
    return events, case.count, 0


def compare(number, case, got, want):
    """got is (events, count, answer) from the real code, want the model's."""
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: call log {got[0]}, want {want[0]}")
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: count {got[1]}, want {want[1]}")
    if got[2] != want[2]:
        raise SystemExit(f"case {number}: answer {got[2]}, want {want[2]}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0, 0, 0, 0),                                   # the default box
        Case(1, 0, 0, 0),                                   # a third text, mode 2
        Case(2, 0, 0, 0),                                   # a two-text box
        Case(3, 0, 0, 0),                                   # the sign idiom's first arm
        Case(7, 0, 0, 0),                                   # the sign idiom's second arm
        Case(6, 0, 0, 0),                                   # no text: the internal error
        Case(6, 0x51515151, 0, 0),                          # the wide box
        Case(10, 0x51515151, 0, 0),                         # the twin of code 6
        Case(14, 0, 0, 0),                                  # the compare matches at 0
        Case(14, 0, 1, 0),                                  # it does not match
        Case(14, 0, 0, 1),                                  # the compare lifts the count to 2
        Case(14, 0, 0, 2),                                  # the count already at 2
        Case(13, 0, 0, 0),                                  # the 0x435330 group
        Case(19, 0, 0, 0),                                  # the 0x4301a0 group
        Case(27, 0x52525252, 0, 0),                         # the early return
        Case(30, 0, 0, 0),                                  # past the table
    ]


def random_cases(rng, n):
    """Random codes, texts, compare answers and counts."""
    cases = []
    for _ in range(n):
        code = rng.randrange(0, 32)
        text = 0 if rng.random() < 0.25 else rng.getrandbits(32)
        cases.append(Case(code, text, rng.randrange(2), rng.randrange(4)))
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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (bnet_message_box)")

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


if __name__ == "__main__":
    main()
