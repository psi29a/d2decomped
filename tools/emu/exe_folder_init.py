# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004158e0 (exe_folder_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python exe_folder_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004158e0

FUN_004158e0 takes no arguments and `ret`s. It calls GetModuleHandleA(NULL)
(the import at 0x6cc198) and feeds its answer plus the static buffer
0x778f28 (0x104 bytes) and the size 0x104 to GetModuleFileNameA (the import
at 0x6cc1bc, resolved with pefile, storm-file.md "Reached code"), then cuts
the buffer at its last backslash with FUN_004134d0 (strrchr; a miss leaves
the buffer alone) and appends one backslash with FUN_00413800(0x778f28,
0x6ff9b8 = "\\", 0x104). The result in 0x778f28 is the exe's folder with a
trailing backslash. The two callers (XrefsTo, measured 2026-12-17),
FUN_00415a80 (sfile_resolve_path) at 0x415a9f and FUN_004160a0 at 0x4160b7,
each call it only when 0x778f28 starts with a zero byte — a lazy one-shot
fill (storm-file.md).

## The oracle

GetModuleFileNameA's import slot is overridden with a handler that records
the handle, buffer and size arguments and writes the case's path (at most
size-1 bytes plus a NUL, the API's shape). FUN_004134d0 and FUN_00413800 run
for real, as in exe_folder_fill.py and archive_open_drive_retry.py. Each
case zeroes 0x778f28, calls the entry and compares the buffer's
NUL-terminated string against the model — write, cut at the last
backslash, append — the recorded arguments, the kept EBX/ESI/EDI sentinels,
EIP and the stack pointer. The fixed cases are a normal exe path, a bare
file name (no backslash: no cut), a path ending in a backslash, the empty
path (the buffer becomes one backslash) and a path longer than the buffer
(the handler truncates it first). Mutants `no_cut`, `cut_at_first_separator`,
`cut_keeps_separator`, `no_append`, `append_forward_slash`,
`handle_not_passed` and `size_wrong` plant model faults; each is caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4158E0
BUFFER = 0x778F28            # the static 0x104-byte folder buffer
BUFFER_SIZE = 0x104
SEP = 0x5C
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 4000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
# the path GetModuleFileNameA answers with, per case
FIXED = (
    b"C:\\D2\\Game.exe",     # a normal exe path: "C:\D2\"
    b"Game.exe",             # no backslash: no cut, "Game.exe\"
    b"C:\\D2\\",             # ends in a backslash: "C:\D2\"
    b"",                     # empty: one backslash
    b"C:\\" + b"x" * 300,    # longer than the buffer: the handler truncates
)


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.trace = []
        self.path = b""

    def install(self):
        def module_name(e):
            self.trace.append((e.arg(0), e.arg(1), e.arg(2)))
            written = self.path[:e.arg(2) - 1]
            e.mu.mem_write(e.arg(1), written + b"\0")
            return len(written), 3

        for address, (name, _) in list(self.m.slots.items()):
            if name == "GetModuleFileNameA":
                self.m.slots[address] = ("GetModuleFileNameA", module_name)
                return
        raise SystemExit("game.exe does not import GetModuleFileNameA")


def model(machine, path, claim=None):
    """The (buffer string, trace) the entry must leave; a claim plants a fault."""
    size = BUFFER_SIZE + 1 if claim == "size_wrong" else BUFFER_SIZE
    buf = bytearray(path[:size - 1])
    last = buf.rfind(SEP)
    if claim != "no_cut" and last >= 0:
        if claim == "cut_at_first_separator":
            last = buf.find(SEP)
        del buf[last + (1 if claim == "cut_keeps_separator" else 0):]
    if claim != "no_append":
        buf.append(0x2F if claim == "append_forward_slash" else SEP)
    handle = 0 if claim == "handle_not_passed" else machine.base
    return bytes(buf), [(handle, BUFFER, size)]


def verify(machine, rig, path, claim=None):
    machine.mu.mem_write(BUFFER, b"\0" * BUFFER_SIZE)
    rig.path = path
    rig.trace.clear()
    machine.call(FUNC, limit=CALL_LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want_str, want_trace = model(machine, path, claim)
    want = want_str + b"\0"
    got = machine.read(BUFFER, len(want) + 1)
    if got[:len(want)] != want:
        raise CaseFailure(f"buffer {got[:len(want)]!r} want {want!r}")
    if rig.trace != want_trace:
        raise CaseFailure(f"trace {rig.trace} want {want_trace}")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261251)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        if made < len(FIXED):
            path = FIXED[made]
        else:
            rng = random.Random(seed + made)
            path = (rng.choice((b"", b"C:", b"C:\\", b"D:\\mods", b"\\\\host\\share"))
                    + rng.choice((b"", b"Game.exe", b"a", b"patch_d", b"x" * rng.randrange(1, 40)))
                    + rng.choice((b"", b"\\", b"\\Data\\global")))
            path = path[:200]
        try:
            verify(machine, rig, path)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({path!r}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004158e0 exe_folder_init")

    if args.mutation_check:
        claims = ("no_cut", "cut_at_first_separator", "cut_keeps_separator",
                  "no_append", "append_forward_slash", "handle_not_passed",
                  "size_wrong")
        for claim in claims:
            caught = False
            for path in FIXED:
                try:
                    verify(machine, rig, path, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004158e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()