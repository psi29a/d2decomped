# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's versioned box test at FUN_00483b40 against a model of it.

Run: cd tools/emu && ./.venv/bin/python in_rect_by_version.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00483b40

    00483b40  CALL 0x0044dcc0                ; is_expansion, hooked here
    00483b45  TEST EAX,EAX
    00483b47  JZ 0x00483b69                  ; the answer of zero takes the classic box
    00483b49  CMP ESI,dword ptr [0x007bca7c]
    00483b4f  JLE 0x00483b8f                 ; x over that lower bound ...
    00483b51  CMP ESI,dword ptr [0x007bca80]
    00483b57  JG 0x00483b8f                  ; ... and up to its upper one
    00483b59  CMP EDI,dword ptr [0x007bca84]
    00483b5f  JL 0x00483b8f                  ; y from its lower bound ...
    00483b61  CMP EDI,dword ptr [0x007bca88]
    00483b67  JMP 0x00483b87                 ; ... and up to its upper one (that JG falls through)
    00483b69  CMP ESI,dword ptr [0x007bcb44] ; the same four tests on the classic box
    00483b6f  JLE 0x00483b8f
    00483b71  CMP ESI,dword ptr [0x007bcb48]
    00483b77  JG 0x00483b8f
    00483b79  CMP EDI,dword ptr [0x007bcb4c]
    00483b7f  JL 0x00483b8f
    00483b81  CMP EDI,dword ptr [0x007bcb50]
    00483b87  JG 0x00483b8f
    00483b89  MOV EAX,0x1                    ; inside: 1
    00483b8e  RET
    00483b8f  XOR EAX,EAX                    ; outside: 0
    00483b91  RET

(`Disasm 00483B40..00483C40`, read on 2026-12-22; the code past 0x483b91 is
`FUN_00483ba0`. `XrefsTo 007BCA7C` lists three readers of that box, this function,
`FUN_00487740` and `FUN_004912a0`, all panel code. names.tsv:557 has
`is_expansion` reading DAT_007a04f4.)

The claim is that this answers 1 when ESI x and EDI y lie in the box of
`is_expansion`'s answer — the LoD box at 0x7bca7c..0x7bca88 for a non-zero one,
the classic box at 0x7bcb44..0x7bcb50 for zero — x strictly above its lower bound
and up to its upper one while y takes both of its bounds, and 0 otherwise. It
writes no memory beyond nothing and keeps every register but EAX. `XrefsTo
00483B40` lists six sites in five functions: 0x487595 (`FUN_004873a0`),
0x489a7c (`FUN_00489a30`), 0x491bd2 and 0x491bf3 (`FUN_00491ad0`), 0x49264d
(`FUN_00492510`) and 0x48436a (`FUN_00483ff0`). `is_expansion` is hooked, so its
own reading of DAT_007a04f4 is outside this claim; both boxes are planted per case
with a witness word on each side of them, since a wrong selection and any write
have to be visible. Observables: EAX, the seven registers at exit, `ESP`, those
words left as planted, and a window around the entry carrying nothing but its own
return word. `--mutation-check` plants one defect at a time in the model:
`answer_inverted`, `x_lower_bound_inclusive`, `x_upper_bound_exclusive`,
`y_lower_bound_exclusive`, `y_upper_bound_exclusive`, `boxes_swapped`,
`expansion_answer_ignored`, `lod_x_with_classic_y`, `axes_swapped`,
`unsigned_comparisons`, `esi_clobbered_by_the_call`, `edi_clobbered_by_the_call`,
`eax_keeps_its_own`, `stack_word_left_behind`, `box_word_zeroed` and
`window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x483B40                            # ESI x and EDI y are the only things it reads
IS_EXPANSION = 0x44DCC0                    # hooked: its answer picks the box
LOD_BOX = (0x7BCA7C, 0x7BCA80, 0x7BCA84, 0x7BCA88)     # lower x, upper x, lower y, upper y
CLASSIC_BOX = (0x7BCB44, 0x7BCB48, 0x7BCB4C, 0x7BCB50)
WITNESS = ((0x900, 0xA00), (0xB00, 0xC00))  # the words planted on each side of a box
STACK_DEPTH = 0x10                         # a window around the entry, for its return word alone
CALL_LIMIT = 10_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # this call's own return word
CALL_RETURN = 0x483B45                                 # where its own CALL returns to; that word outlives it
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def word(value):
    return value & 0xFFFFFFFF


def signed(value):
    value &= 0xFFFFFFFF
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def planted(case):
    """Every box word the case plants as (address, value): witnesses around each box included."""
    pairs = []
    for index, (addresses, key) in enumerate(((LOD_BOX, "lod_box"), (CLASSIC_BOX, "classic_box"))):
        before, after = WITNESS[index]
        pairs.append((addresses[0] - 4, before))
        pairs.extend(zip(addresses, case[key]))
        pairs.append((addresses[3] + 4, after))
    return pairs


def model(case, mutation=None):
    """Its answer: which box it selects, then the four comparisons that box has to pass."""
    expansion = case["expansion"]
    if mutation == "boxes_swapped":
        expansion = not expansion
    if mutation == "expansion_answer_ignored":
        expansion = False
    lod_box, classic_box = case["lod_box"], case["classic_box"]
    box = lod_box if expansion else classic_box
    lo_x, hi_x, lo_y, hi_y = box
    if mutation == "lod_x_with_classic_y":                   # the other box's x bounds
        other = classic_box if expansion else lod_box
        lo_x, hi_x = other[0], other[1]
    x, y = case["x"], case["y"]
    if mutation == "axes_swapped":
        x, y = y, x
    if mutation == "unsigned_comparisons":                   # the same tests on unsigned words
        inside = word(lo_x) < word(x) <= word(hi_x) and word(lo_y) <= word(y) <= word(hi_y)
    else:
        lower = lo_x < x if mutation != "x_lower_bound_inclusive" else lo_x <= x
        upper = x <= hi_x if mutation != "x_upper_bound_exclusive" else x < hi_x
        low_y = lo_y <= y if mutation != "y_lower_bound_exclusive" else lo_y < y
        high_y = y <= hi_y if mutation != "y_upper_bound_exclusive" else y < hi_y
        inside = lower and upper and low_y and high_y
    value = 1 if inside else 0
    return 1 - value if mutation == "answer_inverted" else value


def registers_of(case, mutation=None):
    """Its registers: EAX the answer and every other one what it came in with."""
    outgoing = {name: case["incoming"][name] for name in REGISTERS}
    answer = model(case, mutation)
    outgoing["eax"] = answer
    if mutation == "esi_clobbered_by_the_call":
        outgoing["esi"] = word(case["lod_box"][1])           # what a box word would leave behind
    if mutation == "edi_clobbered_by_the_call":
        outgoing["edi"] = word(case["classic_box"][2])
    if mutation == "eax_keeps_its_own":
        outgoing["eax"] = case["incoming"]["eax"]
    return outgoing


def expected_window(case, mutation=None):
    """The window around the entry: its pattern, this call's return word and that CALL's."""
    image = bytearray(pattern(2 * STACK_DEPTH, case["seed"]))
    if mutation == "window_unmodelled":
        return bytes(image)
    image[STACK_DEPTH - 4:STACK_DEPTH] = word(CALL_RETURN).to_bytes(4, "little")
    image[STACK_DEPTH:STACK_DEPTH + 4] = word(emu.RET_MAGIC).to_bytes(4, "little")
    return bytes(image)


def fixed_cases():
    """Every comparison edge of both boxes, a point in the other box, and the sign edges."""
    lod = (-40, -8, 70, 96)
    classic = (200, 300, -64, -16)
    wide = (-40, 0x7FFF_FFF0, -40, 0x7FFF_FFF0)              # a box straddling zero on both axes

    def case(number, expansion, x, y, boxes=(lod, classic)):
        seed = word(0x1100 * number + 7)
        incoming = {"eax": word(0x0F00CA00 + seed), "ebx": word(0x2B000000 + seed),
                    "ecx": word(0x31000000 + seed), "edx": word(0x55000000 + seed),
                    "esi": word(x), "edi": word(y), "ebp": word(0x7FFE0000 + seed)}
        return {"seed": seed, "expansion": expansion, "x": x, "y": y, "lod_box": boxes[0],
                "classic_box": boxes[1], "incoming": incoming}

    return (case(0, 1, -20, 80),                             # inside the LoD box
            case(1, 0, 250, -40),                            # inside the classic one
            case(2, 1, -40, 80),                             # x on its lower bound: outside
            case(3, 1, -39, 80),                             # and one above it: inside
            case(4, 1, -8, 80),                              # x on its upper bound: inside
            case(5, 1, -7, 80),                              # and one past it: outside
            case(6, 0, 250, -64),                            # y on the classic box's lower bound
            case(7, 0, 250, -65),                            # and one below it: outside
            case(8, 0, 250, -16),                            # y on its upper bound
            case(9, 0, 250, -15),                            # and one above it: outside
            case(10, 1, 250, -40),                           # inside the classic box only
            case(11, 0, -20, 80),                            # inside the LoD box only
            case(12, 1, -20, -64, boxes=(lod, (200, 300, -96, -32))),   # a point outside both boxes
            case(13, 1, 5, 5, boxes=(wide, wide)),           # signed inside, unsigned outside
            case(14, 0, -1_000, -1_000))                     # coordinates below every bound


def random_case(rng):
    """Any expansion answer and x or y on a bound of the box it selects, or anywhere else."""
    def box():
        low = rng.randrange(-64, 8)
        return (low, low + rng.randrange(1, 96), rng.randrange(-64, 8), 0x7FFF_FFF0)

    lod_box, classic_box = box(), box()
    expansion = rng.choice((0, 1))
    lo_x, hi_x, lo_y, hi_y = lod_box if expansion else classic_box
    x = rng.choice((lo_x, lo_x + 1, hi_x - 1, hi_x, hi_x + 1, rng.randrange(-512, 512),
                   rng.choice((-1_000_000, 0x7FFF_FFF0))))
    y = rng.choice((lo_y, lo_y - 1, hi_y - 1, hi_y, hi_y + 1, rng.randrange(-512, 512)))
    seed = word(rng.getrandbits(24) * 31 + 3)
    incoming = {"eax": seed, "ebx": word(0x2B00_0000 + (seed & 0xFFFF)), "ecx": word(0x3100_0000 + (seed & 0xFFFF)),
                "edx": word(0x5500_0000 + (seed & 0xFFFF)), "esi": word(x), "edi": word(y),
                "ebp": word(0x7FFE_0000 + (seed & 0xFF))}
    return {"seed": seed, "expansion": expansion, "x": x, "y": y, "lod_box": lod_box,
            "classic_box": classic_box, "incoming": incoming}


class Rig:
    """One emulator with is_expansion hooked to whatever answer the case asks for."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.answer = 1
        self.machine.hook(IS_EXPANSION, lambda machine: self.answer, 0)

    def run(self, case):
        """Plant the case and its window, call, and gather what it leaves behind."""
        machine = self.machine
        mu = machine.mu
        for address, value in planted(case):
            mu.mem_write(address, word(value).to_bytes(4, "little"))
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, case["seed"]))
        self.answer = case["expansion"]
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: case["incoming"][name] for name in REGISTERS})
        return {"registers": {name: word(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": word(mu.reg_read(UC_X86_REG_ESP)),
                "boxes": {address: int.from_bytes(mu.mem_read(address, 4), "little")
                        for address, value in planted(case)},
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} expansion={case['expansion']} "
                 f"x={signed(case['x'])} y={signed(case['y'])}")
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != word(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={word(expected_word):#x}")
        want_esp = ENTRY_ESP + 8 if mutation == "stack_word_left_behind" else ENTRY_ESP + 4
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        words = dict(planted(case))
        if mutation == "box_word_zeroed":
            addresses = LOD_BOX if case["expansion"] else CLASSIC_BOX
            words[addresses[1]] = 0                          # its upper x bound read as zero
        for address, value in words.items():
            if got["boxes"][address] != word(value):
                return (f"{where} {address & 0xFF_FFFF:#x}: got={got['boxes'][address]:#x} "
                        f"want={word(value):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("answer_inverted", "x_lower_bound_inclusive", "x_upper_bound_exclusive",
             "y_lower_bound_exclusive", "y_upper_bound_exclusive", "boxes_swapped",
             "expansion_answer_ignored", "lod_x_with_classic_y", "axes_swapped",
             "unsigned_comparisons", "esi_clobbered_by_the_call", "edi_clobbered_by_the_call",
             "eax_keeps_its_own", "stack_word_left_behind", "box_word_zeroed", "window_unmodelled")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} in_rect_by_version ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()