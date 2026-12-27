# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's versioned rectangle test at FUN_00483ba0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python in_rect_by_version_b.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00483ba0

    00483ba0  CALL 0x0044dcc0                ; ESI an x and EDI a y; no stack word at all
10→    00483ba5  TEST EAX,EAX                   ; that accessor answers the dword at 0x7a04f4 ...
    00483ba7  JZ 0x00483bc5                  ; ... and a zero answer takes the first set of boxes
    00483ba9  CMP ESI,dword ptr [0x007bcaf4] ; that set's x bounds at +0 and +4 of 0x7bcaf4 ...
15→    00483baf  JL 0x00483be7                  ; ... and its own bottom word at +0xc (0x7bcb00)
    00483bb1  CMP ESI,dword ptr [0x007bcaf8]
    00483bb7  JGE 0x00483be7
    00483bb9  TEST EDI,EDI                   ; with that y not below 0 ...
20→    00483bbb  JL 0x00483be7
    00483bbd  CMP EDI,dword ptr [0x007bcb00]
    00483bc3  JMP 0x00483bdf
    00483bc5  CMP ESI,dword ptr [0x007bca68] ; the other set: its x bounds at +0 and +4 of 0x7bca68 ...
25→    00483bcb  JL 0x00483be7
    00483bcd  CMP ESI,dword ptr [0x007bca6c]
    00483bd3  JGE 0x00483be7
    00483bd5  TEST EDI,EDI                   ; ... and the same y test against its bottom at +0xc
    00483bd7  JL 0x00483be7                  ; (0x7bca74), which joins the shared tail below
30→    00483bd9  CMP EDI,dword ptr [0x007bca74]
    00483bdf  JG 0x00483be7                  ; past that bottom, or outside either x bound ...
    00483be1  MOV EAX,0x1
    00483be6  RET                            ; ... answers 0; inside all of them answers 1
    00483be7  XOR EAX,EAX
    00483be9  RET                            ; plain: this function moves no stack word of its own

(`Disasm 00483BA0..00483BF0` and `Disasm 0044DCC0..0044DCD8`, read on 2026-12-22. The accessor at
0x44dcc0 reads the dword at `0x7a04f4` with a plain `RET`; `XrefsTo 00483ba0` finds one caller,
`FUN_00492510` at 0x492700 as a tail call. names.tsv:1071 lists the sibling `in_rect_by_version` with
its own pair of boxes and calls this one's y bound "from 0", which is the `TEST EDI,EDI` above; its row
is unnamed-frontier.md:124. Nothing here is compared against d2d: no counterpart in components/.)

The claim is that choice of box set from that word, the four comparisons per set — x at or above its
first bound and below its second, y not negative and not past the third — and 1 or 0 for the two
outcomes, with both coordinate registers and the whole stack left as they came. The accessor runs for
real here, so these cases plant that word and the two box sets themselves. Observables: the answer,
seven registers, `ESP` and a window below it. Fixed cases walk an inside point of each set, both x
bounds of each, a negative y and a y just inside the last bound. `--mutation-check` plants one defect at a time in
the model: `box_sets_swapped`, `version_test_dropped`, `classic_always_used`, `x_lower_bound_strict`,
45→`x_upper_bound_inclusive`, `y_negative_test_dropped`, `bottom_test_exclusive`,
`upper_field_is_the_top_word`, `bottom_field_is_the_top_word`, `classic_takes_the_lod_bottom`,
`answer_inverted`, `answer_always_one`, `esi_clobbered`,
`call_word_left_unmodelled` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x483BA0                          # ESI an x, EDI a y; two plain `RET`s and no stack word
VERSION_WORD = 0x7A04F4                  # the dword the accessor at 0x44dcc0 answers
CLASSIC_BOX = 0x7BCA68                   # its x bounds at +0 and +4, its bottom word at +0xc
LOD_BOX = 0x7BCAF4                       # the same three offsets in the other set
BOTTOM_OFF = 0xC                         # where each set keeps that bottom word
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word and nothing else
ESP_AFTER_RET = ENTRY_ESP + 4            # its own plain `RET` lifts that off
STACK_DEPTH = 0x20                       # a window either side: this function writes none of it
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

CLASSIC = {"left": 0x100, "right": 0x200, "top": 0x33, "bottom": 0x50}
LOD = {"left": 0x900, "right": 0xA00, "top": 0x44, "bottom": 0x70}


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as the signed coordinate the code compares."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers its caller leaves behind: ESI an x and EDI a y."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(0x0F00CA00 + low), "ebx": mask(0x2B000000 + low), "ecx": mask(0x3C000000 + low),
            "edx": mask(0x55000000 + low), "esi": mask(case["x"]), "edi": mask(case["y"]),
            "ebp": mask(0x7FFE0000 + low)}


def box_of(case, which):
    """That set's four words as this case plants them; its top word is one it never reads."""
    return {name: mask(case["boxes"][which][name]) for name in CLASSIC}


def version_of(case, mutation=None):
    """Which set of boxes that word picks out; mutants swap the sets or drop the question."""
    answer = mask(case["version"]) != 0
    if mutation == "box_sets_swapped":
        return not answer
    if mutation == "version_test_dropped":
        return True
    if mutation == "classic_always_used":
        return False
    return answer


def box_fields(case, which, mutation=None):
    """The three words that set's comparisons use; two mutants take another word of it."""
    planted = case["boxes"][which]
    left, right, bottom = mask(planted["left"]), mask(planted["right"]), mask(planted["bottom"])
    if mutation == "upper_field_is_the_top_word":
        right = mask(planted["top"])
    if mutation == "bottom_field_is_the_top_word":
        bottom = mask(planted["top"])
    if mutation == "classic_takes_the_lod_bottom" and which == "classic":
        bottom = mask(case["boxes"]["lod"]["bottom"])
    return left, right, bottom


def inside(case, which, mutation=None):
    """Whether x and y fall inside that set's bounds."""
    left, right, bottom = box_fields(case, which, mutation)
    x = signed(mask(incoming_of(case)["esi"]))
    y = signed(mask(incoming_of(case)["edi"]))
    if mutation == "x_lower_bound_strict":
        left = mask(left + 1)
    if mutation == "x_upper_bound_inclusive":
        right = mask(right - 1)
    if x < signed(left):
        return False
    if x >= signed(right):
        return False
    if mutation != "y_negative_test_dropped" and y < 0:
        return False
    past = y >= bottom if mutation == "bottom_test_exclusive" else y > bottom
    return not past


def result_of(case, mutation=None):
    """What it answers: 1 when the point falls inside the set that word picks out."""
    which = "lod" if version_of(case, mutation) else "classic"
    return inside(case, which, mutation)


def answer_of(case, mutation=None):
    """The answer under test: a 1 everywhere and an inverted one are the defects."""
    value = 1 if result_of(case, mutation) else 0
    if mutation == "answer_inverted":
        return 1 - value
    if mutation == "answer_always_one":
        return 1
    return value


def write(image, address, value):
    """One word of that planted stack at that address."""
    offset = address - (ENTRY_ESP - STACK_DEPTH)
    image[offset: offset + 4] = dword(value)


def plant_image(case, mutation=None):
    """The stack as this case plants it: pattern and the accessor's return word over it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    write(image, ENTRY_ESP, emu.RET_MAGIC)
    if mutation != "call_word_left_unmodelled":
        write(image, ENTRY_ESP - 4, mask(FUNC + 0x5))         # that call's own return word, left there
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX and both coordinates as they came."""
    outgoing = dict(incoming_of(case))
    outgoing["eax"] = answer_of(case, mutation)
    if mutation == "esi_clobbered":
        outgoing["esi"] = mask(outgoing["esi"] + 1)           # the x is read, never moved anywhere
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    return {"registers": registers_of(case, mutation), "stack": plant_image(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("box_sets_swapped", "version_test_dropped", "classic_always_used",
             "x_lower_bound_strict", "x_upper_bound_inclusive", "y_negative_test_dropped",
             "bottom_test_exclusive", "upper_field_is_the_top_word", "bottom_field_is_the_top_word",
             "classic_takes_the_lod_bottom", "answer_inverted", "answer_always_one", "esi_clobbered",
             "call_word_left_unmodelled", "esp_off_by_four")


class Rig:
    """One emulator; every case plants its version word, both box sets and the stack."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def plant(self, case, mutation=None):
        """That word, those two box sets and this stack."""
        machine = self.machine
        machine.mu.mem_write(VERSION_WORD, dword(mask(case["version"])))
        for which, address in (("classic", CLASSIC_BOX), ("lod", LOD_BOX)):
            bounds = case["boxes"][which]
            for offset, name in ((0x0, "left"), (0x4, "right"), (0x8, "top"), (BOTTOM_OFF, "bottom")):
                machine.mu.mem_write(address + offset, dword(mask(bounds[name])))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, plant_image(case, mutation))

    def run(self, case, mutation=None):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.plant(case, mutation)
        incoming = incoming_of(case)
        machine.call(FUNC, regs={name: incoming[name] for name in REGISTERS})
        return {"registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "stack": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(found, want):
    """One line naming the first difference of those registers."""
    for name in REGISTERS:
        if found[name] != want[name]:
            return f"{name}: got={found[name]:#x} want={want[name]:#x}"
    return "the registers differ with no field naming it"


def case_of(seed, version=0, x=None, y=None, classic=None, lod=None):
    """One point: that version word, an x and a y, and the two box sets around them."""
    boxes = {"classic": dict(CLASSIC), "lod": dict(LOD)}
    boxes["classic"].update(classic or {})
    boxes["lod"].update(lod or {})
    return {"seed": seed, "version": mask(version), "x": mask(CLASSIC["left"] if x is None else x),
            "y": mask(1 if y is None else y), "boxes": boxes}


def fixed_cases():
    """An inside point and both x bounds of each set, a negative y and a y past a bottom."""
    return (case_of(1, version=0, x=CLASSIC["left"], y=CLASSIC["bottom"]),
            case_of(2, version=0, x=CLASSIC["right"], y=1),
            case_of(3, version=1, x=LOD["left"] + 1, y=LOD["bottom"]),
            case_of(4, version=1, x=LOD["right"] - 1, y=LOD["bottom"] + 1),
            case_of(5, version=0, x=CLASSIC["left"] + 1, y=-1),
            case_of(6, version=1, x=LOD["left"], y=LOD["bottom"]),
            case_of(7, version=1, x=LOD["right"] - 1, y=LOD["bottom"]),
            case_of(8, version=0, x=CLASSIC["left"] + 1, y=CLASSIC["bottom"] + 0x10))


def random_case(rng):
    """Either set or neither: coordinates around both sets' bounds and a negative y sometimes."""
    return case_of(rng.getrandbits(24), version=rng.choice((0, 0, 1, 2, 0xFFFFFFFF)),
                   x=rng.choice((0x80, CLASSIC["left"], CLASSIC["right"] - 1, CLASSIC["right"],
                                 LOD["left"], LOD["right"] - 1, LOD["right"], rng.randrange(0, 0xC00))),
                   y=rng.choice((-1, 0, CLASSIC["bottom"], CLASSIC["bottom"] + 1, LOD["bottom"],
                                 LOD["bottom"] + 1, rng.randrange(0, 0x80))))


def describe_case(case):
    """One line naming the case's own inputs."""
    def bounds(which):
        return tuple(box_of(case, which)[name] for name in ("left", "right", "bottom"))
    return (f"version={case['version']:#x} x={signed(case['x'])} y={signed(case['y'])} "
            f"classic={bounds('classic')} lod={bounds('lod')}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case, mutation)
        want = model(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["registers"] != want["registers"]:
            return f"{where} registers: {describe(got['registers'], want['registers'])}"
        if got["stack"] != want["stack"]:
            found, expected = got["stack"], want["stack"]
            position = next((offset for offset in range(len(expected))
                             if found[offset] != expected[offset]), -1)
            return (f"{where} stack: byte {position:#x}: got={found[position]:#02x} "
                    f"want={expected[position]:#02x}")
        if got["esp"] != want["esp"]:
            return f"{where} esp: got={got['esp']:#x} want={want['esp']:#x}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} in_rect_by_version_b "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()