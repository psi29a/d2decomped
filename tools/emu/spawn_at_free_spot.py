# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's spawn at a free spot FUN_0054e190 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python spawn_at_free_spot.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0054e190

    0054e190  PUSH EBP                       ; one stack word in ([EBP+8]); it saves no register
    0054e193  MOV EDX,dword ptr [EBP + 0x8]
    0054e196  SUB ESP,0x8                    ; two words of its own frame: [EBP-8] and [EBP-4]
    0054e199  LEA EAX,[EBP + -0x4]           ; ... handed out as addresses, [EBP-4] pushed first
    0054e19c  PUSH EAX
    0054e19d  LEA ECX,[EBP + -0x8]
    0054e1a0  PUSH ECX
    0054e1a1  PUSH ESI                       ; ... then ESI, EDI, 0, EBX and that stack word
    0054e1a2  PUSH EDI
    0054e1a3  PUSH 0x0
    0054e1a5  PUSH EBX
    0054e1a6  PUSH EDX
    0054e1a7  CALL 0x0054ddc0                ; seven words; `RET 0x1c` takes them back itself
    0054e1ac  TEST EAX,EAX
    0054e1ae  JNZ 0x0054e1b6
    0054e1b0  MOV ESP,EBP                    ; a zero answer: nothing else runs ...
    0054e1b2  POP EBP
    0054e1b3  RET 0x4                        ; ... and its own word comes back with the return address
    0054e1b6  MOV EAX,dword ptr [EBP + -0x4] ; otherwise those two words hold coordinates ...
    0054e1b9  MOV ECX,dword ptr [EBP + -0x8]
    0054e1bc  PUSH 0x0                       ; ... and go out again: x, y, 0, EDI, 1, ESI, 0
    0054e1be  PUSH ESI
    0054e1bf  PUSH 0x1
    0054e1c1  PUSH EDI
    0054e1c2  PUSH 0x0
    0054e1c4  PUSH EAX
    0054e1c5  PUSH ECX
    0054e1c6  MOV ECX,dword ptr [EBP + 0x8]  ; with the stack word in ECX and EBX in EDX
    0054e1c9  MOV EDX,EBX
    0054e1cb  CALL 0x005b3270                ; EAX is whatever that answers
    0054e1d0  MOV ESP,EBP
    0054e1d2  POP EBP
    0054e1d3  RET 0x4

(`Disasm 0054E190..0054E1E0`, read on 2026-12-22; the next function starts at 0x54e1e0. `FUN_0054ddc0`
pops those seven words itself: both of its `RET`s are `RET 0x1c` (0x54df53 and 0x54df70) and it reads
its own words at `[EBP+8]` upwards. `FUN_005b3270` is cdecl over the same seven slots — it takes its
sixth (`[EBP+0x1c]`, read at 0x5b327a) as a record pointer; the other call site, 0x5b3546..0x5b3559,
puts 0x73d4f0 there (skills.md:3775). One caller, `FUN_0054ec90` at 0x5054eef4, pushes ESI and reloads
EDI/EBX from its own frame right before; the word it pushes is what `FUN_005bdff0` answered there.
Nothing here is compared against d2d: no counterpart in components/.)

The claim is those seven words on each side, that the coordinates come out of the finder's own two
address arguments — `[EBP-8]` into the spawn's first word and `[EBP-4]` into its second — and that a
zero answer from the finder skips the spawn while any other value takes it. Observables: both callees'
own log with the ECX and EDX that go to the spawn, the whole stack window round the frame (its pushed
words, both call sites' return words and the two coordinates), seven registers and `ESP`. Fixed cases
walk a finder answer of zero, an answer of 0x80000001 and an answer of 1 with another argument word.
`--mutation-check` plants one defect at a time in the model: `finder_second_word_is_zero`,
`finder_fourth_word_is_zero`, `finder_takes_six_words`, `finder_answers_with_ecx`,
`out_addresses_swapped`, `spawn_first_word_is_the_finder_answer`, `spawn_third_word_is_one`,
`spawn_fifth_word_is_zero`, `ecx_is_not_the_argument`, `edx_is_its_own`, `not_found_still_spawns`,
`found_skips_the_spawn`, `answer_kept_from_the_finder`, `ebx_clobbered`, `frame_never_written`, `frame_written`,
`stack_written`, `return_word_wrong` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x54E190                          # one stack word in, `RET 0x4` out
FINDER = 0x54DDC0                        # seven words, `RET 0x1c`: it pops them itself
SPAWN = 0x5B3270                         # seven words over the same slots, its sixth a record pointer
ARG_WORDS = 7
FIRST_FRAME_WORD = 0x8                   # [EBP-8]: the finder's first address, the spawn's first word
                                        # SUB ESP,8 leaves that frame; the first push lands at -0x10
SECOND_FRAME_WORD = 0x4                  # [EBP-4]: the finder's second address, the spawn's y
FOUND_ANSWER = 0x0F0F0BEE                # what a hooked finder hands back when it found something
NOT_FOUND_ANSWER = 0                     # ... and when it did not
SPAWN_ANSWER = 0x7E5A11D3                # what the hooked spawn hands back; that becomes EAX
FINDER_RETURNS_TO = 0x54E1AC             # both call sites' own return words, left in the frame
SPAWN_RETURNS_TO = 0x54E1D0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 500
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the harness's return word and its one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8            # `RET 0x4` drops that word with the return address
STACK_DEPTH = 0x40                       # a window either side of both, deep enough for all the pushes
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers its caller leaves behind; this function saves none of them."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(0x1A000000 + low), "ebx": mask(case["ebx"]),
            "ecx": mask(0x43000000 + low), "edx": mask(0x55000000 + low),
            "esi": mask(case["argument"]), "edi": mask(case["edi"]),
            "ebp": mask(0x7FFE0000 + low)}


def frame_base():
    """Where its own EBP lands: one word under the harness's return word."""
    return ENTRY_ESP - 4


def coordinates_of(case):
    """The two words it reads back out of that frame once a spot was found."""
    low = case["seed"] & 0xFFFF
    return (mask(0x11110000 + low), mask(0x22220000 + low))


def finder_answer(case, mutation=None):
    """What the hooked finder answers for that case."""
    answer = FOUND_ANSWER if case["found"] else NOT_FOUND_ANSWER
    if mutation == "not_found_still_spawns":
        return FOUND_ANSWER
    if mutation == "found_skips_the_spawn":
        return NOT_FOUND_ANSWER if case["found"] else FOUND_ANSWER
    return answer


def finder_words(case, mutation=None):
    """The seven words it passes to the finder: its argument, EBX, 0, EDI, ESI and two addresses."""
    incoming = incoming_of(case)
    first = mask(frame_base() - FIRST_FRAME_WORD)
    second = mask(frame_base() - SECOND_FRAME_WORD)
    if mutation == "out_addresses_swapped":
        first, second = second, first
    words = [mask(incoming["esi"]), mask(incoming["ebx"]), 0, mask(incoming["edi"]),
             mask(incoming["esi"]), first, second]
    if mutation == "finder_second_word_is_zero":
        words[1] = 0
    if mutation == "finder_fourth_word_is_zero":
        words[3] = 0
    if mutation == "finder_answers_with_ecx":
        words = [words[2], words[1]] + words[2:]
    return tuple(mask(word) for word in words)


def spawn_words(case, mutation=None):
    """The seven words it passes to the spawn: the two coordinates, then EDI's and ESI's words."""
    first_word, second_word = coordinates_of(case)
    if mutation == "out_addresses_swapped":
        first_word, second_word = second_word, first_word
    incoming = incoming_of(case)
    if mutation == "spawn_first_word_is_the_finder_answer":
        first_word = mask(incoming["ebx"])
    words = [first_word, second_word, 0, mask(incoming["edi"]), 1, mask(incoming["esi"]), 0]
    if mutation == "spawn_third_word_is_one":
        words[2] = 1
    if mutation == "spawn_fifth_word_is_zero":
        words[4] = 0
    return tuple(mask(word) for word in words)


def takes_spawn(case, mutation=None):
    """Whether the spawn runs for that case."""
    return finder_answer(case, mutation) != 0


def call_log(case, mutation=None):
    """What both callees are handed, and with which registers when it is the spawn."""
    incoming = incoming_of(case)
    words = finder_words(case, mutation)
    if mutation == "finder_takes_six_words":                     # one of its addresses left out
        words = words[:ARG_WORDS - 1]
    entries = [("finder", words)]
    if takes_spawn(case, mutation):
        extra = (mask(incoming["esi"]), mask(incoming["ebx"]))
        if mutation == "ecx_is_not_the_argument":
            extra = (mask(incoming["ebx"]), mask(incoming["edx"]))
        if mutation == "edx_is_its_own":
            extra = (extra[0], mask(0x5500BEEF + (case["seed"] & 0xFFFF)))
        entries.append(("spawn", spawn_words(case, mutation), extra))
    return tuple(entries)


def plant_image(case):
    """The stack as this case plants it: pattern with the harness's two words back in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    image[STACK_DEPTH: STACK_DEPTH + 4] = emu.RET_MAGIC.to_bytes(4, "little")
    image[STACK_DEPTH + 4: STACK_DEPTH + 8] = dword(incoming_of(case)["esi"])
    return bytearray(image)


def window_offset(address):
    """Where that address sits in the stack window this case plants."""
    return mask(address - (ENTRY_ESP - STACK_DEPTH))


def write(image, address, word):
    """One word of the planted stack at that address."""
    offset = window_offset(address)
    image[offset: offset + 4] = dword(word)


def expected_stack(case, mutation=None):
    """The stack after the call: the last call's pushed words, its return word and any coordinates."""
    image = plant_image(case)
    write(image, frame_base(), incoming_of(case)["ebp"])        # its saved EBP stays there
    runs_spawn = takes_spawn(case, mutation)
    words = spawn_words(case, mutation) if runs_spawn else finder_words(case, mutation)
    for index, word in enumerate(words):                       # the first push lands at ENTRY_ESP-0x10
        write(image, ENTRY_ESP - 0x10 - 4 * (ARG_WORDS - 1 - index), word)
    returned = SPAWN_RETURNS_TO if runs_spawn else FINDER_RETURNS_TO
    write(image, ENTRY_ESP - 0x2C, mask(returned + (4 if mutation == "return_word_wrong" else 0)))
    writes_frame = case["found"]                                  # the machine's finder wrote them
    if mutation == "frame_never_written":
        writes_frame = False
    if mutation == "frame_written":
        writes_frame = True
    if writes_frame:
        first_word, second_word = coordinates_of(case)
        write(image, frame_base() - FIRST_FRAME_WORD, first_word)
        write(image, frame_base() - SECOND_FRAME_WORD, second_word)
    if mutation == "stack_written":
        write(image, ENTRY_ESP + 0x10, 0)
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: EAX from whichever callee ran and the rest as they came in."""
    incoming = incoming_of(case)
    outgoing = dict(incoming)
    runs_spawn = takes_spawn(case, mutation)
    if runs_spawn:
        outgoing["eax"] = SPAWN_ANSWER
        outgoing["ecx"] = mask(incoming["esi"])                # the stack word it moved into ECX
        outgoing["edx"] = mask(incoming["ebx"])
    else:
        outgoing["eax"] = finder_answer(case, mutation)        # the finder's own answer
        outgoing["ecx"] = mask(frame_base() - FIRST_FRAME_WORD)  # the address it took that frame word
        outgoing["edx"] = mask(incoming["esi"])                # its argument, moved in at the top
    if mutation == "answer_kept_from_the_finder":
        outgoing["eax"] = finder_answer(case, None)
    if mutation == "ecx_is_not_the_argument" and runs_spawn:
        outgoing["ecx"] = mask(incoming["ebx"])
    if mutation == "edx_is_its_own" and runs_spawn:
        outgoing["edx"] = mask(0x5500BEEF + (case["seed"] & 0xFFFF))
    if mutation == "ebx_clobbered":
        outgoing["ebx"] = mask(incoming["esi"])
    return {name: outgoing[name] for name in REGISTERS}


def esp_of(case, mutation=None):
    """ESP where the run stops: `RET 0x4` drops its own word with the return address."""
    return mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))


def model(case, mutation=None):
    """The observables for that case."""
    return {"calls": call_log(case, mutation), "stack": expected_stack(case, mutation),
            "registers": registers_of(case, mutation), "esp": esp_of(case, mutation)}


MUTATIONS = ("finder_second_word_is_zero", "finder_fourth_word_is_zero", "finder_takes_six_words",
             "finder_answers_with_ecx", "out_addresses_swapped", "spawn_first_word_is_the_finder_answer",
             "spawn_third_word_is_one", "spawn_fifth_word_is_zero", "ecx_is_not_the_argument",
             "edx_is_its_own", "not_found_still_spawns", "found_skips_the_spawn",
             "answer_kept_from_the_finder", "ebx_clobbered", "frame_never_written", "frame_written",
             "stack_written", "return_word_wrong", "esp_off_by_four")


class Rig:
    """One emulator; both callees hooked and the stack replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.calls = []
        self.case = None
        machine.hook(FINDER, lambda current: self.on_finder(current), ARG_WORDS)
        machine.hook(SPAWN, lambda current: self.on_spawn(current), ARG_WORDS)

    def on_finder(self, machine):
        """Its seven words, then the coordinates it writes for a case that found something."""
        words = tuple(mask(machine.arg(index)) for index in range(ARG_WORDS))
        self.calls.append(("finder", words))
        if self.case["found"]:
            first_word, second_word = coordinates_of(self.case)
            machine.w32(machine.arg(5), first_word)             # its sixth word is where [EBP-8] goes
            machine.w32(machine.arg(6), second_word)
        return finder_answer(self.case)

    def on_spawn(self, machine):
        """Its seven words and the ECX and EDX that go with them."""
        words = tuple(mask(machine.arg(index)) for index in range(ARG_WORDS))
        extra = (mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX)),
                 mask(machine.mu.reg_read(x86_const.UC_X86_REG_EDX)))
        self.calls.append(("spawn", words, extra))
        return SPAWN_ANSWER

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.case = case
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, bytes(plant_image(case)))
        incoming = incoming_of(case)
        machine.call(FUNC, mask(incoming["esi"]), ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in REGISTERS})
        return {"calls": tuple(self.calls),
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


def case_of(seed, found, argument=0x40A0B300):
    """One call: which kind of answer its finder gives and the registers around it."""
    return {"seed": seed, "found": found, "argument": argument,
            "ebx": mask(0x2BC0DE00 + (seed & 0xFFFF)), "edi": mask(0x79001FED ^ (seed & 0x3FF))}


def fixed_cases():
    """A finder answer of zero, then found answers whose arguments differ from each other."""
    return (case_of(1, False), case_of(2, True), case_of(3, True, argument=0x40A0B400))


def random_case(rng):
    """Either kind of finder answer and any registers around it."""
    seed = rng.getrandbits(24)
    return {"seed": seed, "found": rng.random() < 0.6,
            "argument": mask(0x40A0B000 + rng.getrandbits(12)),
            "ebx": mask(0x2BC0DE00 + (seed & 0xFFFF)), "edi": mask(0x79001FED ^ (seed & 0x3FF))}


def describe_case(case):
    """One line naming the case's own inputs."""
    answer = FOUND_ANSWER if case["found"] else NOT_FOUND_ANSWER
    return (f"argument={case['argument']:#x} ebx={case['ebx']:#x} edi={case['edi']:#x} "
            f"finder answers {answer:#x}")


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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} spawn_at_free_spot "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()