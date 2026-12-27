# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005085c0 (popup_input_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python popup_input_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005085c0

FUN_005085c0 takes no arguments (70 bytes, 0x5085c0..0x508606). It answers
whether the open popup list takes input; d2win-messages.md:184 and :210 show
the mouse (`FUN_004fa860`) and wheel (`FUN_004fa340`) handlers returning at
once when it does. Measured body, four steps:

1. `DAT_0087e974` (the open popup list control) is read; null answers 0.
2. A control whose type word is not 0xb takes the abort trio of
   runtime-support.md (line 0x62); afterwards the same pointer continues, so
   the flag check below still runs on it.
3. The flag word at `+8` must carry one bit of each live mask: tested against
   `DAT_006ce270` first and then `DAT_006ce268` (both single bits in stock,
   4 and 1; char-create-table.md:226 calls them the live table words). The
   first test that finds none answers 0.
4. Both pass: return 1.

## The oracle

The abort trio is hooked at nstack 0 (`ADD ESP,0xc` in the body removes its
words); `FUN_00681e09` pops its argument (nstack 1) and falls through, which
stock never does but keeps the final RET balanced. Each case writes the type
and flag words of a control record and the global into the emulator's own
copy of memory, calls the function and compares the event log and EAX against
a model written from the disassembly; the two mask words are read from the
machine at setup. The 70-byte body is compared byte for byte before any case
runs. Mutants `null_returns_one`, `type_compare_six`, `first_mask_not_tested`,
`second_mask_not_tested`, `masks_or_ed`, `answer_zeroed`,
`flag_offset_wrong` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5085C0
NAME = "popup_input_gate"
POPUP = 0x87E974             # DAT_0087e974, the open popup list control
MASK_FIRST = 0x6CE270        # tested against first; stock value 4 (1 << 2)
MASK_SECOND = 0x6CE268       # then this; stock value 1 (1 << 0)
TYPE = 0xB                   # the popup list control type
LINE_SITE = 0x408090         # abort trio, line word on the stack
REPORT = 0x408A60
EXIT = 0x681E09              # pops its argument here so the RET stays balanced
LIMIT = 100                  # no loop, four hooked calls at most
STOCK = ("a174e98700" "85c0" "743a" "83380b" "741c" "6a62" "e8bbfaefff"
         "50" "6837c86c00" "e88004f0ff" "83c40c" "6aff" "e81f981700"
         "8b4008" "850570e26c00" "740e" "850568e26c00" "7406"
         "b801000000c3" "33c0c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills a control record and the global, then calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.mask_first = self.machine.r32(MASK_FIRST)
        self.mask_second = self.machine.r32(MASK_SECOND)
        self.events = []
        self.record = self.machine.alloc(0x20)
        # The real FUN_00408090 hands back a site word the body then reads +8 of;
        # this block stands in so the fall-through after the abort stays readable.
        self.site = self.machine.alloc(0x20)
        self.site_four = 1
        self.site_flags = 5
        self.machine.w32(self.site + 4, self.site_four)
        self.machine.w32(self.site + 8, self.site_flags)
        self.machine.hook(LINE_SITE, lambda e: self._line(e), 0)
        self.machine.hook(REPORT, lambda e: self._report(e), 0)
        self.machine.hook(EXIT, lambda e: self._exit(e), 1)

    def _line(self, machine):
        """FUN_00408090: records the assert line; the body cleans its stack."""
        self.events.append(("abort", machine.arg(0)))
        return self.site

    def _report(self, machine):
        """FUN_00408a60: the body's EAX at convergence is this hook's answer, so
        it stands in for the site word the fall-through reads +8 of."""
        return self.site

    def _exit(self, machine):
        """The real exit never returns; popping keeps the fall-through balanced, and
        its answer becomes EAX at convergence, so it stands in for the site word too."""
        self.events.append(("exit", machine.arg(0)))
        return self.site

    def run(self, case):
        """(seed, control_null, type_word, plus4, flags): fill memory, then call."""
        (seed, control_null, type_word, plus_four, flags) = case
        machine = self.machine
        machine.w32(self.record, type_word)
        machine.w32(self.record + 4, plus_four)
        machine.w32(self.record + 8, flags)
        machine.w32(POPUP, 0 if control_null else self.record)
        self.events = []
        result = machine.call(ADDR, limit=LIMIT)
        return {"events": list(self.events), "eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def model(rig, case, mutation=None):
    """What FUN_005085c0 should leave behind, from the disassembly and the case."""
    (seed, control_null, type_word, plus_four, flags) = case
    events = []
    if control_null:
        return {"events": events, "eax": 1 if mutation == "null_returns_one" else 0,
                "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000}

    aborted = type_word != (6 if mutation == "type_compare_six" else TYPE)
    if aborted:
        events.append(("abort", 0x62))
        events.append(("exit", 0xFFFFFFFF))

    # After the abort the body reads +8 of the site word, not of the control.
    if aborted:
        plus_four = rig.site_four
        flags = rig.site_flags
    flag_word = plus_four if mutation == "flag_offset_wrong" else flags
    first = rig.mask_first
    second = rig.mask_second
    if mutation == "masks_or_ed":
        passes = (flag_word & (first | second)) != 0
    elif mutation == "first_mask_not_tested":
        passes = (flag_word & second) != 0
    elif mutation == "second_mask_not_tested":
        passes = (flag_word & first) != 0
    else:
        passes = (flag_word & first) != 0 and (flag_word & second) != 0

    answer = 1 if passes else 0
    if mutation == "answer_zeroed":
        answer = 0
    return {"events": events, "eax": answer,
            "eip": emu.RET_MAGIC,
            # The exit hook pops its argument, so the function's RET leaves ESP as found.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, control_null, type_word, plus4, flags): no popup and each gate."""
    return [(0x11, True, 0, 0, 0),
            (0x22, False, TYPE, 0, 0),
            # Both live bits (stock masks 4 and 1) together: the one answer of 1.
            (0x33, False, TYPE, 0, 5),
            (0x44, False, TYPE, 0, 1),        # second mask only
            (0x55, False, TYPE, 0, 4),        # first mask only
            # A wrong type aborts and still answers from the flag word.
            (0x66, False, 6, 0, 5),
            (0x77, False, 6, 0, 0),
            # plus4 carries the passing bits while +8 is zero: a wrong offset flips it.
            (0x88, False, TYPE, 5, 0)]


def random_case(rng):
    control_null = rng.choice((True, False))
    type_word = rng.choice((TYPE, TYPE, 6, rng.getrandbits(32)))
    plus_four = rng.choice((0, 1, rng.getrandbits(32)))
    flags = rng.choice((0, 1, 4, 5, rng.getrandbits(32)))
    return (rng.getrandbits(8), control_null, type_word, plus_four, flags)


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("events", "eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("null_returns_one", "type_compare_six", "first_mask_not_tested",
             "second_mask_not_tested", "masks_or_ed", "answer_zeroed",
             "flag_offset_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()