# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00411CD0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_mem_sections_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00411cd0

`FUN_00411CD0` (0x411cd0..0x411d31, 97 bytes) is the one-time init of the
Storm tracked allocator's 256 bucket locks and of the two debug switches the
allocator reads.  It takes no argument and ends in a plain `ret`:

    00411cd0  CMP dword ptr [0x007788d0],0x0     ; the "already run" guard
    00411cd7  JNZ 0x00411d30                     ; set: return at once
    00411cd9  PUSH EBX / PUSH ESI / PUSH EDI
    00411cdc  PUSH 0x7784c4 ; PUSH 0x0 ; PUSH 0x6cecbc ; PUSH 0x6cecb0
    00411ced  CALL 0x00414f10                    ; "Internal" / "Debug Memory"
    00411cf2  PUSH 0x776cbc ; PUSH 0x0 ; PUSH 0x6ceca0 ; PUSH 0x6cecb0
    00411d03  CALL 0x00414f10                    ; "Internal" / "Protect Memory"
    00411d08  MOV EBX,dword ptr [0x006cc210]     ; the InitializeCriticalSection import
    00411d0e  MOV ESI,0x776cc0                   ; the section array
    00411d13  MOV EDI,0x100                      ; 256 of them
    00411d18  PUSH ESI / CALL EBX / ADD ESI,0x18 / SUB EDI,0x1 / JNZ 0x00411d18
    00411d23  POP EDI / POP ESI
    00411d25  MOV dword ptr [0x007788d0],0x1
    00411d2f  POP EBX
    00411d30  RET

`FUN_00414F10` is the registry dword reader the other option loaders use
(`chat-ignorelist.md`, `frontier-ring.md`): a cdecl helper taking four words,
(key, value name, flags, `uint *out`) and removed by the callee with `ret 0x10`
at `0x414f74`.  The three constants are the strings at `0x6cecb0` ("Internal"),
`0x6cecbc` ("Debug Memory") and `0x6ceca0` ("Protect Memory"), read back from
the image with `DumpBytes 0x6ceca0 0x6cecd0 0x10`.  `0x6cc210` is the
`InitializeCriticalSection` slot of the PE import directory; `emu.py`'s
`w_InitializeCriticalSection` returns `(0, 1)`, the callee taking and popping
the one word.

The oracle hooks the registry reader twice (once per call site, so the four
words of each call are recorded) and answers it with a sentinel that is also
written to the `out` pointer, so the two globals show what the read produced.
The observables of a case are the ordered call log (the reader's key, value
name, flags and out pointer, and the section pointers the import was entered
with), the two globals, the guard word, the seven dwords that surround the
section array and must keep their sentinels, the junk values EBX/ESI/EDI leave
with, the returned EAX, the ESP after the `ret` and EIP == `emu.RET_MAGIC`.

The fixed cases cover the guard at 0 and 1 (with a guard of 2 as well), the
reader answering 0, 1 and a non-zero value that is not 1, the two names being
read in the code order, and the section array starting at `0x776cc0` with a
stride of 0x18 for 0x100 entries.  The random cases draw the guard, the two
answers and the junk registers.  `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught.  Checks game.exe only: d2d
has no counterpart of this init (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x411CD0
NAME = "storm_mem_sections_init"
REG_READER = 0x414F10                   # the registry dword reader, cdecl, ret 0x10
INIT_CS_IMPORT = 0x6CC210               # the InitializeCriticalSection slot
GUARD = 0x7788D0                        # the "already run" word
DEBUG_MEM = 0x7784C4                    # "Debug Memory", the first read's out
PROTECT_MEM = 0x776CBC                  # "Protect Memory", the second read's out
SECTIONS = 0x776CC0                     # the CRITICAL_SECTION array
STRINGS = {"internal": 0x6CECB0, "debug": 0x6CECBC, "protect": 0x6CECA0}
SECTION_STRIDE = 0x18
SECTION_COUNT = 0x100
# dwords that sit next to the section array and must keep their sentinels
NEIGHBOURS = (0x776CB8, 0x776CBC, 0x776CC0, 0x776CC4, 0x7784C0, 0x7784C8)
READER_WORDS = 4                        # (key, value name, flags, out)
CALL_LIMIT = 200_000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_TOP - 4                  # ESP at the first instruction
JUNK = {"ebx": 0x88888888, "esi": 0x99999999, "edi": 0xAAAAAAAA}
GUARD_SET = 1


def sentinels():
    out = {GUARD: 0xBEEF0000, DEBUG_MEM: 0xDEAD0001, PROTECT_MEM: 0xDEAD0002}
    for addr in NEIGHBOURS:
        out[addr] = 0x5A5A0000 + (addr & 0xFFFF)
    return out


SENTINELS = sentinels()
WATCHED = tuple(sorted(set(SENTINELS)))


def fixed_cases():
    """(guard, debug answer, protect answer).  The guard is the branch, the two
    answers are what the registry reader produces for the two names."""
    return [
        (0, 0, 0),                      # nothing in the registry: both stay 0
        (0, 1, 0),                      # "Debug Memory" set
        (0, 0, 1),                      # "Protect Memory" set
        (0, 1, 1),
        (0, 7, 3),                      # answers that are not 0 and not 1
        (0, 0xFFFFFFFF, 0x80000000),    # the extremes
        (GUARD_SET, 0, 0),              # the guard set: nothing runs
        (GUARD_SET, 5, 6),
        (2, 1, 1),                      # any non-zero guard returns at once
    ]


def random_case(rng):
    guard = rng.choice([0, 0, GUARD_SET, rng.randrange(0, 3), rng.getrandbits(32)])
    answers = []
    for _ in range(2):
        answers.append(rng.choice([
            0, 1, rng.getrandbits(32), rng.getrandbits(8),
            rng.choice([0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]),
        ]))
    return (guard & 0xFFFFFFFF, answers[0] & 0xFFFFFFFF, answers[1] & 0xFFFFFFFF)


def reads(mutation=None):
    """The two registry reads in code order: (key, value name, flags, out)."""
    pairs = (
        (STRINGS["internal"], STRINGS["debug"], DEBUG_MEM),
        (STRINGS["internal"], STRINGS["protect"], PROTECT_MEM),
    )
    if mutation == "second_key_swapped":
        pairs = (pairs[0], (STRINGS["protect"], STRINGS["protect"], PROTECT_MEM))
    elif mutation == "names_swapped":
        pairs = ((STRINGS["internal"], STRINGS["protect"], DEBUG_MEM),
                 (STRINGS["internal"], STRINGS["debug"], PROTECT_MEM))
    elif mutation == "second_read_skipped":
        pairs = pairs[:1]
    elif mutation == "third_read_added":
        pairs = pairs + ((STRINGS["internal"], STRINGS["protect"], PROTECT_MEM),)
    if mutation == "out_pointers_swapped":
        pairs = (pairs[0][:2] + (PROTECT_MEM,), pairs[1][:2] + (DEBUG_MEM,))
    log = []
    for key, value_name, out in pairs:
        flags = 0
        if mutation == "flags_nonzero":
            flags = 1
        log.append(("read", key, value_name, flags, out))
    return log


def model(case, mutation=None):
    """What FUN_00411CD0 should do, from its disassembly.  The expectation is
    built from the inputs only, never from the run."""
    guard_in, debug_answer, protect_answer = case
    state = dict(SENTINELS)
    state[GUARD] = guard_in & 0xFFFFFFFF      # the guard keeps its value when set
    log = []
    sections = []
    if guard_in != 0 and mutation != "guard_test_ignored":
        already_run = True
    else:
        already_run = False
    if not already_run:
        for entry in reads(mutation):
            _, key, value_name, flags, out = entry
            log.append(entry)
            answer = debug_answer if out == DEBUG_MEM else protect_answer
            if mutation == "answer_from_first":
                answer = debug_answer
            elif mutation == "answer_always_zero":
                answer = 0
            state[out] = answer & 0xFFFFFFFF
        for index in range(SECTION_COUNT):
            sections.append((SECTIONS + index * SECTION_STRIDE) & 0xFFFFFFFF)
        if mutation == "stride_0x1c":
            sections = [(SECTIONS + index * 0x1C) & 0xFFFFFFFF
                        for index in range(SECTION_COUNT)]
        elif mutation == "count_0xff":
            sections = [(SECTIONS + index * SECTION_STRIDE) & 0xFFFFFFFF
                        for index in range(0xFF)]
        elif mutation == "sections_offset":
            sections = [(SECTIONS + 0x18 + index * SECTION_STRIDE) & 0xFFFFFFFF
                        for index in range(SECTION_COUNT)]
        log.extend(("init_cs", pointer) for pointer in sections)
        guard = GUARD_SET
        if mutation == "guard_two":
            guard = 2
        elif mutation == "guard_not_set":
            guard = 0
        state[GUARD] = guard & 0xFFFFFFFF
    return {
        "log": tuple(log),
        "globals": {addr: state[addr] for addr in WATCHED},
        "ebx": JUNK["ebx"],
        "esi": JUNK["esi"],
        "edi": JUNK["edi"],
        "esp": ENTRY_ESP + 4,
    }


MUTATIONS = (
    "guard_test_ignored", "guard_not_set", "guard_two", "names_swapped",
    "second_key_swapped", "second_read_skipped", "third_read_added",
    "out_pointers_swapped", "flags_nonzero", "answer_from_first",
    "answer_always_zero", "stride_0x1c", "count_0xff", "sections_offset",
)

KEYS = ("log", "globals", "ebx", "esi", "edi", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


class Rig:
    """One emulator; every case rewrites the watched dwords and hooks the two
    callees, so the run records what the init asked for."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.answers = [0, 0]
        machine = self.machine
        machine.hook(REG_READER, self.on_read, READER_WORDS)
        # the import slot already holds a stub, and Emu.hook refuses an address
        # it knows, so the slot is replaced directly
        self.init_cs_slot = machine.r32(INIT_CS_IMPORT)
        machine.slots[self.init_cs_slot] = ("init_cs", lambda e: (self.on_init_cs(e), 1))

    def on_read(self, machine):
        """The registry reader takes (key, value name, flags, out) and stores
        its answer through the last word."""
        key, value_name, flags, out = (machine.arg(i) for i in range(READER_WORDS))
        answer = self.answers[min(len(self.log), len(self.answers) - 1)]
        machine.w32(out, answer)
        self.log.append(("read", key, value_name, flags, out))
        return 1

    def on_init_cs(self, machine):
        """InitializeCriticalSection takes the section pointer."""
        self.log.append(("init_cs", machine.arg(0)))
        return 0

    def run(self, guard, debug_answer, protect_answer):
        machine = self.machine
        for addr in WATCHED:
            machine.w32(addr, SENTINELS[addr])
        machine.w32(GUARD, guard & 0xFFFFFFFF)
        self.answers = [debug_answer & 0xFFFFFFFF, protect_answer & 0xFFFFFFFF]
        self.log.clear()
        machine.call(FUNC, regs=dict(JUNK), limit=CALL_LIMIT)
        return {
            "log": tuple(self.log),
            "globals": {addr: machine.r32(addr) for addr in WATCHED},
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"  caught: {mutation}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} ({NAME})")


if __name__ == "__main__":
    main()