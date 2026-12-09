# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005706a0 (clamp a byte, take the table word it picks, forward two words and that value) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python clamped_table_value_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005706a0

`FUN_005706a0` (`0x5706a0..0x5706ce`, 48 bytes) takes a byte in AL and two dwords on the stack (`ret 8`). It clamps
the byte to 4 (values of 5 and up become 4; the re-check against `[0x7326b4]`, which holds 5, then always passes),
takes that word of the five-dword table at `DAT_0x6e1520` ({1, 15, 20, 26, 32}, read from .rdata on 2026-12-09), and
calls `FUN_0057eb10` with ECX = the first stack word, EDX = the second and that table word pushed:

    cmp al,5 / jc keep / mov al,4          ; clamp to 4
keep:  movzx ecx,al / cmp ecx,[ds:0x7326b4] / jl ok / xor al,al / ok:
    mov ecx,[ebp+8]                        ; the first stack word travels in ECX
    movzx edx,al
    mov eax,[edx*4 + ds:0x6e1520]          ; the table word this index picks
    mov edx,[ebp+0xc]                      ; the second stack word travels in EDX
    push eax                               ; and that value goes as FUN_0057eb10's third argument
    call FUN_0057eb10

`FUN_0057eb10` is cited, not traced as an item: stats.md:85 and char-panel.md:339 place it on the level-up side of
the unit code (it compares stat 0xc against its third word and, for a player short of experience, adds the shortfall
through `FUN_0057e510`). The wrapper's own shape mirrors the tail of `d2d_unit_start_stats` (`FUN_005706d0`, stats.md:
"Starting stats from a class record"), which does the same clamp and table pick inline. Nothing reaches this copy:
XrefsTo lists no reference and a scan of the initialized data sections for absolute dwords found none (measured
2026-12-09), so what would have called it is unknown; the engine is hooked here with per-case values, and this oracle
checks only what this function itself does.

```sh
cd tools/emu
.venv/bin/python clamped_table_value_forward.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5706A0

ENGINE = 0x57EB10                  # __fastcall: ECX and EDX in registers, the table word pushed
TABLE = 0x6E1520                   # five dwords {1, 15, 20, 26, 32} in .rdata (read 2026-12-09)
TABLE_WORDS = (1, 15, 20, 26, 32)

WATCH_BYTES = 16                   # a block watched for writes; nothing here should touch memory


def pattern(seed):
    """The watched block: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


class Rig:
    """One emulator per case; the engine records its three incoming arguments and answers with a fixed word."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.events = []
        self.machine.hook(ENGINE, self.on_engine, 1)

    def on_engine(self, e):
        self.events.append(("engine", e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFF_FFFF,
                            e.mu.reg_read(U.UC_X86_REG_EDX) & 0xFFFF_FFFF, e.arg(0) & 0xFFFF_FFFF))
        return 0x1234_5678

    def run(self, case):
        (first_word, second_word, al_in, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.watch, pattern(seed))
        self.events = []
        eax = machine.call(FUNC, first_word & 0xFFFF_FFFF, second_word & 0xFFFF_FFFF,
                           regs={"EAX": al_in & 0xFFFF_FFFF}, limit=200)
        return {"events": tuple(self.events), "eax": eax & 0xFFFF_FFFF,
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP)}


def clamped(al):
    """The index this function uses: AL itself below 5, 4 from there up."""
    return al & 0xFF if (al & 0xFF) < 5 else 4


def expected_events(case, mutation=None):
    """One engine call carrying the two stack words and the table word at the clamped index."""
    (first_word, second_word, al_in) = case[:3]
    first_word &= 0xFFFF_FFFF
    second_word &= 0xFFFF_FFFF
    if mutation == "engine_args_swapped":                                  # a model that trades the two words
        first_word, second_word = second_word, first_word
    elif mutation == "second_word_dropped":                                # a model that leaves EDX at zero
        second_word = 0
    index = clamped(al_in)
    if mutation == "index_from_the_first_word":                             # a model that clamps ECX's byte instead of AL's
        index = clamped(first_word)
    value = 0 if mutation == "table_value_dropped" else TABLE_WORDS[index]  # a model that pushes zero instead
    return (("engine", first_word, second_word, value),)


MUTATIONS = ("engine_args_swapped", "second_word_dropped", "index_from_the_first_word", "table_value_dropped",
             "engine_call_dropped")


def cases(count, seed):
    """AL at and around the clamp, the table index each picks, and words whose bytes differ from AL."""
    rng = random.Random(seed)
    fixed = [(0x7000_1234, 0x6000_5678, 0, 1), (0x7000_1234, 0x6000_5678, 4, 2),
             (0x7000_1234, 0x6000_5678, 5, 3), (0x7000_1234, 0x6000_5678, 6, 4),
             (0x7000_1234, 0x6000_5678, 0xF5, 5), (0xFFFF_FF00, 1, 0xFF, 6),
             (4, 4, 4, 7)]                                                  # index-from-ECX would read the same here
    extra = [(rng.getrandbits(32), rng.getrandbits(32), rng.choice([0, 1, 4, 5, 7, 250, 255]), rng.getrandbits(6))
             for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000                     # ret 8 over the frame and both words
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        if mutation == "engine_call_dropped":                              # a model where the engine never runs
            expected = ()
        else:
            expected = expected_events(case, mutation)
        problems = []
        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["watch"] != pattern(case[3]):                                # this function writes no memory of its own
            problems.append("the watched block changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                                 # the caller's EBP, restored by pop ebp
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if problems:
            return (f"case {number} first={case[0]:#x} second={case[1]:#x} al={case[2] & 0xFF:#x}: "
                    + "; ".join(problems[:2]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} clamped_table_value_forward")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()