# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fbd20 (textbox_last_row_index) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_last_row_index.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbd20

FUN_004fbd20 takes ECX a box and answers EAX (71 bytes, 0x4fbd20..0x4fbd67).
frontend-text-box.md:82 lists it among the kind-4 (`D2WinTextBox.cpp`) list
accessors, traced by reading on 2026-11-24; measured body:

1. A null box takes the abort trio of runtime-support.md (line 0x309); a box
   whose type word is not 4 takes it again at line 0x30a. The real `exit`
   does not return, so the oracle's exit hook raises and the case ends there.
2. `+0x48` (the first line) is walked through each line's `+0x1c` next
   pointer — the `+0x54` count field is not read — counting one per link:
   n lines answer n − 1, an empty list answers 0.

Sole caller `FUN_00442c20` (`0x442ce4`, the chat-list rebuild that keeps a
selection), which stores the answer for its row clamp.

## The oracle

Each case plants a box record (type word, `+0x48` head, a decoy `+0x54`
count) and a chain of line records whose only used field is `+0x1c`; then it
calls the function with ECX set. The abort trio is hooked at nstack 0 (the
body's `ADD ESP,0xc` removes its words) and `FUN_00681e09` raises, as the
real exit never returns. The 71-byte body is compared byte for byte before
any case runs. Mutants `null_box_answer_zero`, `type_compare_six`,
`count_field_used`, `off_by_one_high`, `loop_stops_early`,
`next_offset_wrong` and `empty_returns_minus_one` plant model faults; each
is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FBD20
NAME = "textbox_last_row_index"
FIRST_FIELD = 0x48           # the first line
COUNT_FIELD = 0x54           # the count field, a decoy here: the body walks, never reads it
NEXT_FIELD = 0x1C            # each line's next
TYPE = 4                     # the text-box control type
LINE_SIZE = 0x20             # room for the +0x18 and +0x1c words to differ
BOX_SIZE = 0x98              # past +0x54, the highest field the decoy touches
LIMIT = 100                  # a walk of at most a handful of links
STOCK = ("85c9751f" "6809030000" "e862c3f0ff" "50" "6837c86c00" "e827cdf0ff"
         "83c40c" "6aff" "e8c6601800" "833904" "7407" "680a030000" "ebda"
         "8b4948" "33c0" "85c9" "740e" "8b491c" "85c9" "7407" "83c001"
         "85c9" "75f2" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Aborted(Exception):
    """The exit call ran: the real code does not come back from it."""


class Rig:
    """One emulator; each case builds a box and its line chain, then calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(0x408090, lambda e: self._line(e), 0)
        self.machine.hook(0x408A60, lambda e: 0, 0)
        self.machine.hook(0x681E09, lambda e: self._exit(e), 0)

    def _line(self, machine):
        """FUN_00408090: records the assert line; the body cleans its stack."""
        self.events.append(("abort", machine.arg(0)))
        return 0

    def _exit(self, machine):
        """The real exit never returns, so it ends the case as an event."""
        self.events.append(("exit", machine.arg(0)))
        raise Aborted()

    def build_chain(self, length, decoy_count):
        """A line chain of `length` records plus the box record; returns ECX."""
        machine = self.machine
        head = 0
        for _ in range(length):
            line = machine.alloc(LINE_SIZE)
            machine.w32(line + NEXT_FIELD, head)
            # +0x18 stays zero: a next read at the wrong offset ends the walk.
            head = line
        box = machine.alloc(BOX_SIZE)
        machine.w32(box, TYPE)
        machine.w32(box + FIRST_FIELD, head)
        machine.w32(box + COUNT_FIELD, decoy_count)
        return box

    def run(self, case):
        """(seed, null_box, wrong_type, length, decoy_count)."""
        (seed, null_box, wrong_type, length, decoy_count) = case
        machine = self.machine
        if null_box:
            ecx = 0
        else:
            box = self.build_chain(length, decoy_count)
            if wrong_type:
                machine.w32(box, 6)
            ecx = box
        self.events = []
        result = None
        try:
            result = machine.call(ADDR, ecx=ecx, limit=LIMIT)
        except Aborted:
            pass
        return {"events": list(self.events), "eax": result}


def model(rig, case, mutation=None):
    """What FUN_004fbd20 should leave behind, from the disassembly and the case."""
    (seed, null_box, wrong_type, length, decoy_count) = case
    if null_box:
        if mutation == "null_box_answer_zero":
            return {"events": [], "eax": 0}
        return {"events": [("abort", 0x309), ("exit", 0xFFFFFFFF)], "eax": None}
    if wrong_type and mutation != "type_compare_six":
        # The box's type word is 6 while the body compares it against 4.
        return {"events": [("abort", 0x30a), ("exit", 0xFFFFFFFF)], "eax": None}

    # Past the guards the walk counts one per link and never reads +0x54. A
    # next read at +0x18 finds zero, so the walk ends with EAX still 0.
    if mutation == "count_field_used":
        answer = (decoy_count - 1) & 0xFFFFFFFF
    elif mutation == "off_by_one_high":
        answer = length
    elif mutation == "loop_stops_early":
        answer = 1 if length >= 1 else 0
    elif mutation == "next_offset_wrong":
        answer = 0
    else:
        answer = max(length - 1, 0)
    if mutation == "empty_returns_minus_one" and length == 0:
        answer = 0xFFFFFFFF
    return {"events": [], "eax": answer & 0xFFFFFFFF}


def fixed_cases():
    """(seed, null_box, wrong_type, length, decoy_count): the guards and each walk size."""
    return [(0x11, True, False, 0, 0),
            (0x22, False, True, 3, 7),
            # An empty list answers 0 whatever the count field says.
            (0x33, False, False, 0, 0),
            (0x44, False, False, 0, 9),
            (0x55, False, False, 1, 7),
            (0x66, False, False, 2, 3),
            (0x77, False, False, 3, 9)]


def random_case(rng):
    null_box = rng.choice((True, False))
    wrong_type = rng.choice((False, False, True))
    length = rng.getrandbits(3)
    decoy = rng.choice((0, rng.getrandbits(8)))
    return (rng.getrandbits(8), null_box, wrong_type, length, decoy)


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
        for key in ("events", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("null_box_answer_zero", "type_compare_six", "count_field_used",
             "off_by_one_high", "loop_stops_early", "next_offset_wrong",
             "empty_returns_minus_one")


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