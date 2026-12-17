# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's SFile chunk search, FUN_0041b210.

Run: cd tools/emu; .venv/bin/python -u sfile_find_chunk.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0041b210

A walk over the 8-byte chunk headers of an SFile stream. ESI carries the
handle, EBX the 4cc to look for and EDI a two-dword output (the chunk size
at +0 and the stream position at +4). A plain `RET`, no stack words.

Each step reads 8 bytes through `FUN_0041b050` (names.tsv's sfile_read5,
stdcall: the handle, a buffer, 8 and two zeros). When the first dword of the
header equals EBX, the chunk is found: the size word goes to [EDI], then
`FUN_004165a0` (SFileSetFilePointer, stdcall: handle, 0, 0, method 1) gives
the position just past the header, that value goes to [EDI+4] and the answer
is 1 when it is not -1. Otherwise the header's size word is skipped with
SFileSetFilePointer(handle, size, 0, 1); a -1 answer ends the walk with 0,
else the next header is read and a 0 answer (the stream ended) also ends the
walk with 0.

The rig hooks both callees: the read hook writes the next scripted header
into the buffer it is handed (0 when the script runs out) and the seek hook
answers from a scripted list of positions (-1 possible). Two call sites were
measured with XrefsTo (2026-12-17), both in `FUN_0041b280`
(sfile_open_wave_stream): 0x41b417 looks for 'fmt ' and 0x41b49d for 'data'.
Fixed cases cover an immediate hit, a stream with no header, one miss then a
hit, a seek failure, a stream end after a skip, a hit whose position call
answers -1, two misses then a hit, and a zero 4cc with a zero size; more are
random. `--mutation-check` plants defects in the model and requires each to
be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41B210
READ5 = 0x41B050                               # sfile_read5(handle, buf, 8, 0, 0)
SETPOINTER = 0x4165A0                          # SFileSetFilePointer(h, off, high, method)
OUT_SIZE = 8                                   # the two output dwords
GUARD_SIZE = 4
GUARD_FILL = 0xC7
FMT4CC = 0x20746D66                            # 'fmt '
DATA4CC = 0x61746164                          # 'data'
HANDLE = 0x51F151F1                            # the handle word the rig passes
LIMIT = 400
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One walk: the header script, the seek answers and the search word."""

    def __init__(self, machine, headers=((FMT4CC, 0x20),), seek_rets=(0x28,),
                 search=FMT4CC):
        self.header_script = tuple(tuple(h) for h in headers)
        self.seek_script = tuple(seek_rets)
        self.search = search & 0xFFFFFFFF
        self.handle = HANDLE
        self.out = machine.alloc(OUT_SIZE + GUARD_SIZE)
        self.guard = bytes((GUARD_FILL,)) * GUARD_SIZE
        self.arm(machine)

    def arm(self, machine):
        """Reset the output block and the two scripts."""
        machine.mu.mem_write(self.out, bytes((GUARD_FILL,)) * (OUT_SIZE + GUARD_SIZE))
        self.headers = list(self.header_script)
        self.seek_rets = list(self.seek_script)


def predict(case, claim=None):
    """The calls, the answer and the output record the walk should produce."""
    calls = []
    seeks = list(case.seek_rets)
    reads = list(case.headers)

    def do_read():
        if claim == "read_bytes_wrong":
            calls.append(("read", case.handle, 4, 0, 0))
        elif claim == "read_extra_word_wrong":
            calls.append(("read", case.handle, 8, 1, 0))
        else:
            calls.append(("read", case.handle, 8, 0, 0))
        return reads.pop(0) if reads else None

    def do_seek(offset, high=0, method=1):
        if claim == "skip_method_wrong" and offset != 0:
            method = 0
        if claim == "match_method_wrong" and offset == 0:
            method = 0
        if claim == "match_high_wrong" and offset == 0:
            high = 1
        if claim == "skip_records_high_wrong" and offset != 0:
            high = 1
        calls.append(("seek", case.handle, offset, high, method))
        return seeks.pop(0) if seeks else 0

    def eof_answer():
        return 1 if claim == "eof_answer_one" else 0

    header = do_read()
    if header is None:
        return ("done", eof_answer(), calls, None)
    seen_second = False
    while True:
        hit = header[0] == case.search
        if claim == "id_check_inverted":
            hit = header[0] != case.search
        if claim == "id_checked_once" and seen_second:
            hit = True
        if hit:
            offset = header[1] if claim == "match_offset_wrong" else 0
            position = do_seek(offset)
            answer = 0 if position == -1 else 1
            if claim == "answer_inverted":
                answer = 1 if position == -1 else 0
            elif claim == "answer_always_one":
                answer = 1
            if claim in ("out_size_not_stored", "out_swapped", "out_pos_not_stored"):
                record = None
                if claim == "out_swapped":
                    record = (position, header[1])
                return ("done", answer, calls, record)
            return ("done", answer, calls, (header[1], position))
        seen_second = True
        offset = 0 if claim == "skip_offset_zero" else header[1]
        position = do_seek(offset)
        if position == -1 and claim != "skip_fail_continues":
            return ("done", 0, calls, None)
        following = do_read()
        if following is None:
            return ("done", eof_answer(), calls, None)
        header = following


def run(machine, case):
    return machine.call(FUNC, limit=LIMIT,
                        regs={"esi": case.handle, "ebx": case.search, "edi": case.out})


class World:
    """The rig: the read hook feeds scripted headers, the seek hook scripted answers."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        self.seeks = []
        machine.hook(READ5, self.on_read, 5)
        machine.hook(SETPOINTER, self.on_seek, 4)

    def reset(self, case):
        self.calls = []
        self.case = case
        self.seeks = list(case.seek_rets)
        case.arm(self.machine)

    def on_read(self, machine):
        self.calls.append(("read", machine.arg(0), machine.arg(2), machine.arg(3),
                           machine.arg(4)))
        if self.case.headers:
            ident, size = self.case.headers.pop(0)
            machine.mu.mem_write(machine.arg(1),
                                 ident.to_bytes(4, "little") + size.to_bytes(4, "little"))
            return 8
        return 0

    def on_seek(self, machine):
        self.calls.append(("seek", machine.arg(0), machine.arg(1), machine.arg(2),
                           machine.arg(3)))
        return self.seeks.pop(0) if self.seeks else 0


def verify(machine, world, case, claim=None):
    """One real walk against the model, or against a bent model when claimed."""
    world.reset(case)
    kind, answer, want_calls, want_out = predict(case, claim)
    got = run(machine, case)
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    if want_out is None:
        found = machine.read(case.out, OUT_SIZE)
        if found != bytes((GUARD_FILL,)) * OUT_SIZE:
            diffs.append(f"the output block is {found.hex()}, the model wants it untouched")
    else:
        size, position = want_out
        for offset, wanted, label in ((0, size, "the size word"), (4, position, "the position word")):
            found = machine.r32(case.out + offset)
            if found != wanted & 0xFFFFFFFF:
                diffs.append(f"{label} at {case.out + offset:#x} is {found:#x}, "
                             f"the model wants {wanted & 0xFFFFFFFF:#x}")
    tail = machine.read(case.out + OUT_SIZE, GUARD_SIZE)
    if tail != case.guard:
        diffs.append(f"the guard tail is {tail.hex()}, the model wants {case.guard.hex()}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = case.search + 1 if claim == "ebx_clobbered" else case.search
    esi_want = case.handle + 1 if claim == "esi_clobbered" else case.handle
    edi_want = case.out + 1 if claim == "edi_clobbered" else case.out
    ebp_want = 1 if claim == "ebp_not_restored" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "read_bytes_wrong",
    "read_extra_word_wrong",
    "id_check_inverted",
    "id_checked_once",
    "skip_offset_zero",
    "skip_method_wrong",
    "skip_fail_continues",
    "skip_records_high_wrong",
    "match_offset_wrong",
    "match_method_wrong",
    "match_high_wrong",
    "out_size_not_stored",
    "out_pos_not_stored",
    "out_swapped",
    "answer_inverted",
    "answer_always_one",
    "eof_answer_one",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_not_restored",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                     # an immediate hit
        Case(machine, headers=(), seek_rets=(0,)),                         # no header to read
        Case(machine, headers=((0x11111111, 4), (FMT4CC, 0x10)),
             seek_rets=(0x10, 0x14)),                                      # one miss, then a hit
        Case(machine, headers=((0x11111111, 4),), seek_rets=(-1,)),        # the skip fails
        Case(machine, headers=((0x11111111, 4),), seek_rets=(0x10,)),      # the stream ends
        Case(machine, headers=((DATA4CC, 0x100),), seek_rets=(-1,),
             search=DATA4CC),                                              # the hit's position is -1
        Case(machine, headers=((0xAAAAAAAA, 8), (0xBBBBBBBB, 0xC), (FMT4CC, 0x18)),
             seek_rets=(0x20, 0x2C, 0x38)),                                # two misses, then a hit
        Case(machine, headers=((0, 0),), seek_rets=(0,), search=0),        # a zero 4cc, zero size
    ]


def random_cases(rng, machine, count):
    """Random walks: header scripts, seek answers and search words."""
    pool = (FMT4CC, DATA4CC, 0, 0x11111111)
    cases = []
    for _ in range(count):
        search = rng.choice(pool)
        length = rng.randrange(0, 5)
        headers = []
        for index in range(length):
            ident = search if rng.random() < 0.4 else rng.choice(pool)
            headers.append((ident, rng.choice((0, 4, 8, 0x10, rng.randrange(0x100)))))
        if rng.random() < 0.7:
            headers.append((search, rng.choice((0, 8, 0x18))))
        seek_rets = [rng.choice((0, 8, 0x10, 0x28, -1, rng.randrange(0x100)))
                     for _ in range(length + 2)]
        cases.append(Case(machine, headers=tuple(headers), seek_rets=tuple(seek_rets),
                          search=search))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"search {case.search:#x}, headers {case.header_script}, "
            f"seek answers {case.seek_script}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_0041b210 sfile_find_chunk")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_0041b210.{claim}")
            print(f"caught FUN_0041b210.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()