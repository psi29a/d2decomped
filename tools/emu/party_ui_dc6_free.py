# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0049c0f0 (party_ui_dc6_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_ui_dc6_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049c0f0

FUN_0049c0f0() - no arguments, plain RET - is the twin of `party_ui_dc6_load`
(FUN_0049c0a0), which stores five DC6 cel pointers into DAT_007bf018 ..
DAT_007bf028 (party_ui_dc6_load.py:13); this function frees them (the same
teardown the ui_state call-order walk registers at 0x49C0F0, ui_state.py:253,
whose only caller is the teardown FUN_00453de0, XrefsTo measured 2026-12-27).
Its body walks the five dwords in ascending address order and, for each one
that is not zero, passes it in ECX to the cels free at FUN_00478a00 (the
helper names.tsv gives client_cels_free) and zeroes the slot. ESI is saved and
restored.

The oracle hooks only the cels free and logs what each call carries; every
case plants the five slots with sentinel pointers or zeros, then compares the
ordered free log, all five slots after the run (each zeroed), the freed words
and the ESI / stack invariants. Fixed cases cover five distinct slots, a mix
with zeros, first-only, last-only and all-zero; random cases re-roll them.
Every mutation must be caught by a fixed case, so `--count 1` proves the same
thing as the default run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x49C0F0                # the party DC6 teardown itself
FREE = 0x478A00                # FUN_00478a00, the cels free (names.tsv: client_cels_free)
SLOTS = 0x7BF018               # DAT_007bf018 .. 0x7bf028: the five cel pointers
SLOT_COUNT = 5
KEEP_ESI = 0x60000033          # a register sentinel the run must restore
LIMIT = 100_000

MUTATIONS = (
    "the_free_order_is_reversed",     # the slots run from the last to the first
    "the_zero_slots_are_freed_too",   # a zero slot still reaches the cels free
    "the_first_slot_is_skipped",      # DAT_007bf018 is never looked at
    "the_last_slot_is_skipped",       # DAT_007bf028 is never looked at
    "the_freed_word_moves",           # each call carries the next slot's word
    "the_globals_are_not_cleared",    # the freed slots keep their pointers
)

Case = namedtuple("Case", "slots")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def model(case, mutation):
    """{frees, slots_after} under a mutation; the real flow is no-mutation."""
    order = list(range(SLOT_COUNT))
    if mutation == "the_free_order_is_reversed":
        order.reverse()
    if mutation == "the_first_slot_is_skipped":
        order = order[1:]
    if mutation == "the_last_slot_is_skipped":
        order = order[:-1]
    frees = []
    for index in order:
        word = case.slots[index]
        if mutation == "the_zero_slots_are_freed_too" or word:
            carries = case.slots[(index + 1) % SLOT_COUNT] \
                if mutation == "the_freed_word_moves" else word
            frees.append(("free", carries))
    slots_after = (0,) * SLOT_COUNT
    if mutation == "the_globals_are_not_cleared":
        slots_after = tuple(case.slots)
    return {"frees": frees, "slots_after": slots_after}


class Rig:
    """One emulated game.exe with only the cels free hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.frees = []
        machine.hook(FREE, self.on_free, 0)

    def on_free(self, current):
        """FUN_00478a00(pointer in ECX): logged, then a plain answer."""
        self.frees.append(("free", current.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        mu = machine.mu
        for index, word in enumerate(case.slots):
            machine.w32(SLOTS + 4 * index, word)
        self.frees.clear()
        try:
            machine.call(ADDR, regs={"esi": KEEP_ESI}, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        slots_after = tuple(machine.r32(SLOTS + 4 * index) for index in range(SLOT_COUNT))
        return {
            "frees": list(self.frees),
            "slots_after": slots_after,
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp_ok": mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
        }


def compare(number, case, got, mutation):
    """The free log, the slots and the invariants against the model's. Raises on
    the first difference."""
    want = model(case, mutation)
    if [tuple(e) for e in got["frees"]] != [tuple(e) for e in want["frees"]]:
        raise SystemExit(f"case {number}: free log differs:\n  got  {got['frees']}\n  want {want['frees']}")
    if got["slots_after"] != tuple(want["slots_after"]):
        raise SystemExit(f"case {number}: slots after the run are "
                         f"{[hex(v) for v in got['slots_after']]}, model {[hex(v) for v in want['slots_after']]}")
    if got["esi"] != KEEP_ESI:
        raise SystemExit(f"case {number}: ESI is {got['esi']:#x}, expected {KEEP_ESI:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")


def fixed_cases(rig):
    return [
        # five distinct pointers: the full teardown in order
        Case((0x5A5A0001, 0x5A5A0002, 0x5A5A0003, 0x5A5A0004, 0x5A5A0005)),
        # zeros in the middle: only the set slots are freed
        Case((0x5A5A0001, 0, 0x5A5A0003, 0, 0x5A5A0005)),
        # the first slot alone
        Case((0x5A5A0001, 0, 0, 0, 0)),
        # the last slot alone
        Case((0, 0, 0, 0, 0x5A5A0005)),
        # nothing set: no call at all
        Case((0, 0, 0, 0, 0)),
    ]


def random_case(rng, rig):
    """Any mix of zero and sentinel pointers across the five slots."""
    return Case(tuple(0 if rng.random() < 0.4 else (0x5A5A0000 | rng.randrange(1, 8))
                      for _ in range(SLOT_COUNT)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(rig)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (party_ui_dc6_free)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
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