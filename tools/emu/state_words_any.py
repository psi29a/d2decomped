# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's state-word test at FUN_00639f20 against a model of it.

Run: cd tools/emu && ./.venv/bin/python state_words_any.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00639f20

    00639f20  PUSH EBP                       ; a frame, so [EBP+8] reads the one stack word
    00639f21  MOV EBP,ESP
    00639f23  MOV EAX,dword ptr [EBP + 0x8]  ; that word, a unit ...
    00639f26  PUSH ESI                       ; ... saved on the way ...
    00639f27  PUSH EAX                       ; ... and pushed to FUN_00625be0 ...
    00639f28  CALL 0x00625be0                ; ... the second state bitmap's base
    00639f2d  MOV ESI,EAX
    00639f2f  TEST ESI,ESI                   ; and no base answers nothing at all
    00639f31  JZ 0x00639f5e
    00639f33  MOV EDX,dword ptr [0x00744304] ; the data tables ...
    00639f39  MOV EAX,dword ptr [EDX + 0xc4] ; ... and their state count (names.tsv:3542)
    00639f3f  ADD EAX,0x1f                   ; whole dwords of 32 states ...
    00639f42  CDQ                            ; ... plus 31 more when that sum is negative ...
    00639f43  AND EDX,0x1f                   ; ... the five low bits of that sign word
    00639f46  ADD EAX,EDX
    00639f48  SAR EAX,0x5                    ; and a signed shift: whole dwords it covers
    00639f4b  XOR ECX,ECX                    ; then that many dwords of the base are walked
    00639f4d  TEST EAX,EAX
    00639f4f  JLE 0x00639f5e                 ; none to walk answers nothing either
    00639f51  CMP dword ptr [ESI + ECX*0x4],0x0   ; a word set ...
    00639f55  JNZ 0x00639f65                 ; ... answers 1 there, with that index in ECX
    00639f57  ADD ECX,0x1
    00639f5a  CMP ECX,EAX
    00639f5c  JL 0x00639f51
    00639f5e  XOR EAX,EAX                    ; none of them set answers 0, and with no base too
    00639f60  POP ESI                        ; the saved register comes back ...
    00639f61  POP EBP
    00639f62  RET 0x4                        ; ... and so does its own argument

(`Disasm 00639F20..00639F78` and `Disasm 00625BE0..00625C60`, read on 2026-12-22. The accessor at
0x625be0 answers 0 for a null unit, for one without the stat block at +0x5c or without that block's
+0x10 bit 0x80000000, and otherwise `[[stat]+0x58] + 4*((count + 31 + sign*31) >> 5)` for the same
count at `[0x744304]+0xc4`; names.tsv:3542 and :3545 read that accessor, and it runs here for real on
the blocks each case plants. `XrefsTo 00639f20` on that date lists two call sites: 0x58094b in
FUN_00580860 and 0x59838b in FUN_00598220, the pair unnamed-frontier.md:422 calls "and one more".)

The claim is that the answer is 1 when any of those dwords is set and 0 when none is, that no base
answers 0 without reading anything, and that ECX keeps the index it stopped at: the count itself when
none was set, and on the three paths with no base whatever the accessor left there (that unit's own
null stat word for one without a stat block, its stat block for one without the flag, untouched for a
null unit). EDX keeps the sign word `CDQ` left on the base path and comes in as it went on the other
three, where nothing loads it. `ESP` comes back +8 past this call's entry (`RET 0x4` over its own
argument). Observables: the
answer, seven registers, `ESP`, the region and page bytes left as they were planted, and a window
around this call's entry holding the two saved registers, the unit word it pushes, the return address
that call left and the accessor's own frame word. Fixed cases walk counts of 0, one, 32, 33, 40, -33
and -64, words set in the first, a middle and the last dword walked, words past the count, a unit
without its stat block, one without that flag and a null unit whose page holds words. `--mutation-check` plants one defect at a time in the model: `first_word_only`,
`index_starts_at_one`, `groups_minus_one`, `groups_plus_one`, `stride_eight_bytes`,
`count_offset_wrong`, `rounding_floor`, `rounding_off_by_one`, `sign_correction_always`,
`shift_logical`, `answer_inverted`, `answer_always_one`, `null_base_scanned`, `ecx_left_at_incoming`,
`edx_cleared`, `esi_clobbered`, `ebp_not_restored`, `esp_off_by_four` and
`entry_words_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)



import emu

FUNC = 0x639F20                          # one stack word, a unit; no registers of its own matter
TABLES_POINTER = 0x744304                # the data tables this function and its accessor read
STATE_COUNT_OFFSET = 0xC4                # their state count
STATE_DECOY_OFFSET = 0xC8                # the neighbour a wrong offset would read
UNIT_STAT_OFFSET = 0x5C                  # the unit's stat block
STAT_FLAG_OFFSET = 0x10                  # its bit 0x80000000 marks the second bitmap
STAT_FLAG_BIT = 0x80000000
STAT_BASE_OFFSET = 0x58                  # and that bitmap's own base word
REGION_WORDS = 64                        # dwords each case plants for the base to point at
FILL_WORD = 0x4D4D4D4D                   # a word past what it plants: nonzero, so a long walk shows
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
BLOCK_SIZE = 0x300                       # one block holds the unit, its stat and that region
UNIT_OFFSET = 0x0                        # where in it the unit sits
STAT_OFFSET = 0x100                      # and the stat block
REGION_OFFSET = 0x180                    # the region's own start; the base word points inside it
NULL_BLOCK = 0x0                         # a null unit reads its own page, mapped for that case
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # this call's return word and its one argument
ESP_AFTER_RET = ENTRY_ESP + 8            # its `RET 0x4` lifts the return word and that argument
STACK_DEPTH = 0x18                       # a window around the entry: five words of that frame below
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as the count this function shifts."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def incoming_of(case):
    """The registers its caller leaves behind; nothing here but the stack word matters."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed),
            "ecx": mask(0x3C000000 + seed), "edx": mask(0x55000000 + seed),
            "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def groups_of(count, mutation=None):
    """How many dwords of states that count covers; each mutant bends the rounding."""
    addend = 0x20 if mutation == "rounding_off_by_one" else (0 if mutation == "rounding_floor" else 0x1F)
    total = signed(mask(count)) + addend                  # what EAX holds after that ADD
    correction = 0x1F if (mutation == "sign_correction_always" or total < 0) else 0
    value = mask(total + correction)
    return value >> 5 if mutation == "shift_logical" else signed(value) >> 5


def sign_word(count):
    """The EDX that function leaves: the sign of count + 31, masked to five bits."""
    return 0x1F if signed(mask(count + 0x1F)) < 0 else 0


def base_of(case):
    """What its accessor answers for that unit: the region's own start, or nothing."""
    return 0 if (case["no_stat"] or case["no_flag"] or case["unit"] == 0) else case["region_start"]


def ecx_after_access(case):
    """ECX it leaves when there is no base: untouched, that unit's null stat word, or its block."""
    if case["unit"] == 0:
        return incoming_of(case)["ecx"]                        # a null unit reads nothing at all
    if case["no_stat"]:
        return 0                                               # that unit's own null +0x5c word
    return case["block"] + STAT_OFFSET                          # the block it loaded and rejected


def word_at(region, index):
    """One dword of that region; past what it plants lies a nonzero word."""
    return region[index] if 0 <= index < len(region) else FILL_WORD


def walk(case, groups, mutation=None):
    """(the answer, the index it stops at) over those dwords; each mutant bends the walk."""
    region = case["page"] if base_of(case) == 0 else case["region"]
    stride = 2 if mutation == "stride_eight_bytes" else 1
    first = 1 if mutation == "index_starts_at_one" else 0
    limit = max(0, groups)
    if mutation == "groups_minus_one":
        limit = max(0, groups - 1)
    elif mutation == "groups_plus_one":
        limit = max(0, groups + 1)
    for index in range(max(0, first), limit, stride):
        word = word_at(region, index)
        if word and (mutation != "first_word_only" or index == 0):
            return (1, index)
    return (answer_default(mutation), limit)


def answer_default(mutation=None):
    """The answer when no word of that walk was set."""
    return 1 if mutation == "answer_always_one" else 0


def outcome_of(case, mutation=None):
    """(the answer, ECX, EDX) a run should leave: the accessor's base first."""
    incoming = incoming_of(case)
    if base_of(case) == 0 and mutation != "null_base_scanned":
        return (0, ecx_after_access(case), incoming["edx"])   # it never loads either register
    count = case["decoy_count"] if mutation == "count_offset_wrong" else case["count"]
    groups = groups_of(count, mutation)
    if groups <= 0:
        return (answer_default(mutation), 0, sign_word(count))
    answer, index = walk(case, groups, mutation)
    if mutation == "answer_inverted":
        answer = 1 - answer
    return (answer, index, sign_word(count))


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX and the walk's own ECX and EDX."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    answer, ecx, edx = outcome_of(case, mutation)
    outgoing["eax"] = answer
    if mutation == "ecx_left_at_incoming":
        ecx = incoming_of(case)["ecx"]
    outgoing["ecx"] = mask(ecx)
    if mutation == "edx_cleared":
        edx = 0
    outgoing["edx"] = mask(edx)
    if mutation == "esi_clobbered":
        outgoing["esi"] = base_of(case)                           # the base it held while walking
    if mutation == "ebp_not_restored":
        outgoing["ebp"] = 0                                       # its frame word stays where it fell
    return outgoing


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern and the words that frame leaves."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_words_unmodelled":
        return bytes(image)
    put(image, STACK_DEPTH - 4, dword(incoming_of(case)["ebp"]))   # its own saved frame word
    put(image, STACK_DEPTH - 8, dword(incoming_of(case)["esi"]))   # then the register it saves
    put(image, STACK_DEPTH - 0xC, dword(mask(case["unit"])))       # the unit word it pushes
    put(image, STACK_DEPTH - 0x10, dword(FUNC + 0xD))              # what its CALL to 0x625be0 left
    put(image, STACK_DEPTH - 0x14, dword(ENTRY_ESP - 4))           # that accessor's frame word
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))                  # this call's return word ...
    put(image, STACK_DEPTH + 4, dword(mask(case["unit"])))         # ... and its argument above it
    return bytes(image)


MUTATIONS = ("first_word_only", "index_starts_at_one", "groups_minus_one", "groups_plus_one",
             "stride_eight_bytes", "count_offset_wrong", "rounding_floor", "rounding_off_by_one",
             "sign_correction_always", "shift_logical", "answer_inverted", "answer_always_one",
             "null_base_scanned", "ecx_left_at_incoming", "edx_cleared", "esi_clobbered",
             "ebp_not_restored", "esp_off_by_four", "entry_words_unmodelled")


class Rig:
    """One emulator; each case plants its unit, its stat block, that region and the tables."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.mu.mem_map(NULL_BLOCK, 0x1000, UC_PROT_ALL)   # a null unit reads its own page

    def plant(self, case):
        """That block, the tables and the pattern around this call's entry."""
        machine = self.machine
        block = bytearray(pattern(BLOCK_SIZE, mask(case["seed"])))
        put(block, UNIT_STAT_OFFSET, dword(0 if case["no_stat"] else case["block"] + STAT_OFFSET))
        flag = 0 if case["no_flag"] else STAT_FLAG_BIT
        put(block, STAT_OFFSET + STAT_FLAG_OFFSET, dword(flag))
        put(block, STAT_OFFSET + STAT_BASE_OFFSET,
            dword(case["block"] + REGION_OFFSET - 4 * case["groups"]))
        machine.mu.mem_write(case["block"], bytes(block))
        region = bytearray(REGION_WORDS * 4)
        for index, word in enumerate(case["region"]):
            put(region, index * 4, dword(word))
        machine.mu.mem_write(case["block"] + REGION_OFFSET, bytes(region))
        page = bytearray(REGION_WORDS * 4)
        for index, word in enumerate(case["page"]):
            put(page, index * 4, dword(word))
        machine.mu.mem_write(NULL_BLOCK, bytes(page))
        tables = bytearray(0x100)
        put(tables, STATE_COUNT_OFFSET, dword(mask(case["count"])))
        put(tables, STATE_DECOY_OFFSET, dword(mask(case["decoy_count"])))
        machine.mu.mem_write(case["tables"], bytes(tables))
        machine.w32(TABLES_POINTER, case["tables"])
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, mask(case["unit"]), limit=CALL_LIMIT,
                     regs={name: incoming[name] for name in REGISTERS})
        return {"registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "region": bytes(mu.mem_read(case["block"] + REGION_OFFSET, REGION_WORDS * 4)),
                "page": bytes(mu.mem_read(NULL_BLOCK, REGION_WORDS * 4)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, count=5, set_words=(), past=False, null_unit=False, no_stat=False,
           no_flag=False, decoy_count=None):
    """One call: that state count, those words set in the region and a unit that has that flag."""
    base_word = emu.HEAP + 0x400000 + (mask(seed) % 128) * BLOCK_SIZE
    tables = emu.HEAP + 0x1000000 + (mask(seed) % 64) * 0x100
    groups = groups_of(count)
    region = [0] * REGION_WORDS                                    # words nobody set are zero
    for index in set_words:
        region[index] = mask(index + 1) * 7
    if past and groups >= 0:
        region[min(REGION_WORDS - 1, groups)] = mask(0x5A5A0000 + seed)
    return {"seed": mask(seed), "count": mask(count), "unit": NULL_BLOCK if null_unit else base_word,
            "block": base_word, "region_start": base_word + REGION_OFFSET, "tables": tables,
            "no_stat": no_stat, "no_flag": no_flag, "groups": groups,
            "decoy_count": mask(count + 0x11) if decoy_count is None else mask(decoy_count),
            "region": region, "page": [FILL_WORD] * REGION_WORDS}


def fixed_cases():
    """Counts of 0, one, 32, 33, 40 and two negative ones, words in each position and the flags."""
    return (case_of(1, count=5),
            case_of(2, count=5, set_words=(3,)),
            case_of(3, count=1, past=True),
            case_of(4, count=32, past=True),
            case_of(5, count=33, set_words=(1,)),
            case_of(6, count=40, set_words=(0,)),
            case_of(7, count=40, set_words=(1,), past=True),
            case_of(8, count=-33, past=True),
            case_of(9, count=-64, past=True),
            case_of(10, count=0, set_words=tuple(range(4))),
            case_of(11, null_unit=True, set_words=(0, 1)),
            case_of(12, no_stat=True, set_words=(0, 1)),
            case_of(13, no_flag=True, set_words=(0, 1)))


def random_case(rng):
    """Any count around zero and any words set in the region."""
    count = rng.choice((0, 1, 2, 31, 32, 33, 63, 64, -1, -33, rng.randrange(-64, 128)))
    return case_of(rng.getrandbits(24), count=count,
                   set_words=tuple(rng.sample(range(REGION_WORDS), rng.randrange(0, 5))),
                   past=rng.randrange(2) == 0, null_unit=rng.randrange(8) == 0,
                   no_stat=rng.randrange(10) == 0, no_flag=rng.randrange(10) == 0,
                   decoy_count=rng.choice((0, 1, 5, rng.randrange(0, 200))))


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"count={signed(case['count'])} unit={'null' if case['unit'] == 0 else 'set'} "
            f"no_stat={case['no_stat']} no_flag={case['no_flag']} decoy={signed(case['decoy_count'])}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = registers_of(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        wanted_window = expected_window(case, mutation)
        if got["window"] != wanted_window:
            found = got["window"]
            position = next((offset for offset in range(len(wanted_window))
                             if found[offset] != wanted_window[offset]), -1)
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={wanted_window[position]:#02x}")
        for name, expected_register in want.items():
            if got["registers"][name] != expected_register:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={expected_register:#x}")
        for image_name, words in (("region", case["region"]), ("page", case["page"])):
            planted = bytearray(REGION_WORDS * 4)
            for index, word in enumerate(words):
                put(planted, index * 4, dword(word))
            if got[image_name] != bytes(planted):
                return f"{where} the {image_name} changed under the walk"
        wanted_esp = ENTRY_ESP + 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET
        if got["esp"] != wanted_esp:
            return f"{where} esp: got={got['esp']:#x} want={wanted_esp:#x}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} state_words_any "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()