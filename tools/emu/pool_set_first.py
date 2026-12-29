# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's pool first-word setter FUN_00409ff0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python pool_set_first.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00409ff0

    00409ff0  PUSH EBP
    00409ff1  MOV EBP,ESP
    00409ff3  PUSH ESI
    00409ff4  MOV ESI,dword ptr [EBP + 0x8]  ; the pool; zero means the global one
    00409ff7  TEST ESI,ESI
    00409ff9  JNZ 0x0040a000
    00409ffb  MOV ESI,0x74f104               ; the global pool of FUN_00409dd0
    0040a000  CMP dword ptr [ESI + 0x1c],0x0 ; no sub-pools: nothing to do at all
    0040a004  JZ 0x0040a01e
    0040a006  PUSH EDI
    0040a007  LEA EDI,[ESI + 0x4]            ; the pool's own lock, at +4
    0040a00a  PUSH EDI
    0040a00b  CALL dword ptr [0x006cc218]    ; EnterCriticalSection
    0040a011  MOV EAX,dword ptr [EBP + 0xc]  ; the value, the second stack word
    0040a014  PUSH EDI
    0040a015  MOV dword ptr [ESI],EAX        ; stored while the lock is still held
    0040a017  CALL dword ptr [0x006cc214]    ; LeaveCriticalSection
    0040a01d  POP EDI
    0040a01e  POP ESI
    0040a01f  POP EBP
    0040a020  RET                            ; the caller removes its two words

(`Disasm 00409FF0..0040A0B0`, 176 bytes, read on 2026-12-21; this function ends at the `RET` of
0x40a020 and 0x40a040 starts the next one.) A cdecl setter over two stack words: ECX a pool and
EDX a value, with zero in the first taking the global pool at `0x74f104`. A pool whose +0x1c is
zero is left alone entirely — no lock, no store. Otherwise its own critical section at +4 is
entered, its first dword takes EDX and that section is left; only ESI and EDI are put back and
EAX holds whatever the leave answers.

The two slots are the CRT's `EnterCriticalSection` (`0x6cc218`) and `LeaveCriticalSection`
(`0x6cc214`), each taking one stack word, as the pool code beside it uses them; the stand-ins this
oracle plants in them record their argument and read the first dword at that moment, so a store
outside the pair of calls shows.

names.tsv:37 and src-frontier.md:19 name this `pool_set_first`;
`XrefsTo 00409ff0` puts its two callers at 0x44b8b8 in `FUN_0044b8a0` (the app start) and
0x44f52f in `FUN_0044f360`, both pushing a zero pool and the value 1.

A case lays out one pool block, plants what it needs at `0x74f104` when the argument is zero, and
calls with two stack words. The observables are the ordered lock log with each argument and the
first dword as it stood then, every byte of both pools, EAX at the end, ESP there, ECX/EDX and
EBX/ESI/EDI/EBP back at what came in, and EIP == emu.RET_MAGIC. `--mutation-check` plants one
defect at a time in the model: `default_pool_not_used`, `sub_pool_gate_dropped`,
`gate_test_inverted`, `lock_argument_not_the_lock`, `store_outside_the_lock`,
`unlock_before_the_store`, `store_offset_wrong`, `value_not_stored`,
`first_word_forwarded`, `esi_not_restored` and `ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x409FF0
GLOBAL_POOL = 0x74F104            # the pool FUN_00409dd0 leaves behind, for a zero argument
ENTER_IMPORT = 0x6CC218           # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214           # the LeaveCriticalSection slot
FIRST_WORD_OFF = 0x0              # where EDX lands
LOCK_OFF = 0x4                    # the pool's own critical section, passed to both calls
SUB_POOL_OFF = 0x1C               # a zero here leaves the pool alone
BLOCK_SIZE = 0x40

MASK32 = 0xFFFFFFFF
ENTER_ANSWER = 0xE7E7E7E7         # what the two stand-ins answer
LEAVE_ANSWER = 0x1E1E1E1E
# Registers a caller leaves behind. This function restores ESI and EDI and never touches EBX.
INCOMING_EAX = 0x1D2ADA
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ECX = 0xD2EDA5B
INCOMING_EDX = 0x4764E0A
INCOMING_ESI = 0x409FF0A           # not either pool's address, so a missing pop shows
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a pool holds around its fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One pool's first dword and sub-pool count, the value handed over and what stands at the
    global pool when the argument is zero."""

    def __init__(self, first=0xFEEDFACE, sub_pools=2, value=1, null_pool=False):
        self.first = first & MASK32
        self.sub_pools = sub_pools & MASK32
        self.value = value & MASK32
        self.null_pool = null_pool

    def __repr__(self):
        pool = "global" if self.null_pool else f"first {self.first:#x}"
        return (f"{pool}, sub-pools={self.sub_pools:#x}, "
                f"value={self.value:#x}")


class Rig:
    """One emulator; the two import slots hold stand-ins that log what they were given."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.log = ()
        self.first_word = 0
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def on_enter(self, machine):
        """The pool's lock; the first dword as it stood when the lock went in."""
        self.log += (("enter", machine.arg(0), machine.r32(machine.arg(0) - LOCK_OFF)),)
        return ENTER_ANSWER, 1

    def on_leave(self, machine):
        """The same lock; by then the store has happened, so it reads the new word."""
        self.log += (("leave", machine.arg(0), machine.r32(machine.arg(0) - LOCK_OFF)),)
        return LEAVE_ANSWER, 1

    def plant_global(self, case):
        """What stands at the global pool for a call that names no pool of its own."""
        data = bytearray(fill(BLOCK_SIZE, 0x5B))
        data[FIRST_WORD_OFF:FIRST_WORD_OFF + 4] = (case.first & MASK32).to_bytes(4, "little")
        data[SUB_POOL_OFF:SUB_POOL_OFF + 4] = \
            (case.sub_pools & MASK32).to_bytes(4, "little")
        self.machine.mu.mem_write(GLOBAL_POOL, bytes(data))

    def run(self, case):
        """Lay out the pool and call FUN_00409ff0 with two stack words."""
        machine = self.machine
        pool = machine.alloc(BLOCK_SIZE + 16)
        data = bytearray(fill(BLOCK_SIZE, 0x2A))
        for offset, word in ((FIRST_WORD_OFF, case.first), (SUB_POOL_OFF, case.sub_pools),
                             (LOCK_OFF, 0x882004)):
            data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
        machine.mu.mem_write(pool, bytes(data))
        before = bytes(machine.read(pool, BLOCK_SIZE))     # what it held before the call
        self.plant_global(case)
        global_before = bytes(machine.read(GLOBAL_POOL, BLOCK_SIZE))

        self.log = ()
        returned = machine.call(FUNC, 0 if case.null_pool else pool, case.value,
                                limit=1000, ecx=INCOMING_ECX, edx=INCOMING_EDX,
                                regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX,
                                      "esi": INCOMING_ESI,
                                      "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "pool": pool,
            "before": before,
            "global_before": global_before,
            "log": self.log,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "local_after": bytes(machine.read(pool, BLOCK_SIZE)),
            "global_after": bytes(machine.read(GLOBAL_POOL, BLOCK_SIZE)),
            "value": case.value,
        }


ARGUMENTS = 2
# A bare RET pops only the return word, so the caller's two words are still there when it ends.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * ARGUMENTS


def store(data, offset, value):
    """A copy of a block's bytes with one word replaced."""
    out = bytearray(data)
    out[offset:offset + 4] = (value & MASK32).to_bytes(4, "little")
    return bytes(out)


def word_at(block, offset):
    """One word of a block as the emulator holds it."""
    return int.from_bytes(block[offset:offset + 4], "little")


def model(case, got, mutation=None):
    """What it does: a zero argument names the global pool; a pool whose +0x1c is zero is left
    alone — no lock and no store; otherwise its lock at +4 goes in, the first dword takes EDX and
    that lock goes out. Only ESI and EDI are put back and nothing else changes."""
    if case.null_pool and mutation == "default_pool_not_used":
        # A port that never substitutes the global pool reads through a null pointer, so it does
        # nothing at all for such a call.
        return idle(got, mutation)

    using_global = case.null_pool
    address = GLOBAL_POOL if using_global else got["pool"]
    before = got["global_before"] if using_global else got["before"]
    first = word_at(before, FIRST_WORD_OFF)
    works = word_at(before, SUB_POOL_OFF) != 0
    if mutation == "sub_pool_gate_dropped":            # one that never looks at it
        works = True
    elif mutation == "gate_test_inverted":
        works = not works

    if not works:
        return idle(got, mutation, address=address, using_global=using_global)

    stored = first                                     # a port that writes the word it found, or none
    if mutation not in ("value_not_stored", "first_word_forwarded"):
        stored = case.value
    offset = LOCK_OFF if mutation == "store_offset_wrong" else FIRST_WORD_OFF
    after = store(before, offset, stored)
    given = address + LOCK_OFF                        # the pool's own lock
    if mutation == "lock_argument_not_the_lock":      # the first word instead of the lock's
        given = address

    # Both calls read the pool's first dword: what a store did to that word is what they see.
    seen_first = first if mutation == "store_offset_wrong" else stored
    log = (("enter", given, first), ("leave", given, seen_first))
    if mutation == "store_outside_the_lock":           # stored before the lock went in
        log = (("enter", given, seen_first), ("leave", given, seen_first))
    elif mutation == "unlock_before_the_store":        # and the lock left before it
        log = (("enter", given, first), ("leave", given, first))

    local_after = after if not using_global else got["before"]
    global_after = after if using_global else got["global_before"]
    return {
        "log": log,
        "eax": LEAVE_ANSWER,                          # what the leave answers is EAX at the end
        "ecx": INCOMING_ECX,
        "edx": INCOMING_EDX,
        "ebx": INCOMING_EBX,
        "esi": (address if mutation == "esi_not_restored" else INCOMING_ESI),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "local_after": local_after,
        "global_after": global_after,
    }


def idle(got, mutation=None, address=0, using_global=False):
    """A call that does nothing: no lock at all, EDX and both registers as they came."""
    return {
        "log": (),
        "eax": INCOMING_EAX,                          # nothing runs to change it
        "ecx": INCOMING_ECX,
        "edx": INCOMING_EDX,
        "ebx": INCOMING_EBX,
        "esi": (address if mutation == "esi_not_restored" else INCOMING_ESI),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "local_after": got["before"],                  # nothing wrote into either block
        "global_after": got["global_before"],
    }


MUTATIONS = (
    "default_pool_not_used", "sub_pool_gate_dropped", "gate_test_inverted",
    "lock_argument_not_the_lock", "store_outside_the_lock", "unlock_before_the_store",
    "store_offset_wrong", "value_not_stored", "first_word_forwarded", "esi_not_restored",
    "ret_leaves_a_word",
)

KEYS = ("log", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip",
        "local_after", "global_after")


def fixed_cases():
    """A pool that has sub-pools and one that has none, the value at each of its readings, the
    global pool by a zero argument with sub-pools and without."""
    return (
        Case(0xFEEDFACE, 2, 1),
        Case(0x0, 1, 0xFFFFFFFF),
        Case(0x12345678, MASK32, 0x44B8B8),
        Case(0xFEEDFACE, 0, 1),                 # no sub-pools: nothing at all happens
        Case(0xFEEDFACE, 0, 0),
        Case(0xFEEDFACE, 3, 1, null_pool=True),  # the global pool, with sub-pools
        Case(0xFEEDFACE, 0, 1, null_pool=True),  # and without
    )


def random_case(rng):
    return Case(rng.getrandbits(32), rng.choice((0, 0, 1, 2, rng.getrandbits(32))),
                rng.choice((0, 1, MASK32, rng.getrandbits(32))),
                null_pool=rng.random() < 0.3)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} pool_set_first")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()