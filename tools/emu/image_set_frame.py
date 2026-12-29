# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's image_set_frame FUN_004fd0b0 against a model written from its
disassembly, the shape its sibling `FUN_004fd070` (tools/emu/image_set_4_and_48.py) also has.

Run: cd tools/emu && ./.venv/bin/python image_set_frame.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fd0b0

    004fd0b0  PUSH EBP
    004fd0b1  MOV EBP,ESP
    004fd0b3  MOV EAX,[EBP + 0x8]          ; cdecl: the control in the first argument
    004fd0b6  CMP dword ptr [EAX],0x2      ; its kind word
    004fd0b9  JZ 0x004fd0d7
    004fd0bb  PUSH 0x6c                    ; another kind: the internal-error path ...
    004fd0bd  CALL 0x00408090              ; ... line 0x6c, and FUN_00408090 is `MOV EAX,[ESP]; RET`
    004fd0c2  PUSH EAX                     ; so it hands back this call's return address
    004fd0c3  PUSH 0x6cc837                ; the empty string, then the report ...
    004fd0c8  CALL 0x00408a60
    004fd0cd  ADD ESP,0xc                  ; ... and `PUSH -1; CALL FUN_00681e09` ends the process
    004fd0d0  PUSH -0x1
    004fd0d2  CALL 0x00681e09
    004fd0d7  MOV ECX,[EBP + 0xc]          ; otherwise the two arguments go into two dwords ...
    004fd0da  MOV EDX,[EBP + 0x10]
    004fd0dd  MOV [EAX + 0xc],ECX          ; ... +0xc and +0x10, one beside the other
    004fd0e0  MOV [EAX + 0x10],EDX
    004fd0e3  MOV EAX,0x1
    004fd0e8  POP EBP
    004fd0e9  RET 0xc                      ; three words cleaned by the callee

(`Disasm 004FD0B0..004FD110`, 26 instructions, read on 2026-12-21; the entry ends at the `RET 0xc`
of 0x4fd0e9 and `FUN_004fd0f0` starts at 0x4fd0f0.) names.tsv:1703 and src-frontier.md:92 carry this
name and its reading; the two fields sit next to each other here, where `FUN_004fd070` writes +0x4
and +0x48.

Three observables of a storing run: the call log of the internal-error trio (the line constant, the
word the report is given and the exit code) for a control whose kind word is not 2, and for a run
that stores, seven registers, `ESP`, the block around the entry `ESP`, every byte of the control and
a buffer it must leave alone. The control starts as a pattern with no zero byte and only its kind
written, so a store that does not happen shows. Fixed cases: the image kind, kinds 1 and 0, the two
values at their ends, both values equal, a second control and values whose halves differ; random
cases draw those words. `--mutation-check` plants one defect at a time in the model:
`caller_address_not_called`, `caller_address_arg_is_not_line`, `caller_address_answer_is_zero`,
`diagnostic_not_called`, `diagnostic_file_is_wrong`, `diagnostic_address_is_not_return`,
`diagnostic_line_is_not_the_line`, `fatal_exit_not_called`, `fatal_exit_word_is_zero`,
`kind_test_inverted`, `kind_read_at_field_one`, `kind_read_below_the_control`, `field_one_not_written`,
`field_one_is_minus_4`, `field_one_takes_the_third`, `field_two_not_written`, `field_two_is_plus_4`,
`field_two_takes_the_first`, `both_fields_share_one_slot`, `second_word_dropped`, `third_word_dropped`,
`result_is_zero`, `result_is_the_second`, `ebx_clobbered`, `ecx_clobbered`, `edx_clobbered`,
`esi_clobbered`, `edi_clobbered`, `ebp_not_restored`, `saved_ebp_missing`, `esp_off_by_four`,
`below_written`, `above_written` and `guard_written`.

d2d has no counterpart of this setter compared here (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x4FD0B0                          # image_set_frame: fastcall-free cdecl, three words
LINE = 0x6C                              # the internal-error line this site pushes
RETURN_WORD = 0x4FD0C2                   # what FUN_00408090 hands back for this call site
FILE_WORD = 0x6CC837                     # the empty string the report names
EXIT_WORD = 0xFFFFFFFF                   # PUSH -1 sign-extends to this
KIND = 0x00000002                        # the image kind, as FUN_004fd070 reads it too
FIELD_ONE = 0x0C                         # the second argument's home
FIELD_TWO = 0x10                         # the third argument's home, one dword above it
RESULT = 0x00000001                      # what a storing run answers

CALLER_ADDRESS = 0x408090                # MOV EAX,[ESP]; RET (runtime-support.md)
DIAGNOSTIC = 0x408A60                    # the internal-error report, two words its caller pops
FATAL_EXIT = 0x681E09                    # ends the process in game.exe

CONTROL = emu.HEAP + 0x50000             # the control blocks the cases use
CONTROL_TWO = emu.HEAP + 0x60000
GUARD = emu.HEAP + 0x70000               # a buffer this entry must not touch
CONTROL_SIZE = 0x60
GUARD_SIZE = 0x40
STACK_WINDOW = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_LEN = 60                           # the body up to and including the RET 0xc
STOCK_SHA256 = "bd0259eb906a3dd71c089104980bd519b878704cad73350f85abd873060e5b46"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                 # the return word and three arguments
ESP_AFTER_RET = ENTRY_ESP + 16           # RET 0xc pops all four
FIRST_INDEX = 4                          # the control, above the return word
SECOND_INDEX = 8                         # the second argument
THIRD_INDEX = 12                         # the third argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """FUN_00681e09 was reached: the process ends and nothing returns."""


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def dword(value):
    return struct.pack("<I", value & MASK32)


def word_at(block, offset):
    """The dword at that offset inside the block."""
    word = block[offset: offset + 4]
    assert len(word) == 4, f"the read at {offset:#x} runs past +{len(block):#x}"
    return int.from_bytes(word, "little")


def incoming_of(seed):
    """The registers a caller leaves behind; this function carries none of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def control_of(kind, seed):
    """A control block: its kind written at +0 and the two fields left as the pattern has them."""
    block = bytearray(pattern(CONTROL_SIZE, seed))
    struct.pack_into("<I", block, 0, kind)
    return bytes(block)


def fixed_cases():
    """The image kind over a patterned block, kinds 1 and 0, the two values at their ends, both
    values equal, a second control and values with differing halves."""
    return ((CONTROL, KIND, 0x11111111, 0x22222222, 1),
            (CONTROL, 0x00000001, 0, 0, 2),
            (CONTROL, 0x00000000, 0x7FFFFFFF, 0x80000000, 3),
            (CONTROL, KIND, 0x00000000, MASK32, 4),
            (CONTROL_TWO, KIND, 0x33333333, 0x44444444, 5),
            (CONTROL, KIND, 0x00000007, 0x00000007, 6),
            (CONTROL_TWO, KIND, 0x0000FFFF, 0xFFFF0000, 7))


def random_case(rng):
    """A control block (often the first one), a kind word and two values."""

    def word():
        return rng.choice((0, 1, 2, MASK32, rng.getrandbits(32)))

    control = CONTROL if rng.randrange(6) else CONTROL_TWO
    return (control, rng.choice((KIND, KIND, word())), word(), word(), rng.getrandbits(24))


def fatal_calls(mutation):
    """The three calls of the internal-error path as this model claims them."""
    calls = ()
    if mutation != "caller_address_not_called":
        line = LINE - 1 if mutation == "caller_address_arg_is_not_line" else LINE
        calls += (("caller_address", (line,)),)
    if mutation != "diagnostic_not_called":
        answer = 0 if mutation == "caller_address_answer_is_zero" else RETURN_WORD
        file_word = 0 if mutation == "diagnostic_file_is_wrong" else FILE_WORD
        address = (RETURN_WORD - 5 if mutation == "diagnostic_address_is_not_return"
                   else answer)
        line = LINE + 1 if mutation == "diagnostic_line_is_not_the_line" else LINE
        calls += (("diagnostic", (file_word, mask(address), mask(line))),)
    if mutation != "fatal_exit_not_called":
        code = 0 if mutation == "fatal_exit_word_is_zero" else EXIT_WORD
        calls += (("fatal_exit", (mask(code),)),)
    return calls


def fatal_code(case, mutation):
    """The word the exit takes on that control, or None when nothing ends the run."""
    block = control_of(case[1], case[4])
    fatal = word_at(block, 0) != KIND
    if mutation == "kind_read_at_field_one":
        fatal = word_at(block, FIELD_ONE) != KIND
    elif mutation == "kind_read_below_the_control":
        fatal = word_at(block, CONTROL_SIZE - 4) != KIND
    if mutation == "kind_test_inverted":
        fatal = not fatal
    return None if not fatal else (0 if mutation == "fatal_exit_word_is_zero" else EXIT_WORD)


def stored_block(case, mutation):
    """The control after a storing run, or None when the kind test sends it to the error path."""
    (control, kind, one, two, seed) = case
    block = bytearray(control_of(kind, seed))
    if fatal_code(case, mutation) is not None:
        return None
    if mutation == "field_one_not_written":
        pass
    elif mutation == "field_one_is_minus_4":
        struct.pack_into("<I", block, FIELD_ONE - 4, one)
    elif mutation == "field_one_takes_the_third":
        struct.pack_into("<I", block, FIELD_ONE, two)
    elif mutation == "both_fields_share_one_slot":
        struct.pack_into("<I", block, FIELD_ONE, one)
    else:
        struct.pack_into("<I", block, FIELD_ONE, one)

    if mutation == "field_two_not_written":
        pass
    elif mutation == "field_two_is_plus_4":
        struct.pack_into("<I", block, FIELD_TWO + 4, two)
    elif mutation == "field_two_takes_the_first":
        struct.pack_into("<I", block, FIELD_TWO, one)
    elif mutation == "both_fields_share_one_slot":
        pass
    else:
        struct.pack_into("<I", block, FIELD_TWO, two)
    return bytes(block)


def model(case, mutation=None):
    """The observables for that control, kind and pair of values."""
    seed = case[4]
    incoming = incoming_of(seed)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    untouched = control_of(case[1], seed)
    code = fatal_code(case, mutation)
    if code is not None:
        return {"calls": fatal_calls(mutation), "fatal": mask(code), "control": untouched,
                "guard": guard}

    registers = dict(incoming)
    # The two loads leave their words in ECX and EDX, which nothing puts back.
    registers["ecx"] = mask(case[2])
    registers["edx"] = mask(case[3])
    registers["eax"] = 0 if mutation == "result_is_zero" else (
        case[3] if mutation == "result_is_the_second" else RESULT)
    for name in ("ebx", "ecx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[STACK_WINDOW - 4: STACK_WINDOW] = dword(incoming["ebp"])   # the PUSH EBP word
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = bytearray(dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:])
    above[FIRST_INDEX: FIRST_INDEX + 4] = dword(case[0])
    above[SECOND_INDEX: SECOND_INDEX + 4] = dword(0 if mutation == "second_word_dropped" else case[2])
    above[THIRD_INDEX: THIRD_INDEX + 4] = dword(0 if mutation == "third_word_dropped" else case[3])
    if mutation == "above_written":
        above[0:4] = dword(0)

    return {"calls": (), "fatal": None, "control": stored_block(case, mutation), "guard": guard,
            "esp": ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0),
            "below": bytes(below), "above": bytes(above), "registers": registers}


MUTATIONS = ("caller_address_not_called", "caller_address_arg_is_not_line",
             "caller_address_answer_is_zero", "diagnostic_not_called",
             "diagnostic_file_is_wrong", "diagnostic_address_is_not_return",
             "diagnostic_line_is_not_the_line", "fatal_exit_not_called",
             "fatal_exit_word_is_zero", "kind_test_inverted", "kind_read_at_field_one",
             "kind_read_below_the_control", "field_one_not_written", "field_one_is_minus_4",
             "field_one_takes_the_third", "field_two_not_written", "field_two_is_plus_4",
             "field_two_takes_the_first", "both_fields_share_one_slot", "second_word_dropped",
             "third_word_dropped", "result_is_zero", "result_is_the_second", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "esp_off_by_four", "below_written",
             "above_written", "guard_written")

KEYS = ("calls", "fatal", "control", "guard", "esp", "below", "above", "registers")


def mask(value):
    return value & MASK32


class Rig:
    """One emulator; the three callees of the error path are hooked and the control blocks planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        body = bytes(machine.read(FUNC, STOCK_LEN))
        if hashlib.sha256(body).hexdigest() != STOCK_SHA256:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {STOCK_LEN} body bytes expected")
        self.calls = ()
        machine.hook(CALLER_ADDRESS, lambda current: self.on_caller_address(current), 0)
        machine.hook(DIAGNOSTIC, lambda current: self.on_diagnostic(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_fatal_exit(current), 0)

    def on_caller_address(self, machine):
        self.calls += (("caller_address", (machine.arg(0),)),)
        return RETURN_WORD

    def on_diagnostic(self, machine):
        self.calls += (("diagnostic", tuple(mask(machine.arg(index)) for index in range(3))),)
        return 0

    def on_fatal_exit(self, machine):
        self.calls += (("fatal_exit", (mask(machine.arg(0)),)),)
        raise Fatal(mask(machine.arg(0)))

    def run(self, case):
        """Plant the blocks and the stack windows for that case, then call."""
        machine = self.machine
        mu = machine.mu
        (control, kind, _one, _two, seed) = case
        block = control_of(kind, seed)
        self.calls = ()
        mu.mem_write(CONTROL, block)
        mu.mem_write(CONTROL_TWO, block)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))

        fatal = None
        try:
            machine.call(FUNC, control, case[2], case[3], limit=CALL_LIMIT,
                         regs=incoming_of(seed))
        except Fatal as error:
            fatal = error.args[0]

        bundle = {"calls": self.calls, "fatal": fatal,
                  "control": bytes(mu.mem_read(control, CONTROL_SIZE)),
                  "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}
        if fatal is None:
            bundle["esp"] = mu.reg_read(UC_X86_REG_ESP)
            bundle["below"] = bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW))
            bundle["above"] = bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))
            bundle["registers"] = {name: mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                                   for name in REGISTERS}
        return bundle


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "calls":
        return f"got={found!r} want={want!r}"
    if isinstance(found, int):
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    if position < 0 and len(found) != len(want):
        return f"length got={len(found)} want={len(want)}"
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x} "
            f"(length {len(found)}/{len(want)})")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} control={case[0]:#x} kind={case[1]:#x} "
                        f"one={case[2]:#x} two={case[3]:#x} {key}: {describe(key, got[key], want[key])}")
        if want["fatal"] is None:
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            assert eip == emu.RET_MAGIC, f"case {number} did not return: eip={eip:#x}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} image_set_frame "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()