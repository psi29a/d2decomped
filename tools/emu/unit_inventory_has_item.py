# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00464d20 (unit_inventory_has_item) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_inventory_has_item.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00464d20

FUN_00464d20(container, item, excluded), a custom regcall - EAX the container
unit, EDI the item, one stack word (excluded), `ret 4` - answers whether the
container's inventory carries the item (collision.md batch 23; its only caller
is FUN_00464d90, XrefsTo measured 2026-12-24). An excluded unit equal to the
container answers 0 before anything else. Otherwise the container's +0x60 word
is the inventory: a null one answers 0 with no call at all, and otherwise the
first entry comes from FUN_0063b2c0, each entry's carried item from
FUN_0063dfd0 and the next entry from FUN_0063dfa0. A null carried item is
fatal - line 0xa5b through FUN_00408090, then FUN_00408a60 with the empty
string at 0x6cc837 and the line hook's answer pushed to it, then FUN_00681e09
with -1; stock exit does not return, so under a hook that answers the code
falls through to `mov eax, 1` and the call answers 1. A carried item equal to
EDI stops the walk at once with answer 1; an exhausted inventory answers 0.
The function reads one word of the container and writes nothing.

The oracle hooks the three inventory callees and the diagnostic trio with the
nstacks the call sites use, plants a sentinel-filled container block whose
+0x5c and +0x60 words carry two different inventories - so a read at the wrong
offset walks the twin - and compares the ordered call log, the answer in EAX,
the saved registers, the stack pointer and the container block byte for byte.
Fixed cases pin the excluded short-circuit, the null inventory, the empty first
entry, the exhaustion order over two entries, the fatal walk over a null
carried item answering 1 through the hook, a match on the second entry (which
also catches an item check that uses the next entry's carried item), two
inventories whose answers differ and a null target that never matches. Every
mutation must be caught by a fixed case, so `--count 1` proves the same thing
as the default run.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x464D20                # the inventory presence test itself
FIRST_GETTER = 0x63B2C0        # stdcall ret 4: inventory -> first entry
ITEM_OF = 0x63DFD0             # stdcall ret 4: entry -> carried item
NEXT_GETTER = 0x63DFA0         # stdcall ret 4: entry -> next entry
DIAG_LINE = 0xA5B              # the line pushed for the null carried item
REPORT_STRING = 0x6CC837       # the empty string, then "Diablo 2.EXE"
ASSERT_RETURN = 0xCAFEBABE     # what the FUN_00408090 hook hands back
FATAL_RETURN = 0x20000000      # what the FUN_00681E09 hook answers; nothing reads through it
FATAL_STATUS = (-1) & 0xFFFFFFFF
MASK = 0xFFFFFFFF
INV_MAIN_OFF = 0x60            # the word the function reads
INV_TWIN_OFF = 0x5C            # the word a wrong-offset read would take
CONTAINER_SIZE = 0x100
LIMIT = 100_000

MUTATIONS = (
    "the_excluded_short_circuit_is_missing",   # an equal excluded unit walks anyway
    "the_null_inventory_still_walks",          # a zero inventory word still asks for its first entry
    "the_null_carried_item_is_not_fatal",      # a null carried item is only a non-match
    "the_match_answer_is_zero",                # a found match answers 0
    "the_match_does_not_end_the_walk",         # the walk runs on past the match
    "the_item_check_uses_the_next_entry",      # the comparison reads the next entry's carried item
    "the_fatal_exit_code_moves",               # the exit status is 0 instead of -1
    "the_container_offset_moves",              # +0x5c is read instead of +0x60
)

Case = namedtuple("Case", "container excluded item words first_of carried_of next_of")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the container shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def model(case, mutation):
    """The (answer, call log) under a mutation; the real flow is the no-mutation path."""
    calls = []
    if case.excluded == case.container \
            and mutation != "the_excluded_short_circuit_is_missing":
        return 0, calls
    inv_word = INV_TWIN_OFF if mutation == "the_container_offset_moves" else INV_MAIN_OFF
    inventory = case.words.get(inv_word, 0)
    if inventory == 0 and mutation != "the_null_inventory_still_walks":
        return 0, calls
    calls.append(("first", inventory))
    entry = case.first_of.get(inventory, 0)
    if entry == 0:
        return 0, calls
    found = False
    while True:
        carried = case.carried_of.get(entry, 0)
        calls.append(("item", entry))
        if carried == 0 and mutation != "the_null_carried_item_is_not_fatal":
            calls.append(("line", DIAG_LINE))
            calls.append(("report", REPORT_STRING, ASSERT_RETURN))
            status = 0 if mutation == "the_fatal_exit_code_moves" else FATAL_STATUS
            calls.append(("fatal", status))
            return 1, calls    # the hooked exit answers and falls through to mov eax, 1
        checked = case.carried_of.get(case.next_of.get(entry, 0), 0) \
            if mutation == "the_item_check_uses_the_next_entry" else carried
        if checked != 0 and checked == case.item:
            found = True
            if mutation != "the_match_does_not_end_the_walk":
                return (0 if mutation == "the_match_answer_is_zero" else 1), calls
        calls.append(("next", entry))
        nxt = case.next_of.get(entry, 0)
        if nxt == 0:
            return (1 if found and mutation == "the_match_does_not_end_the_walk" else 0), calls
        entry = nxt


def build_case(machine, container, excluded_is_container, item, main_chain, twin_chain,
               zero_first=False):
    """One case from real pointers. `main_chain` / `twin_chain` list the carried
    identities in walk order (a None inside is a null carried item; a None main
    chain plants a null inventory word); each entry, the inventories and the
    excluded unit are fresh allocations."""

    def ident():
        return machine.alloc(8)

    first_of = {}
    carried_of = {}
    next_of = {}

    def lay(chain):
        entries = [ident() for _ in chain]
        for index, entry in enumerate(entries):
            carried_of[entry] = chain[index] or 0
            next_of[entry] = entries[index + 1] if index + 1 < len(entries) else 0
        return entries

    main_inv = ident() if main_chain is not None else 0   # None plants a null inventory word
    twin_inv = ident() if twin_chain else 0
    if main_inv:
        first_of[main_inv] = (lay(main_chain) or [0])[0]
    if twin_inv:
        first_of[twin_inv] = (lay(twin_chain) or [0])[0]
    if zero_first:
        null_entry = ident()
        carried_of[null_entry] = item or ident()
        next_of[null_entry] = 0
        first_of[0] = null_entry
    excluded = container if excluded_is_container else ident()
    words = {INV_MAIN_OFF: main_inv, INV_TWIN_OFF: twin_inv}
    return Case(container, excluded, item, words, first_of, carried_of, next_of)


class Rig:
    """Hooks the inventory and diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.first_of = {}
        self.carried_of = {}
        self.next_of = {}
        self.container_base = machine.alloc(CONTAINER_SIZE)
        machine.hook(FIRST_GETTER, self.on_first, 1)
        machine.hook(ITEM_OF, self.on_item, 1)
        machine.hook(NEXT_GETTER, self.on_next, 1)
        machine.hook(0x408090, self.on_line, 0)
        machine.hook(0x408A60, self.on_report, 0)
        machine.hook(0x681E09, self.on_fatal, 1)

    def on_first(self, emu_obj):
        self.calls.append(("first", emu_obj.arg(0)))
        return self.first_of.get(emu_obj.arg(0), 0)

    def on_item(self, emu_obj):
        self.calls.append(("item", emu_obj.arg(0)))
        return self.carried_of.get(emu_obj.arg(0), 0)

    def on_next(self, emu_obj):
        self.calls.append(("next", emu_obj.arg(0)))
        return self.next_of.get(emu_obj.arg(0), 0)

    def on_line(self, emu_obj):
        self.calls.append(("line", emu_obj.arg(0)))
        return ASSERT_RETURN

    def on_report(self, emu_obj):
        self.calls.append(("report", emu_obj.arg(0), emu_obj.arg(1)))
        return 0

    def on_fatal(self, emu_obj):
        self.calls.append(("fatal", emu_obj.arg(0)))
        return FATAL_RETURN

    def plant(self, case):
        """The container block for one case: sentinel everywhere, the two inventory
        words planted. Returns (pre-image bytes, absolute container address)."""
        mem = bytearray(sentinel(17, CONTAINER_SIZE))
        for off, pointer in case.words.items():
            mem[off:off + 4] = (pointer & MASK).to_bytes(4, "little")
        return bytes(mem)

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image, EAX,
        ESP back at its base, and the four registers the call must preserve)."""
        machine = self.machine
        base = case.container
        self.first_of = case.first_of
        self.carried_of = case.carried_of
        self.next_of = case.next_of
        pre = self.plant(case)
        machine.mu.mem_write(base, pre)
        self.calls.clear()
        try:
            ret = machine.call(ADDR, case.excluded, regs={"eax": base, "edi": case.item},
                               limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        post = machine.read(base, CONTAINER_SIZE)
        esp_base = emu.STACK + emu.STACK_SIZE - 0x1000
        observations = (post, pre, ret, machine.mu.reg_read(UC_X86_REG_ESP) == esp_base,
                        {register: machine.mu.reg_read(register) for register in
                         (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_ESI)},
                        list(self.calls))
        return observations


def compare(number, case, post, pre, ret, esp_ok, registers, calls, mutation):
    """The answer, the call log, the saved registers and the container against
    the model's. Raises on the first difference."""
    eax, want_calls = model(case, mutation)
    if ret != eax:
        raise SystemExit(f"case {number}: answer differs: got {ret} want {eax}")
    if tuple(calls) != tuple(want_calls):
        raise SystemExit(f"case {number}: call log differs:\n  got  {calls}\n  want {list(want_calls)}")
    for register, value in registers.items():
        want = case.item if register == UC_X86_REG_EDI else 0
        if value != want:
            raise SystemExit(f"case {number}: clobbered register {register:#x}: "
                             f"got {value:#x} want {want:#x}")
    if not esp_ok:
        raise SystemExit(f"case {number}: the stack pointer did not come back")
    if post != pre:
        idx = next(k for k in range(len(post)) if post[k] != pre[k])
        raise SystemExit(f"case {number}: container differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={pre[idx]:#02x}")


def fixed_cases(rig):
    machine = rig.machine

    def ident():
        return machine.alloc(8)

    container = rig.container_base
    target = ident()
    other = ident()
    return [
        # excluded equal to the container: answer 0 before any call, even though
        # the inventory carries the item on its second entry
        build_case(machine, container, True, target, [other, target], []),
        # a null main inventory answers 0 with no call; the planted zero-first
        # entry would match if a missing null check walked anyway
        build_case(machine, container, False, target, None, [], zero_first=True),
        # an inventory whose first entry is null: one call, answer 0
        build_case(machine, container, False, target, [], []),
        # exhaustion order over two entries, neither carrying the item
        build_case(machine, container, False, target, [other, other], [ident()]),
        # a null carried item mid-walk is fatal: the diagnostics run and the
        # hooked exit's fall-through answers 1
        build_case(machine, container, False, target, [other, None], []),
        # the match sits on the second entry: the walk stops there with answer 1
        build_case(machine, container, False, target, [other, target], [ident()]),
        # two inventories whose answers differ: reading +0x5c instead of +0x60
        # walks the twin and gets the other answer
        build_case(machine, container, False, target, [other, other], [target]),
        # a null item can never match a carried one; the full walk answers 0
        build_case(machine, container, False, 0, [ident(), ident()], []),
    ]


def random_case(rng, rig):
    """Random shapes: excluded equal or not, a target item or null, main and
    twin inventories of zero to four entries whose carried items come from the
    target and a small pool, sometimes null (fatal) or missing entirely."""
    machine = rig.machine
    container = rig.container_base

    def ident():
        return machine.alloc(8)

    item = ident() if rng.random() < 0.85 else 0
    pool = [ident() for _ in range(3)]

    def chain():
        carries = []
        for _ in range(rng.randrange(0, 5)):
            roll = rng.random()
            if roll < 0.4 and item:
                carries.append(item)
            elif roll < 0.8:
                carries.append(rng.choice(pool))
            else:
                carries.append(None)
        return carries

    main_chain = None if rng.random() < 0.12 else chain()
    twin_chain = [] if rng.random() < 0.3 else chain()
    zero_first = rng.random() < 0.25 or (not main_chain and rng.random() < 0.5)
    return build_case(machine, container, rng.random() < 0.25, item, main_chain, twin_chain, zero_first)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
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
        post, pre, ret, esp_ok, registers, calls = rig.run(case)
        compare(number, case, post, pre, ret, esp_ok, registers, calls, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (unit_inventory_has_item)")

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