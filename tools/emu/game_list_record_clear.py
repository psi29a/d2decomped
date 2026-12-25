# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00449d60 (game_list_record_clear) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python game_list_record_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00449d60

`FUN_00449d60` (21 bytes, 0x449d60..0x449d74) hands three words to the CRT memset
and cleans them itself. The listing below is `Disasm 0x449d60 0x449d75` of
2026-12-22.

    00449d60  PUSH 0x18c                 ; count, this word lands highest
    00449d65  PUSH 0x0                  ; value = 0
    00449d67  PUSH 0x799108             ; destination, the last push is the first argument
    00449d6c  CALL 0x00681ef0           ; the CRT memset (cel-descriptor-draw.md:66)
    00449d71  ADD ESP,0xc               ; the caller cleans: the memset itself does not pop
    00449d74  RET                       ; no stack word to clean

The argument order matters and it is the reverse of the push order: `Disasm 0x681ef0
0x681f30` shows the CRT reading its destination at `[ESP+4]`, its fill byte at
`[ESP+8]` and its count at `[ESP+0xc]`, so it calls memset(record, 0, 0x18c). The
same three words in that order are why `ADD ESP,0xc` follows the call: unlike the
nearest-palette search `FUN_004fb180` (RET 0xc), this callee leaves its arguments on
the stack for the caller.

mcp-connect.md:65 and :139 record what the cleared bytes are: `0x799108` is the
game-list record whose address `FUN_00449d50` (game_list_record_get, names.tsv)
returns as a bare `MOV EAX,0x799108; RET`, and this function zeroes its 0x18c bytes.
chatdlg.md:223 records the record being cleared after the chat loop reads it.
`XrefsTo 0x449d60` on 2026-12-22 lists `FUN_00441500` as its only caller."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x449D60
NAME = "game_list_record_clear"
MEMSET = 0x681EF0                   # the CRT memset of cel-descriptor-draw.md:66
RECORD = 0x799108                   # DAT_0x799108, the game-list record address
SIZE = 0x18C                        # how many bytes the record occupies

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("688c010000" "6a00" "6808917900" "e87f812300" "83c40c" "c3")
FILL_VALUE = 0x00

LEADING_GUARD = 8                   # bytes before the record, which must survive
WINDOW_SIZE = LEADING_GUARD + SIZE + 8
WINDOW_AT = RECORD - LEADING_GUARD

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack arguments: the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator with the CRT memset hooked, so the three words this function hands
    over are what the oracle observes and the fill happens only as far as those words say."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.seen = []                # (destination, fill value, count) of each memset call

        def crt_memset(entry):
            """Record the three words and fill as far as they say."""
            destination, value, count = entry.arg(0), entry.arg(1), entry.arg(2)
            self.seen.append((destination, value & 0xFF, count))
            low = max(destination, WINDOW_AT)
            high = min(destination + min(count, WINDOW_SIZE * 4), WINDOW_AT + WINDOW_SIZE)
            if high > low:
                machine.mu.mem_write(low, bytes([value & 0xFF]) * (high - low))
            return destination        # a C memset hands its destination back in EAX

        machine.hook(MEMSET, crt_memset, 0)   # the caller cleans with ADD ESP,0xc
        self.window_at = WINDOW_AT

    def run(self, pattern):
        """Fill the window around the record with a pattern that is not zero, call the
        clear and read back what it left behind."""
        machine = self.machine
        self.seen = []
        machine.mu.mem_write(self.window_at, pattern)
        result = machine.call(FUNC, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "seen": list(self.seen),
            "window": bytes(machine.read(self.window_at, WINDOW_SIZE)),
            "eax": result & 0xFFFFFFFF,
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def model(pattern, mutation=None):
    """What the clear should do from the disassembly and the case inputs only."""
    destination = RECORD
    value = FILL_VALUE
    count = SIZE
    if mutation == "count_short_by_four":                # a 0x188-byte record
        count -= 4
    elif mutation == "count_long_by_one":
        count += 1

    window = bytearray(pattern)
    start = LEADING_GUARD
    width = count
    if mutation == "destination_off_by_four":            # the record's second dword
        destination += 4
        start += 4
    elif mutation == "record_address_wrong_by_eight":
        destination -= 8
        start -= 8
    elif mutation == "guard_bytes_cleared_too":          # an over-wide clear
        start = 0
    if mutation == "fill_value_one":                     # a non-zero fill byte
        value = 1
    if mutation == "memset_not_called":
        width = 0
    span = bytes([value]) * max(width, 0)
    window[start:start + len(span)] = span[:len(window) - start]

    seen_out = [] if mutation == "memset_not_called" else [(destination, value, count)]
    if mutation == "memset_called_twice":
        seen_out = seen_out * 2

    eax = destination if seen_out and mutation != "memset_not_called" else 0
    if mutation == "eax_zeroed":                         # as if the function cleared EAX
        eax = 0

    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four_after":              # as if the callee had cleaned too
        esp += 4
    return {
        "seen": list(seen_out),
        "window": bytes(window),
        "eax": eax,
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("seen", "window", "eax", "stack", "esp")

MUTATIONS = ("count_short_by_four", "count_long_by_one", "destination_off_by_four",
             "record_address_wrong_by_eight", "guard_bytes_cleared_too", "fill_value_one",
             "memset_not_called", "memset_called_twice", "eax_zeroed",
             "entry_word_missing", "esp_off_by_four_after")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        if len(got) != len(want):
            return f"call count got={len(got)} want={len(want)}"
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return (f"call {index} words got=(0x{a[0]:x},0x{a[1]:02x},0x{a[2]:x}) "
                        f"want=(0x{b[0]:x},0x{b[1]:02x},0x{b[2]:x})")
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the model over the window patterns; return a message on the first difference
    between the run and the model, else None."""
    rng = random.Random(seed)
    rig = Rig(exe)
    patterns = [bytes(SIZE + 16), bytes([0xFF]) * (SIZE + 16), bytes((i * 7 + 3) & 0xFF for i in range(SIZE + 16))]
    while len(patterns) <= max(count, 6):
        patterns.append(bytes(rng.getrandbits(8) for _ in range(SIZE + 16)))
    for case_index, pattern in enumerate(patterns):
        got = rig.run(pattern)
        want = model(pattern, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} pattern=<{len(pattern)} bytes> "
                        f"{key}: {difference}")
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
    fixed = 3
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
