#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00448a60 (chat_whisper_line) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_whisper_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00448a60

FUN_00448a60 is called by FUN_00448ad0 (the type 0xa ComCallback dispatch,
"the name with its title") with ECX the whisper's target and EAX its text
(102 bytes, 0x448a60..0x448ac5; Src/ComCallback.cpp). It is FUN_00448680's
sibling down to the last constant:

1. The CRT sprintf at [0x6823fd] formats "You whisper to %s: %s" (the string
   at 0x6d595c) with ECX first and EAX second into a stack buffer at
   ebp-0x1f4 (cdecl: ADD ESP,0x10 afterwards). The hook answers it because
   the real CRT chain loops on TlsGetValue under the emulator; the formatter
   is the format string read from game memory itself.
2. 0x480 bytes at ebp-0x674 are zero-filled (0x120 dwords), then the real
   UTF-8 conversion FUN_00526e40 (tbl-strings.md) copies the buffer into it
   with room for 0x240 units, and FUN_00446a90 runs over the result.
3. FUN_0043e610 (chatdlg.md: ECX text, EDX colour) adds it to the chat box
   with colour 2; its answer is the EAX of the function.

## The oracle

Each case plants a name and a text and seeds the chat-box answer; sprintf
formats, the conversion runs for real, the process hook checks that every
unit past the text's NUL in the 0x480-byte region is still zero (what step
2's zero-fill guarantees), and the dispatch hook reads the units back. The
observations are EAX and the recorded calls. Mutants `sprintf_args_swapped`,
`format_is_the_star_frame`, `convert_source_is_first_string`,
`buffer_not_zeroed`, `chat_colour_is_sibling_five` and
`return_is_always_one` plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x448A60
NAME = "chat_whisper_line"
SPRINTF = 0x6823FD              # the CRT sprintf; cdecl, answered by the hook
PROCESS = 0x446A90              # runs over the converted buffer, nstack 1
DISPATCH = 0x43E610             # chat-box add: ECX text, EDX colour, nstack 0
FORMAT_PTR = 0x6D595C           # "You whisper to %s: %s" in game memory
BUF_BYTES = 0x480               # the zero-filled conversion destination
UNITS = 0x240                   # its room in units; also the dispatch scan bound
SPRINTF_LIMIT = 0x1F0           # the frame's room past ebp-0x1f4, cases stay far below
CHAT_COLOUR = 2                 # MOV EDX,2 at 0x448ab1
LIMIT = 20000
STOCK = ("55" "8b ec" "81 ec 74 06 00 00" "57" "50" "51" "8d 95 0c fe ff ff"
         "68 5c 59 6d 00" "52" "e8 80 99 23 00" "33 c0" "83 c4 10"
         "b9 20 01 00 00" "8d bd 8c f9 ff ff" "f3 ab" "68 40 02 00 00"
         "8d 95 0c fe ff ff" "8d 8d 8c f9 ff ff" "e8 9b e3 0d 00"
         "8d 85 8c f9 ff ff" "50" "e8 df df ff ff" "ba 02 00 00 00"
         "8d 8d 8c f9 ff ff" "e8 4f 5b ff ff" "5f" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


def cstr(machine, pointer):
    """A planted NUL-terminated string as text."""
    return bytes(machine.mu.mem_read(pointer, 0x140)).split(b"\x00", 1)[0].decode("latin-1")


class Rig:
    """One emulator with sprintf, the process step and the chat-box add hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.first = machine.alloc(0x180)
        self.second = machine.alloc(0x180)
        self.answer = 0

        def on_sprintf(e):
            dst = e.arg(0) & 0xFFFFFFFF
            fmt = cstr(machine, e.arg(1))
            first = cstr(machine, e.arg(2))
            second = cstr(machine, e.arg(3))
            parts = fmt.split("%s")
            text = parts[0] + first + parts[1] + second + (parts[2] if len(parts) > 2 else "")
            data = text[:SPRINTF_LIMIT].encode("latin-1")
            e.mu.mem_write(dst, data + b"\x00")
            self.calls.append(("sprintf", fmt, first, second))
            return len(text) & 0xFFFFFFFF

        def on_process(e):
            region = bytes(e.mu.mem_read(e.arg(0) & 0xFFFFFFFF, BUF_BYTES))
            units = [int.from_bytes(region[offset:offset + 2], "little")
                     for offset in range(0, BUF_BYTES, 2)]
            end = units.index(0) if 0 in units else len(units)
            self.calls.append(("process", all(unit == 0 for unit in units[end:])))
            return 0

        def on_dispatch(e):
            buffer = e.mu.reg_read(UC_X86_REG_ECX)
            colour = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
            text = []
            for offset in range(0, UNITS * 2, 2):
                unit = int.from_bytes(bytes(e.mu.mem_read(buffer + offset, 2)), "little")
                if not unit:
                    break
                text.append(chr(unit))
            self.calls.append(("chat", colour, "".join(text)))
            return self.answer & 0xFFFFFFFF

        machine.hook(SPRINTF, on_sprintf, 0)
        machine.hook(PROCESS, on_process, 1)
        machine.hook(DISPATCH, on_dispatch, 0)

    def run(self, case):
        (first, second, answer) = case
        machine = self.machine
        self.calls = []
        self.answer = answer & 0xFFFFFFFF
        machine.mu.mem_write(self.first, first.encode() + b"\x00")
        machine.mu.mem_write(self.second, second.encode() + b"\x00")
        result = machine.call(ADDR, ecx=self.first, regs={"EAX": self.second}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00448a60 should leave: EAX and the recorded calls."""
    (first, second, answer) = case
    fmt = "*%s %s*" if mutation == "format_is_the_star_frame" else "You whisper to %s: %s"
    a, b = first, second
    if mutation == "sprintf_args_swapped":
        a, b = second, first
    parts = fmt.split("%s")
    text = parts[0] + a + parts[1] + b + (parts[2] if len(parts) > 2 else "")
    if mutation == "convert_source_is_first_string":
        text = a
    calls = [("sprintf", fmt, a, b),
             ("process", mutation != "buffer_not_zeroed"),
             ("chat", 5 if mutation == "chat_colour_is_sibling_five" else CHAT_COLOUR, text)]
    eax = 1 if mutation == "return_is_always_one" else answer & 0xFFFFFFFF
    return {"eax": eax, "calls": tuple(calls)}


def fixed_cases():
    """(the ECX name, the EAX text, the chat-box answer)."""
    return [
        ("Hero", "hi there", 0x0000_0011),          # a whisper to someone named Hero
        ("", "", 0x0000_0022),                      # empty name and text keep the frame
        ("Cold Realm", "trade?", 0x0000_0033),      # a name with a space inside
        ("W" * 0xC0, "T" * 0xC0, 0xFFFF_FFFF),      # long names, an all-ones answer
    ]


def random_case(rng):
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .:*-%"
    def text():
        return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 0xC1)))
    return (text(), text(), rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("sprintf_args_swapped", "format_is_the_star_frame",
             "convert_source_is_first_string", "buffer_not_zeroed",
             "chat_colour_is_sibling_five", "return_is_always_one")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()