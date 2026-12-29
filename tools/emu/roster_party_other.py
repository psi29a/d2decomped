# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster party test at FUN_0047a2c0 against a model of its disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_party_other.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0047a2c0

    0047a2c0  TEST ECX,ECX                   ; ECX a roster unit or null, no stack word
    0047a2c2  PUSH ESI                       ; ... and two registers saved
10→    0047a2c3  MOV ESI,dword ptr [0x007bb5c0] ; the roster list head (party.md's roster rows)
    0047a2c9  PUSH EDI
    0047a2ca  JNZ 0x0047a2d1                 ; a null unit is compared as id -1 ...
    0047a2cc  OR EDI,0xffffffff              ; ... otherwise its own id at +0xc
    0047a2cf  JMP 0x0047a2d4
15→    0047a2d1  MOV EDI,dword ptr [ECX + 0xc]
    0047a2d4  CALL 0x00465400                ; a plain `RET`: the unit's party word, 0xffff without one
    0047a2d9  MOVZX EAX,AX                   ; ... and only its low word is kept
    0047a2dc  CMP AX,0xffff
    0047a2e0  JZ 0x0047a2fb                  ; that answers 0 with no walk at all
20→    0047a2e2  TEST ESI,ESI
    0047a2e4  JZ 0x0047a2fb                  ; an empty list answers 0
10→    0047a2e6  CMP word ptr [ESI + 0x22],AX   ; a record of that party ...
    0047a2ea  JNZ 0x0047a2f1
    0047a2ec  CMP dword ptr [ESI + 0x10],EDI ; ... whose id is not this unit's is somebody else
    0047a2ef  JNZ 0x0047a300                 ; ... so that answers 1
25→    0047a2f1  MOV ESI,dword ptr [ESI + 0x80] ; the next record, and the walk ends at null
    0047a2f7  TEST ESI,ESI
    0047a2f9  JNZ 0x0047a2e6
    0047a2fb  POP EDI                        ; both registers back ...
30→    0047a2fc  XOR EAX,EAX                    ; ... and 0 for nobody else in that party
    0047a2fe  POP ESI
    0047a2ff  RET                            ; plain: those two pushes are the only words it moves
15→    0047a300  POP EDI
    0047a301  MOV EAX,0x1
    0047a306  POP ESI
    0047a307  RET

(`Disasm 0047A2C0..0047A310` and `Disasm 00465400..004654C0`, read on 2026-12-22; the function after
it starts at 0x47a310. `FUN_00465400` answers 0xffff for a null unit and for one whose first dword is
0, else tail-jumps to `FUN_00479c00`, and every entry it owns returns plainly, so it is hooked with no
stack word. party.md:454 lists this row and names its caller `FUN_00493340`; its neighbouring rows call
`DAT_007bb5c0` the roster list and `DAT_007bb5c4` another one, which is why the cases leave a different
head in that neighbour. Nothing here is compared against d2d: no counterpart in components/.)

The claim is that test: the two registers it saves, the id of -1 for a null unit, the party word
truncated to 0xffff and refused there, the walk over `+0x80` comparing `+0x22` as a word and `+0x10`
against that id, and both registers coming back — with nothing else stored. Observables: the party
getter's log (what it was handed), the whole stack window round the entry point, seven registers and
`ESP`. Fixed cases walk a null unit beside another record, a unit alone in its party, two records of
that party where only the second is somebody else, a 0xffff answer over such a record, an empty list,
a party whose high word is set and a record whose id is the decoy word below the unit's.
`--mutation-check` plants one defect at a time in the model: `null_unit_id_not_minus_one`,
`party_never_compared`, `id_test_dropped`, `record_party_offset_wrong`, `record_id_offset_wrong`,
`unit_id_offset_wrong`, `next_record_offset_wrong`, `chain_stops_at_the_first_record`,
`head_null_test_dropped`, `list_head_is_its_neighbour`, `party_not_masked_to_a_word`,
`party_zero_answer_continues`, `party_answer_is_a_constant`, `esi_not_restored`,
`edi_left_as_the_id`, `push_order_swapped` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x47A2C0                          # ECX a roster unit or null; two registers saved, `RET` plain
PARTY_OF_UNIT = 0x465400                 # a plain `RET`: the unit's party word, 0xffff without one
LIST_HEAD_ADDR = 0x7BB5C0                # the roster list head (party.md's roster rows)
LIST_NEIGHBOUR_ADDR = 0x7BB5C4           # another list: these cases leave a null head in it
UNIT_ID_OFF = 0xC                        # inside the unit: the id its records are compared against
RECORD_PARTY_OFF = 0x22                  # inside a record: its party word ...
RECORD_ID_OFF = 0x10                     # ... its id at +0x10 and its next record at +0x80
RECORD_NEXT_OFF = 0x80
NO_PARTY = 0xFFFF                        # the answer that refuses the walk, and a record's own "none"
NONE_ID = 0xFFFFFFFF                     # what a null unit's id is compared as
DECOY_ID = 0x700                         # the word these cases plant below the unit's id

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word and nothing else
ESP_AFTER_RET = ENTRY_ESP + 4            # its own plain `RET` lifts that off
STACK_DEPTH = 0x20                       # a window either side: two pushes and one call go down here
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

UNIT = emu.HEAP + 0x140000               # the unit block, the roster records and address 0's block
RECORDS = emu.HEAP + 0x160000
UNIT_SIZE = 0x80
RECORD_SIZE = 0x100
RECORD_COUNT = 3
NULL_ID = 0x5A5A5A5C                     # the id address 0 reads as, so a dropped null test shows


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def word(value):
    return (value & 0xFFFF).to_bytes(2, "little")


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers its caller leaves behind; ECX is the unit and the rest are filler."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(0x0F00CA00 + low), "ebx": mask(0x2B000000 + low), "ecx": mask(case["unit"]),
            "edx": mask(0x55000000 + low), "esi": mask(0x67000000 + low),
            "edi": mask(0x11000000 + low), "ebp": mask(0x7FFE0000 + low)}


def unit_image(case):
    """The unit block: pattern with its id at +0xc and that decoy word below the next field."""
    image = bytearray(pattern(UNIT_SIZE, mask(case["seed"] + UNIT)))
    image[UNIT_ID_OFF: UNIT_ID_OFF + 4] = dword(mask(case["unit_id"]))
    image[UNIT_ID_OFF + 4: UNIT_ID_OFF + 8] = dword(DECOY_ID)
    return bytes(image)


def null_image(party):
    """What address 0 reads as once it is mapped: this party over it and an id of its own."""
    image = bytearray(pattern(0x100, 0x3C))
    image[UNIT_ID_OFF: UNIT_ID_OFF + 4] = dword(NULL_ID)
    image[RECORD_PARTY_OFF: RECORD_PARTY_OFF + 2] = word(party)
    return bytes(image)


def records_image(case):
    """The record region as this case plants it: pattern with each record's fields and links over."""
    image = bytearray(pattern(RECORD_SIZE * RECORD_COUNT, mask(case["seed"] + RECORDS)))
    for index, record in enumerate(case["records"]):
        base = index * RECORD_SIZE
        following = RECORDS + (index + 1) * RECORD_SIZE if index + 1 < len(case["records"]) else 0
        image[base + RECORD_ID_OFF: base + RECORD_ID_OFF + 4] = dword(mask(record[0]))
        image[base + RECORD_PARTY_OFF: base + RECORD_PARTY_OFF + 2] = word(record[1])
        image[base + RECORD_NEXT_OFF: base + RECORD_NEXT_OFF + 4] = dword(following)
    return bytes(image)


def block_of(address, case):
    """The planted block that address falls in: the unit's, the record region's or address 0's."""
    if UNIT <= address < UNIT + UNIT_SIZE:
        return unit_image(case), address - UNIT
    if RECORDS <= address < RECORDS + RECORD_SIZE * RECORD_COUNT:
        return records_image(case), address - RECORDS
    if 0 <= address < 0x100:
        return null_image(mask(case["party"])), address
    return None, 0


def data_word(address, case):
    """That .data word this case plants: one of the two list heads, and nothing else lives there."""
    if address == LIST_HEAD_ADDR:
        return RECORDS if case["records"] else 0
    if address == LIST_NEIGHBOUR_ADDR:
        return 0
    return None


def read(address, size, case):
    """Those bytes of whichever block holds the address, or zeros where no block is planted."""
    word_value = data_word(mask(address), case)
    if word_value is not None and size == 4:
        return mask(word_value)
    image, offset = block_of(address, case)
    if image is None or offset + size > len(image):
        return 0
    return int.from_bytes(image[offset: offset + size], "little")


def read_dword(address, case):
    """That dword of whichever block holds it."""
    return read(mask(address), 4, case)


def read_word(address, case):
    """That word of whichever block holds it."""
    return read(mask(address), 2, case)


def list_head(mutation=None):
    """The head of the roster list; a mutant takes the other list's word beside it."""
    return LIST_HEAD_ADDR + (4 if mutation == "list_head_is_its_neighbour" else 0)


def party_of(case, mutation=None):
    """The party word under test: its answer's low word, and mutants keep the whole dword or one value."""
    answer = mask(0xFFFE) if mutation == "party_answer_is_a_constant" else mask(case["party"])
    return answer if mutation == "party_not_masked_to_a_word" else answer & 0xFFFF


def unit_id_of(case, mutation=None):
    """The id another record's is compared against: -1 for a null unit unless one test is dropped."""
    if mask(incoming_of(case)["ecx"]) == 0:
        if mutation == "null_unit_id_not_minus_one":
            return read_dword(UNIT_ID_OFF, case)              # what `[ECX+0xc]` reads with ECX null
        return NONE_ID
    offset = UNIT_ID_OFF + (4 if mutation == "unit_id_offset_wrong" else 0)
    return read_dword(UNIT + offset, case)


def next_record(record, case, mutation=None):
    """The record after that one: null where the list ends, and a mutant reads another word."""
    offset = RECORD_NEXT_OFF if mutation != "next_record_offset_wrong" else 0x7C
    following = read_dword(record + offset, case)
    return following if block_of(following, case)[0] is not None else 0


def walk(case, mutation=None):
    """1 when a record shares the party under test and its id is another unit's."""
    party = party_of(case, mutation)
    continues = mutation == "party_zero_answer_continues" or party != NO_PARTY
    record = read_dword(list_head(mutation), case)
    # a dropped empty-list test walks the null head as if it were a record, reading address 0's block
    walked_null = mutation == "head_null_test_dropped"
    while continues and (record or walked_null):
        party_field = RECORD_PARTY_OFF + (2 if mutation == "record_party_offset_wrong" else 0)
        id_field = RECORD_ID_OFF + (4 if mutation == "record_id_offset_wrong" else 0)
        shares = True if mutation == "party_never_compared" else read_word(record + party_field, case) == party
        if shares and (True if mutation == "id_test_dropped"
                       else read_dword(record + id_field, case) != unit_id_of(case, mutation)):
            return 1
        if mutation == "chain_stops_at_the_first_record":
            break
        record = next_record(record, case, mutation)
        walked_null = False
    return 0


def result_of(case, mutation=None):
    """What it answers for that case."""
    party = party_of(case, mutation)
    head = read_dword(list_head(mutation), case)
    if party == NO_PARTY and mutation != "party_zero_answer_continues":
        return 0
    if not head and mutation != "head_null_test_dropped":
        return 0
    return walk(case, mutation)


def write(image, address, value):
    """One word of that planted stack at that address."""
    offset = address - (ENTRY_ESP - STACK_DEPTH)
    image[offset: offset + 4] = dword(value)


def plant_image(case):
    """The stack as this case plants it: pattern with the harness's return word in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    write(image, ENTRY_ESP, emu.RET_MAGIC)
    return image


def expected_stack(case, mutation=None):
    """The stack after the call: pattern with its two saved registers and that call's word over them."""
    image = bytearray(plant_image(case))
    incoming = incoming_of(case)
    first, second = ("esi", "edi") if mutation != "push_order_swapped" else ("edi", "esi")
    write(image, ENTRY_ESP - 4, incoming[first])                 # the register pushed first ...
    write(image, ENTRY_ESP - 8, incoming[second])                # ... then the second one ...
    write(image, ENTRY_ESP - 0xC, mask(FUNC + 0x19))             # ... and that call's return word
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX and every other one back as it came in."""
    outgoing = dict(incoming_of(case))
    outgoing["eax"] = result_of(case, mutation)
    if mutation == "esi_not_restored":
        outgoing["esi"] = read_dword(list_head(), case)          # the head it walked, not its own
    if mutation == "edi_left_as_the_id":
        outgoing["edi"] = unit_id_of(case, mutation)             # the id it compared with, never popped
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    return {"calls": (("party", (mask(incoming_of(case)["ecx"]),)),), "stack": expected_stack(case,
            mutation), "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("null_unit_id_not_minus_one", "party_never_compared", "id_test_dropped",
             "record_party_offset_wrong", "record_id_offset_wrong", "unit_id_offset_wrong",
             "next_record_offset_wrong", "chain_stops_at_the_first_record", "head_null_test_dropped",
             "list_head_is_its_neighbour", "party_not_masked_to_a_word", "party_zero_answer_continues",
             "party_answer_is_a_constant", "esi_not_restored", "edi_left_as_the_id",
             "push_order_swapped", "esp_off_by_four")


class Rig:
    """One emulator; the party getter hooked, address 0 mapped and every block replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.case = None
        self.calls = ()
        machine.hook(PARTY_OF_UNIT, lambda current: self.on_party(current), 0)
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)

    def on_party(self, machine):
        """Log the unit it was handed and answer this case's party word."""
        self.calls += (("party", (mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX)),)),)
        return mask(self.case["party"])

    def plant(self, case):
        """This case's unit, record region, list head and stack."""
        machine = self.machine
        machine.mu.mem_write(0, null_image(mask(case["party"])))
        machine.mu.mem_write(UNIT, unit_image(case))
        machine.mu.mem_write(RECORDS, records_image(case))
        machine.mu.mem_write(LIST_HEAD_ADDR, dword(RECORDS if case["records"] else 0))
        machine.mu.mem_write(LIST_NEIGHBOUR_ADDR, dword(0))      # the other list stands empty here
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, bytes(plant_image(case)))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.calls = ()
        self.plant(case)
        incoming = incoming_of(case)
        machine.call(FUNC, regs={name: incoming[name] for name in REGISTERS})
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


def case_of(seed, unit=UNIT, unit_id=0x101, party=7, records=()):
    """One call: the unit in ECX, the party's answer and the records the roster list holds."""
    return {"seed": seed, "unit": mask(unit), "unit_id": mask(unit_id), "party": mask(party),
            "records": tuple(records)}


def fixed_cases():
    """A null unit beside another record, one of its own party alone, two records of that party,"""
    """a 0xffff answer over such a record, an empty list, a high word set and a record of another party."""
    return (case_of(1, unit=0, records=((NULL_ID, 7),)),
            case_of(2, unit_id=0x202, records=((0x202, 7),)),
            case_of(3, unit_id=0x303, records=((0x303, 7), (0x404, 7))),
            case_of(4, party=NO_PARTY, records=((0x909, NO_PARTY),)),
            case_of(5, records=()),
            case_of(6, party=0x12340005, records=((9, 5),)),
            case_of(7, unit_id=0x404, records=((DECOY_ID, 7),)),
            case_of(8, records=((0x606, 0x808),)))


def random_case(rng):
    """Any unit or null, any party answer and up to three records of any id and party."""
    count = rng.randrange(0, RECORD_COUNT + 1)
    records = tuple((rng.getrandbits(32), rng.getrandbits(16)) for _ in range(count))
    return case_of(rng.getrandbits(24), unit=UNIT if rng.randrange(0, 8) else 0,
                   unit_id=rng.choice((0x77, 0x101, 0x202, DECOY_ID, rng.getrandbits(32))),
                   party=rng.choice((NO_PARTY, rng.getrandbits(16), rng.getrandbits(16),
                                     rng.getrandbits(32))), records=records)


def describe_case(case):
    """One line naming the case's own inputs."""
    where = "null" if case["unit"] == 0 else f"{case['unit']:#x}"
    return (f"unit={where} id={case['unit_id']:#x} party={case['party']:#x} records="
            f"{tuple((record[0] & 0xFFFF, record[1]) for record in case['records'])}")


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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} roster_party_other "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()