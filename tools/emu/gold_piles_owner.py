# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's gold-piles owner, FUN_0057f390.

Run: cd tools/emu; .venv/bin/python -u gold_piles_owner.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0057f390

Read from the disassembly (127 bytes, 0x57f390..0x57f40e) and from the
helpers it calls. names.tsv row 0062b400 gives `item_unit_type`, row
00629ed0 `item_data_set_c` (item data +0xc, the owner id; items-common-
trace.md), and items.md:363 names this function as the writer that gives
an owner id to the gold piles `FUN_0055a090` makes; `FUN_0055a090` is
d2d-ported (travel.cpp:325; combat.md:784, items.md:366: it drops gold
piles of the code "gld "). frontier-ring.md:35 names `FUN_00408a60` /
`FUN_00681e09` as the assert-and-exit pair and names.tsv row 00408090 as
the caller-address helper. Run by `tools/emu/gold_piles_owner.py`
(`--mutation-check`), which hooks the gold drop, the type check, the owner
store and the three error helpers, and reads the call list, the registers
and the stack back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x57f390 0x57f410`.

ECX passes through unread, EDX the owner unit, three stack words (`RET 0xc`):
the unit the gold drops from, the amount, and a word the body does not read.
While the amount is over zero (signed), `FUN_0055a090(EDX the drop unit, the
amount, the body's array, the body's count, 0x20)` runs and answers through
the count; at zero or below (signed) the call is skipped and the amount comes
back in EAX. For each pile in the array the body requires `FUN_0062b400` to
answer 4, else the internal error raises on line 0x24c with the empty string
at 0x6cc837 and the exit follows. Each checked pile then takes
`FUN_00629ed0(pile, value)` with the value read from the owner unit's `+0xc`
by `FUN_00451f50` (the unit id, or -1 for a null unit; items.md:126 keeps it
unidentified, items.md:363 reads it as the owner id here). The caller
(`FUN_0057f700` at 0x57fac2, the PlrModes corpse walk) passes the dead unit's
stat 0xe, zeroed right after the read, as the amount. The answer in EAX is
whatever the last call left there; the caller ignores it.
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x57F390
NAME = "gold_piles_owner"
DROP = 0x55A090                                 # FUN_0055a090, the gold drop
TYPE = 0x62B400                                 # FUN_0062b400, item_unit_type
SET = 0x629ED0                                  # FUN_00629ed0, item_data_set_c
CALLER = 0x408090                               # FUN_00408090, the caller address
ASSERT = 0x408A60                               # FUN_00408a60, the internal error
EXIT = 0x681E09                                 # FUN_00681e09, the fatal exit
EMPTY_FILE = 0x6CC837                           # the empty string
OTHER_FILE = 0x6DD070                           # another file string
FATAL_LINE = 0x24C                              # the line the internal error reports
OWNER_ID = 0xC                                  # the unit id word
UNIT_SIZE = 0x40                                # the bytes of the rig's unit blocks
PILE_SIZE = 0x20                                # the bytes of the rig's pile blocks
CLASS_OK = 4                                    # the class the pile check wants
CLASS_WRONG = 3                                 # a class the check rejects
MAX_PILES = 0x20                                # the maximum the drop is given
CALLER_STRING = 0x5C5C5C5C                      # what the caller-address hook hands back
DROP_ANSWER = 0x52525252                        # what the drop hook hands back
SET_ANSWER = 0x41414141                         # what the store hook hands back
KEEP_EBX = 0x12345678                           # a register the run must restore
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must restore
KEEP_ECX = 0x77777777                           # the word the caller leaves in ECX
MASK = 0xFFFFFFFF
LIMIT = 200000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "owner_read_offset_wrong",
    "owner_null_not_handled",
    "owner_dropped",
    "set_dropped",
    "set_arg_order_wrong",
    "pile_order_reversed",
    "count_off_by_one",
    "type_dropped",
    "class_check_dropped",
    "class_check_wrong",
    "fatal_line_wrong",
    "store_before_check",
    "exit_value_wrong",
    "assert_file_wrong",
    "caller_string_wrong",
    "drop_unit_wrong",
    "drop_amount_wrong",
    "drop_max_wrong",
    "amount_check_dropped",
    "amount_check_unsigned",
    "eax_wrong",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "ebp_clobbered",
)


class CaseFailure(Exception):
    pass


class FatalExit(Exception):
    """Raised inside the exit hook: the run stops where game.exe would exit."""


def pattern(size):
    return bytes(((i * 11 + 5) & 0xFF) for i in range(size))


def pattern_dword(offset):
    return int.from_bytes(pattern(UNIT_SIZE)[offset:offset + 4], "little")


class Case:
    """One call: a drop unit, an owner unit, the piles and the amount."""

    def __init__(self, machine, amount=1500, owner_id=0x1234, owner_null=False,
                 classes=(CLASS_OK,)):
        self.amount = amount & MASK
        self.owner_id = owner_id & MASK
        self.owner_null = owner_null
        self.classes = tuple(classes)
        self.owner = 0 if owner_null else machine.alloc(UNIT_SIZE)
        self.drop_unit = machine.alloc(UNIT_SIZE)
        self.piles = [machine.alloc(PILE_SIZE) for _ in self.classes]

    def arm(self, machine):
        """Write the units and the piles the way the rig leaves them."""
        if self.owner:
            machine.mu.mem_write(self.owner, pattern(UNIT_SIZE))
            machine.w32(self.owner + OWNER_ID, self.owner_id)
        machine.mu.mem_write(self.drop_unit, pattern(UNIT_SIZE))
        for pile in self.piles:
            machine.mu.mem_write(pile, pattern(PILE_SIZE))


def run(machine, case):
    return machine.call(FUNC, case.drop_unit, case.amount, 0x55555555,
                        ecx=KEEP_ECX, edx=case.owner, limit=LIMIT,
                        regs={"ebx": KEEP_EBX, "esi": KEEP_ESI,
                              "edi": KEEP_EDI})


def owner_value(case, claim):
    """The value FUN_00451f50 reads from the owner unit."""
    if case.owner_null:
        return 0 if claim == "owner_null_not_handled" else (-1 & MASK)
    if claim == "owner_read_offset_wrong":
        return pattern_dword(0x8)
    if claim == "owner_dropped":
        return 0
    return case.owner_id


def signed(word):
    return word - 0x100000000 if word >= 0x80000000 else word


def simulate(case, claim=None):
    """What one call leaves: the hook calls, whether the exit stops it, EAX."""
    runs = signed(case.amount) > 0
    if claim == "amount_check_dropped":
        runs = False
    elif claim == "amount_check_unsigned":
        runs = case.amount != 0
    if not runs:
        return [], False, case.amount

    unit = case.owner if claim == "drop_unit_wrong" else case.drop_unit
    amount = (case.amount + 1) & MASK if claim == "drop_amount_wrong" else case.amount
    maximum = MAX_PILES - 1 if claim == "drop_max_wrong" else MAX_PILES
    events = [("drop", unit & MASK, amount & MASK, maximum & MASK)]

    pairs = list(zip(case.piles, case.classes, strict=True))
    if claim == "pile_order_reversed":
        pairs.reverse()
    count = len(pairs)
    if claim == "count_off_by_one":
        count = max(count - 1, 0)

    value = owner_value(case, claim)
    for pile, cls in pairs[:count]:
        if claim != "type_dropped":
            events.append(("type", pile & MASK))
        ok = True if claim == "class_check_dropped" else \
            (cls == (CLASS_WRONG if claim == "class_check_wrong" else CLASS_OK))
        if not ok:
            if claim == "store_before_check":
                events.append(("set", pile & MASK, value & MASK))
            line = FATAL_LINE + 1 if claim == "fatal_line_wrong" else FATAL_LINE
            text = OTHER_FILE if claim == "assert_file_wrong" else EMPTY_FILE
            handed = CALLER_STRING + 1 if claim == "caller_string_wrong" else CALLER_STRING
            code = 0 if claim == "exit_value_wrong" else (-1 & MASK)
            events += [("caller", line & MASK), ("assert", text & MASK, handed & MASK),
                       ("exit", code)]
            return events, True, None
        if claim != "set_dropped":
            if claim == "set_arg_order_wrong":
                events.append(("set", value & MASK, pile & MASK))
            else:
                events.append(("set", pile & MASK, value & MASK))

    eax = SET_ANSWER if case.piles else DROP_ANSWER
    if claim == "eax_wrong":
        eax = 0
    return events, False, eax & MASK


class World:
    """The rig: the drop, the type check, the store and the error helpers hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(DROP, self.on_drop, 4)
        machine.hook(TYPE, self.on_type, 1)
        machine.hook(SET, self.on_set, 2)
        machine.hook(CALLER, self.on_caller, 1)
        machine.hook(ASSERT, self.on_assert, 2)
        machine.hook(EXIT, self.on_exit, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_drop(self, machine):
        """FUN_0055a090(EDX the drop unit, amount, array, count, max): hand back
        the rig's piles through the array and the count."""
        self.events.append(("drop", machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(3)))
        array = machine.arg(1)
        count_at = machine.arg(2)
        for index, pile in enumerate(self.case.piles):
            machine.mu.mem_write(array + 4 * index, (pile & MASK).to_bytes(4, "little"))
        machine.mu.mem_write(count_at, (len(self.case.piles) & MASK).to_bytes(4, "little"))
        return DROP_ANSWER

    def on_type(self, machine):
        """FUN_0062b400(pile): the pile's class from the rig."""
        pile = machine.arg(0)
        self.events.append(("type", pile))
        return self.case.classes[self.case.piles.index(pile)]

    def on_set(self, machine):
        """FUN_00629ed0(pile, value): the owner store."""
        self.events.append(("set", machine.arg(0), machine.arg(1)))
        return SET_ANSWER

    def on_caller(self, machine):
        """FUN_00408090: the caller address, with the line word the body pushed."""
        self.events.append(("caller", machine.arg(0)))
        return CALLER_STRING

    def on_assert(self, machine):
        """FUN_00408a60(text, file): the internal error."""
        self.events.append(("assert", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09(code): the run stops here."""
        self.events.append(("exit", machine.arg(0)))
        raise FatalExit


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_fatal, want_eax = simulate(case, claim)
    diffs = []
    stopped = False
    got = 0
    try:
        got = run(machine, case)
    except FatalExit:
        stopped = True
    if stopped != want_fatal:
        diffs.append("the run" + (" stopped at the exit" if stopped
                                  else " ran to its RET while the model stops at the exit"))
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if stopped:
        if diffs:
            raise CaseFailure("; ".join(diffs))
        return
    if want_eax is None:
        # the model stops at the exit while the run reached its RET
        raise CaseFailure("; ".join(diffs))
    mu = machine.mu
    if got != want_eax:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                 ("ESI", UC_X86_REG_ESI, KEEP_ESI),
                                 ("EDI", UC_X86_REG_EDI, KEEP_EDI)):
        val = mu.reg_read(register)
        want = 0 if claim == name.lower() + "_not_restored" else keep
        if val != want:
            diffs.append(f"{name} left at {val:#x}, the model wants {want:#x}")
    ebp = mu.reg_read(UC_X86_REG_EBP)
    want_ebp = 1 if claim == "ebp_clobbered" else 0
    if ebp != want_ebp:
        diffs.append(f"EBP left at {ebp:#x}, the model wants {want_ebp:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    return [
        Case(machine),                                          # one pile, an owner id
        Case(machine, classes=(4, 4, 4), amount=0x123456),       # three piles
        Case(machine, classes=(), amount=800),                   # the drop answers none
        Case(machine, owner_null=True),                          # a null owner unit
        Case(machine, amount=0),                                 # zero amount, no drop
        Case(machine, amount=0x80000001),                        # a signed-negative amount
        Case(machine, classes=(4, 3), amount=300),               # fatal on the second pile
        Case(machine, classes=(3,), amount=0x20),                # fatal on the first pile
        Case(machine, amount=1, owner_id=0),                     # one unit of gold
    ]


def random_case(machine, rng):
    amount = rng.choice((0, 1, 2, 0x80000000, 0x80000001, 0xFFFFFFFF,
                         rng.randrange(0, 0x10000),
                         rng.randrange(0x80000000, 0x100000000)))
    count = rng.randrange(0, 5)
    classes = tuple(rng.choice((4, 4, 4, 3, 0, 5)) for _ in range(count))
    return Case(machine, amount=amount, owner_id=rng.randrange(0, 0x100000000),
                owner_null=rng.random() < 0.25, classes=classes)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256 {digest}")

    machine = emu.Emu(str(Path(args.exe).resolve()))
    world = World(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases(machine)
    cases = fixed + [random_case(machine, rng) for _ in range(max(args.count - len(fixed), 0))]

    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as exc:
            raise SystemExit(f"case {index} failed: {exc}") from exc
    print(f"ok: {len(cases)} cases for {FUNC:#x} {NAME}")

    if args.mutation_check:
        caught = 0
        for claim in CLAIMS:
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as exc:
                    print(f"caught {FUNC:#x}.{claim} — case {index}: {exc}", flush=True)
                    caught += 1
                    break
            else:
                raise SystemExit(f"UNCAUGHT {FUNC:#x}.{claim}")
        print(f"mutants ok: {caught} caught")


if __name__ == "__main__":
    main()