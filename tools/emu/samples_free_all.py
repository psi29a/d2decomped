# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's samples_free_all FUN_004dfa60 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python samples_free_all.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004dfa60

    004dfa60  CMP dword ptr [0x007c8c78],0x0 ; the samples-allocated gate
    004dfa67  JZ 0x004dfa97          ; a clear gate leaves at once
    004dfa69  PUSH ESI
    004dfa6a  CALL 0x004df800        ; stop everything playing (sound_load_sweep's tail)
    004dfa6f  MOV ESI,0x7c8a78       ; the slot array's first entry
    004dfa74  MOV ECX,dword ptr [ESI]
    004dfa76  CALL 0x005160d0        ; fastcall: that entry's own word (sample_release)
    004dfa7b  MOV dword ptr [ESI],0x0
    004dfa81  ADD ESI,0x20
    004dfa84  CMP ESI,0x7c8c78       ; the address of the gate, so sixteen entries
    004dfa8a  JL 0x004dfa74
    004dfa8c  MOV dword ptr [0x007c8c78],0x0
    004dfa96  POP ESI
    004dfa97  RET

(`Disasm 004DFA60..004DFAA0`, 62 bytes, read on 2026-12-21; `CMP ESI,0x7c8c78` is an immediate, so the
walk stops at the gate's own address and covers exactly the sixteen slots of stride 0x20 from 0x7c8a78.)
No argument, no stack words: with the gate at `DAT_007c8c78` clear it returns without touching anything.
With it set it runs `FUN_004df800` once, then for each of the sixteen entries passes the word stored
there to `FUN_005160d0` — whose own listing takes ECX and asserts on a null one (`Disasm 005160D0`,
2026-12-21) — and clears that word, then zeroes the gate. ESI is saved and put back.

Callers: `XrefsTo 004dfa60` lists 0x4e006c and 0x4e009b (FUN_004e0050), 0x4dfb46 (FUN_004dfaa0) and
0x4e0025 (FUN_004e0000), plus a thunk at 0x4e00c0; names.tsv:1523 already named this `samples_free_all`
and unnamed-frontier.md:189 describes the same shape. This oracle turns that row into a verified claim.

The oracle fills the whole 512-byte slot array with sentinels and plants each entry's word, plants the
gate, then calls with no argument at all. Both callees are hooked (neither takes a stack word) and
recorded. Observables: the log of what ran in which order with which word, every byte of the slot array
afterwards, the gate dword, EAX (the last callee's answer when it ran), EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP.
`--mutation-check` plants one defect at a time in the model: `gate_always_on`, `gate_test_inverted`,
`stop_all_not_called`, `stop_all_runs_last`, `release_not_called`, `release_argument_is_the_slot_address`,
`release_sees_the_cleared_word`, `entry_not_cleared`, `first_entry_skipped`, `last_entry_skipped`,
`stride_wrong`, `gate_left_set`, `esi_not_restored`, `eax_left_as_it_came`, `edx_clobbered`,
`ebx_clobbered`, `edi_clobbered`, `ebp_not_passed_on` and `stack_imbalanced`.

d2d has no counterpart of this teardown compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DFA60                     # samples_free_all: no argument, no stack words
GATE = 0x7C8C78                     # DAT_007c8c78: the samples-allocated gate, cleared at the end
SLOT_BASE = 0x7C8A78                # entry i sits here; its +0 word is what gets freed and cleared
STRIDE = 0x20
SLOTS = 16                          # (GATE - SLOT_BASE) // STRIDE
STOP_ALL = 0x4DF800                 # runs once, ahead of the slots
RELEASE = 0x5160D0                  # fastcall ECX an entry's word; asserts on a null one

# The registers a caller leaves behind. ESI is saved and put back by this function.
INCOMING_EAX = 0xD1CE00D1
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xBEEFBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000
STOP_ALL_ANSWER = 0xC0FFEE11        # what a hooked FUN_004df800 leaves in EAX
RELEASE_ANSWER = 0xABCD1234         # and what a hooked FUN_005160d0 does

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """The gate's value, the sixteen entries' words and what each hooked callee answers."""

    def __init__(self, gate=0x1234, words=(), stop_all_answer=STOP_ALL_ANSWER,
                 release_answer=RELEASE_ANSWER):
        self.gate = mask(gate)
        self.words = tuple(mask(word) for word in words)
        self.stop_all_answer = mask(stop_all_answer)
        self.release_answer = mask(release_answer)

    def __repr__(self):
        return f"gate={self.gate:#x} words=[{len(self.words)}] stop={self.stop_all_answer:#x}"


class Rig:
    """One emulator; both callees are hooked and the slot array is filled before every call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.gate = 0
        self.stop_all_answer = STOP_ALL_ANSWER
        self.release_answer = RELEASE_ANSWER
        # Neither callee takes a stack word; both clean nothing.
        self.machine.hook(STOP_ALL, lambda current: self.on_stop_all(current), 0)
        self.machine.hook(RELEASE, lambda current: self.on_release(current), 0)

    def on_stop_all(self, machine):
        read = machine.mu.reg_read
        self.events += (("stop_all", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)),)
        return self.stop_all_answer

    def on_release(self, machine):
        self.events += (("release", machine.mu.reg_read(UC_X86_REG_ECX)),)
        return self.release_answer

    def run(self, case):
        """Plant the gate and a sentinel-filled slot array, then call; return what was asked and left."""
        machine = self.machine
        self.events = ()
        self.gate = case.gate
        self.stop_all_answer = case.stop_all_answer
        self.release_answer = case.release_answer
        machine.mu.mem_write(SLOT_BASE, block_before(case))
        machine.w32(GATE, case.gate)

        eax = machine.call(FUNC, ecx=INCOMING_EAX, edx=INCOMING_EDX, limit=CALL_LIMIT,
                           regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                 "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "slots": bytes(machine.read(SLOT_BASE, STRIDE * SLOTS)),
            "gate": machine.r32(GATE),
            "eax": eax,
            "ebx": read(UC_X86_REG_EBX),
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# No stack words of its own and none it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_before(case):
    """The sentinel-filled slot array with this case's words in the sixteen entries."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(STRIDE * SLOTS))
    for index, word in enumerate(list(case.words) + [0] * (SLOTS - len(case.words))):
        position = index * STRIDE
        data[position: position + 4] = word.to_bytes(4, "little")
    return bytes(data)


def reached_entries(case, mutation=None):
    """The entries this function walks over, as their addresses."""
    first = 1 if mutation == "first_entry_skipped" else 0
    count = SLOTS - 1 if mutation == "last_entry_skipped" else SLOTS
    stride = 4 if mutation == "stride_wrong" else STRIDE
    return [index * stride for index in range(first, count)]


def released_word(case, address, mutation=None):
    """The word an entry hands to FUN_005160d0: the one stored there."""
    if mutation == "release_argument_is_the_slot_address":
        return address
    words = list(case.words) + [0] * (SLOTS - len(case.words))
    index = address // STRIDE
    return words[index] if index < len(words) else 0


def outcome(case, got, mutation=None):
    """What it does: the two callees in order with each entry's word, then that array and the gate."""
    ran = case.gate != 0
    if mutation == "gate_always_on":
        ran = True
    elif mutation == "gate_test_inverted":
        ran = case.gate == 0

    addresses = reached_entries(case, mutation)
    if not ran:
        events = ()
    else:
        releases = tuple(("release", released_word(case, address, mutation)) for address in addresses)
        if mutation == "release_not_called":
            releases = ()
        stop = () if mutation == "stop_all_not_called" else (("stop_all", INCOMING_EAX, INCOMING_EDX),)
        events = (releases + stop) if mutation == "stop_all_runs_last" else (stop + releases)

    data = bytearray(block_before(case))
    if ran:
        for address in addresses:
            if mutation != "entry_not_cleared":
                data[address: address + 4] = (0).to_bytes(4, "little")

    # EAX is the last callee's answer and ECX the word the last entry held; both are what came in
    # when the gate left before any of it ran.
    if not ran:
        eax_expected, ecx_expected = INCOMING_EAX, INCOMING_EAX
    elif addresses:
        eax_expected = case.release_answer
        ecx_expected = released_word(case, addresses[-1], mutation)
    else:
        eax_expected, ecx_expected = case.stop_all_answer, INCOMING_EAX

    return {
        "events": events,
        "slots": bytes(data),
        "gate": case.gate if not ran or mutation == "gate_left_set" else 0,
        "eax": INCOMING_EAX if mutation == "eax_left_as_it_came" else eax_expected,
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "ecx": CLOBBERED if mutation == "ecx_clobbered" else ecx_expected,
        "edx": CLOBBERED if mutation == "edx_clobbered" else INCOMING_EDX,
        "esi": CLOBBERED if mutation == "esi_not_restored" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
        "ebp": 0 if mutation == "ebp_not_passed_on" else INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "gate_always_on", "gate_test_inverted", "stop_all_not_called", "stop_all_runs_last",
    "release_not_called", "release_argument_is_the_slot_address", "entry_not_cleared",
    "first_entry_skipped", "last_entry_skipped", "stride_wrong", "gate_left_set", "esi_not_restored",
    "eax_left_as_it_came", "ecx_clobbered", "edx_clobbered", "ebx_clobbered", "edi_clobbered",
    "ebp_not_passed_on", "stack_imbalanced",
)

KEYS = ("events", "slots", "gate", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")


def model(case, got, mutation=None):
    """The expected observables for that gate and those sixteen words."""
    want = outcome(case, got, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected in want.items():
        found = got.get(key)
        if isinstance(expected, bytes):
            length = min(len(found or b""), len(expected))
            position = next((offset for offset in range(length) if found[offset] != expected[offset]), -1)
            if position < 0 and len(found or b"") != len(expected):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected:
            return f"{key}: got={found!r} want={expected!r}"
    return None


def fixed_cases():
    """A full set of entries, a partly empty array, a clear gate over busy slots and one whose words
    repeat."""
    full = tuple(0x1000 + 0x40 * index for index in range(SLOTS))
    sparse = tuple(0 if index not in (3, 11) else 0x200000 + index for index in range(SLOTS))
    return (
        Case(0x1234, full),                            # samples allocated and all sixteen busy
        Case(1, sparse),                               # and an array with two of them in use
        Case(0, full),                                 # the gate clear over a busy array
        Case(MASK32, tuple(full)),                     # a gate whose top bit is set
        Case(2, (0x99, 0x99) + sparse[2:]),            # two entries holding the same word
        Case(0x80000000, tuple(reversed(full))),       # and one in the last place first
        Case(3, full, stop_all_answer=INCOMING_EAX, release_answer=INCOMING_EAX),
                                                            # both answers as this came in
        Case(4, (GATE,) + sparse[1:]),                 # a word equal to the gate's own address
    )


def random_case(rng):
    """A gate that is clear nearly half the time and sixteen words of any value."""
    words = tuple(rng.choice((0, 0, rng.getrandbits(32), rng.getrandbits(16))) for _ in range(SLOTS))
    return Case(rng.choice((0, 0, 1, 2, MASK32, rng.getrandbits(32))), words,
                stop_all_answer=rng.getrandbits(32), release_answer=rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(case, got, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} samples_free_all")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()