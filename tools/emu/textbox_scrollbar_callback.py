# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's text box scrollbar callback wiring, FUN_004fc6e0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u textbox_scrollbar_callback.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fc6e0

FUN_004fc6e0 is a fastcall forwarder (ECX a control, EDX the callback address).
It asserts the control is not null (line 0x5aa) and that the dword at its +0 is
kind 4 (line 0x5ab), reporting through FUN_00408090 and FUN_00408a60 and then
calling FUN_00681e09(-1) when either assert fails.  Otherwise it loads ECX with
the control's scrollbar at +0x90 — the field FUN_00507ee0 destroys in
textbox_destroy — and tail-jumps to FUN_00508000 (scrollbar_set_5c), which stores
EDX at that scrollbar's +0x5c, the bar's callback field scrollbar_mouse reads.
The caller FUN_0043ae30 at 0x43af40 passes the record's control and the change
callback 0x439df0 that char-select.md:48 wires for record 0xa7.

The oracle hooks the three report callees and the tail target, fills a control
block and a scrollbar block with a sentinel and checks both byte for byte after
the call: this function writes nothing itself.  The observations are the event log
(the asserted line, the reported name and site, the exit code, and the two
registers the jump carries) plus EAX, ESP and the incoming registers.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FC6E0
TARGET = 0x508000                    # FUN_00508000, scrollbar_set_5c: the tail jump
CONTROL_SIZE = 0x98                  # the control block the oracle fills
BAR_SIZE = 0x60                      # the scrollbar block, as scrollbar_set_5c sees it
KIND_OFF = 0                         # the control's kind dword: 4 is a text box
BAR_OFF = 0x90                       # the control's scrollbar
NEXT_OFF = 0x94                      # the word after it, a mutant value
KIND = 4
FORMATTER = 0x408090                 # FUN_00408090: the constant in, a site dword out
REPORT = 0x408A60                    # FUN_00408a60(text, site): the fatal report
EXIT = 0x681E09                      # FUN_00681e09(code): does not return
TEXT = 0x6CC837                      # the reported name: the byte there is a NUL
TEXT_FAKE = 0x6CC838                 # a word further on, a mutant value
SITE = 0x1234                        # what the hooked formatter hands back as a site
LINE_NULL = 0x5AA                    # the control is null
LINE_KIND = 0x5AB                    # the control is not a kind 4
LINE_FAKE = 0x5AC                    # a line further on, a mutant value
EXIT_CODE = 0xFFFFFFFF               # exit(-1), as an unsigned dword
FILL = 0x5A                          # the sentinel byte the two blocks start as
CALLBACK = 0x439DF0                  # the address the caller FUN_0043ae30 passes


class CaseFailure(Exception):
    pass


class Case:
    """One call: the control block, its scrollbar field and the value EDX carries."""

    def __init__(self, control, kind, bar, next_word, value, answer):
        self.control = control       # None for a null control
        self.kind = kind             # the dword at the control's +0
        self.bar = bar               # what +0x90 holds: None for a null scrollbar
        self.next_word = next_word   # the dword at the control's +0x94
        self.value = value           # EDX, the callback address
        self.answer = answer         # what the hooked scrollbar_set_5c answers


class World:
    """The rig: the three report callees and a recording stand-in for the tail target."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.exited = False
        self.answer = 0
        machine.hook(FORMATTER, self._format, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 1)
        machine.hook(TARGET, self._forward, 0)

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

    def _forward(self, machine):
        self.events.append(("forward", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return self.answer


def entry_stack():
    """The ESP machine.call starts FUN_004fc6e0 at: the return word, no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def fill_block(world, size):
    block = world.machine.alloc(size)
    world.machine.mu.mem_write(block, bytes([FILL]) * size)
    return block


def write_case(world, case):
    """The two blocks for a case, with their bytes before the call for the comparison."""
    case.bar_image = None if case.bar is None else world.machine.read(case.bar, BAR_SIZE)
    if case.control is None:
        case.control_image = None
        return
    world.machine.w32(case.control + KIND_OFF, case.kind)
    world.machine.w32(case.control + BAR_OFF, 0 if case.bar is None else case.bar)
    world.machine.w32(case.control + NEXT_OFF, case.next_word)
    case.control_image = world.machine.read(case.control, CONTROL_SIZE)


def assert_path(line, claim=None):
    """(events, EAX, ESP) of the fatal path, with the name and site a claim bends."""
    text = TEXT_FAKE if claim == "report_text_wrong" else TEXT
    site = 0 if claim == "site_dword_dropped" else SITE
    events = [("format", line), ("report", text, site)]
    if claim != "report_without_the_exit":
        events.append(("exit", EXIT_CODE))
    return events, 0, entry_stack()


def model(case, claim=None):
    """(events, EAX, ESP) the call leaves, from the case alone."""
    sp = entry_stack()
    if case.control is None:
        if claim == "null_check_dropped" and case.kind == KIND:
            return [("forward", BAR_OFF, case.value)], case.answer, sp + 4
        line = LINE_KIND if claim == "null_line_wrong" else LINE_NULL
    else:
        kind_ok = case.kind == (5 if claim == "kind_compare_is_five" else KIND)
        if claim == "kind_check_dropped":
            kind_ok = True
        if not kind_ok:
            line = LINE_NULL if claim == "kind_line_wrong" else LINE_KIND
        else:
            bar = 0 if case.bar is None else case.bar
            if claim == "forwards_the_control":
                bar = case.control
            if claim == "scrollbar_field_is_four_off":
                bar += 4
            value = 0 if claim == "value_dropped" else case.value
            return [("forward", bar, value)], case.answer, sp + 4
    events, eax, esp = assert_path(line, claim)
    return events, eax, esp


CLAIMS = (
    "null_check_dropped",
    "null_line_wrong",
    "kind_check_dropped",
    "kind_compare_is_five",
    "kind_line_wrong",
    "report_text_wrong",
    "site_dword_dropped",
    "report_without_the_exit",
    "forwards_the_control",
    "scrollbar_field_is_four_off",
    "value_dropped",
)


def fixed_cases(world):
    """(name, Case): a null control, the two kinds, a null scrollbar and a differing +0x94."""
    return [
        ("null_control", Case(None, KIND, None, 0, CALLBACK, 1)),
        ("null_control_other_kind", Case(None, 7, None, 0, 0, 1)),
        ("kind_four_forwards", Case(fill_block(world, CONTROL_SIZE), KIND,
                                    fill_block(world, BAR_SIZE), CALLBACK + 4, CALLBACK, 1)),
        ("kind_five_asserts", Case(fill_block(world, CONTROL_SIZE), 5,
                                   fill_block(world, BAR_SIZE), 0, CALLBACK, 1)),
        ("null_scrollbar_field", Case(fill_block(world, CONTROL_SIZE), KIND,
                                      None, 0, 0, 1)),
        ("next_word_differs", Case(fill_block(world, CONTROL_SIZE), KIND,
                                   fill_block(world, BAR_SIZE), 0x70000, CALLBACK, 1)),
        ("kind_four_other_value", Case(fill_block(world, CONTROL_SIZE), KIND,
                                       fill_block(world, BAR_SIZE), 0, 0x439E60, 0)),
    ]


def random_cases(world, rng, count):
    cases = []
    for _ in range(count):
        control = None if rng.random() < 0.25 else fill_block(world, CONTROL_SIZE)
        bar = None if rng.random() < 0.25 else fill_block(world, BAR_SIZE)
        cases.append(("random", Case(control, rng.choice((0, 1, 2, 4, 5, 6, 0xFFFF)), bar,
                                     rng.randrange(0x1000, 0x10000),
                                     rng.randrange(0x400000, 0x6CC000), rng.randrange(0, 2))))
    return cases


def describe(case):
    return (f"control={'null' if case.control is None else hex(case.control)} kind={case.kind} "
            f"bar={'null' if case.bar is None else hex(case.bar)} value={case.value:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.events = []
    world.exited = False
    world.answer = case.answer
    write_case(world, case)
    answer = machine.call(ADDR, ecx=0 if case.control is None else case.control,
                          edx=case.value, limit=200,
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
    if case.control is not None and machine.read(case.control, CONTROL_SIZE) != case.control_image:
        raise CaseFailure(f"{describe(case)}: the control block changed")
    if case.bar is not None and machine.read(case.bar, BAR_SIZE) != case.bar_image:
        raise CaseFailure(f"{describe(case)}: the scrollbar block changed")
    for register, want in ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_EDX, case.value),
                           (UC_X86_REG_EDI, 0x9192), (UC_X86_REG_ESI, 0x8182)):
        if machine.mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    if not world.exited and machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the text box scrollbar callback wiring")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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
    cases = fixed_cases(world)
    cases += random_cases(world, rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004fc6e0 textbox_scrollbar_callback")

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
            print(f"caught FUN_004fc6e0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()