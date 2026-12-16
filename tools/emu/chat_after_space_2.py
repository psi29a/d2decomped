# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043f870 of game.exe 1.14d, the ChatDlg twin of chat_after_space, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_after_space_2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043f870

`FUN_0043f870` (`0x43f870..0x43f898`, 40 bytes, Src/ChatDlg.cpp,
`Disasm 0x43f870 0x43f898`, 2026-12-16):

    0043f870  PUSH EBP
    0043f871  MOV EBP,ESP
    0043f873  PUSH 0x20
    0043f875  PUSH EAX
    0043f876  CALL 0x00413490         ; str_find_char(line, ' ')
    0043f87b  TEST EAX,EAX
    0043f87d  JZ 0x0043f891
    0043f87f  MOV ECX,dword ptr [EBP + 0x8]   ; the stack size
    0043f882  PUSH ECX
    0043f883  ADD EAX,0x1
    0043f886  PUSH EAX                        ; the text after the space
    0043f887  PUSH ESI                        ; the out buffer
    0043f888  CALL 0x004135d0                 ; the bounded copy, ret 0xc
    0043f88d  POP EBP
    0043f88e  RET 0x4
    0043f891  MOV byte ptr [ESI],0x0
    0043f894  POP EBP
    0043f895  RET 0x4

So `chat_after_space_2` (names.tsv): the line in EAX, the out buffer in ESI
and one stack size (`ret 4`). str_find_char (FUN_00413490) locates the first
0x20 byte; when one exists, the bounded copy FUN_004135d0 puts the text after
it into the out buffer, at most size - 1 bytes plus a NUL (source-sbig-api.md);
with no space the first out byte becomes 0 and nothing else is touched. The
twin: `Disasm 0x47c3f0 0x47c418` and a `DumpBytes` of both bodies (2026-12-16)
show the same instruction sequence — the only byte differences are the two
CALL rel32 fields, which resolve to the same targets — and FUN_0047c3f0 is
`chat_after_space` (chat-commands.md), verified by chat_helpers.py. The only
caller is `FUN_004423b0` (`chatdlg_typed_line`, names.tsv) at five sites
(0x4424ee .. 0x442767); the first passes a frame buffer in ESI and 0x104 on
the stack to pull a command's argument out of the typed line (chatdlg.md:333).

The rig runs the function stock (both callees run for real; no CRT state is
needed) on a NUL-terminated line and an out region filled with a pattern. The
copy path compares the first len(want) + 1 out bytes against the model (the
text plus its NUL — the copy's tail past the NUL belongs to FUN_004135d0 and
stays unchecked, as in chat_helpers.py); the no-space path compares the whole
region against the model's single NUL over the pattern. The fixed cases put a
two-space line, a spaceless line, a truncated copy (size 5), a size-1 copy, an
empty line and a trailing space in; each mutant is caught there.
`--mutation-check` plants defects in the model: the last space instead of the
first, the space kept, no truncation, a truncation of size instead of size - 1,
no write on the spaceless path, or a zeroed region there.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43F870
OUT_SIZE = 0x200
LIMIT = 200_000
NAME = "chat_after_space_2"

MUTATIONS = ("last_space",          # the model takes the text after the last space
             "space_included",      # the model keeps the space itself
             "no_truncation",       # the model copies the whole remainder
             "trunc_size",          # the model truncates to size instead of size - 1
             "spaceless_untouched", # the model expects no write without a space
             "spaceless_cleared")   # the model expects a zeroed region then


def pattern(size, seed):
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fixed_cases():
    return [
        {"line": b"a bb ccc", "size": 0x22, "tag": 3},
        {"line": b"nospaces", "size": 5, "tag": 5},
        {"line": b"x hello world", "size": 5, "tag": 7},
        {"line": b"ab cd", "size": 1, "tag": 11},
        {"line": b"", "size": 3, "tag": 13},
        {"line": b"trail ", "size": 0x11, "tag": 17},
    ]


LETTERS = list(b"aAbB *!@?09_") + [0x7F, 0x80, 0xC9, 0xE9, 0xFF]
SIZES = (1, 2, 3, 5, 0x11, 0x22, 0x104)


def random_case(rng):
    line = bytes(rng.choice(LETTERS) for _ in range(rng.randint(0, 14)))
    if rng.random() < 0.3:
        line += b" "                          # a trailing space
    return {"line": line, "size": rng.choice(SIZES), "tag": rng.randrange(1 << 20)}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.scratch = self.machine.alloc(OUT_SIZE)
        self.out = self.machine.alloc(OUT_SIZE)

    def run_case(self, case):
        machine = self.machine
        machine.mu.mem_write(self.scratch, case["line"] + b"\0")
        machine.mu.mem_write(self.out, pattern(OUT_SIZE, case["tag"]))
        machine.call(FUNC, case["size"],
                     regs={"eax": self.scratch, "esi": self.out}, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_{FUNC:08x} left the wrong ESP")
        return machine.read(self.out, OUT_SIZE)


def expected(case, mutation, prefill):
    """(want, whole): the bytes the out region must hold, and whether the tail past
    the copy counts. Computed from the case alone, independent of the run."""
    line, size = case["line"], case["size"]
    space = line.rfind(b" ") if mutation == "last_space" else line.find(b" ")
    if space < 0:
        if mutation == "spaceless_untouched":
            return prefill, True
        if mutation == "spaceless_cleared":
            return bytes(OUT_SIZE), True
        return b"\0" + prefill[1:], True
    start = space if mutation == "space_included" else space + 1
    text = line[start:]
    if mutation == "no_truncation":
        want = text
    elif mutation == "trunc_size":
        want = text[:max(size, 0)]
    else:
        want = text[:max(size - 1, 0)]
    return want + b"\0", False


def describe(case):
    return f"line={case['line']!r} size={case['size']:#x}"


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed) + [random_case(rng) for _ in range(max(0, count - len(fixed)))]
    for number, case in enumerate(cases):
        got = rig.run_case(case)
        want, whole = expected(case, mutation, pattern(OUT_SIZE, case["tag"]))
        span = OUT_SIZE if whole else len(want)
        if got[:span] != want:
            at = next(i for i in range(span) if got[i] != want[i])
            return (f"case {number} FUN_{FUNC:08x} {describe(case)}: out[{at:#x}] "
                    f"{got[at]:#x} != expected {want[at]:#x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()