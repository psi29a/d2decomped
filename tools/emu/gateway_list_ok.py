#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00434700 (gateway_list_ok) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gateway_list_ok.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00434700

FUN_00434700 is the gateway list's OK (90 bytes, 0x434700..0x434759,
`ret 4`). frontend-mainmenus.md "The gateway list's OK" describes it: take
the gateway from the client's +0x98 and the list's selection
(FUN_004fb990); with a selection, BNGatewayAccess::SetCurGateway and its
Realm written to Diablo II\\Preferred Realm; then a teardown and the title.
Measured body:

1. The client pointer comes from DAT_0077abf0; its +0x98 callable runs and
   its answer becomes the gateway. The selection getter answers the list at
   DAT_00779590.
2. A selection of -1 skips everything between: no setters, no registry
   write. Otherwise the row (selection + 1) and the gateway go to
   FUN_00518150 and FUN_005180e0 in that order; the latter's answer goes to
   FUN_00415070 with "Diablo II" (0x6cc8b8) and 0x6d4c5c, the Preferred
   Realm write.
3. Then FUN_0042f480 and FUN_004336c0 teardown, and 1 is the answer.

## The oracle

Each case plants a client block whose +0x98 (and +0x9c, for one mutant)
points at its own hooked stubs, seeds every callee's answer, and calls; the
observations are EAX and the recorded calls with their arguments. Mutants
`selection_minus_one_sets`, `row_index_not_plus_one`,
`setters_swapped`, `realm_write_dropped`, `teardown_order_swapped` and
`gateway_offset_plus_four` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x434700
NAME = "gateway_list_ok"
CLIENT_DAT = 0x77ABF0            # the client object's slot, planted per case
LIST_DAT = 0x779590              # the gateway list's box slot
REALM_TEXT = 0x6CC8B8            # "Diablo II"
REALM_KEY = 0x6D4C5C             # the Preferred Realm key under it
CLIENT_WORDS = 0xC0
LIMIT = 20000
STOCK = ("a1 f0 ab 77 00" "8b 88 98 00 00 00" "56" "57" "ff d1"
         "8b 0d 90 95 77 00" "8b f8" "e8 74 72 0c 00" "8b f0" "83 fe ff"
         "74 23" "83 c6 01" "56" "57" "e8 23 3a 0e 00" "56" "57"
         "e8 ac 39 0e 00" "50" "6a 00" "68 5c 4c 6d 00" "68 b8 c8 6c 00"
         "e8 2a 09 fe ff" "e8 35 ad ff ff" "e8 70 ef ff ff" "5f"
         "b8 01 00 00 00" "5e" "c2 04 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; every callee hooked to record and answer a seed."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.client = machine.alloc(CLIENT_WORDS)
        self.gate_stub = machine.alloc(0x20)
        self.alt_stub = machine.alloc(0x20)
        self.box = machine.alloc(0x80)
        self.calls = []
        self.gateway_answer = 0
        self.alt_answer = 0
        self.selection = -1
        self.realm_answer = 0

        def make(tag):
            def on_call(e):
                self.calls.append((tag,))
                return self.gateway_answer if tag == "gate" else self.alt_answer
            return on_call

        def on_selection(e):
            self.calls.append(("selection",))
            return self.selection

        def on_set_first(e):
            self.calls.append(("set_cur_gateway", e.arg(0), e.arg(1)))
            return 0x5A5A0001

        def on_set_second(e):
            self.calls.append(("realm_of", e.arg(0), e.arg(1)))
            return self.realm_answer

        def on_realm_write(e):
            self.calls.append(("realm_write", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return 0

        def on_teardown_one(e):
            self.calls.append(("teardown_a",))
            return 0

        def on_teardown_two(e):
            self.calls.append(("teardown_b",))
            return 0

        machine.hook(self.gate_stub, make("gate"), 0)
        machine.hook(self.alt_stub, make("alt"), 0)
        machine.hook(0x4FB990, on_selection, 0)
        machine.hook(0x518150, on_set_first, 2)
        machine.hook(0x5180E0, on_set_second, 2)
        machine.hook(0x415070, on_realm_write, 4)
        machine.hook(0x42F480, on_teardown_one, 0)
        machine.hook(0x4336C0, on_teardown_two, 0)

    def run(self, case):
        (gateway_answer, alt_answer, selection, realm_answer) = case
        machine = self.machine
        self.calls = []
        self.gateway_answer = gateway_answer
        self.alt_answer = alt_answer
        self.selection = selection
        self.realm_answer = realm_answer
        machine.w32(self.client + 0x98, self.gate_stub)
        machine.w32(self.client + 0x9C, self.alt_stub)
        machine.w32(CLIENT_DAT, self.client)
        machine.w32(LIST_DAT, self.box)
        result = machine.call(ADDR, 0xDEADBEEF, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00434700 should do: the call list and the constant 1."""
    (gateway_answer, _alt, selection, realm_answer) = case
    calls = ()
    if mutation != "gateway_offset_plus_four":
        calls += (("gate",),)
    else:
        gateway_answer = _alt
    calls += (("selection",),)
    if selection != -1 or mutation == "selection_minus_one_sets":
        row = (selection + (1 if mutation != "row_index_not_plus_one" else 0)) & 0xFFFFFFFF
        first, second = ("set_cur_gateway", "realm_of")
        if mutation == "setters_swapped":
            first, second = second, first
        gateway_word = gateway_answer & 0xFFFFFFFF
        calls += ((first, gateway_word, row), (second, gateway_word, row))
        if mutation != "realm_write_dropped":
            calls += (("realm_write", REALM_TEXT, REALM_KEY, 0, realm_answer & 0xFFFFFFFF),)
    one, two = ("teardown_a", "teardown_b")
    if mutation == "teardown_order_swapped":
        one, two = two, one
    calls += ((one,), (two,))
    return {"eax": 1, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(the gateway answer, the alt-slot answer, the selection, the realm answer)."""
    return [
        (0x600D, 0x9999, -1, 0),                           # no selection: setters skipped
        (0x600D, 0x9999, 0, 0x4C4C),                       # the first row
        (0x7A1E, 0x8888, 3, 0x5245),                       # a later row, distinct answers
        (-1, 0xBEEF, 1, 0xFFFF_FFFF),                      # negative gateway and realm words
    ]


def random_case(rng):
    return (rng.choice((0, rng.getrandbits(32))), rng.getrandbits(32),
            rng.choice((-1, 0, 1, 2, 7, rng.getrandbits(4) - 2)), rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("selection_minus_one_sets", "row_index_not_plus_one", "setters_swapped",
             "realm_write_dropped", "teardown_order_swapped", "gateway_offset_plus_four")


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