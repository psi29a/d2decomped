# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's exe folder fill, FUN_00406b60.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u exe_folder_fill.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00406b60

FUN_00406b60 (`exe_folder_fill`) is fastcall: ECX the buffer, EDX its size. It
calls `GetModuleFileNameA(NULL, buffer, size)` through the import at 0x6cc1bc
(PE import table, read 2026-12-14), answers 0 when that returns 0 or when the
length comes back equal to the size, and otherwise cuts the text after its last
'\\' with `FUN_004134d0` (`strrchr`, the last-match half of `str_find_char_pick`,
names.tsv:81) by writing a NUL over the byte after the separator, then answers 1.
A path with no separator keeps its text.

The oracle replaces the import's stub handler so the path and the reported length
come from the case, runs the real `strrchr` behind it, and checks the answer, the
whole buffer, the three arguments the import saw and ESI/EDI across the pushes.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x406B60
IMPORT = "GetModuleFileNameA"       # the stub slot behind the import at 0x6cc1bc
FILL = 0x2E                         # '.' fills the buffer, so a missing write shows
BASE = 0x400000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the path the API reports, the buffer size and the length it returns."""

    def __init__(self, path, size, reported):
        self.path = path
        self.size = size
        self.reported = reported


class ModuleName:
    """Stands in for GetModuleFileNameA: records the arguments, writes the case's path."""

    def __init__(self, machine):
        self.calls = []
        self.path = b""
        self.reported = 0
        for address, (slot, _) in list(machine.slots.items()):
            if slot == IMPORT:
                machine.slots[address] = (IMPORT, self.run)
                return
        raise SystemExit(f"game.exe does not import {IMPORT}")

    def run(self, machine):
        self.calls.append((machine.arg(0), machine.arg(1), machine.arg(2)))
        if self.reported:
            machine.mu.mem_write(machine.arg(1), self.path[:machine.arg(2) - 1] + b"\0")
        return self.reported, 3


class Scene:
    """A buffer of filler, big enough for the size the case asks for."""

    def __init__(self, machine, case):
        self.machine = machine
        self.length = case.size + 8
        self.buffer = machine.alloc(self.length)
        machine.mu.mem_write(self.buffer, bytes([FILL]) * self.length)

    def image(self):
        return self.machine.read(self.buffer, self.length)


def model(case, claim=None):
    """The answer and the buffer bytes.

    Computed from the case alone, never from what the run recorded.
    """
    buf = bytearray(bytes([FILL]) * (case.size + 8))
    written = case.path[:case.size - 1] + b"\0"
    if case.reported:
        buf[:len(written)] = written
    if not case.reported and claim != "zero_return_ignored":
        return 0, bytes(buf)
    if case.reported == case.size and claim != "size_compare_dropped":
        return 0, bytes(buf)
    if claim == "cut_dropped":
        return 1, bytes(buf)
    found = bytes(buf).find(b"\\") if claim == "first_separator" else bytes(buf).rfind(b"\\")
    if found < 0:
        return (0 if claim == "no_separator_fails" else 1), bytes(buf)
    buf[found if claim == "cut_at_separator" else found + 1] = 0
    return 1, bytes(buf)


CLAIMS = (
    "zero_return_ignored",
    "size_compare_dropped",
    "cut_dropped",
    "cut_at_separator",
    "first_separator",
    "no_separator_fails",
    "api_handle_wrong",
)


def fixed_cases():
    """(name, Case): each announced boundary."""
    return [
        ("plain_path", Case(b"C:\\D2\\game.exe", 0x104, 15)),
        ("no_separator", Case(b"game.exe", 0x104, 8)),
        ("api_failed", Case(b"C:\\D2\\game.exe", 0x104, 0)),
        ("truncated", Case(b"C:\\D2\\game.exe", 0x104, 0x104)),
        ("separator_at_end", Case(b"C:\\D2\\", 0x104, 6)),
        ("separator_first", Case(b"\\game.exe", 0x104, 10)),
        # the buffer only takes three characters of the path
        ("tiny_buffer", Case(b"C:\\D2\\game.exe", 4, 15)),
    ]


def random_cases(rng, count):
    names = (b"game.exe", b"D2Windows.exe", b"SystemSurvey.exe", b"a.exe")
    roots = (b"C:\\D2\\", b"D:\\Games\\Diablo II\\", b"\\\\server\\d2\\", b"")
    cases = []
    for _ in range(count):
        path = rng.choice(roots) + rng.choice(names)
        size = rng.choice((4, 8, 0x20, 0x104))
        if rng.random() < 0.15:
            reported = 0                      # the API failed
        elif rng.random() < 0.15:
            reported = size                   # the path did not fit
        else:
            reported = len(path)
        cases.append(("random", Case(path, size, reported)))
    return cases


def describe(case):
    return f"path={case.path!r} size={case.size:#x} reported={case.reported:#x}"


def verify(machine, module, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    module.calls.clear()
    module.path = case.path
    module.reported = case.reported
    before = scene.image()
    eax = machine.call(ADDR, ecx=scene.buffer, edx=case.size,
                       regs={"esi": 0x5150, "edi": 0x6162}, limit=4000)
    want_result, want_bytes = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if eax != want_result:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model wants {want_result:#x}")
    got = scene.image()
    if got != want_bytes:
        first = next(i for i in range(len(got)) if got[i] != want_bytes[i])
        raise CaseFailure(f"{describe(case)}: the buffer differs at +{first:#x}: got "
                          f"{got[:12].hex(' ')}, model wants {want_bytes[:12].hex(' ')}")
    handle = BASE if claim == "api_handle_wrong" else 0
    if module.calls != [(handle, scene.buffer, case.size)]:
        raise CaseFailure(f"{describe(case)}: the import saw {module.calls}, model wants "
                          f"{[(handle, scene.buffer, case.size)]}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != 0x5150:
        raise CaseFailure(f"{describe(case)}: ESI came back")
    if machine.mu.reg_read(UC_X86_REG_EDI) != 0x6162:
        raise CaseFailure(f"{describe(case)}: EDI came back")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the exe folder fill")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    module = ModuleName(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    extra = max(0, args.count - len(cases))
    cases += random_cases(rng, extra)

    for number, (name, case) in enumerate(cases):
        scene = Scene(machine, case)
        try:
            verify(machine, module, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00406b60 exe_folder_fill")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                scene = Scene(machine, case)
                try:
                    verify(machine, module, scene, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00406b60.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
