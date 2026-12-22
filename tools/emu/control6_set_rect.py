# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's kind-6 control rectangle setter FUN_00500a70 against a model written from
its disassembly.

Run: cd tools/emu && ./.venv/bin/python control6_set_rect.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00500a70

    00500a70  PUSH EBP
    00500a71  MOV EBP,ESP
    00500a73  CMP dword ptr [ECX],0x6     ; the control's kind word
    00500a76  JZ 0x00500a97
    00500a78  PUSH 0xab                   ; another kind: the internal error at line 0x6b + 2
    00500a7d  CALL 0x00408090             ; MOV EAX,[ESP]; RET, so it hands back its return word
    00500a82  PUSH EAX
    00500a83  PUSH 0x6cc837               ; the empty string
    00500a88  CALL 0x00408a60             ; three words, which its caller drops below
    00500a8d  ADD ESP,0xc
    00500a90  PUSH -0x1
    00500a92  CALL 0x00681e09             ; the process ends here in game.exe
5→   00500a97  MOV EAX,[EBP + 0x8]
    00500a9a  MOV [ECX + 0xc],EDX         ; that one register value, not a stack word
    00500a9d  MOV EDX,[EBP + 0xc]
    00500aa0  MOV [ECX + 0x10],EAX
    00500aa3  MOV EAX,[EBP + 0x10]
    00500aa6  MOV [ECX + 0x14],EDX
    00500aa9  MOV [ECX + 0x18],EAX
    00500aac  POP EBP
   00500aad  RET 0xc

(`Disasm 00500A70..00500AE0`, 39 instructions, read on 2026-12-21; the next function starts at
0x500ab0 and `XrefsTo 00500a70` lists two call sites, 0x43b2bf and 0x43b426, both in FUN_0043b080.
At the first of them that caller sets EDX to 0x27a, ECX from [0x779a1c] and pushes 0x8f, 0x1d and
0x14, which is where the reading in unnamed-frontier.md:233 comes from — three stack words, not four.)

So `RET 0xc` pops the return word and three arguments while a fourth value arrives in EDX: the claim
is that word's place at +0xc, the three argument words at +0x10, +0x14 and +0x18, and that on the way
out EAX holds the last argument and EDX the middle one because the body shuffles them through those
registers. The kind test gates all of it, and a control whose kind is not 6 runs the report at line
0xab instead. `FUN_00408090`, `FUN_00408a60` and `FUN_00681e09` are hooked with nothing for them to
pop, so their words are logged here rather than left in game.exe; the exit ends the run. Observables:
those logs and the word the process ended on, the control block and a guard block whole, both stack
windows either side of the entry `ESP`, seven registers and `ESP`. Fixed cases walk a kind-6 control
with three distinct arguments, two other kinds, and a kind-6 control at the edges of the signed range.
`--mutation-check` plants one defect at a time in the model: `kind_compare_value_wrong`,
`kind_test_inverted`, `kind_word_one_offset_up`, `kind_word_one_offset_down`, `first_store_skipped`,
`field_offsets_off_by_four`, `writes_past_the_fourth_field`, `register_word_is_an_argument`,
`third_and_fourth_fields_swapped`, `argument_read_one_offset_up`, `argument_read_one_offset_down`,
`final_eax_is_the_first_argument`, `edx_left_holding_its_value`, `ebp_not_restored`, `ecx_clobbered`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered`, `error_line_wrong`, `file_word_wrong`,
`exit_word_wrong`, `guard_block_touched`, `leftover_word_missing` and `esp_off_by_four`.

d2d has no counterpart of this setter compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x500A70                          # the kind-6 setter: ECX a control, EDX one value, three words
KIND_OFF = 0x0                           # the word this function tests
KIND = 0x6                               # the kind it takes
LINE = 0xAB                              # the internal-error line its report pushes
FILE_WORD = 0x6CC837                     # the empty string that report names
EXIT_WORD = 0xFFFFFFFF                   # PUSH -1 sign-extends to this
CALLER_ADDRESS = 0x408090                # MOV EAX,[ESP]; RET, so it hands back its own return word
DIAGNOSTIC = 0x408A60                    # the report, three words its caller drops below
FATAL_EXIT = 0x681E09                    # ends the process in game.exe
REPORT_RETURNS_TO = 0x500A8D             # the word the report's call leaves behind
EXIT_RETURNS_TO = 0x500A97               # and the one the exit's call leaves
CALLER_ADDRESS_ANSWER = 0x500A82         # what FUN_00408090 hands back for this call site

CONTROL = emu.HEAP + 0x50000             # the control these cases pass
GUARD = emu.HEAP + 0x60000               # a record beside it nothing here may touch
CONTROL_SIZE = 0x80
GUARD_SIZE = 0x40
STACK_WINDOW = 0x20
FIELDS = (0xC, 0x10, 0x14, 0x18)         # where the four values land
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                 # the harness's return word and the three arguments
ESP_AFTER_RET = ENTRY_ESP + 16           # RET 0xc pops all four of them
EXIT_ESP = ENTRY_ESP - 12                # under the saved EBP, its PUSH -1 and that call's word
ARG_INDEXES = (4, 8, 12)                 # the argument words above that return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """FUN_00681e09 was reached: the process ends and nothing returns."""


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read signed."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def word_at(block, offset):
    """The dword at that offset inside a block this oracle builds."""
    assert len(block[offset: offset + 4]) == 4
    return int.from_bytes(block[offset: offset + 4], "little")


def incoming_of(seed):
    """The registers a caller leaves behind apart from the two this call's arguments come in."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def call_registers(case):
    """Those registers with the control and its value where this function reads them."""
    return dict(incoming_of(case.seed), ecx=CONTROL, edx=case.register_word)


class Case:
    """A control's kind word, the value in EDX and its three arguments."""

    def __init__(self, kind=KIND, register_word=0x27A, seed=1, arguments=(0x8F, 0x1D, 0x14)):
        self.kind = mask(kind)
        self.register_word = mask(register_word)
        self.seed = seed
        self.arguments = tuple(mask(argument) for argument in arguments)

    def __repr__(self):
        return (f"kind {signed(self.kind)} seed {self.seed} word {self.register_word:#x} "
                f"arguments {[signed(value) for value in self.arguments]}")


def fixed_cases():
    """A kind-6 control with three distinct arguments, two other kinds and a kind-6 control at the
    edges of the signed range."""
    return (Case(), Case(kind=5, seed=2), Case(kind=0, seed=3),
            Case(register_word=0, seed=4, arguments=(MASK32, 0, 0x80000000)))


def random_case(rng):
    """A kind near the one it takes and words of either sign."""
    kind = rng.choice((0, 1, 5, 6, 7, KIND, rng.getrandbits(32)))
    arguments = tuple(rng.getrandbits(32) if rng.random() > 0.3 else signed(rng.randint(-4, 4))
                      for _ in range(3))
    return Case(kind, rng.choice((0, 0x27A, rng.getrandbits(32))), rng.getrandbits(24), arguments)


def control_block(case):
    """The planted control: its kind word and pattern everywhere else."""
    block = bytearray(pattern(CONTROL_SIZE, mask(case.seed)))
    block[KIND_OFF: KIND_OFF + 4] = dword(case.kind)
    return bytes(block)


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word and the three arguments."""
    above = bytearray(pattern(STACK_WINDOW, mask(case.seed)))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    for index, value in zip(ARG_INDEXES, case.arguments):
        above[index: index + 4] = dword(value)
    return bytes(above)


def kind_tested(case, mutation=None):
    """Whether that kind test passes as this implementation reads it."""
    if mutation == "kind_test_inverted":
        return case.kind != KIND
    offsets = {"kind_word_one_offset_up": KIND_OFF + 4, "kind_word_one_offset_down": 0 - 4}
    block = control_block(case)
    offset = offsets.get(mutation, KIND_OFF)
    if offset < 0:
        return case.kind != KIND                     # below the block reads as nothing planted
    return word_at(block, offset) == (5 if mutation == "kind_compare_value_wrong" else KIND)


def argument_words(case, mutation=None):
    """The words this implementation reads for its three fields; one dword off lands on the return
    word above them or on the next argument."""
    offsets = {"argument_read_one_offset_up": 4, "argument_read_one_offset_down": -4}
    shift = offsets.get(mutation, 0)
    above = above_window(case)
    return tuple(word_at(above, index + shift) for index in ARG_INDEXES)


def stores_of(case, mutation=None):
    """Where this implementation puts its four values and what it leaves in EAX and EDX."""
    first, second, third = argument_words(case, mutation)
    fields = list(FIELDS)
    if mutation == "field_offsets_off_by_four":
        fields = [field + 4 for field in fields]
    values = {fields[0]: case.register_word, fields[1]: first, fields[2]: second, fields[3]: third}
    if mutation == "first_store_skipped":
        values.pop(fields[0], None)
    if mutation == "writes_past_the_fourth_field":
        values[max(fields) + 4] = MASK32
    if mutation == "register_word_is_an_argument":
        values[fields[0]] = first
    if mutation == "third_and_fourth_fields_swapped":
        values[fields[2]], values[fields[3]] = values[fields[3]], values[fields[2]]

    registers = dict(call_registers(case), eax=third, edx=second)
    if mutation == "final_eax_is_the_first_argument":
        registers["eax"] = first
    if mutation == "edx_left_holding_its_value":
        registers["edx"] = case.register_word
    for name in ("ecx", "ebx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0x11000000 + (case.seed & 0xFFFF)
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4
    return values, registers


def below_window(kind_goes_on, case, mutation=None):
    """The stack below the entry `ESP`: nothing on the storing path, the report's words on the other.

    The exit never returns in game.exe, so what its call left is where the run stops.
    """
    below = bytearray(pattern(STACK_WINDOW, mask(case.seed)))
    if kind_goes_on:
        below[STACK_WINDOW - 4: STACK_WINDOW] = dword(incoming_of(case.seed)["ebp"])
        return bytes(below)

    below[STACK_WINDOW - 4: STACK_WINDOW] = dword(incoming_of(case.seed)["ebp"])   # its saved word
    below[STACK_WINDOW - 8: STACK_WINDOW - 4] = \
        dword(0 if mutation == "exit_word_wrong" else EXIT_WORD)                    # its PUSH -1
    below[STACK_WINDOW - 12: STACK_WINDOW - 8] = dword(EXIT_RETURNS_TO)             # that call's own
    below[STACK_WINDOW - 16: STACK_WINDOW - 12] = \
        dword(0x6CC836 if mutation == "file_word_wrong" else FILE_WORD)              # the report's words
    if mutation != "leftover_word_missing":
        below[STACK_WINDOW - 20: STACK_WINDOW - 16] = dword(REPORT_RETURNS_TO)      # and its return
    return bytes(below)


def events_of(case, mutation=None):
    """The three words of the report and the word the process ends on."""
    if kind_tested(case, mutation):
        return ()
    line = 0xAA if mutation == "error_line_wrong" else LINE
    answer = CALLER_ADDRESS_ANSWER
    return (("caller_address", (mask(line),)),
            ("report", (mask(0x6CC836 if mutation == "file_word_wrong" else FILE_WORD),
                        mask(answer), mask(line))),
            ("fatal", (0xFFFFFFFE if mutation == "exit_word_wrong" else EXIT_WORD,)))


def model(case, mutation=None):
    """The observables for that control."""
    values, registers = stores_of(case, mutation)
    kind_goes_on = kind_tested(case, mutation)
    block = bytearray(control_block(case))
    if kind_goes_on:
        for offset, value in values.items():
            if 0 <= offset < CONTROL_SIZE - 3:
                block[offset: offset + 4] = dword(value)
    guard = pattern(GUARD_SIZE, mask(case.seed + GUARD))
    if mutation == "guard_block_touched":
        guard = b"\x00" * 4 + guard[4:]

    if kind_goes_on:
        registers["esp"] = ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0)
    else:
        registers = dict(call_registers(case), eax=0, ebp=ENTRY_ESP - 4)   # and EBP stays its own frame
        registers["esp"] = EXIT_ESP - (4 if mutation == "esp_off_by_four" else 0)

    return {"events": events_of(case, mutation), "control": bytes(block), "guard": guard,
            "below": below_window(kind_goes_on, case, mutation), "above": above_window(case),
            "registers": {name: registers[name] for name in REGISTERS},
            "esp": registers.pop("esp")}


MUTATIONS = ("kind_compare_value_wrong", "kind_test_inverted", "kind_word_one_offset_up",
             "kind_word_one_offset_down", "first_store_skipped", "field_offsets_off_by_four",
             "writes_past_the_fourth_field", "register_word_is_an_argument",
             "third_and_fourth_fields_swapped", "argument_read_one_offset_up",
             "argument_read_one_offset_down", "final_eax_is_the_first_argument",
             "edx_left_holding_its_value", "ebp_not_restored", "ecx_clobbered", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "error_line_wrong", "file_word_wrong",
             "exit_word_wrong", "guard_block_touched", "leftover_word_missing", "esp_off_by_four")


class Rig:
    """One emulator; the three callees of the report path hooked and the blocks replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.hook(CALLER_ADDRESS, lambda current: self.on_caller_address(current), 0)
        machine.hook(DIAGNOSTIC, lambda current: self.on_report(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_fatal_exit(current), 0)

    def on_caller_address(self, machine):
        """The line its caller pushed for it."""
        self.events += (("caller_address", (mask(machine.arg(0)),)),)
        return CALLER_ADDRESS_ANSWER

    def on_report(self, machine):
        """The three words that report was called with."""
        self.events += (("report", tuple(mask(machine.arg(index)) for index in range(3))),)
        return 0

    def on_fatal_exit(self, machine):
        """The word the process ends on."""
        raise Fatal(mask(machine.arg(0)))

    def run(self, case):
        """Plant the control, the guard and both stack windows for that case, then call."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        mu.mem_write(CONTROL, control_block(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, mask(case.seed + GUARD)))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, mask(case.seed)))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, mask(case.seed)))

        fatal = None
        try:
            machine.call(FUNC, *case.arguments, ecx=CONTROL, edx=case.register_word,
                         regs=incoming_of(case.seed))
        except Fatal as error:
            fatal = error.args[0]

        return {"events": self.events + (() if fatal is None else (("fatal", (fatal,),),)),
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "events":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "control", "guard", "below", "above", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} control6_set_rect "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()