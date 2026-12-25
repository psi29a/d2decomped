# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00497290 (stamina_blue_colour_index) of game.exe 1.14d against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stamina_blue_colour_index.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00497290

`FUN_00497290` (20 bytes, 0x497290..0x4972a3) caches one palette index. The
listing below is `Disasm 0x497290 0x4972b0` of 2026-12-22.

    00497290  PUSH 0xff                 ; b = 0xff, the last push lands at [ESP+8]
    00497295  PUSH 0x0                  ; g = 0
    00497297  PUSH 0x0                  ; r = 0   (the last push is the first argument)
    00497299  CALL 0x004fb180           ; the nearest-palette search, answer in AL
    0049729e  MOV byte ptr [0x007befe4],AL
    004972a3  RET                       ; no stack word to clean

`FUN_004fb180(r, g, b)` is the nearest-palette search automap.md:207 documents;
the argument order is (R, G, B), which automap.md:210-213 records from a playtest.
char-panel.md:478 names the three colours the stamina bar works with — red
(ff, 0, 0), gold (f4, c0, 4c) and blue (0, 0, ff) — and this function is the blue
one of the three, storing its index into `DAT_0x7befe4`. Its siblings are
`FUN_00497250` (red into 0x7befba) and `FUN_00497270` (gold into 0x7befbb).

`XrefsTo 0x7befe4` on 2026-12-22 shows one reader besides the writers:
`FUN_004975b0`, the stamina bar of char-panel.md:478, which at 0x49763b loads it
once the branch at 0x497624..0x49763a has decided the bar is past maximum or in
state 0x18 — the case that doc reads as drawing it blue. The same three setters run
from `ui_colours_init` (`FUN_00452130`, names.tsv) and from `d2d_loading_screen_end`
(`FUN_004547b0`, names.tsv), both of which XrefsTo lists as this function's callers
(0x452153 and 0x454806)."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x497290
NAME = "stamina_blue_colour_index"
PALETTE_SEARCH = 0x4FB180             # FUN_004fb180(r, g, b), the nearest-palette search
COLOUR_GLOBAL = 0x7BEFE4              # DAT_0x7befe4, read back by the stamina bar

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("68ff000000" "6a00" "6a00" "e8e23e0600" "a2e4ef7b00" "c3")
RED, GREEN, BLUE = 0x00, 0x00, 0xFF

WINDOW_SIZE = 8

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack arguments: the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator with the palette search hooked, so the index it answers and the
    three words it receives are what the oracle observes."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.seen = []                # (r, g, b) of each call to the palette search
        self.answer = 0

        def nearest(entry):
            """Record the colour words and answer the case's palette index."""
            self.seen.append((entry.arg(0), entry.arg(1), entry.arg(2)))
            return self.answer

        machine.hook(PALETTE_SEARCH, nearest, 3)   # FUN_004fb180 is RET 0xc: it cleans its three words
        # run over the real data section: [COLOUR_GLOBAL] lives at its own address
        self.window_at = COLOUR_GLOBAL

    def run(self, answer):
        """Fill the window with a pattern that is not the index, call the setter and
        read back what it left behind."""
        machine = self.machine
        self.seen = []
        self.answer = answer
        before = bytes(range(0x11, 0x11 + WINDOW_SIZE))
        machine.mu.mem_write(self.window_at, before)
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


def model(answer, window_before, mutation=None):
    """What the setter should do from the disassembly and the case inputs only."""
    colour = (RED, GREEN, BLUE)
    if mutation == "colour_order_rotated":                 # b, g, r instead of r, g, b
        seen_out = ((BLUE, GREEN, RED),)
    elif mutation == "red_set_too":                        # a red the setter does not ask for
        seen_out = ((0xFF, GREEN, BLUE),)
    elif mutation == "search_not_called":
        seen_out = []
    else:
        seen_out = (colour,)
    if mutation == "search_called_twice":
        seen_out = seen_out + (colour,)

    written = answer & 0xFF
    if mutation == "answer_dropped":
        written = 0
    elif mutation == "answer_not_masked_to_a_byte":
        written = answer & 0xFFFFFFFF

    window = bytearray(window_before)
    position = 0                      # the window starts at the global itself
    width = 1
    if mutation == "four_bytes_written":                   # a dword store, not a byte one
        width = 4
    elif mutation == "global_off_by_one_up":
        position += 1
    elif mutation == "global_off_by_one_down":
        position -= 1
    if mutation == "answer_not_masked_to_a_byte":
        width = 4                      # a dword store would carry EAX's upper bits too
    if seen_out:
        window[position:position + width] = dword(written)[:width]

    eax = answer & 0xFFFFFFFF
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four_after":
        esp += 4
    return {
        "seen": list(seen_out),
        "window": bytes(window),
        "eax": eax,
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("seen", "window", "eax", "stack", "esp")

MUTATIONS = ("colour_order_rotated", "red_set_too", "search_not_called",
             "search_called_twice", "answer_dropped", "answer_not_masked_to_a_byte",
             "four_bytes_written", "global_off_by_one_up", "global_off_by_one_down",
             "entry_word_missing", "esp_off_by_four_after")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        if len(got) != len(want):
            return f"call count got={len(got)} want={len(want)}"
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return (f"call {index} colours got=({a[0]:#x},{a[1]:#x},{a[2]:#x}) "
                        f"want=({b[0]:#x},{b[1]:#x},{b[2]:#x})")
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
    """Run the model over the window shapes and the index answers; return a message
    on the first difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig = Rig(exe)
    # answers past a byte too: the store takes AL, so its upper bits must not reach memory
    cases = [answer for answer in (0x00, 0x01, 0x7F, 0x80, 0xFE, 0xFF, 0x12345678,
                                   0xFFFFFF00, 0xABCD_EF00)]
    index = 0
    while len(cases) <= max(count, 6):
        cases.append(rng.getrandbits(32) if index % 4 == 3 else index % 256)
        index += 1
    for case_index, answer in enumerate(cases):
        window_before = bytes(range(0x11, 0x11 + WINDOW_SIZE))
        got = rig.run(answer)
        want = model(answer, window_before, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} inputs={(answer,)} "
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
    fixed = 6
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
    raise SystemExit(main())