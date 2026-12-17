# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00575af0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python pet_lists_alloc.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00575af0

`pet_lists_alloc` builds the owner's pet-list container (0x575af0..0x575bb4,
unit in ECX and a word in EDX, no stack words, plain `RET`; the one caller is
`FUN_005348c0` at 0x53494f):

    EDI = ECX (unit), EBX = EDX (word)
    EAX = FUN_006221a0(unit)                  ; player data (unit +0x14)
    zero EAX: FUN_00408090 (0x9a), FUN_00408a60 (the empty string at
        0x6cc837) and FUN_00681e09(-1) run; that path does not return
    [EAX+0x44] non-zero: FUN_005746d0(unit, word)   ; the old lists go first
    FUN_0040b430(pool=[unit+0x1c], 4, 0x6e15d8, 0xa2, 0)   ; the struct
    [struct] = 0; [player data +0x44] = struct
    count = [[0x744304] + 0xbf0]              ; the PetType.txt row count
    FUN_0040b430(pool, 12*count, 0x6e15d8, 0xa6, 0)        ; the array
    [struct] = the array
    FUN_00681ef0(array, 0, 12*count)          ; the zero fill
    return FUN_00575a80(unit, word)           ; the row maxima are applied

The oracle hooks the eight callees (the pool allocator pops its three words,
the zero fill and the rest leave the stack to the caller) and the fake table
behind 0x744304, records each call with its arguments, and reads back the
struct word at +0x44, the struct's first word and the array bytes. The fatal
path raises out of the FUN_00681e09 hook, since game.exe's exit does not
return. `--mutation-check` plants one defect per run; each mutant must be
caught by a fixed case. Fixed fixtures cover a zero row count, the free
branch, the fatal path, the documented 36-row maximum and a null player data.

`d2d` owns its pet lists as values, so this allocation has no counterpart
(pet-ai.md "The owner's pet lists").
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x575AF0                  # pet_lists_alloc
PDATA = 0x6221A0                 # player data (unit +0x14)
ASSERT = 0x408090                # the caller-address check
REPORT = 0x408A60                # the internal-error report
FATAL = 0x681E09                 # exit(-1)
FREE = 0x5746D0                  # pet_lists_free_all
ALLOC = 0x40B430                 # the pool allocator (pops three words)
MEMSET = 0x681EF0                # the zero fill
TAIL = 0x575A80                  # the row maxima, applied after the build
M32 = 0xFFFFFFFF
TABLE_PTR = 0x744304             # the data-table pointer global
TABLE_SIZE = 0xC00               # the fake table block (the count at +0xbf0)
COUNT_OFF = 0xBF0
ASSERT_LINE = 0x9A               # PUSH 0x9a before FUN_00408090
EMPTY_STRING = 0x6CC837
ASSERT_RET = 0xCAFEBABE          # what the assert hook hands back
FILE_ARG = 0x6E15D8              # the file word of the two allocations
LINE_STRUCT = 0xA2               # PlayerPets.cpp line of the struct alloc
LINE_ARRAY = 0xA6                # PlayerPets.cpp line of the array alloc
CALL_LIMIT = 100000


class FatalStop(Exception):
    """Raised out of the exit hook: game.exe's exit does not return."""


def pattern(size, seed):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def wrap(x):
    return x & M32


class Rig:
    """One emulator; the case fills the fixtures, the hooks record the calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        self.table = m.alloc(TABLE_SIZE)
        m.w32(TABLE_PTR, self.table)
        self.calls = []
        self.fatal_code = None
        self.pdata_ptr = 0
        self.tail_answer = 0
        self.pattern_seed = 0
        m.hook(PDATA, self.on_pdata, 0)
        m.hook(ASSERT, self.on_assert, 0)
        m.hook(REPORT, self.on_report, 0)
        m.hook(FATAL, self.on_fatal, 1)
        m.hook(FREE, self.on_free, 0)
        m.hook(ALLOC, self.on_alloc, 3)
        m.hook(MEMSET, self.on_memset, 0)
        m.hook(TAIL, self.on_tail, 0)

    def on_pdata(self, e):
        self.calls.append(("pdata", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.pdata_ptr

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return ASSERT_RET

    def on_report(self, e):
        self.calls.append(("report", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_fatal(self, e):
        code = e.arg(0)
        self.calls.append(("fatal", code))
        self.fatal_code = code
        raise FatalStop()

    def on_free(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                             e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_alloc(self, e):
        pool = e.mu.reg_read(UC_X86_REG_ECX)
        size = e.mu.reg_read(UC_X86_REG_EDX)
        block = e.alloc(size, zero=False)
        e.mu.mem_write(block, pattern(size, self.pattern_seed))
        self.calls.append(("alloc", pool, size, e.arg(0), e.arg(1), e.arg(2)))
        return block

    def on_memset(self, e):
        dst, val, n = e.arg(0), e.arg(1), e.arg(2)
        self.calls.append(("memset", dst, val, n))
        if n:
            e.mu.mem_write(dst, bytes([val & 0xFF]) * n)
        return 0

    def on_tail(self, e):
        self.calls.append(("tail", e.mu.reg_read(UC_X86_REG_ECX),
                             e.mu.reg_read(UC_X86_REG_EDX)))
        return self.tail_answer

    def setup(self, spec):
        """(count, has_lists, null_pdata, tail_answer, arg2, seed): the unit,
        the pool, the player data and the fake table behind 0x744304."""
        (count, has_lists, null_pdata, tail_answer, arg2, seed) = spec
        m = self.machine
        self.calls = []
        self.fatal_code = None
        self.tail_answer = tail_answer
        self.pattern_seed = seed & 0x7F
        unit = m.alloc(0x40)
        pool = m.alloc(0x20)
        m.w32(unit + 0x1C, pool)
        pdata = m.alloc(0x80)
        if has_lists:
            pre = m.alloc(0x10)
            m.w32(pdata + 0x44, pre)
        else:
            pre = 0
        m.w32(self.table + COUNT_OFF, count)
        self.pdata_ptr = 0 if null_pdata else pdata
        brk0 = m.brk                           # the hook blocks follow, in order
        return {"unit": unit, "pool": pool, "pdata": pdata, "pre": pre,
                "count": count, "arg2": arg2, "tail_answer": tail_answer,
                "null_pdata": null_pdata, "b1": brk0, "b2": brk0 + 16}

    def run(self, case):
        """The call; (eax, None) on the return path, (None, code) on the
        fatal path."""
        try:
            eax = self.machine.call(FUNC, ecx=case["unit"],
                                    edx=case["arg2"], limit=CALL_LIMIT)
            eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
            esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
            if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
                raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
            return eax, None
        except FatalStop:
            return None, self.fatal_code

    def observe(self, case, eax, fatal):
        m = self.machine
        result = {"calls": list(self.calls), "fatal": fatal, "eax": eax}
        if fatal is None:
            result["pdata44"] = m.r32(case["pdata"] + 0x44)
            result["struct0"] = m.r32(case["b1"])
            result["array"] = bytes(m.read(case["b2"], 12 * case["count"]))
        else:
            result["pdata44"] = None
            result["struct0"] = None
            result["array"] = None
        return result


def fixed_cases():
    """(count, has_lists, null_pdata, tail_answer, arg2, seed): a plain build,
    a zero row count, the free branch, the fatal path, a one-row build with
    old lists, the documented 36-row maximum, a wide build with zero words,
    and a two-row build."""
    return [
        (3, False, False, 0x11111111, 0x22222222, 1),
        (0, False, False, 0x33333333, 0x44444444, 2),
        (5, True, False, 0x55555555, 0x66666666, 3),
        (7, False, True, 0x77777777, 0x88888888, 4),
        (1, True, False, 0x99999999, 0x12345678, 5),
        (36, False, False, 0xABCDEF01, 0x0F0F0F0F, 6),
        (100, True, False, 0, 0, 7),
        (2, False, False, 0x5A5A5A5A, 0xA5A5A5A5, 8),
    ]


def random_case(rng):
    """A random row count, old-lists flag, fatal flag and words."""
    return (rng.randrange(0, 41), rng.randrange(2), rng.randrange(8) == 0,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    unit = case["unit"]
    if case["null_pdata"]:
        if mutation == "fatal_path_dropped":
            return {"calls": [("pdata", unit)], "fatal": None, "eax": 0,
                    "pdata44": None, "struct0": None, "array": None}
        code = 0 if mutation == "fatal_code_wrong" else M32
        calls = [("pdata", unit), ("assert", ASSERT_LINE),
                 ("report", EMPTY_STRING, ASSERT_RET, ASSERT_LINE),
                 ("fatal", code)]
        return {"calls": calls, "fatal": code, "eax": None,
                "pdata44": None, "struct0": None, "array": None}
    calls = [("pdata", unit)]
    has_lists = case["pre"] != 0
    want_free = (not has_lists) if mutation == "free_branch_inverted" \
        else has_lists
    if want_free:
        if mutation == "free_args_swapped":
            calls.append(("free", case["arg2"], unit))
        else:
            calls.append(("free", unit, case["arg2"]))
    count = case["count"]
    mult = 8 if mutation == "array_mult_wrong" else 12
    size1 = 8 if mutation == "alloc_size_wrong" else 4
    size2 = wrap(mult * count)
    line1, line2 = (LINE_ARRAY, LINE_STRUCT) \
        if mutation == "alloc_lines_swapped" else (LINE_STRUCT, LINE_ARRAY)
    file_arg = 0 if mutation == "file_arg_wrong" else FILE_ARG
    flag = 1 if mutation == "alloc_flag_wrong" else 0
    calls.append(("alloc", case["pool"], size1, file_arg, line1, flag))
    calls.append(("alloc", case["pool"], size2, file_arg, line2, flag))
    n = wrap(size2 - 4) if mutation == "memset_size_wrong" else size2
    calls.append(("memset", case["b2"], 0, n))
    if mutation == "tail_args_swapped":
        calls.append(("tail", case["arg2"], unit))
    else:
        calls.append(("tail", unit, case["arg2"]))
    return {"calls": calls, "fatal": None, "eax": case["tail_answer"],
            "pdata44": 0 if mutation == "struct_store_skipped" else case["b1"],
            "struct0": 0 if mutation == "array_store_skipped" else case["b2"],
            "array": bytes(size2)}


MUTATIONS = ("fatal_code_wrong", "fatal_path_dropped",
             "free_branch_inverted", "free_args_swapped",
             "alloc_size_wrong", "alloc_lines_swapped", "alloc_flag_wrong",
             "file_arg_wrong", "struct_store_skipped", "array_store_skipped",
             "memset_size_wrong", "array_mult_wrong", "tail_args_swapped")

OBSERVABLES = ("calls", "fatal", "eax", "pdata44", "struct0", "array")


class EmuFailure(RuntimeError):
    """The emulator could not complete a case: never a mutation catch."""


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax, fatal = rig.run(case)
            got = rig.observe(case, eax, fatal)
        except (RuntimeError, struct.error) as err:
            raise EmuFailure(f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}") from None
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    try:
        difference = check(rig, args.seed, args.count)
    except EmuFailure as err:
        raise SystemExit(f"FAIL {err}") from None
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} pet_lists_alloc")
    if args.mutation_check:
        fixed = len(fixed_cases())
        for mutation in MUTATIONS:
            try:
                caught = check(rig, args.seed, fixed, mutation)
            except EmuFailure as err:
                raise SystemExit(f"FAIL mutation {mutation}: {err}") from None
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()