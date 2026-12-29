# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unique-row nolimit test at FUN_00575fa0 against a model of its disassembly.

Run: cd tools/emu && ./.venv/bin/python item_unique_row_nolimit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00575fa0

    00575fa0  PUSH ESI                       ; ECX an item, no stack word, one register saved
10→    00575fa1  MOV ESI,ECX                    ; ... and restored on the way out
    00575fa3  TEST ESI,ESI
    00575fa5  JZ 0x00575fe3                  ; a null item answers 0
    00575fa7  CMP dword ptr [ESI],0x4        ; its record type word has to be 4
    00575faa  JNZ 0x00575fe3
15→    00575fac  PUSH ESI
    00575fad  CALL 0x00627e70                ; `RET 0x4`: its quality word (items.md:19)
    00575fb2  CMP EAX,0x7                    ; quality 7 is unique (item-names.md:78)
    00575fb5  JNZ 0x00575fe3
    00575fb7  PUSH ESI
20→    00575fb8  CALL 0x00629da0                ; `RET 0x4`: its UniqueItems index (inventory.md:76)
    00575fbd  TEST EAX,EAX
    00575fbf  JL 0x00575fe3                  ; a negative index answers 0
    00575fc1  PUSH ESI
    00575fc2  CALL 0x00629da0                ; the same call again, and its answer goes to ECX
25→    00575fc7  MOV ECX,EAX
    00575fc9  CALL 0x00483470                ; `unique_items_row`: a plain `RET`, no word of its own
    00575fce  TEST EAX,EAX
    00575fd0  JZ 0x00575fe3                  ; an index past the table's count answers 0
    00575fd2  MOV AL,byte ptr [EAX + 0x2c]   ; that row's flag byte ...
30→    00575fd5  AND AL,byte ptr [0x006ce270]   ; ... against the global mask (collision.md:3661)
    00575fdb  POP ESI                        ; its own ESI back ...
    00575fdc  NEG AL                         ; ... and a 1 for that masked byte being non-zero, else 0
    00575fde  SBB EAX,EAX
35→    00575fe0  NEG EAX
    00575fe2  RET                            ; plain: every push and call above is balanced
    00575fe3  XOR EAX,EAX
    00575fe5  POP ESI
    00575fe6  RET

(`Disasm 00575FA0..00575FF0`, `Disasm 00483470..00483610` and `Disasm 005796A0..00579730`, read on
2026-12-22. `FUN_00627e70` reads `[[item]+0x14]` and answers its first dword, or 2 for a rejected
call (items.md:19); `FUN_00629da0` type-checks `[item]==4` then answers `[[item]+0x14]+0x28`;
`FUN_00483470` is `unique_items_row`, `ECX*0x14c + [tables+0xc24]`, zero past `[tables+0xc28]`
(names.tsv:1065). drops.md:322 calls bit 2 of a row's `+0x2c` its nolimit, and this is the test the
sell handler `FUN_00579510` runs at 0x5796e6 with ECX from ESI. Nothing here is compared against d2d:
no counterpart in components/.)

The claim is that sequence: the three gates, the index read twice with only the first sign-checked,
the row lookup, then that one byte of the row's flag against the global mask as 1 or 0 — with ECX
left holding the index once the lookup has been reached and every word of the stack balanced by the
plain `RET`. Observables: the three callees' log (what each was handed), the whole stack window round
the entry point, seven registers and `ESP`. Fixed cases walk a null item, an item of another record
type, a unique whose row says nolimit, one without it, a non-unique quality, a negative index, an
index past the table and two flag/mask pairs. `--mutation-check` plants one defect at a time in the
model: `null_item_not_tested`, `type_test_dropped`, `quality_answer_ignored`,
`quality_compared_to_six`, `index_sign_test_dropped`, `first_index_call_dropped`,
`second_index_call_dropped`, `index_id_is_the_item`, `row_null_test_dropped`,
`row_byte_from_the_item`, `mask_not_applied`, `mask_is_a_constant`, `result_is_the_masked_byte`,
`result_always_one`, `esi_left_as_the_item`, `ecx_left_as_the_item`, `saved_register_slot_wrong` and
`esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x575FA0                          # ECX an item; a plain `RET` and one register saved
QUALITY_GETTER = 0x627E70                # `RET 0x4`: the item's quality word
ROW_INDEX = 0x629DA0                     # `RET 0x4`: the item's UniqueItems index
UNIQUE_ROW = 0x483470                    # a plain `RET`: its row block, or zero past the table
ITEM_TYPE_OFF = 0x0                      # inside the item: its record type word ...
ITEM_FLAG_OFF = 0x2C                     # ... and a byte at +0x2c these cases plant of their own
ROW_FLAG_OFF = 0x2C                      # inside a UniqueItems row: its flag byte (drops.md:322)
MASK_ADDR = 0x6CE270                     # the global mask, bit 2 there (collision.md:3661)
QUALITY_UNIQUE = 7                       # item-names.md:78's quality 7

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word and nothing else
ESP_AFTER_RET = ENTRY_ESP + 4            # its own plain `RET` lifts that off
STACK_DEPTH = 0x20                       # a window either side: no push goes three words deep
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

ITEM = emu.HEAP + 0x140000               # the item block and the row block these cases plant
ROW = emu.HEAP + 0x150000
ITEM_SIZE = 0x80
ROW_SIZE = 0x60
NULL_FLAG_BYTE = 0x3C                    # what a null row's flag byte reads as once mapped


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as the signed index the code tests."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers its caller leaves behind; ECX is the item and the rest are filler."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(0x0F00CA00 + low), "ebx": mask(0x2B000000 + low), "ecx": mask(case["item"]),
            "edx": mask(0x55000000 + low), "esi": mask(0x67000000 + low),
            "edi": mask(0x11000000 + low), "ebp": mask(0x7FFE0000 + low)}


def item_image(case):
    """The item block: pattern with its record type word and its flag byte over them."""
    image = bytearray(pattern(ITEM_SIZE, mask(case["seed"] + ITEM)))
    image[ITEM_TYPE_OFF: ITEM_TYPE_OFF + 4] = dword(mask(case["item_type"]))
    image[ITEM_FLAG_OFF] = mask(case["item_flag"]) & 0xFF
    return bytes(image)


def row_image(case):
    """The UniqueItems row: pattern with its flag byte over them."""
    image = bytearray(pattern(ROW_SIZE, mask(case["seed"] + ROW)))
    image[ROW_FLAG_OFF] = mask(case["row_flag"]) & 0xFF
    return bytes(image)


def null_image():
    """What address 0 reads as once it is mapped: pattern with a real type word and its own flag."""
    image = bytearray(pattern(0x100, 0x5A))
    image[ITEM_TYPE_OFF: ITEM_TYPE_OFF + 4] = dword(4)
    image[ROW_FLAG_OFF] = NULL_FLAG_BYTE
    return bytes(image)


def flag_byte(address, case):
    """The byte at that address in whichever block this case plants there."""
    if address == ROW:
        return row_image(case)[ROW_FLAG_OFF]
    if address == ITEM:
        return item_image(case)[ITEM_FLAG_OFF]
    if address == 0:
        return NULL_FLAG_BYTE
    raise ValueError(f"no block planted at {address:#x}")


def mask_byte(case, mutation=None):
    """The global's byte this case writes; a mutant answers one constant for all of them."""
    return 0xFF if mutation == "mask_is_a_constant" else mask(case["mask"]) & 0xFF


def stops_at(case, mutation=None):
    """The gate that stops this case: `null`, `type`, `quality` or `sign`, and None past them all."""
    item = mask(incoming_of(case)["ecx"])
    if item == 0 and mutation != "null_item_not_tested":
        return "null"
    if mask(case["item_type"]) != 4 and mutation != "type_test_dropped":
        return "type"
    compared_to = 6 if mutation == "quality_compared_to_six" else QUALITY_UNIQUE
    if mutation != "quality_answer_ignored" and mask(case["quality"]) != compared_to:
        return "quality"
    if mutation != "index_sign_test_dropped" and signed(mask(case["index"])) < 0:
        return "sign"
    return None


def calls_of(case, mutation=None):
    """That log: the three callees in order, each with the item or index it was handed."""
    item = mask(incoming_of(case)["ecx"])
    stop = stops_at(case, mutation)
    if stop is None:
        index = mask(item) if mutation == "index_id_is_the_item" else mask(case["index"])
        calls = [("quality", (item,)), ("index", (item,)), ("index", (item,)), ("row", (index,))]
    elif stop == "sign":
        calls = [("quality", (item,)), ("index", (item,))]
    elif stop == "quality":
        calls = [("quality", (item,))]
    else:                                     # the null and type gates reach no callee at all
        calls = []
    dropped = {"first_index_call_dropped": 1, "second_index_call_dropped": 3}.get(mutation)
    return tuple(call for position, call in enumerate(calls, start=1) if position != dropped)


def result_of(case, mutation=None):
    """What it answers: the row's flag byte against the global mask as 1 or 0."""
    stop = stops_at(case, mutation)
    if stop is not None:
        return 1 if mutation == "result_always_one" else 0
    if case["row_null"] and mutation != "row_null_test_dropped":
        return 1 if mutation == "result_always_one" else 0
    row = ROW if not case["row_null"] else 0
    address = ITEM if mutation == "row_byte_from_the_item" else row
    flag = mask(flag_byte(address, case)) & 0xFF
    if mutation == "mask_not_applied":
        return 1 if flag else 0
    masked = flag & mask_byte(case, mutation)
    if mutation == "result_is_the_masked_byte":
        return masked
    return 1 if (mutation == "result_always_one" or masked) else 0


def write(image, address, word):
    """One word of that planted stack at that address."""
    offset = address - (ENTRY_ESP - STACK_DEPTH)
    image[offset: offset + 4] = dword(word)


def plant_image(case):
    """The stack as this case plants it: pattern with the harness's return word in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    write(image, ENTRY_ESP, emu.RET_MAGIC)
    return image


def expected_stack(case, mutation=None):
    """The stack after the call: pattern with its saved register and every call's words over it."""
    image = bytearray(plant_image(case))
    item = mask(incoming_of(case)["ecx"])
    slot = 4 if mutation != "saved_register_slot_wrong" else 8
    write(image, ENTRY_ESP - slot, incoming_of(case)["esi"])      # the register it pushes at entry
    reads = 0
    for name, _ in calls_of(case, mutation):
        if name == "row":
            # that lookup is handed ECX, so nothing of its own goes down: its word is the return address
            write(image, ENTRY_ESP - 8, mask(FUNC + 0x2E))
            continue
        offset = 0x12 if name == "quality" else (0x1D, 0x27)[reads]
        reads += 1 if name == "index" else 0
        write(image, ENTRY_ESP - 8, item)                         # the pushed argument ...
        write(image, ENTRY_ESP - 0xC, mask(FUNC + offset))        # ... and this call's return address
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX, and ECX the index once the lookup is reached."""
    outgoing = dict(incoming_of(case))
    outgoing["eax"] = result_of(case, mutation)
    if stops_at(case, mutation) is None:                          # `MOV ECX,EAX` has run by then
        outgoing["ecx"] = mask(case["index"])                     # ... so ECX holds the row's index
    if mutation == "ecx_left_as_the_item":
        outgoing["ecx"] = mask(incoming_of(case)["ecx"])
    if mutation == "esi_left_as_the_item":
        outgoing["esi"] = mask(incoming_of(case)["ecx"])          # the item it moved into ESI at entry
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    return {"calls": calls_of(case, mutation), "stack": expected_stack(case, mutation),
            "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("null_item_not_tested", "type_test_dropped", "quality_answer_ignored",
             "quality_compared_to_six", "index_sign_test_dropped", "first_index_call_dropped",
             "second_index_call_dropped", "index_id_is_the_item", "row_null_test_dropped",
             "row_byte_from_the_item", "mask_not_applied", "mask_is_a_constant",
             "result_is_the_masked_byte", "result_always_one", "esi_left_as_the_item",
             "ecx_left_as_the_item", "saved_register_slot_wrong", "esp_off_by_four")


class Rig:
    """One emulator; the three callees hooked, address 0 mapped and every block replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.case = None
        self.calls = ()
        machine.hook(QUALITY_GETTER, lambda current: self.on_quality(current), 1)
        machine.hook(ROW_INDEX, lambda current: self.on_index(current), 1)
        machine.hook(UNIQUE_ROW, lambda current: self.on_row(current), 0)
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)
        machine.mu.mem_write(0, null_image())

    def on_quality(self, machine):
        """Log it with the item and answer this case's quality word."""
        self.log("quality", (mask(machine.arg(0)),))
        return mask(self.case["quality"])

    def on_index(self, machine):
        """The same answer both times; only the first is sign-checked by the code under test."""
        self.log("index", (mask(machine.arg(0)),))
        return mask(self.case["index"])

    def on_row(self, machine):
        """Its row block, or zero for an index past the table."""
        self.log("row", (mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX)),))
        return 0 if self.case["row_null"] else ROW

    def log(self, name, answer):
        self.calls += ((name, answer),)

    def plant(self, case):
        """This case's item, row, mask byte and stack."""
        machine = self.machine
        machine.mu.mem_write(ITEM, item_image(case))
        machine.mu.mem_write(ROW, row_image(case))
        machine.mu.mem_write(MASK_ADDR, dword(mask(case["mask"])))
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


def case_of(seed, item=None, item_type=4, quality=QUALITY_UNIQUE, index=5, row_flag=0x0C,
             mask_value=0x04, item_flag=0x00, row_null=False):
    """One item: its block, the three answers and the flag and mask bytes. `item` of None is that block."""
    return {"seed": seed, "item": ITEM if item is None else mask(item),
            "item_type": mask(item_type), "quality": mask(quality), "index": mask(index),
            "row_flag": row_flag & 0xFF, "mask": mask_value & 0xFF, "item_flag": item_flag & 0xFF,
            "row_null": row_null}


def fixed_cases():
    """A null item, another record type, a unique with the bit set, one without it, three gate cases."""
    return (case_of(1, item=0, index=9), case_of(2, item_type=3), case_of(3, row_flag=0x0C,
            mask_value=0x04), case_of(4, quality=6, row_flag=0xFF, mask_value=0xFF),
            case_of(5, index=-3, row_flag=0x80, mask_value=0xFF), case_of(6, index=700,
            row_null=True, mask_value=0xFF), case_of(7, index=9, row_flag=0x81, mask_value=0x02),
            case_of(8, index=3, row_flag=0xFF, mask_value=0xFF, item_flag=0x00))


def random_case(rng):
    """Any item type, any quality, a signed index and either flag byte pair."""
    return case_of(rng.getrandbits(24), item_type=rng.choice((0, 3, 4, 4, 5)),
                   quality=rng.choice((2, 4, 5, 6, 7, 7, 8)), index=rng.randrange(-8, 900),
                   row_flag=rng.getrandbits(8), mask_value=rng.getrandbits(8),
                   item_flag=rng.getrandbits(8), row_null=rng.randrange(0, 8) == 0)


def describe_case(case):
    """One line naming the case's own inputs."""
    where = "null" if case["item"] == 0 else f"{case['item']:#x}"
    return (f"item={where} type={case['item_type']} quality={case['quality']} "
            f"index={signed(case['index'])} row null={case['row_null']} flags="
            f"{case['row_flag']:#02x}/{case['item_flag']:#02x} mask={case['mask']:#02x}")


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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} item_unique_row_nolimit "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()