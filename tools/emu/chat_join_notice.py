#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00449350 (chat_join_notice) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_join_notice.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00449350

FUN_00449350 is the type 2 ComCallback handler behind FUN_004493c0
(comcallback.md, its line for `FUN_00449350`); it takes the joining player's
name in EDI plus ECX and EAX (102 bytes, 0x449350..0x4493b5). Its steps:

1. It pushes EAX, ECX and EDI into the user-record builder FUN_00449050
   (`RET 0xc` there) and gets the 0xb4-byte record back in EAX. The hook
   answers that call because the builder's body walks the whole user-list
   machinery this claim does not cover; only the field it reads matters:
   `+0x36`, the character name (comcallback.md).
2. With join notices on (`DAT_0077bd54`, chatdlg.md) it walks the record's
   charname: when it has no character, the sprintf at [0x6823fd] gets EDI,
   otherwise the field at +0x36, against "%s has joined the channel." (the
   string at 0x6d599c). The hook answers sprintf because the real CRT chain
   loops on TlsGetValue under the emulator; the formatter is the format
   string read from game memory itself.
3. FUN_00447ab0 runs for real with colour 5 pushed: it zero-fills a
   0x480-byte buffer, converts through the real UTF-8 routine FUN_00526e40
   (tbl-strings.md), runs over the result at FUN_00446a90 and dispatches it
   to the chat box at FUN_0043e610 (chatdlg.md: ECX text, EDX colour), then
   answers 1 whatever the dispatch answered. That EAX is the function's.

With notices off (or when the record has no charname and none of it runs)
nothing past step 1 happens and the builder's pointer stays in EAX.

## The oracle

Each case plants the EDI name, the record's charname and the notice gate,
and seeds the dispatch answer; sprintf formats against the game string, the
conversion runs for real, the process hook checks that every unit past the
text's NUL in the 0x480-byte region is still zero (what step 3's zero-fill
guarantees) and the dispatch hook reads the units back with the colour it
was handed. The observations are EAX and the recorded calls: with notices on
EAX is always the post's 1, with them off it is the record pointer. Mutants
`gate_ignored`, `join_text_is_the_leave_format`,
`chat_colour_is_whisper_two`, `buffer_not_zeroed`, `builder_args_reordered`
and `returns_the_dispatch_answer` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x449350
NAME = "chat_join_notice"
BUILDER = 0x449050               # the record builder, nstack 3 (its RET 0xc)
SPRINTF = 0x6823FD               # the CRT sprintf; cdecl, answered by the hook
PROCESS = 0x446A90               # runs over the converted buffer, nstack 1
DISPATCH = 0x43E610              # chat-box add: ECX text, EDX colour, nstack 0
GATE = 0x77BD54                  # the join-notice toggle; seeded per case
FORMAT_PTR = 0x6D599C            # "%s has joined the channel." in game memory
CHARNAME_FIELD = 0x36            # the record's character name (comcallback.md)
BUF_BYTES = 0x480                # FUN_00447ab0's zero-filled conversion buffer
UNITS = 0x240                    # its room in units; also the dispatch scan bound
SPRINTF_LIMIT = 0x1F4            # the frame's room at ebp-0x1f8, cases stay below
CHAT_COLOUR = 5                  # PUSH 0x5 at 0x4493a5
POST_ANSWER = 1                  # MOV EAX,1 at 0x447af3
LIMIT = 20000
STOCK = ("55" "8b ec" "81 ec f8 01 00 00" "50" "51" "57" "e8 ef fc ff ff"
         "83 3d 54 bd 77 00 00" "74 48" "8d 50 36" "8b c2" "56" "8d 70 01"
         "8a 08" "83 c0 01" "84 c9" "75 f7" "2b c6" "5e" "74 0f" "52"
         "68 9c 59 6d 00" "8d 95 08 fe ff ff" "52" "eb 0d" "57"
         "68 9c 59 6d 00" "8d 85 08 fe ff ff" "50" "e8 5b 90 23 00"
         "83 c4 0c" "6a 05" "8d 95 08 fe ff ff" "e8 fe e6 ff ff"
         "8b e5" "5d" "c3")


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
    """One emulator with the builder, sprintf, the process step and the chat-box add hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.record = machine.alloc(0x200)
        self.name_buf = machine.alloc(0x180)
        self.extra_one = machine.alloc(0x40)   # ECX and EAX stand-ins: distinct words, so the
        self.extra_two = machine.alloc(0x40)   # handler's push order into the builder is observable

        def on_builder(e):
            first, second, third = (e.arg(index) & 0xFFFFFFFF for index in range(3))
            self.calls.append(("builder", first, second, third))
            return self.record

        def on_sprintf(e):
            dst = e.arg(0) & 0xFFFFFFFF
            fmt = cstr(machine, e.arg(1))
            name = cstr(machine, e.arg(2))
            parts = fmt.split("%s")
            text = parts[0] + name + "".join(parts[1:])
            data = text[:SPRINTF_LIMIT].encode("latin-1")
            e.mu.mem_write(dst, data + b"\x00")
            self.calls.append(("sprintf", fmt, name))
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

        machine.hook(BUILDER, on_builder, 3)
        machine.hook(SPRINTF, on_sprintf, 0)
        machine.hook(PROCESS, on_process, 1)
        machine.hook(DISPATCH, on_dispatch, 0)

    def run(self, case):
        (name, charname, gate, answer) = case
        machine = self.machine
        self.calls = []
        self.answer = answer & 0xFFFFFFFF
        machine.mu.mem_write(self.name_buf, name.encode() + b"\x00")
        machine.w32(GATE, gate & 0xFFFFFFFF)
        machine.mu.mem_write(self.record + CHARNAME_FIELD,
                             charname.encode() + b"\x00")
        result = machine.call(ADDR, ecx=self.extra_one,
                              regs={"EAX": self.extra_two, "EDI": self.name_buf}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00449350 should leave: EAX and the recorded calls."""
    (name, charname, gate, answer) = case
    first, second, third = rig.name_buf, rig.extra_one, rig.extra_two
    if mutation == "builder_args_reordered":
        first, third = third, first
    if gate == 0 and mutation != "gate_ignored":
        return {"eax": rig.record, "calls": (("builder", first, second, third),)}
    fmt = "%s has joined the channel."
    if mutation == "join_text_is_the_leave_format":
        fmt = "%s has left "
    used_name = charname if charname != "" else name
    parts = fmt.split("%s")
    text = parts[0] + used_name + "".join(parts[1:])
    calls = [("builder", first, second, third),
             ("sprintf", fmt, used_name),
             ("process", mutation != "buffer_not_zeroed"),
             ("chat", 2 if mutation == "chat_colour_is_whisper_two" else CHAT_COLOUR, text)]
    eax = answer & 0xFFFFFFFF if mutation == "returns_the_dispatch_answer" else POST_ANSWER
    return {"eax": eax, "calls": tuple(calls)}





def fixed_cases():
    """(the EDI name, the record's charname, the notice gate, the dispatch answer)."""
    return [
        ("Hero", "Squire", 1, 0x0000_0011),         # a character joining: its name is announced
        ("Ghost", "", 1, 0x0000_0022),              # no character: the EDI name stands in
        ("Alone", "Someone", 0, 0x0000_0033),       # notices off: nothing is announced
        ("", "", 1, 0xFFFF_FFFF),                   # both empty keep the frame and a big answer
        ("W" * 0xC0, "C" * 0x40, 1, 0x7F89_ABCD),   # long names, an ordinary answer
    ]


def random_case(rng):
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .:*-"

    def text():
        return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 0x61)))
    return (text(), text(), rng.randrange(0, 2), rng.getrandbits(32))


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


MUTATIONS = ("gate_ignored", "join_text_is_the_leave_format",
             "chat_colour_is_whisper_two", "buffer_not_zeroed",
             "builder_args_reordered", "returns_the_dispatch_answer")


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