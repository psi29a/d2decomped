# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's composition-layer byte test at FUN_00503920 against a model of it.

Run: cd tools/emu && ./.venv/bin/python comp_layer_byte_test.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00503920

    00503920  PUSH EBP                       ; a frame, so [EBP+8] reads the one stack word
10→    00503923  CMP BL,0x40                    ; BL that layer word ...
    00503926  JC 0x00503947                  ; ... under 0x40 goes on, and at or above it this runs
    00503928  PUSH 0x576                     ; line 1398
    0050392d  CALL 0x00408090                ; answers the address that call left behind
15→    00503932  PUSH EAX                       ; ... and that answer is passed on with the string ...
    00503933  PUSH 0x6cc837                  ; ... to the reporter ...
    00503938  CALL 0x00408a60                ; ... which pops nothing, as ADD ESP below asks
    0050393d  ADD ESP,0xc                    ; that line word and those two words go
20→    00503940  PUSH -0x1                      ; exit(-1), a call game.exe does not come back from
    00503942  CALL 0x00681e09
    00503947  MOV EAX,dword ptr [EBP + 0x8]  ; that stack word, a mask ...
    0050394a  PUSH EAX                       ; ... goes to FUN_00517abb (bsf + 1, 0 for no bit) ...
    0050394b  CALL 0x00517abb
25→    00503950  MOVZX ECX,BL                   ; ... and the layer word becomes that column
    00503953  SHL EAX,0x6                    ; a row of 0x40 bytes ...
    00503956  MOV AL,byte ptr [EAX + ECX*0x1 + 0x6dca60]   ; ... one byte of which is the answer
    0050395d  ADD ESP,0x4                    ; the mask word goes back
30→    00503960  CMP AL,0x40                    ; that byte above 0x40 ...
    00503962  JBE 0x0050396b                 ; ... joins the report below, line 1400
    00503964  PUSH 0x578
    00503969  JMP 0x0050392d
35→    0050396b  POP EBP                        ; and otherwise it returns with that byte in AL, the
    0050396c  RET 0x4                        ; row offset left above it

(`Disasm 00503920..00503978`, `Disasm 00517ABB..00517AE0` and `Disasm 00503D40..00503DA0`, read on
2026-12-22. The helper at 0x517abb answers 0 for a mask with no bit set and otherwise the index of
its lowest set bit plus one, and it pops nothing, which the `ADD ESP,0x4` above asks for; it runs here
for real, so this function's argument is that mask word. names.tsv:3047 reads that helper the same way
for the 32-step cel table. The caller at 0x503d72 (`XrefsTo 00503920`, one site) loads EAX from
`[EDI+5]`, puts the layer in BL from `[EDI+4]` and pushes EAX, then takes `MOVZX EAX,AL` of the answer,
so the byte is what its caller uses. The table at 0x6dca60 sits in .rdata, reads as zero bytes in the
image and is planted per case here; src-frontier.md:129 carries this row.)

The claim is that a layer word of 0x40 or above reports line 1398, and that otherwise the mask goes to
`FUN_00517abb`, the byte at 0x6dca60 + column*0x40 + layer answers, a byte above 0x40 reports line 1400
and anything at or below returns with that byte in AL over the row offset. `ESP` comes back +8 past
this call's entry (`RET 0x4` over its own argument), ECX keeps the layer word and nothing else moves.
The reporter is hooked with nothing popped and the exit raises here instead of ending the process.
Observables: the answer, seven registers, `ESP`, the table bytes and a window below the entry holding
this call's saved frame word, the mask word it pushes and the return address that call left. Fixed
cases walk a passing byte at each limit, both report arms, a layer word above 0x80, masks with one bit
set and with several (its lowest counts), and columns of 0 and 32.
`--mutation-check` plants one defect at a time in the model: `layer_test_dropped`,
`layer_test_inclusive`, `layer_test_signed`, `byte_test_dropped`, `byte_test_inverted`,
`byte_limit_exclusive`, `row_multiplier_32`, `column_off_by_one`, `column_takes_the_top_bit`,
`answer_is_only_the_byte`, `ecx_not_set`, `ebp_not_restored`,
`argument_word_not_popped`, `entry_words_unmodelled`,
`report_line_low_wrong`, `report_line_high_wrong`, `report_string_wrong`,
`site_word_not_passed_on` and `exit_code_not_negative_one`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x503920                          # BL that layer word, one stack word a mask
TABLE = 0x6DCA60                         # the bytes it reads, 0x40 per column
TABLE_SIZE = 0x980                       # covers column 32 at any layer byte
ROW_BYTES = 0x40                         # the bytes of one column of that table
LAYER_LIMIT = 0x40                       # the layer word and the table byte are compared with this
LOW_LINE = 0x576                         # line 1398: a layer word at or above the limit
HIGH_LINE = 0x578                        # line 1400: that byte above the limit
ACCESSOR_RETURN_WORD = 0x503950          # what the CALL to FUN_00517abb leaves behind
REPORT = 0x408A60                        # FUN_00408a60: takes that string and site word, pops nothing
EXIT = 0x681E09                          # FUN_00681e09: exit(-1), which does not come back here
REPORT_TEXT = 0x6CC837                   # the empty string this report hands it
SITE_WORD = 0x503932                     # what FUN_00408090 answers for this call site
EXIT_CODE = 0xFFFFFFFF                   # the -1 pushed before that exit
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # this call's return word and its mask word
ESP_AFTER_RET = ENTRY_ESP + 8            # its `RET 0x4` lifts the return word and that argument
STACK_DEPTH = 0x10                       # a window below the entry: four words of that frame
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def signed(value):
    """That byte read as the layer word its caller passes."""
    value = mask(value)
    return value - 0x100 if value & 0x80 else value


def incoming_of(case):
    """The registers its caller leaves behind: BL that layer word and nothing else of note."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + case["layer"]),
            "ecx": mask(0x3C000000 + seed), "edx": mask(0x55000000 + seed),
            "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def column_of(case, mutation=None):
    """What FUN_00517abb answers for that mask: 0 without a bit, else its lowest one plus one."""
    word = mask(case["mask_word"])
    if word == 0:
        return 0
    index = (word & -word).bit_length()
    if mutation == "column_off_by_one":
        return max(0, index - 1)
    if mutation == "column_takes_the_top_bit":
        return word.bit_length()
    return index


def row_offset(case, column, mutation=None):
    """The table offset that column's byte sits at; a mutant takes a 32-byte row."""
    stride = ROW_BYTES >> 1 if mutation == "row_multiplier_32" else ROW_BYTES
    return column * stride + case["layer"]


def answer_of(case, mutation=None):
    """What lands in EAX: that table byte over the row offset it was read from."""
    column = column_of(case, mutation)
    byte = case["table"][row_offset(case, column, mutation)]
    value = (column * ROW_BYTES & MASK32 & 0xFFFFFF00) | byte
    return byte if mutation == "answer_is_only_the_byte" else value


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX and the layer word in ECX."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    outgoing["eax"] = answer_of(case, mutation)
    if mutation != "ecx_not_set":
        outgoing["ecx"] = case["layer"] & 0xFF                # MOVZX ECX,BL at 0x503950
    return outgoing


def expected_window(case):
    """The window around this call's entry: its pattern and the words that frame leaves."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    put(image, 0, dword(ENTRY_ESP - 4))                       # FUN_00517abb's saved frame word
    put(image, 4, dword(ACCESSOR_RETURN_WORD))                # the return address that CALL left
    put(image, 8, dword(mask(case["mask_word"])))             # the mask word this call pushed
    put(image, STACK_DEPTH - 4, dword(incoming_of(case)["ebp"]))   # its own saved frame word
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))             # and its return word ...
    put(image, STACK_DEPTH + 4, dword(mask(case["mask_word"])))     # ... with that argument above it
    return bytes(image)


def expected_calls(line, mutation=None):
    """The two records the report arm leaves; a mutant bends one of their words."""
    text = 0 if mutation == "report_string_wrong" else REPORT_TEXT
    site = 0 if mutation == "site_word_not_passed_on" else SITE_WORD
    code = 0 if mutation == "exit_code_not_negative_one" else EXIT_CODE
    return [("report", text, site, mask(line)), ("exit", code)]


def reports(case, mutation=None):
    """The line this case's arm pushes, or None when it returns."""
    layer = case["layer"] & 0xFF
    if mutation == "layer_test_dropped":
        too_far = False
    elif mutation == "layer_test_inclusive":
        too_far = layer > LAYER_LIMIT
    elif mutation == "layer_test_signed":
        too_far = layer < 0x80 and layer >= LAYER_LIMIT
    else:
        too_far = layer >= LAYER_LIMIT
    if too_far:
        return 0x577 if mutation == "report_line_low_wrong" else LOW_LINE
    byte = case["table"][row_offset(case, column_of(case), mutation)]
    if mutation == "byte_test_dropped":
        over = False
    elif mutation == "byte_test_inverted":
        over = byte <= LAYER_LIMIT
    elif mutation == "byte_limit_exclusive":
        over = byte > LAYER_LIMIT - 1
    else:
        over = byte > LAYER_LIMIT
    return 0x579 if (mutation == "report_line_high_wrong" and over) else (HIGH_LINE if over else None)


def expected(case, mutation=None):
    """Every observable that case should leave."""
    line = reports(case, mutation)
    if line is not None:
        return {"calls": expected_calls(line, mutation), "registers": None, "table": None,
                "window": None, "esp": None}
    registers = registers_of(case, mutation)
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0                                   # the frame word stays where it fell
    return {"calls": [], "registers": registers, "table": case["table"],
            "window": (pattern(2 * STACK_DEPTH, mask(case["seed"]))
                       if mutation == "entry_words_unmodelled" else expected_window(case)),
            "esp": ENTRY_ESP if mutation == "argument_word_not_popped" else ESP_AFTER_RET}


MUTATIONS = ("layer_test_dropped", "layer_test_inclusive", "layer_test_signed", "byte_test_dropped",
             "byte_test_inverted", "byte_limit_exclusive", "row_multiplier_32", "column_off_by_one",
             "column_takes_the_top_bit", "answer_is_only_the_byte", "ecx_not_set",
             "ebp_not_restored", "argument_word_not_popped", "entry_words_unmodelled",
             "report_line_low_wrong", "report_line_high_wrong",
             "report_string_wrong", "site_word_not_passed_on", "exit_code_not_negative_one")


class FatalAbort(Exception):
    """The exit(-1) ran: game.exe does not come back from that call."""


class Rig:
    """One emulator with the reporter and the exit hooked; each case plants its own table bytes."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(EXIT, self.on_exit, 1)

    def on_report(self, machine):
        """FUN_00408a60(string, site, line): record all three and pop nothing."""
        self.calls.append(("report", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))))
        return 0

    def on_exit(self, machine):
        self.calls.append(("exit", mask(machine.arg(0))))
        raise FatalAbort()

    def plant(self, case):
        """That table and the pattern below this call's entry."""
        machine = self.machine
        machine.mu.mem_write(TABLE, bytes(case["table"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        machine = self.machine
        mu = machine.mu
        self.plant(case)
        try:
            machine.call(FUNC, mask(case["mask_word"]), limit=CALL_LIMIT,
                         regs={name: incoming_of(case)[name] for name in REGISTERS})
            stopped = None
        except FatalAbort:
            stopped = True
        return {"calls": list(self.calls), "stopped": stopped,
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "table": bytes(mu.mem_read(TABLE, TABLE_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, mask_word=0, layer=0, byte=0x40):
    """One call: that mask word, that layer word and the byte its column holds."""
    table = bytearray(pattern(TABLE_SIZE, mask(seed)))
    table[column_of({"mask_word": mask_word}) * ROW_BYTES + (layer & 0xFF)] = byte & 0xFF
    return {"seed": mask(seed), "mask_word": mask(mask_word), "layer": layer & 0xFF,
            "table": bytes(table)}


def fixed_cases():
    """A passing byte at each limit, both report arms and columns of 0 and 32."""
    return (case_of(1, mask_word=0x2, layer=5, byte=0x3F),
            case_of(2, mask_word=0x80, layer=0, byte=LAYER_LIMIT),
            case_of(3, mask_word=1, layer=LAYER_LIMIT, byte=0x20),
            case_of(4, mask_word=0xFFFFFFF0, layer=0x3F, byte=0xFF),
            case_of(5, mask_word=0, layer=0x3E, byte=0x20),
            case_of(6, mask_word=4, layer=1, byte=LAYER_LIMIT + 1),
            case_of(7, mask_word=0x80000000, layer=0x3F, byte=LAYER_LIMIT),
            case_of(8, mask_word=0x100, layer=7, byte=0x00),
            case_of(9, mask_word=0x2, layer=0x80, byte=0x10),
            case_of(10, mask_word=0x6, layer=3, byte=0x30),         # two bits: its lowest one counts
            case_of(11, mask_word=0xFFFFFFFF, layer=0, byte=LAYER_LIMIT))


def random_case(rng):
    """Any mask, any layer word and a byte around the limit as often as not."""
    return case_of(rng.getrandbits(24), mask_word=rng.choice((0, 1, 2, 4, 0x80, 0xFFFFFFF0,
                                                              rng.getrandbits(32))),
                   layer=rng.choice((0, 1, 0x3E, 0x3F, LAYER_LIMIT, LAYER_LIMIT + 1, 0x80,
                                     rng.randrange(0, 0x100))),
                   byte=rng.choice((0x00, 0x3F, LAYER_LIMIT, LAYER_LIMIT + 1, 0xFF,
                                    rng.randrange(0, 0x100))))


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"mask={case['mask_word']:#x} layer={signed(case['layer'])} "
            f"byte={case['table'][column_of(case) * ROW_BYTES + case['layer']]:#02x}")


def show(calls):
    """The recorded calls as one line."""
    return "[" + ", ".join("(" + ", ".join(f"{value:#x}" for value in call[1:]) + ")"
                           for call in calls) + "]"


def first_difference(found, wanted):
    """Where two byte images differ, as one clause."""
    position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), -1)
    return f"byte {position:#x}: got={found[position]:#02x} want={wanted[position]:#02x}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expected(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={show(got['calls'])} want={show(want['calls'])}"
        if want["registers"] is None:
            if not got["stopped"]:
                return f"{where} the run returned instead of ending on exit(-1)"
            continue
        if got["stopped"]:
            last = got["calls"][-1][1] if got["calls"] else 0
            return f"{where} the run ended on exit({last:#x}), the model returns"
        for name, wanted in want["registers"].items():
            if got["registers"][name] != wanted:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={wanted:#x}")
        if got["table"] != want["table"]:
            return f"{where} table: {first_difference(got['table'], want['table'])}"
        if got["window"] != want["window"]:
            return f"{where} window: {first_difference(got['window'], want['window'])}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} comp_layer_byte_test "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()