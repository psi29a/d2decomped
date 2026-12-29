# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00444e20 (chatdlg_queue_panel_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_queue_panel_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00444E20

FUN_00444e20 takes no arguments (67 bytes, 0x444e20..0x444e5f) and answers 1.
Its only caller is `chatdlg_close_all` (`0x43f900`, when `DAT_00798cc0` is 1,
frontier-ring.md:79). Three steps:

1. Four control-slot addresses go to `FUN_004f95c0` (the per-type destroy,
   which takes the address on the stack), in the order `0x798cbc`, `0x798cb0`,
   `0x798cb4`, `0x798cb8`. None of those slots is named in the docs.
2. `DAT_0077b080` (the last tab button, chatdlg-panel-build.md:39) is pushed
   as the argument of `FUN_004fa450`, and the flag `DAT_00798cc0` is zeroed
   before that call — the same tail shape `chatdlg_stack_free` has
   (chatdlg.md:320).
3. EAX = 1, RET.

## The oracle

`FUN_004f95c0` and `FUN_004fa450` (both `ret 4`, both hooked at nstack 1) record
the word the caller pushed; the release hook also reads the flag at that moment,
which shows the zeroing happening before the call. Each case writes the button
and the flag into the emulator's own copy of .bss, calls the function and
compares the event log, the flag, EIP, ESP and EAX against a model written from
the disassembly. The 67-byte body is compared byte for byte before any case
runs. Mutants `slot_order_wrong`, `third_destroy_skipped`,
`first_slot_is_flag`, `flag_not_cleared`, `release_sees_flag_set`,
`button_word_wrong` and `answer_zero` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x444E20
NAME = "chatdlg_queue_panel_free"
BUTTON = 0x77B080            # DAT_0077b080, the last tab button (chatdlg-panel-build.md:39)
FLAG = 0x798CC0              # DAT_00798cc0, zeroed before the release call
SLOT_FIRST = 0x798CBC        # the four slot addresses, in push order
SLOTS = (0x798CBC, 0x798CB0, 0x798CB4, 0x798CB8)
DESTROY = 0x4F95C0           # the per-type control destroy, ret 4
RELEASE = 0x4FA450           # takes the button word on the stack, ret 4
LIMIT = 1000                 # five hooked calls and no loop
STOCK = ("68bc8c7900e896470b00" "68b08c7900e88c470b00"
         "68b48c7900e882470b00" "68b88c7900e878470b00"
         "a180b0770050c705c08c790000000000e8f3550b00"
         "b801000000c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills the two globals and calls FUN_00444e20."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(DESTROY, lambda e: self._destroy(e), 1)
        self.machine.hook(RELEASE, lambda e: self._release(e), 1)

    def _destroy(self, machine):
        """FUN_004f95c0: the caller pushes the slot's address; the hook answers 0."""
        self.events.append(("destroy", machine.arg(0)))
        return 0

    def _release(self, machine):
        """FUN_004fa450: the pushed word plus the flag as it stands at the call."""
        self.events.append(("release", machine.arg(0), machine.r32(FLAG)))
        return 0

    def run(self, case):
        """(button, flag): fill the globals, then call."""
        button, flag = case
        machine = self.machine
        machine.w32(BUTTON, button & 0xFFFFFFFF)
        machine.w32(FLAG, flag & 0xFFFFFFFF)
        self.events = []
        eax = machine.call(ADDR, limit=LIMIT)
        return {"events": list(self.events),
                "flag": machine.r32(FLAG),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eax": eax}


def model(rig, case, mutation=None):
    """What FUN_00444e20 should leave behind, from the disassembly and the case."""
    button, flag = case
    slots = list(SLOTS)
    if mutation == "slot_order_wrong":
        slots[0], slots[1] = slots[1], slots[0]
    events = [("destroy", slot) for slot in slots]
    if mutation == "third_destroy_skipped":
        del events[2]
    if mutation == "first_slot_is_flag":
        events[0] = ("destroy", FLAG)
    release_word = 0 if mutation == "button_word_wrong" else button & 0xFFFFFFFF
    seen_flag = flag & 0xFFFFFFFF if mutation == "release_sees_flag_set" else 0
    events.append(("release", release_word, seen_flag))
    return {"events": events,
            "flag": flag & 0xFFFFFFFF if mutation == "flag_not_cleared" else 0,
            "eip": emu.RET_MAGIC,
            # The five push/ret-4 pairs balance and the body has no frame of its
            # own, so the RET leaves ESP where the call found it.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "eax": 0 if mutation == "answer_zero" else 1}


def fixed_cases():
    """(button, flag): the caller's own shape and edges around it."""
    return [(0x440001, 1),
            (0, 3),
            (0x450002, 0),
            (0x7F00ABCD, 2)]


def random_case(rng):
    button = rng.choice((0, 0x710000 + rng.getrandbits(20), rng.getrandbits(32)))
    flag = rng.choice((0, 1, 2, 3, rng.getrandbits(32)))
    return (button, flag)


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
        for key in ("events", "flag", "eip", "esp", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("slot_order_wrong", "third_destroy_skipped", "first_slot_is_flag",
             "flag_not_cleared", "release_sees_flag_set", "button_word_wrong",
             "answer_zero")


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