# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's second release invoker, FUN_00469370.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u release_callback_tail_jump.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00469370

FUN_00469370 is the word-2 invoker of release-callback-dispatch.md. It takes no
argument, reads DAT_007a6f8c — the release-side pointer FUN_004694a0 installs for
control key 0x102 — and returns at once when that slot is null. A stored pointer
goes to IsBadCodePtr (the import at 0x6cc34c). A failed check pushes the constant
0x375 through FUN_00408090, reports the name at 0x6cc837 together with the address
that call gave back, and calls FUN_00681e09(-1), which does not return. A good
pointer is tail-jumped into, so the handler is entered with the stack the invoker
was entered with and its answer reaches the dispatcher's caller in EAX.

The oracle scripts IsBadCodePtr through its import slot, replaces the three report
callees with recording stand-ins and gives each marker address a stub-slot handler,
since jumping into the STUB region lands in emu's own RET machinery. The
observations are the event log — the checked pointer, the reported line, name and
site, the exit code and the word a jumped-into handler would return to — plus
EAX, ESP and the incoming registers.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x469370
SLOT = 0x7A6F8C                       # DAT_007a6f8c, the pointer this invoker reads
SIBLING_SLOT = 0x7A6B14               # DAT_007a6b14, the word-1 release invoker's pointer
PRESS_SLOT = 0x7A7410                 # DAT_007a7410, the press side of control key 0x102
ISBAD_IMPORT = "IsBadCodePtr"         # the import at 0x6cc34c, scripted per case
FORMATTER = 0x408090                  # FUN_00408090: the constant in, a site dword out
REPORT = 0x408A60                     # FUN_00408a60(text, site): the fatal report
EXIT = 0x681E09                       # FUN_00681e09(code): does not return
TEXT = 0x6CC837                       # the reported name: the byte there is a NUL
TEXT_FAKE = 0x6CC838                  # a word further on, a mutant value
SITE = 0x1234                         # what the hooked formatter hands back as a site
LINE = 0x375                          # the constant this invoker pushes before reporting
LINE_SIBLING = 0x35D                  # FUN_004692f0's constant, a mutant value
EXIT_CODE = 0xFFFFFFFF                # exit(-1), as an unsigned dword
RETURN_TO = ADDR + 0x39               # 0x4693a9, where a CALL into the handler would return
MARKER_BASE = 4000                    # stub slots no import takes; RET_MAGIC is 4086

STOCK = ("a18c6f7a0085c0743050ff154cc36c0085c0741f6875030000e802edf9ff"
         "506837c86c00e8c7f6f9ff83c40c6affe8668a2100ff258c6f7a00c3")


class CaseFailure(Exception):
    pass


class Case:
    """One call: what the three callback slots hold, the check's answer, the handler's word."""

    def __init__(self, slot, sibling, press, bad, answer):
        self.slot = slot              # None, or one of "a", "b", "c"
        self.sibling = sibling
        self.press = press
        self.bad = bad
        self.answer = answer


class World:
    """The rig: the import slot, the three report callees and three marker handlers."""

    def __init__(self, machine):
        self.machine = machine
        want = bytes.fromhex(STOCK)
        got = bytes(machine.read(ADDR, len(want)))
        if got != want:
            raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                             f"reads: {got.hex()}")
        self.events = []
        self.exited = False
        self.bad_answer = 0
        self.answer = 0
        self.marker_at = {}
        free = emu.STUB + 16 * MARKER_BASE
        if free + 48 >= emu.RET_MAGIC:
            raise SystemExit("emu: no free stub slots for the markers")
        for marker, at in zip("abc", (free, free + 16, free + 32), strict=True):
            self.marker_at[at] = marker
            machine.slots[at] = (f"marker_{marker}", self._enter)
        machine.hook(FORMATTER, self._format, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 1)
        found = False
        for at, (name, _) in list(machine.slots.items()):
            if name == ISBAD_IMPORT:
                machine.slots[at] = (name, self._isbad)
                found = True
        if not found:
            raise SystemExit(f"emu: no {ISBAD_IMPORT} import slot to script")

    def _isbad(self, machine):
        self.events.append(("isbad", machine.arg(0) & 0xFFFFFFFF))
        return self.bad_answer, 1

    def _format(self, machine):
        self.events.append(("format", machine.arg(0) & 0xFFFFFFFF))
        return SITE

    def _report(self, machine):
        self.events.append(("report", machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF))
        return 0

    def _exit(self, machine):
        self.exited = True
        self.events.append(("exit", machine.arg(0) & 0xFFFFFFFF))
        machine.mu.emu_stop()
        return 0

    def _enter(self, machine):
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.events.append(("enter", self.marker_at[machine.mu.reg_read(UC_X86_REG_EIP)],
                            machine.r32(sp)))
        return self.answer, 0


def entry_stack():
    """The ESP machine.call starts FUN_00469370 at: the return word, no arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def marker_at(marker):
    return 0 if marker is None else emu.STUB + 16 * (MARKER_BASE + "abc".index(marker))


def write_slots(world, case):
    for address, marker in ((SLOT, case.slot), (SIBLING_SLOT, case.sibling),
                            (PRESS_SLOT, case.press)):
        world.machine.w32(address, marker_at(marker))
    world.bad_answer = case.bad
    world.answer = case.answer


def read_slot(claim=None):
    """Which callback slot the invoker reads, with the one it really reads as the default."""
    return {"reads_the_sibling_slot": SIBLING_SLOT,
            "reads_the_press_slot": PRESS_SLOT}.get(claim, SLOT)


def model(case, claim=None):
    """(events, EAX, ESP) the call leaves, from the case alone."""
    marker = {SLOT: case.slot, SIBLING_SLOT: case.sibling,
              PRESS_SLOT: case.press}[read_slot(claim)]
    sp = entry_stack()
    events = []
    if marker is None and claim != "null_check_dropped":
        return events, 0, sp + 4                    # the RET at 0x4693a9 pops the return word
    if claim == "jumps_before_the_check" and marker is not None:
        events.append(("enter", marker, emu.RET_MAGIC))
    events.append(("isbad", marker_at(marker)))
    bad = case.bad != 0
    if claim == "bad_answer_ignored":
        bad = not bad
    if not bad:
        events.append(("enter", marker, RETURN_TO if claim == "the_jump_is_a_call" else emu.RET_MAGIC))
        return events, case.answer, sp + 4
    line = LINE_SIBLING if claim == "sibling_constant" else LINE
    text = TEXT_FAKE if claim == "report_text_wrong" else TEXT
    site = 0 if claim == "site_dword_dropped" else SITE
    events += [("format", line), ("report", text, site)]
    if claim != "report_without_the_exit":
        events.append(("exit", EXIT_CODE))
    return events, 0, sp


CLAIMS = (
    "null_check_dropped",
    "jumps_before_the_check",
    "reads_the_sibling_slot",
    "reads_the_press_slot",
    "bad_answer_ignored",
    "sibling_constant",
    "report_text_wrong",
    "site_dword_dropped",
    "report_without_the_exit",
    "the_jump_is_a_call",
)


def fixed_cases():
    """(name, Case): the null slot with each neighbour filled, and a good and a bad pointer."""
    return [
        ("null_slot", Case(None, "b", "c", 1, 0x77)),
        ("null_with_the_sibling", Case(None, "a", None, 0, 0x78)),
        ("null_with_the_press", Case(None, None, "a", 0, 0x79)),
        ("good_pointer", Case("a", "b", "c", 0, 0x7A)),
        ("good_pointer_other_slot", Case("b", "a", "c", 0, 0x7B)),
        ("bad_pointer", Case("a", "b", "c", 1, 0x7C)),
        ("bad_pointer_other_answer", Case("c", "b", "a", 0x2A, 0x7D)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        kind = rng.choice(("null", "good", "bad"))
        slot = None if kind == "null" else rng.choice(("a", "b", "c"))
        cases.append(("random", Case(slot, rng.choice((None, "a", "b", "c")),
                                     rng.choice((None, "a", "b", "c")),
                                     0 if kind == "good" else rng.randrange(1, 0x7FFFFFFF),
                                     rng.randrange(0x10, 0x100))))
    return cases


def describe(case):
    return (f"slot={case.slot} sibling={case.sibling} press={case.press} "
            f"bad={case.bad:#x} answer={case.answer:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_slots(world, case)
    world.events = []
    world.exited = False
    answer = machine.call(ADDR, ecx=0x6162, edx=0x7172, limit=200,
                          regs={"ebx": 0x5150, "esi": 0x8182, "edi": 0x9192})
    want_events, want_eax, want_sp = model(case, claim)
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the callees saw {got}, the model wants {want_events}")
    if answer != want_eax:
        raise CaseFailure(f"{describe(case)}: EAX {answer:#x}, the model wants {want_eax:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != want_sp:
        raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants {want_sp:#x}")
    for register, want in ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_EDX, 0x7172),
                           (UC_X86_REG_EDI, 0x9192), (UC_X86_REG_ESI, 0x8182)):
        if machine.mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    if not world.exited and machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the second release invoker")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00469370 release_callback_tail_jump")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00469370.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()