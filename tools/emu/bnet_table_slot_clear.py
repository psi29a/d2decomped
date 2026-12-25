# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00520c00 (bnet_table_slot_clear) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_table_slot_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00520c00

`FUN_00520c00` (22 bytes, 0x520c00..0x520c15) clears one slot of two battle.net reply
tables. The listing below is `Disasm 0x520c00 0x520c16` of 2026-12-22.

    00520c00  MOVZX EAX,CL               ; the byte index, zero-extended
    00520c03  ADD EAX,EAX                ;   -> x2
    00520c05  ADD EAX,EAX                ;   -> x4: a dword offset
    00520c07  XOR ECX,ECX                ; the value to store
    00520c09  MOV [EAX + 0x882128],ECX   ; that slot of the first table
    00520c0f  MOV [EAX + 0x8822a8],ECX   ; the same index of the second table
    00520c15  RET                        ; no stack word to clean

Both tables are dword arrays indexed by CL: `bnet_table_882128` (names.tsv) reads
`[CL*4 + 0x882128]`, `bnet_table_8822a8` reads `[CL*4 + 0x8822a8]`, and the setter at
0x520c30 writes `[CL*4 + 0x8822a8]`. src-logon-word-dispatch.md:90 calls this function
"the clear half of the reply arrays", and its two rows above record the indices the
senders use — 0x31 for the CHANGEPASSWORD branch and 0x56 for the other one. sr-p-sha.md:150
mentions the same clearing before a hash round. Its twelve callers come from
`XrefsTo 0x520c00`, among them logon_word_send_pick's two branches."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_ECX

import emu

FUNC = 0x520C00
NAME = "bnet_table_slot_clear"
TABLE_ONE = 0x882128                  # DAT_0x882128, read back by bnet_table_882128
TABLE_TWO = 0x8822A8                  # DAT_0x8822a8, read back by bnet_table_8822a8

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("0fb6c1" "03c0" "03c0" "33c9" "898828218800" "8988a8228800" "c3")

# Two windows per table: eight bytes before the slot, the slot itself and eight more
GUARD = 8
WINDOW_SIZE = GUARD * 2 + 4

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack arguments: the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4


class Rig:
    """One emulator running the real stores, so the two slots and their neighbours are
    what the oracle observes."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def run(self, index):
        """Call the clear with CL set to one index and read back both windows."""
        machine = self.machine
        offset = index * 4
        self.spots = [TABLE_ONE + offset - GUARD, TABLE_TWO + offset - GUARD]
        patterns = [bytes(range(0x21 + slot * 0x30, 0x21 + slot * 0x30 + WINDOW_SIZE))
                    for slot in range(2)]
        for at, pattern in zip(self.spots, patterns):
            machine.mu.mem_write(at, pattern)
        result = machine.call(FUNC, ecx=index, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "windows": [bytes(machine.read(at, WINDOW_SIZE)) for at in self.spots],
            "patterns": patterns,
            "eax": result & 0xFFFFFFFF,
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def model(index, patterns, mutation=None):
    """What the clear should do from the disassembly and the case inputs only."""
    delta = 4 if mutation == "slot_off_by_four" else 1 if mutation == "slot_one_byte_high" else 0
    # Each window already sits eight bytes before its own target, so the model only has
    # to say which of the two slots it clears and how wide that clear is.
    windows = []
    for table, pattern in enumerate(patterns):
        window = bytearray(pattern)
        cleared = True
        if mutation == "first_table_not_cleared" and table == 0:
            cleared = False
        elif mutation == "second_table_not_cleared" and table == 1:
            cleared = False
        elif mutation == "both_stores_hit_one_table" and table == 1:
            cleared = False           # the second store repeats the first table's address
        width = 1 if mutation == "byte_instead_of_dword" else 4
        value = b"\xff" * width if mutation == "stored_value_not_zero" else b"\0" * width
        if cleared:
            start = GUARD + delta
            stop = min(start + width, len(window))
            window[start:stop] = value[:max(stop - start, 0)]
        windows.append(bytes(window))

    eax = index & 0xFFFFFFFF if mutation == "index_scale_dropped" else index * 4 & 0xFFFFFFFF
    ecx = index if mutation == "value_register_left_alone" else 0
    stack = b"" if mutation == "entry_word_missing" else dword(emu.RET_MAGIC)
    esp = ESP_AFTER_RET + (4 if mutation == "esp_off_by_four_after" else 0)
    return {
        "windows": windows,
        "eax": eax,
        "ecx": ecx,
        "stack": stack,
        "esp": esp,
    }


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


OBSERVABLES = ("windows", "eax", "ecx", "stack", "esp")

MUTATIONS = ("slot_off_by_four", "slot_one_byte_high", "byte_instead_of_dword",
             "first_table_not_cleared", "second_table_not_cleared", "both_stores_hit_one_table",
             "stored_value_not_zero", "index_scale_dropped", "value_register_left_alone",
             "entry_word_missing", "esp_off_by_four_after")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        for position, (a, b) in enumerate(zip(got, want)):
            if a != b:
                if isinstance(a, bytes) and isinstance(b, bytes):
                    for index in range(min(len(a), len(b))):
                        if a[index] != b[index]:
                            return (f"window {position} first difference at +0x{index:x}: "
                                    f"got=0x{a[index]:02x} want=0x{b[index]:02x}")
                    return f"window {position} length got={len(a)} want={len(b)}"
                return f"item {position} got={a!r} want={b!r}"
        return None
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the model over the indices the senders use and random ones."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = [0x31, 0x56, 0x00, 0x01]        # the two documented indices plus two small ones
    while len(cases) <= max(count, 6):
        cases.append(rng.randrange(0, 0x100))
    for case_index, index in enumerate(cases):
        got = rig.run(index)
        want = model(index, got["patterns"], mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return f"case {case_index} FUN_{FUNC:08x} CL=0x{index:02x} {key}: {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 4
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
