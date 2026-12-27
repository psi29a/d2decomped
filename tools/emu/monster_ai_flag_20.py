# SPDX-License-Identifier: GPL-3.0-or-later
r"""The monster AI flag word's bit 0x20, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python monster_ai_flag_20.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005dd250

FUN_005dd250 (`0x5dd250..0x5dd278`, 40 bytes, fastcall ECX unit, EDX flag, plain
`RET`) is the only caller of its kind: the teleport MonUMod init
`FUN_005a1600` calls it at `0x5a163e`. It resolves an AI-control block and
sets or clears bit 0x20 of the word at block +8:

- Resolve: ECX zero, `[ECX]` not 1 (not a monster unit), or `[ECX + 0x14]`
  zero (no data) leaves EAX at 0; otherwise EAX is
  `[[ECX + 0x14] + 0x28]` (the data's AI-control pointer).
- EDX non-zero: `OR word ptr [EAX + 8], 0x20`. EDX zero:
  `AND word ptr [EAX + 8], 0xffdf` (clears only bit 0x20).

There is no check on EAX itself: a failed resolve writes the word at
address 8 and faults. The oracle treats that fault as the claim for the
invalid-unit cases, checking the faulting instruction (`0x5dd26b` for the
OR, `0x5dd271` for the AND) and that EAX is zero, so the address is 8.

## The oracle

The function runs as game.exe wrote it, with no hooks. A valid case
allocates a unit, a data block and an AI block, plus a decoy AI block
pointed at by `data + 0x2c`, so a wrong AI offset shows in the wrong block.
The AI block starts as `0xa5` bytes with only the word at +8 set to the
case's value; afterwards every byte of both blocks is compared against the
model, which pins the word width, the offset and the untouched bytes.
Invalid cases expect the fault at address 8.

Fixed cases cover the set and clear paths, the bit already set or clear,
other bits preserved, EDX values 0, 1 and other non-zero values, and each
resolve failure (null unit, wrong type, null data, null AI pointer);
random cases re-roll the word and EDX.
`--mutation-check` plants defects in the model: `type_gate_dropped`,
`data_gate_dropped`, `ai_offset_wrong`, `flag_value_wrong`,
`clear_mask_wrong`, `edx_gate_inverted`, `null_unit_safe` and
`word_wide`.

No MPQs are read. `umod_stats.py` only hooked this function as a structural
stub; this oracle runs it.
"""
import argparse
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

FUNC = 0x5DD250                  # set or clear bit 0x20 of the AI flag word
UNIT_TYPE = 1                    # [unit] must be this, else the resolve fails
DATA_OFFSET = 0x14                # unit + 0x14: the data block
AI_OFFSET = 0x28                  # data + 0x28: the AI-control block
DECOY_OFFSET = 0x2C               # data + 0x2c: a decoy block the code must not touch
FLAG_OFFSET = 0x8                 # the flag word inside the AI block
FLAG_BIT = 0x20
BLOCK_SIZE = 0x40
FILLER = 0xA5
DECOY_FILLER = 0x5A
FAULT_EIP_SET = "005dd26b"       # the OR word ptr [EAX + 8] with EAX 0
FAULT_EIP_CLEAR = "005dd271"     # the AND word ptr [EAX + 8] with EAX 0


def _word(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _set_word(data, offset, value):
    struct.pack_into("<H", data, offset, value & 0xFFFF)


def expected(case, mutation=None):
    """What a case must do: (\"fault\", eip) or (\"ok\", ai_bytes, decoy_bytes)."""
    valid = case["unit"] != 0 and case["type"] == UNIT_TYPE and case["data"] and case["ai"]
    if mutation == "type_gate_dropped":
        valid = case["unit"] != 0 and case["data"] and case["ai"]
    if mutation == "data_gate_dropped":
        valid = case["unit"] != 0 and case["type"] == UNIT_TYPE and case["ai"]
    if mutation == "null_unit_safe":
        valid = True
    if not valid:
        return ("fault", FAULT_EIP_CLEAR if case["edx"] == 0 else FAULT_EIP_SET)
    setting = case["edx"] != 0
    if mutation == "edx_gate_inverted":
        setting = not setting
    data = bytearray([FILLER]) * BLOCK_SIZE
    _set_word(data, FLAG_OFFSET, case["word"])
    if setting:
        if mutation == "flag_value_wrong":
            value = _word(data, FLAG_OFFSET) | 0x10
        else:
            value = _word(data, FLAG_OFFSET) | FLAG_BIT
    elif mutation == "clear_mask_wrong":
        value = _word(data, FLAG_OFFSET) & 0xFFEF
    else:
        value = _word(data, FLAG_OFFSET) & ~FLAG_BIT
    _set_word(data, FLAG_OFFSET, value)
    if mutation == "word_wide":
        struct.pack_into("<I", data, FLAG_OFFSET, value & 0xFFFF)  # leaks into +0xa
    decoy = bytearray([DECOY_FILLER]) * BLOCK_SIZE
    _set_word(decoy, FLAG_OFFSET, 0x2222)
    if mutation == "ai_offset_wrong":
        data, decoy = decoy, data  # the model watches the decoy block instead
    return ("ok", bytes(data), bytes(decoy))


def fixed_cases():
    """One case per resolve failure and per set/clear shape."""
    def case(unit, kind, data, ai, edx, word):
        return {"unit": unit, "type": kind, "data": data, "ai": ai, "edx": edx, "word": word}

    return [
        case(1, 1, True, True, 1, 0x0000),                # set from clear
        case(1, 1, True, True, 1, 0x0020),                # set when already set
        case(1, 1, True, True, 1, 0xFFFF),                # set, other bits kept
        case(1, 1, True, True, 0, 0x0020),                # clear when set
        case(1, 1, True, True, 0, 0x0000),                # clear when already clear
        case(1, 1, True, True, 0, 0xFFDF),                # clear, other bits kept
        case(1, 1, True, True, 2, 0x0000),                # EDX other non-zero sets
        case(1, 1, True, True, 0xFFFFFFFF, 0x001F),       # EDX -1 sets, bit 0x20 only
        case(0, 1, True, True, 1, 0x0000),                # null unit: fault
        case(0, 1, True, True, 0, 0x0000),                # null unit, clear path: fault
        case(1, 0, True, True, 1, 0x0000),                # type 0: fault
        case(1, 2, True, True, 0, 0x0000),                # type 2: fault
        case(1, 1, False, True, 1, 0x0000),               # null data: fault
        case(1, 1, True, False, 1, 0x0000),               # null AI pointer: fault
    ]


def random_case(rng):
    return {"unit": 1, "type": UNIT_TYPE, "data": True, "ai": True,
            "edx": rng.choice((0, 1, 2, 0x80000000)), "word": rng.randrange(0x10000)}


def compare(machine, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        want = expected(one, mutation)
        unit = machine.alloc(0x100) if one["unit"] else 0
        data = machine.alloc(0x40) if one["data"] else 0
        ai = machine.alloc(BLOCK_SIZE) if one["ai"] else 0
        decoy = machine.alloc(BLOCK_SIZE)
        if unit:
            machine.w32(unit, one["type"])
            machine.w32(unit + DATA_OFFSET, data)
        if data:
            machine.w32(data + AI_OFFSET, ai)
            machine.w32(data + DECOY_OFFSET, decoy)
        machine.mu.mem_write(decoy, bytes([DECOY_FILLER]) * BLOCK_SIZE)
        machine.mu.mem_write(decoy + FLAG_OFFSET, struct.pack("<H", 0x2222))
        if ai:
            machine.mu.mem_write(ai, bytes([FILLER]) * BLOCK_SIZE)
            machine.mu.mem_write(ai + FLAG_OFFSET, struct.pack("<H", one["word"] & 0xFFFF))
        try:
            machine.call(FUNC, ecx=unit, edx=one["edx"])
        except RuntimeError as error:
            if want[0] != "fault":
                return f"case {number}: faulted ({error}) but the model says ok"
            if want[1] not in str(error):
                return f"case {number}: fault at {error}, the model says {want[1]}"
            eax = machine.mu.reg_read(UC_X86_REG_EAX)
            if eax != 0:
                return f"case {number}: faulted with EAX {eax:#x}, expected 0 (address 8)"
            continue
        if want[0] == "fault":
            return f"case {number}: returned but the model says a fault at {want[1]}"
        _, want_ai, want_decoy = want
        got_ai = bytes(machine.read(ai, BLOCK_SIZE))
        if got_ai != want_ai:
            at = next(at for at in range(BLOCK_SIZE) if got_ai[at] != want_ai[at])
            return f"case {number}: AI byte +{at:#x} is {got_ai[at]:#x}, the model says {want_ai[at]:#x}"
        got_decoy = bytes(machine.read(decoy, BLOCK_SIZE))
        if got_decoy != want_decoy:
            at = next(at for at in range(BLOCK_SIZE) if got_decoy[at] != want_decoy[at])
            return f"case {number}: decoy byte +{at:#x} is {got_decoy[at]:#x}, the model says {want_decoy[at]:#x}"
    return None


MUTATIONS = [
    "type_gate_dropped",        # [unit] == 1 not required, so wrong types write the flag
    "data_gate_dropped",        # a null data block resolves instead of faulting
    "ai_offset_wrong",          # the AI block read at data + 0x2c, the decoy
    "flag_value_wrong",         # bit 0x10 set instead of 0x20
    "clear_mask_wrong",         # 0xffef clears bit 0x10 instead of 0x20
    "edx_gate_inverted",        # EDX non-zero clears, zero sets
    "null_unit_safe",           # a null unit returns quietly instead of faulting at 8
    "word_wide",                # a dword store leaks into byte +0xa
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    machine = emu.Emu(str(exe))
    difference = compare(machine, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} monster AI flag bit 0x20 cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(machine, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
