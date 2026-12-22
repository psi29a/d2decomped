# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit sound at FUN_0046ca60 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python unit_sound_at.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0046ca60

    0046ca60  PUSH EBP                       ; EDI the unit, EAX and ECX whatever its caller held, two words
    0046ca61  MOV EBP,ESP                    ; ([EBP+8] a mode and [EBP+0xc] a wait); `RET 0x8` at the end
    0046ca63  SUB ESP,0x1c                   ; seven words of its own frame
    0046ca66  PUSH ESI                       ; ... and the register it restores on the way out
    0046ca67  MOV ESI,dword ptr [EDI + 0x2c] ; the unit's path block
    0046ca6a  PUSH ESI
    0046ca6b  MOV dword ptr [EBP - 0x1c],EAX ; frame +0: that EAX ...
    0046ca6e  MOV dword ptr [EBP - 0x18],ECX ; frame +4: that ECX, and +8 stays zero below
    0046ca71  MOV dword ptr [EBP - 0x14],0x0
    0046ca78  CALL 0x00648e30                ; `RET 0x4`: the path's type, its dword at +0x3c
    0046ca7d  MOV EDX,dword ptr [EBP + 0xc]
    0046ca80  PUSH ESI
    0046ca81  MOV dword ptr [EBP - 0x10],EAX ; frame +0xc: that type
    0046ca84  MOV dword ptr [EBP - 0xc],EDX  ; frame +0x10: the wait word it was given
    0046ca87  CALL 0x00648ea0                ; `RET 0x4`: the path's byte at +0x91
    0046ca8c  MOVZX EAX,AL                   ; its low byte only
    0046ca8f  LEA ECX,[EBP - 0x1c]           ; the frame's own first word goes out as the address ...
    0046ca92  PUSH ECX
    0046ca93  MOV ECX,dword ptr [EBP + 0x8]
    0046ca96  MOV EDX,EDI                    ; ... with the mode in ECX and the unit in EDX
    0046ca98  MOV dword ptr [EBP - 0x8],EAX  ; frame +0x14: that byte; +0x18 is never written
    0046ca9b  CALL 0x004aff60                ; one word, `RET 0x4` at 0x4b0dbb; its answer becomes EAX
    0046caa0  POP ESI                        ; its own ESI back ...
    0046caa1  MOV ESP,EBP
    0046caa3  POP EBP
    0046caa4  RET 0x8                        ; ... and its two words dropped

(`Disasm 0046CA60..0046CACB`, read on 2026-12-22; the next function starts at 0x46cab0, which builds
the same seven-word frame with every word zeroed. `FUN_00648e30` reads `[arg]+0x3c` and `FUN_00648ea0`
byte `[arg]+0x91`, both `RET 0x4`; path.md:88 lists them as the path type get and the max distance get,
and critters.md:85 calls the second one the steps. One caller, `FUN_0046ce40` at 0x46d05c, which pushes
0x1 then 0x0 and computes EAX and ECX from its own locals just before. Nothing here is compared
against d2d: no counterpart in components/.)

The claim is those six words in that frame, in that order, with the last one left as it was found, and
the three registers the command gets. Observables: the command's own log (the unit, the mode and the
frame's seven words read through the address it was handed), the whole stack window round the frame,
seven registers and `ESP`. Fixed cases walk a plain request, one with both keys above 0xff so the byte
truncation shows and another with a null-ish path type. `--mutation-check` plants one defect at a time in
the model: `first_word_is_the_other`, `zero_word_is_the_mode`, `type_word_is_the_steps_byte`,
`steps_word_not_truncated`, `wait_word_is_the_mode`, `last_word_zeroed`, `path_type_never_read`,
`command_log_is_its_own_address`, `mode_is_the_unit`, `unit_is_not_edx`, `command_answer_dropped`,
`esi_clobbered`, `edi_clobbered`, `stack_written`, `frame_base_wrong` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x46CA60                          # EDI the unit; `RET 0x8`, two words and no register saved
COMMAND = 0x4AFF60                       # one word, `RET 0x4`; answers whatever the path pointer was
PATH_TYPE_OFF = 0x3C                     # inside the path block: its type dword ...
STEPS_OFF = 0x91                         # ... and its byte at +0x91
UNIT_PATH_OFF = 0x2C                     # inside the unit: its path block
RECORD_WORDS = 7
COMMAND_ANSWER = 0x3B4D6E17              # what the hooked command hands back; that becomes EAX
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 500
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                 # the harness's return word and its two stack words
ESP_AFTER_RET = ENTRY_ESP + 12           # `RET 0x8` drops those two words with it
STACK_DEPTH = 0x40                       # a window either side of both, deep enough for the frame
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


UNIT = emu.HEAP + 0x140000               # the unit block and the path block these cases plant
PATH = emu.HEAP + 0x148000
UNIT_SIZE = 0x200
PATH_SIZE = 0x100


def incoming_of(case):
    """The registers its caller leaves behind; EAX and ECX go into the frame, EDI is the unit."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(case["first"]), "ebx": mask(0x2B000000 + low), "ecx": mask(case["second"]),
            "edx": mask(0x55000000 + low), "esi": mask(0x67000000 + low), "edi": UNIT,
            "ebp": mask(0x7FFE0000 + low)}


def unit_image(case):
    """The unit block: pattern with its path pointer at +0x2c."""
    image = bytearray(pattern(UNIT_SIZE, mask(case["seed"] + UNIT)))
    image[UNIT_PATH_OFF: UNIT_PATH_OFF + 4] = dword(PATH)
    return bytes(image)


def path_image(case):
    """The path block: pattern with its type and its byte over them."""
    image = bytearray(pattern(PATH_SIZE, mask(case["seed"] + PATH)))
    image[PATH_TYPE_OFF: PATH_TYPE_OFF + 4] = dword(mask(case["path_type"]))
    image[STEPS_OFF] = mask(case["steps"]) & 0xFF
    return bytes(image)


def found_word(case):
    """The stack word the frame's last slot held before the call: this case's pattern there."""
    image = plant_image(case)
    offset = STACK_DEPTH - 8                                  # [EBP-0x4] is that slot
    return int.from_bytes(image[offset: offset + 4], "little")


def record_words(case, mutation=None):
    """The frame's seven words as this implementation leaves them; `None` for the one it never writes."""
    first = mask(incoming_of(case)["eax"])
    second = mask(case["second"])                          # its own ECX; a mutant takes the other word
    if mutation == "first_word_is_the_other":
        second = mask(incoming_of(case)["eax"])
    words = [first, second, 0, mask(case["path_type"]), mask(case["wait"])]
    if mutation == "zero_word_is_the_mode":
        words[2] = mask(case["mode"])
    if mutation == "type_word_is_the_steps_byte":
        words[3] = mask(case["steps"]) & 0xFF
    if mutation == "path_type_never_read":
        words[3] = 0
    if mutation == "wait_word_is_the_mode":
        words[4] = mask(case["mode"])
    steps = mask(case["steps"]) & 0xFF
    if mutation == "steps_word_not_truncated":
        steps = mask(case["path_type"] >> 8)
    words.append(steps)
    words.append(0 if mutation == "last_word_zeroed" else mask(found_word(case)))
    return tuple(mask(word) for word in words)


def command_log(case, mutation=None):
    """What the command is handed: the unit, the mode and the frame's words."""
    unit = mask(incoming_of(case)["edi"]) if mutation != "unit_is_not_edx" else mask(
        incoming_of(case)["edx"])
    mode = mask(case["mode"])                          # the word its caller pushed, moved into ECX
    if mutation == "mode_is_the_unit":
        mode = unit
    words = record_words(case, mutation)
    if mutation == "command_log_is_its_own_address":
        words = (mask(ENTRY_ESP - 0x20),) * RECORD_WORDS
    return (("command", (unit, mode)) + tuple(words),)


def expected_stack(case, mutation=None):
    """The stack after the call: pattern with the frame's words written over it."""
    image = plant_image(case)
    base = frame_base(mutation)
    for index, word in enumerate(record_words(case, mutation)):
        write(image, base - 0x1C + 4 * index, word)
    # what the real callees and this frame leave behind: their saved EBP, the last argument, its return
    # address and this function's own saved EBP
    write(image, ENTRY_ESP - 0x30, frame_base(mutation))
    write(image, ENTRY_ESP - 0x28, frame_base(mutation) - 0x1C)
    write(image, ENTRY_ESP - 0x2C, mask(FUNC + 0x40))
    write(image, ENTRY_ESP - 0x24, incoming_of(case)["esi"])       # the register its POP restores
    write(image, ENTRY_ESP - 0x4, incoming_of(case)["ebp"])
    if mutation == "stack_written":
        offset = 0x10 - (ENTRY_ESP - STACK_DEPTH)
        image[offset: offset + 4] = dword(0)
    return bytes(image)


def frame_base(mutation=None):
    """Where its own EBP lands; a mutant reads the frame from the wrong word."""
    return ENTRY_ESP - 4 - (4 if mutation == "frame_base_wrong" else 0)


def write(image, address, word):
    """One word of that planted stack at that address."""
    offset = address - (ENTRY_ESP - STACK_DEPTH)
    image[offset: offset + 4] = dword(word)


def plant_image(case):
    """The stack as this case plants it: pattern with the harness's three words back in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    write(image, ENTRY_ESP, emu.RET_MAGIC)
    write(image, ENTRY_ESP + 4, case["mode"])
    write(image, ENTRY_ESP + 8, case["wait"])
    return bytearray(image)


def registers_of(case, mutation=None):
    """The registers it leaves: the command's answer and every other word as it came in."""
    outgoing = dict(incoming_of(case))
    outgoing["eax"] = 0 if mutation == "command_answer_dropped" else COMMAND_ANSWER
    outgoing["ecx"] = mask(case["mode"])                     # the mode word it moved in
    outgoing["edx"] = UNIT                                   # the unit it moved in
    if mutation == "esi_clobbered":
        outgoing["esi"] = PATH                               # the path pointer its POP put back over
    if mutation == "edi_clobbered":
        outgoing["edi"] = mask(0x11223344 + (case["seed"] & 0xFFFF))
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    return {"calls": command_log(case, mutation), "stack": expected_stack(case, mutation),
            "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("first_word_is_the_other", "zero_word_is_the_mode", "type_word_is_the_steps_byte",
             "steps_word_not_truncated", "wait_word_is_the_mode", "last_word_zeroed",
             "path_type_never_read", "command_log_is_its_own_address", "mode_is_the_unit",
             "unit_is_not_edx", "command_answer_dropped", "esi_clobbered", "edi_clobbered",
             "stack_written", "frame_base_wrong", "esp_off_by_four")


class Rig:
    """One emulator; the command hooked and every planted block replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.calls = ()
        machine.hook(COMMAND, lambda current: self.on_command(current), 1)

    def on_command(self, machine):
        """The unit and the mode it was given, then the frame's words through that address."""
        unit = mask(machine.mu.reg_read(x86_const.UC_X86_REG_EDX))
        mode = mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX))
        record = machine.arg(0)
        words = tuple(mask(machine.r32(record + 4 * index)) for index in range(RECORD_WORDS))
        self.calls += (("command", (unit, mode)) + words,)
        return COMMAND_ANSWER

    def plant(self, case):
        machine = self.machine
        machine.mu.mem_write(UNIT, unit_image(case))
        machine.mu.mem_write(PATH, path_image(case))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, bytes(plant_image(case)))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.calls = ()
        self.plant(case)
        incoming = incoming_of(case)
        machine.call(FUNC, mask(case["mode"]), mask(case["wait"]),
                     regs={name: incoming[name] for name in REGISTERS})
        return {"calls": self.calls,
                "stack": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "calls":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "the registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def case_of(seed, path_type, steps, mode=1, wait=0):
    """One request: those two path words and the two its caller pushes."""
    low = seed & 0xFFFF
    return {"seed": seed, "path_type": mask(path_type), "steps": steps, "mode": mask(mode),
            "wait": mask(wait),
            "first": mask(0x1A00CA00 + low), "second": mask(0x4300CA00 + (low ^ 0x55))}


def fixed_cases():
    """A plain request, one whose steps byte sits above 0xff and one with a type of its own."""
    return (case_of(1, 5, 3), case_of(2, 6, 0xA1, mode=9, wait=0x20),
            case_of(3, 0x100, 0xFF, mode=0x17, wait=1))


def random_case(rng):
    """Any path words and any two words a caller might push."""
    return case_of(rng.getrandbits(24), rng.getrandbits(24), rng.getrandbits(16),
                   mode=rng.randrange(0, 0x20), wait=rng.randrange(0, 0x100))


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"path type={case['path_type']:#x} steps={case['steps'] & 0xFF:#x} mode={case['mode']:#x} "
            f"wait={case['wait']:#x}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("calls", "stack", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe_case(case)} {key}: "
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} unit_sound_at "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()