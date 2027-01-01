# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005825b0 (inv_has_item_type) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_has_item_type.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005825b0

FUN_005825b0 (`0x5825b0..0x58260a`, 91 bytes, custom regcall - EAX the unit,
EDI the item type code, plain `RET`) answers whether any item in the unit's
inventory is of that type. Its only caller is FUN_00582610 (OperateFn 17, the
obelisk) at `0x58268f` with EDI = 0x14, XrefsTo measured 2026-12-26; the
obelisk objects themselves are in no object group, preset table or DS1
(objects.md "Clickables", stubs.md).

The unit's +0x60 word is the inventory head. A null one is fatal - line 0x6d3
through FUN_00408090, then FUN_00408a60 with the string at 0x6cc837 and the
line hook's answer pushed to it, then FUN_00681e09 with -1; stock exit does
not return, so under a hook that answers the code falls through into the walk
with the exit hook's answer in EAX, which becomes the first-getter's argument.
Otherwise entries come from FUN_0063b2c0 (first), each entry's carried item
from FUN_0063dfd0 and the next entry from FUN_0063dfa0; an item of the type
answers nonzero from FUN_00629bb0(item, EDI) (`ret 8`), and the first one that
passes stops the walk with answer 1. An exhausted inventory answers 0. The
function reads one word of the unit and writes nothing; ESI is saved and
restored.

The oracle hooks the three inventory callees, the type test and the diagnostic
trio with the nstacks the call sites use, plants a sentinel-filled unit block
whose +0x5c and +0x60 words carry two different inventories - so a read at the
wrong offset walks the twin - and compares the ordered call log, the answer in
EAX, the saved registers, the stack pointer and the unit block byte for byte.
Fixed cases pin the fatal null-inventory path including its fall-through, the
empty inventory, a match on the first of two entries (which also catches a
type test that keys on the entry instead of its carried item, and a walk that
runs past the match), a twin whose answer differs, and a full miss walk. Every
mutation must be caught by a fixed case, so `--count 1` proves the same thing
as the default run.

No MPQs are read.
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
ADDR = 0x5825B0                # the inventory type scan itself
FIRST_GETTER = 0x63B2C0        # stdcall ret 4: inventory -> first entry
ITEM_OF = 0x63DFD0             # stdcall ret 4: entry -> carried item
NEXT_GETTER = 0x63DFA0         # stdcall ret 4: entry -> next entry
TYPE_TEST = 0x629BB0           # ret 8: (item, type) -> nonzero when of that type
DIAG_LINE = 0x6D3              # the line pushed for the null inventory head
REPORT_STRING = 0x6CC837       # the string FUN_00408a60 is called with
ASSERT_RETURN = 0xCAFEBABE     # what the FUN_00408090 hook hands back
FATAL_RETURN = 0x20000000      # what the FUN_00681E09 hook answers; the fall-through walks from it
FATAL_STATUS = (-1) & 0xFFFFFFFF
MASK = 0xFFFFFFFF
INV_MAIN_OFF = 0x60            # the word the function reads
INV_TWIN_OFF = 0x5C            # the word a wrong-offset read would take
UNIT_SIZE = 0x100
LIMIT = 100_000

MUTATIONS = (
    "the_null_inventory_still_walks",       # a zero inventory head walks anyway
    "the_container_offset_moves",           # +0x5c is read instead of +0x60
    "the_match_answer_is_zero",             # a found item of the type answers 0
    "the_match_does_not_end_the_walk",      # the walk runs on past the match
    "the_type_check_uses_the_entry",        # the type test gets the entry, not its carried item
    "the_exhausted_answer_is_one",          # an exhausted inventory answers 1
    "the_first_getter_reads_the_unit",      # the first getter is called with the unit itself
    "the_fatal_exit_code_moves",            # the exit status is 0 instead of -1
)

Case = namedtuple("Case", "unit unit_words kind first_of data_of next_of matches")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the unit block shows up."""
    return bytes((((i * 2654435761 + seed * 40503) >> 16) & 0xFF) or 0x5B
                 for i in range(size))


def model(case, mutation):
    """The (answer, call log) under a mutation; the real flow is the no-mutation path."""
    calls = []
    inv_off = INV_TWIN_OFF if mutation == "the_container_offset_moves" else INV_MAIN_OFF
    inventory = case.unit_words[inv_off]
    walk_inv = inventory
    if inventory == 0 and mutation != "the_null_inventory_still_walks":
        calls.append(("line", DIAG_LINE))
        calls.append(("report", REPORT_STRING, ASSERT_RETURN))
        status = 0 if mutation == "the_fatal_exit_code_moves" else FATAL_STATUS
        calls.append(("fatal", status))
        walk_inv = FATAL_RETURN    # the fall-through carries the exit hook's answer in EAX
    first_arg = case.unit if mutation == "the_first_getter_reads_the_unit" else walk_inv
    calls.append(("first", first_arg))
    entry = case.first_of.get(first_arg, 0)
    found = False
    while entry:
        carried = case.data_of.get(entry, 0)
        calls.append(("item", entry))
        checked = entry if mutation == "the_type_check_uses_the_entry" else carried
        calls.append(("type", checked, case.kind))
        if checked in case.matches:
            found = True
            if mutation != "the_match_does_not_end_the_walk":
                return (0 if mutation == "the_match_answer_is_zero" else 1), calls
        calls.append(("next", entry))
        nxt = case.next_of.get(entry, 0)
        if nxt == 0:
            break
        entry = nxt
    if found and mutation == "the_match_does_not_end_the_walk":
        return 1, calls
    return (1 if mutation == "the_exhausted_answer_is_one" else 0), calls


def build_case(machine, unit_base, unit_words, kind, main_chain=(), twin_chain=(), matches=frozenset()):
    """One case from real pointers. The chains list the carried identities in
    walk order (each a fresh allocation); `unit_words` plants the +0x5c / +0x60
    words and keys each chain's first entry. A null main word still takes its
    chain, keyed at 0: only a missing null check would ever look it up."""
    first_of = {}
    data_of = {}
    next_of = {}

    def lay(chain, head):
        entries = [machine.alloc(8) for _ in chain]
        for index, entry in enumerate(entries):
            data_of[entry] = chain[index]
            next_of[entry] = entries[index + 1] if index + 1 < len(entries) else 0
        if entries:
            first_of[head] = entries[0]

    words = {INV_MAIN_OFF: unit_words.get(INV_MAIN_OFF, 0), INV_TWIN_OFF: unit_words.get(INV_TWIN_OFF, 0)}
    lay(main_chain, words[INV_MAIN_OFF])
    if words[INV_TWIN_OFF]:
        lay(twin_chain, words[INV_TWIN_OFF])
    return Case(unit_base, words, kind, first_of, data_of, next_of, set(matches))


class Rig:
    """Hooks the inventory, type and diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.first_of = {}
        self.data_of = {}
        self.next_of = {}
        self.matches = set()
        self.unit_base = machine.alloc(UNIT_SIZE)
        machine.hook(FIRST_GETTER, self.on_first, 1)
        machine.hook(ITEM_OF, self.on_item, 1)
        machine.hook(NEXT_GETTER, self.on_next, 1)
        machine.hook(TYPE_TEST, self.on_type, 2)
        machine.hook(0x408090, self.on_line, 0)
        machine.hook(0x408A60, self.on_report, 0)
        machine.hook(0x681E09, self.on_fatal, 1)

    def on_first(self, emu_obj):
        self.calls.append(("first", emu_obj.arg(0)))
        return self.first_of.get(emu_obj.arg(0), 0)

    def on_item(self, emu_obj):
        self.calls.append(("item", emu_obj.arg(0)))
        return self.data_of.get(emu_obj.arg(0), 0)

    def on_next(self, emu_obj):
        self.calls.append(("next", emu_obj.arg(0)))
        return self.next_of.get(emu_obj.arg(0), 0)

    def on_type(self, emu_obj):
        self.calls.append(("type", emu_obj.arg(0), emu_obj.arg(1)))
        return 1 if emu_obj.arg(0) in self.matches else 0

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
        """The unit block for one case: sentinel everywhere, the two inventory
        words planted. Returns (pre-image bytes, absolute unit address)."""
        mem = bytearray(sentinel(17, UNIT_SIZE))
        for off, pointer in case.unit_words.items():
            mem[off:off + 4] = (pointer & MASK).to_bytes(4, "little")
        return bytes(mem), self.unit_base

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image, EAX,
        ESP back at its base, and the four registers the call must preserve)."""
        machine = self.machine
        self.first_of = dict(case.first_of)
        self.data_of = dict(case.data_of)
        self.next_of = dict(case.next_of)
        self.matches = set(case.matches)
        pre, base = self.plant(case)
        machine.mu.mem_write(base, pre)
        self.calls.clear()
        try:
            ret = machine.call(ADDR, regs={"eax": base, "edi": case.kind}, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        post = machine.read(base, UNIT_SIZE)
        esp_base = emu.STACK + emu.STACK_SIZE - 0x1000
        observations = (post, pre, ret, machine.mu.reg_read(UC_X86_REG_ESP) == esp_base,
                        {register: machine.mu.reg_read(register) for register in
                         (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_ESI)},
                        list(self.calls))
        return observations


def compare(number, case, post, pre, ret, esp_ok, registers, calls, mutation):
    """The answer, the call log, the saved registers and the unit block against
    the model's. Raises on the first difference."""
    eax, want_calls = model(case, mutation)
    if ret != eax:
        raise SystemExit(f"case {number}: answer differs: got {ret} want {eax}")
    if tuple(calls) != tuple(want_calls):
        raise SystemExit(f"case {number}: call log differs:\n  got  {calls}\n  want {list(want_calls)}")
    for register, value in registers.items():
        want = case.kind if register == UC_X86_REG_EDI else 0
        if value != want:
            raise SystemExit(f"case {number}: clobbered register {register:#x}: "
                             f"got {value:#x} want {want:#x}")
    if not esp_ok:
        raise SystemExit(f"case {number}: the stack pointer did not come back")
    if post != pre:
        idx = next(k for k in range(len(post)) if post[k] != pre[k])
        raise SystemExit(f"case {number}: unit block differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={pre[idx]:#02x}")


def fixed_cases(rig):
    machine = rig.machine

    def ident():
        return machine.alloc(8)

    main, twin = ident(), ident()
    da, db, dc = ident(), ident(), ident()
    return [
        # a null inventory head: the diagnostics run and the fall-through walks
        # from the exit hook's answer; the planted zero-head chain would match
        # if a missing null check walked anyway
        build_case(machine, rig.unit_base, {}, 0x14, [da], matches={da}),
        # an empty inventory answers 0 after one call
        build_case(machine, rig.unit_base, {INV_MAIN_OFF: main}, 0x14),
        # the match sits on the first of two entries: the walk stops there; the
        # second entry also catches a type test keyed on the entry itself
        build_case(machine, rig.unit_base, {INV_MAIN_OFF: main, INV_TWIN_OFF: twin}, 0x14, [da, db], matches={da}),
        # two inventories whose answers differ: reading +0x5c instead of +0x60
        # walks the empty twin and gets the other answer
        build_case(machine, rig.unit_base, {INV_MAIN_OFF: main, INV_TWIN_OFF: twin}, 0x14, [da], matches={da}),
        # a full miss walk over three entries answers 0
        build_case(machine, rig.unit_base, {INV_MAIN_OFF: main}, 0x14, [da, db, dc]),
    ]


def random_case(rng, rig):
    """Random shapes: a main inventory of zero to four entries whose carried
    items come from a small pool, an optional differing twin at +0x5c, sometimes
    a null head, and the type code 0x14 or any dword."""
    machine = rig.machine
    pool = [machine.alloc(8) for _ in range(3)]

    def chain():
        return [rng.choice(pool) if rng.random() < 0.7 else machine.alloc(8)
                for _ in range(rng.randrange(0, 5))]

    main_chain = chain()
    twin_chain = [] if rng.random() < 0.6 else chain()
    words = {}
    if rng.random() >= 0.12:
        words[INV_MAIN_OFF] = machine.alloc(8)
    if twin_chain or rng.random() < 0.3:
        words[INV_TWIN_OFF] = machine.alloc(8)
    kind = 0x14 if rng.random() < 0.5 else rng.randrange(1 << 32)
    matches = {data for data in set(main_chain) if rng.random() < 0.4}
    return build_case(machine, rig.unit_base, words, kind, main_chain, twin_chain, matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261226)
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

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (inv_has_item_type)")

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