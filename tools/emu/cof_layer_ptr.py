# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's COF layer pointer at FUN_005032b0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python cof_layer_ptr.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005032b0

    005032b0  PUSH EBP                       ; a frame of its own, EAX the COF and two stack words
    005032b1  MOV EBP,ESP
    005032b3  TEST EAX,EAX                   ; a null COF never reaches the arithmetic
    005032b5  JNZ 0x005032d6
    005032b7  PUSH 0x400                     ; the internal error at line 0x400 ...
    005032bc  CALL 0x00408090                ; ... which hands back its own call site ...
    005032c1  PUSH EAX                       ; ... and the text address and that site go to ...
    005032c2  PUSH 0x6cc837
    005032c7  CALL 0x00408a60                ; ... the diagnostic, which reads neither word back
    005032cc  ADD ESP,0xc                    ; three words off, all of them the caller's pushes
    005032cf  PUSH -0x1
    005032d1  CALL 0x00681e09                ; ... and the fatal exit; game.exe never comes back
    005032d6  MOVZX ECX,byte ptr [EAX + 0x1] ; c = COF[+1], n = COF[+0] further down
    005032da  MOV EDX,ECX
    005032dc  IMUL EDX,dword ptr [EBP + 0x8] ; ... times the first stack word ...
    005032e0  PUSH ESI
    005032e1  MOV ESI,dword ptr [EBP + 0xc]  ; ... plus the second and 9 ...
    005032e4  LEA EDX,[EDX + ESI*0x1 + 0x9]
    005032e8  MOVZX ESI,byte ptr [EAX]
    005032eb  IMUL EDX,ESI                   ; ... times n ...
    005032ee  ADD EDX,ECX                    ; ... plus c ...
    005032f0  LEA EAX,[EDX + EAX*0x1 + 0x1c] ; ... plus the COF and 0x1c
    005032f4  TEST EAX,EAX                   ; a zero result takes the same path at line 0x408
    005032f6  POP ESI
    005032f7  JNZ 0x00503300
    005032f9  PUSH 0x408
    005032fe  JMP 0x005032bc
    00503300  POP EBP                        ; its frame back and both stack words dropped
    00503301  RET 0x8

(`Disasm 005032B0..00503400` read on 2026-12-22; `XrefsTo 005032b0` gives two
sites, 0x503afd in `FUN_00503a50` and 0x503d01 in `FUN_00503ba0`, each passing a
direction byte and a layer word; `Disasm 00408A60..00408AC0` shows the
diagnostic reading two words above its frame, and runtime-support.md has the
internal-error path: the line is a source line for the reader of the asm, the
value reported at run time is the code address. names.tsv:1769 and
src-frontier.md:121 both say "null for a null COF", which no instruction does.)

The claim is that `FUN_005032b0` takes the COF in EAX with a direction word at
[EBP+8] and a layer word at [EBP+0xc], writes nothing, and returns
`COF + 0x1c + c + (direction * c + layer + 9) * n` in EAX where `c = COF[+1]`
and `n = COF[+0]`, all of it mod 2^32; a null COF takes the internal error at line
0x400 before any of that arithmetic runs, and a zero result takes the same path at
line 0x408 after it, so `ECX` and `EDX` keep `c` and that scaled sum and `EAX` comes
back zero. On either error path `EBP` stays on this frame and the run ends at
`FUN_00681e09`; a pointer that comes back pops `ESI` and `EBP` over their own words
and leaves ESP at the entry plus 8. The three helpers are hooked: the diagnostic's
answer is read by nothing here, and `FUN_00681e09` stops the run as it does in
game.exe. Observables are every helper call in order with its words, how the run
ended, the seven registers, ESP, the two caller words above the entry and those
below it plus the COF's own bytes.
`--mutation-check` plants one defect at a time in the model: `base_not_added`,
`stride_bytes_swapped`, `layer_not_added`, `nine_not_added`, `direction_ignored`,
`null_cof_returns_null`, `zero_result_returns`, `error_lines_swapped`,
`esi_not_restored`, `frame_word_missing`, `site_address_wrong` and
`cof_byte_zeroed`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5032B0                            # EAX the COF; [EBP+8] a direction, [EBP+0xc] a layer
ADDRESS_CALL = 0x408090                    # hands back its own call site; its line word is data
DIAGNOSTIC = 0x408A60                      # the text address and that site
FATAL_EXIT = 0x681E09                      # exit(-1), which does not return
CALL_SITE = 0x5032C1                       # what FUN_00408090 hands back from either path
LINE_NULL = 0x400                          # the null-COF line word
LINE_ZERO = 0x408                          # and the one for a zero result
TEXT = 0x6CC837                            # the text address both pushes carry
DIAGNOSTIC_ANSWER = 0                      # what the diagnostic leaves in EAX, which nothing reads
EXIT_CODE = 0xFFFF_FFFF                    # the -1 the fatal exit is called with
EXIT_RETURN = 0x5032D6                     # where its own CALL leaves that goes; never run here
COF_SIZE = 16                              # its two counted bytes and twelve pattern bytes
STACK_DEPTH = 0xC                          # the frame's words below this call's entry
CALL_LIMIT = 20_000
ARGUMENT_WORDS = 2                                    # the direction and the layer, both of them
# Its own return word sits below both arguments, so the entry ESP is that much further down.
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WORD = 0xFFFF_FFFF
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & WORD


def pattern(size, seed):
    """Bytes with no zero in them, so a written byte shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def incoming_of(case):
    """The registers its caller leaves behind; it reads EAX only."""
    seed = case["seed"]
    return {"eax": mask(case["cof"]), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(0x3100_0000 + seed),
            "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed), "edi": mask(0x1200_0000 + seed),
            "ebp": mask(0x7FFE_0000 + seed)}


def scaled_of(case, mutation=None):
    """What EDX holds at the exit: c + (direction * c + layer + 9) * n, mod 2^32."""
    cof = case["cof"]
    count, step = cof & 0xFF, (cof >> 8) & 0xFF                         # COF[+0], then COF[+1]
    if mutation == "stride_bytes_swapped":
        count, step = step, count
    direction, layer = case["direction"], case["layer"]
    if mutation == "direction_ignored":
        direction = 0
    if mutation == "layer_not_added":
        layer = 0
    value = mask(direction * step + layer + (0 if mutation == "nine_not_added" else 9))
    return mask(mask(value * count) + step)


def result_of(case, mutation=None):
    """What it returns: that scaled sum plus the COF and 0x1c."""
    base = 0 if mutation == "base_not_added" else case["cof"] + 0x1C
    return mask(scaled_of(case, mutation) + base)


def fatal_line_of(case, mutation=None):
    """The line word of the internal error, or None when it returns a pointer."""
    if not case["cof"]:
        return LINE_NULL
    if mutation == "zero_result_returns":                               # a zero result comes back
        return None
    if result_of(case) == 0:
        return LINE_ZERO
    return None


def helper_calls_of(case, mutation=None):
    """The internal-error calls it makes, or none when it returns a pointer."""
    if fatal_line_of(case, mutation) is None:
        return []
    if mutation == "null_cof_returns_null" and not case["cof"]:         # it comes back with nothing
        return []
    line = fatal_line_of(case, mutation)
    if mutation == "error_lines_swapped":
        line = LINE_ZERO if line == LINE_NULL else LINE_NULL
    site = 0x5032C7 if mutation == "site_address_wrong" else CALL_SITE
    return [("address", (site, mask(line))), ("diagnostic", (TEXT, site)), ("exit", (EXIT_CODE,))]


def registers_of(case, mutation=None):
    """Its registers: EAX the pointer or the diagnostic's answer, the rest as they came."""
    incoming = incoming_of(case)
    outgoing = dict(incoming)
    if case["cof"] or fatal_line_of(case, mutation) is None:
        # a zero result still leaves its own computation in ECX and EDX and pops ESI back
        outgoing["eax"] = result_of(case, mutation)
        outgoing["ecx"] = (case["cof"] >> 8) & 0xFF                     # c, read into ECX first
        outgoing["edx"] = scaled_of(case, mutation)                     # and left in EDX by IMUL
        if mutation == "esi_not_restored":                              # its own push never popped
            outgoing["esi"] = 0
    else:
        outgoing["eax"] = DIAGNOSTIC_ANSWER
    if fatal_line_of(case, mutation) is not None:
        outgoing["ebp"] = mask(ENTRY_ESP - 4)                           # PUSH EBP, never popped back
    return outgoing


def expected_window(case, mutation=None):
    """The frame below the entry: its pattern with what this call and its helpers leave in it."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    saved = 0 if mutation == "frame_word_missing" else incoming_of(case)["ebp"]
    image[STACK_DEPTH - 4:STACK_DEPTH] = mask(saved).to_bytes(4, "little")   # PUSH EBP over it
    def word(value):
        return mask(value).to_bytes(4, "little")
    if fatal_line_of(case, mutation) is not None:
        # the line word lands at [ESP-8], ADD ESP,0xc drops it and PUSH -1 comes back there; the
        # exit's own CALL leaves its return word under that
        image[STACK_DEPTH - 8:STACK_DEPTH - 4] = word(EXIT_CODE)
        image[0:4] = word(EXIT_RETURN)
    else:                                                               # PUSH ESI, then POP over it
        image[STACK_DEPTH - 8:STACK_DEPTH - 4] = word(incoming_of(case)["esi"])
    return bytes(image)


def expected_cof(case):
    """The COF's own bytes: two counted and the rest pattern, and nothing writes them."""
    if not case["cof"]:
        return b""
    image = bytearray(pattern(COF_SIZE, case["seed"] ^ 0x5A))
    image[0] = case["cof"] & 0xFF
    image[1] = (case["cof"] >> 8) & 0xFF
    return bytes(image)


def fixed_cases():
    """A null COF, pointers that come back and the one that comes back zero."""
    heap = emu.HEAP + 0x40_0000

    def case(number, base, count, step, direction, layer):
        seed = mask(0x900 * number + 23)
        return {"seed": seed, "cof": mask(base | count | (step << 8)),
                "direction": mask(direction), "layer": mask(layer)}

    # count 1 and step 0 leave the result COF + 0x1c + layer + 9, so this layer makes it zero
    zero_cof = mask(heap + 0x3_0000 + 1)                                # COF[+0] is 1, COF[+1] is 0
    zero_layer = mask(-(zero_cof + 0x25))
    return (case(0, 0, 0, 0, 3, 2),                                     # a null COF
            case(1, heap + 0x2_0000, 1, 0x80, 4, 6),
            case(2, zero_cof, 1, 0, 5, zero_layer),
            case(3, heap + 0x4_0000, 0xFF, 0x7F, 0, 0),
            case(4, heap + 0x5_0000, 2, 0x13, mask(0x8000_0000), mask(0xFFFF_FFFF)))


def random_case(rng):
    """A COF pointer or a null one, its two bytes and both words from anywhere."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x40_0000

    def byte():
        return rng.randrange(256)

    cof = rng.choice((0, (heap + rng.randrange(512) * 4) | byte() | (byte() << 8)))
    return {"seed": seed, "cof": mask(cof), "direction": mask(rng.getrandbits(32)),
            "layer": mask(rng.getrandbits(32))}


class Rig:
    """One emulator with the internal-error helpers hooked; each case plants its own COF."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.exit_esp = 0
        self.cof_address = 0
        self.machine.hook(ADDRESS_CALL, lambda machine: self.on_address(machine), 0)
        self.machine.hook(DIAGNOSTIC, lambda machine: self.on_diagnostic(machine), 0)
        self.machine.hook(FATAL_EXIT, lambda machine: self.on_exit(machine), 1)

    def on_address(self, machine):
        """FUN_00408090: its own call site back; the line word beside it is not read."""
        entry = machine.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("address", (machine.r32(entry), machine.r32(entry + 4))))
        return machine.r32(entry)

    def on_diagnostic(self, machine):
        """FUN_00408a60: the text address and that site, which it does not read back."""
        self.calls.append(("diagnostic", tuple(machine.arg(index) for index in range(2))))
        return DIAGNOSTIC_ANSWER

    def on_exit(self, machine):
        """FUN_00681e09: exit(-1); game.exe never comes back from it."""
        self.exit_esp = mask(machine.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("exit", (machine.arg(0),)))
        raise FatalExit()

    def plant(self, case):
        """That COF's bytes and a fresh window under this call's entry."""
        machine = self.machine
        self.cof_address = mask(case["cof"])
        if self.cof_address:
            machine.mu.mem_write(self.cof_address, expected_cof(case))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, case["seed"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        ended = "return"
        try:
            machine.call(FUNC, case["direction"], case["layer"], limit=CALL_LIMIT,
                         regs={name: incoming[name] for name in REGISTERS})
        except FatalExit:
            ended = "exit"
        return {"calls": list(self.calls), "ended": ended,
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": (self.exit_esp if ended == "exit" else mask(mu.reg_read(UC_X86_REG_ESP))),
                "cof": bytes(mu.mem_read(self.cof_address, COF_SIZE)) if self.cof_address else b"",
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "arguments": (mask(int.from_bytes(mu.mem_read(ENTRY_ESP + 4, 4), "little")),
                              mask(int.from_bytes(mu.mem_read(ENTRY_ESP + 8, 4), "little")))}


class FatalExit(Exception):
    """Raised by the exit hook: this case ends where game.exe's would."""


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} cof={case['cof']:#x} "
                 f"direction={case['direction']:#x} layer={case['layer']:#x}")
        want_calls = list(helper_calls_of(case, mutation))
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        # at the exit its own CALL's return word is on top; a returned call leaves it past both args
        want_esp = ENTRY_ESP - 12 if got["ended"] == "exit" else mask(ENTRY_ESP + 4 * (ARGUMENT_WORDS + 1))
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_cof = expected_cof(case)
        if mutation == "cof_byte_zeroed" and want_cof:
            want_cof = bytes([0]) + want_cof[1:]
        if got["cof"] != want_cof:
            found = got["cof"]
            position = next((index for index in range(max(len(found), len(want_cof)))
                             if found[index:index + 1] != want_cof[index:index + 1]), None)
            return (f"{where} cof byte {position}: got={found[position]:#02x} "
                    f"want={want_cof[position]:#02x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
        if got["arguments"] != (mask(case["direction"]), mask(case["layer"])):
            return f"{where} arguments: got={got['arguments']} want={(case['direction'], case['layer'])}"
    return None


MUTATIONS = ("base_not_added", "stride_bytes_swapped", "layer_not_added", "nine_not_added",
             "direction_ignored", "null_cof_returns_null", "zero_result_returns",
             "error_lines_swapped", "esi_not_restored", "frame_word_missing",
             "site_address_wrong", "cof_byte_zeroed")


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

    rng = random.Random(arguments.seed)
    rig = Rig(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    while len(cases) < arguments.count:
        cases.append(random_case(rng))
    difference = check(rig, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} cof_layer_ptr ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()