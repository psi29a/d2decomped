# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a7aa0 (the character panel's 15 label widths, measured once) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python char_label_widths.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a7aa0

FUN_004a7aa0 takes no argument and returns nothing (char-panel.md "Plumbing d2d does
its own way"; its only caller is the panel init FUN_00453d90, which ui_state.py hooks
as a callee, so no shipped oracle runs this body). Fifteen iterations over the record
table at DAT_00724824 (stride 0x12, offsets 0..0xfc): `mov cx,[esi+0x724824]` loads
the record's low word into ECX keeping its high bits, calls FUN_00524a30 (the
string-ID resolver used across the UI), moves its answer into ECX, calls FUN_00526800
(the wide text measurer) and stores that dword at [esi+0x724826]. Because `mov cx`
keeps the high word, from the second iteration on the resolver's argument carries the
high half of whatever ECX the previous measurer left; the real FUN_00526800 changes
ECX, and the hooks here leave a deterministic value so that leak is part of the claim.

The harness plants each record with junk around its handle dword, runs the real
function with both callees hooked (an FNV-style resolver mix per case, then a
bijective measurer mix whose result also sets the ECX the next iteration leaks), and
checks: the ordered callee log with every argument, the whole 0x118-byte table against
the planted image with the fifteen measured words patched in, each record's low word
surviving its width store, ESI restored to its incoming sentinel, and the stack back
where it started.

Mutants, each on the model side only: one iteration too many; the handles read one
record late; the full planted dword expected instead of the leaked low word; the
measurer expected to receive the resolver's input instead of its answer; the width
stored at the record start instead of +2; ESI expected to end zero. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4A7AA0
RESOLVE_G = 0x524A30              # string-ID resolver, thiscall on ECX (hooked)
MEASURE_G = 0x526800              # wide text measurer on ECX (hooked)

HANDLE_BASE = 0x724824           # the record table's low words
STORE_IN_RECORD = 2              # each measured width sits at record +2 (DAT_00724826)
STRIDE = 0x12
COUNT = 15                       # offsets 0..0xfc; the loop bound is < 0x10e
REGION = 0x118                   # the planted table plus what a sixteenth store would touch

M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def resolve_mix(value, salt):
    """The hooked resolver's answer: an FNV-style mix of the argument and the case salt."""
    mixed = (salt ^ 0x9E3779B1) & M32
    for byte in value.to_bytes(4, "little"):
        mixed = ((mixed ^ byte) * 0x01000193) & M32
    return mixed


def measure_mix(answer, salt):
    """The hooked measurer's width: bijective in the answer for a fixed salt."""
    return ((answer ^ salt) * 0x85EBCA77 + 0xC2B2AE3D) & M32


def leak_ecx(width, salt):
    """The ECX the hooked measurer leaves: the real one changes ECX too."""
    return ((width >> 5) ^ salt) & M32


class Rig:
    """The machine, the hooks and the per-case model state."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []                       # ordered ("resolve"/"measure", argument) pairs
        self.salt = 0
        self.salt2 = 0
        self.salt3 = 0
        machine.hook(RESOLVE_G, self.resolve, 0)
        machine.hook(MEASURE_G, self.measure, 0)

    def resolve(self, machine):
        value = machine.mu.reg_read(UC_X86_REG_ECX) & M32
        self.log.append(("resolve", value))
        return resolve_mix(value, self.salt)

    def measure(self, machine):
        answer = machine.mu.reg_read(UC_X86_REG_ECX) & M32
        self.log.append(("measure", answer))
        width = measure_mix(answer, self.salt2)
        machine.mu.reg_write(UC_X86_REG_ECX, leak_ecx(width, self.salt3))
        return width

    def plant(self, case):
        """Junk-fill the table region, then place each record's handle dword."""
        handles, salt, salt2, salt3, _ = case
        self.salt, self.salt2, self.salt3 = salt, salt2, salt3
        self.log.clear()
        image = bytearray()
        for index in range(COUNT + 1):      # one record past the table stays junk: a wrong iteration count writes into it
            seed = (0xA5A50000 ^ (index * 0x1F1F1F1F) ^ salt) & M32
            filler = ((seed >> 7) ^ (0x5BF03695 + index)) & M32
            for _ in range(STRIDE // 4):
                image += filler.to_bytes(4, "little")
                filler = (filler * 0x6C0B19A3 + 0x3C6EF372) & M32
        if len(image) < REGION:
            image += bytes(REGION - len(image))
        for index, handle in enumerate(handles):
            offset = index * STRIDE
            image[offset:offset + 4] = (handle & M32).to_bytes(4, "little")
        self.planted = bytes(image[:REGION])
        self.machine.mu.mem_write(HANDLE_BASE, self.planted)

    def expected_log(self, case, claim):
        """The ordered callee entries the model expects; `claim` bends them."""
        handles, salt, salt2, salt3 = case[0], case[1], case[2], case[3]
        limit = COUNT + 1 if claim == "count_off_by_one" else COUNT
        entries = []
        leaked = 0                          # the high bits ECX carries into the next iteration
        for index in range(limit):
            source = index + 1 if claim == "handles_shifted_one_record" else index
            handle = handles[source] if source < len(handles) else 0
            high = ((handle >> 16) << 16) if claim == "full_dword_handle" else (leaked & 0xFFFF0000)
            argument = (high | (handle & 0xFFFF)) & M32
            entries.append(("resolve", argument))
            answer = resolve_mix(argument, salt)
            measured = handle if claim == "measure_raw_handle" else answer
            entries.append(("measure", measured & M32))
            leaked = leak_ecx(measure_mix(answer, salt2), salt3) & 0xFFFF0000
        return entries

    def expected_image(self, case, claim):
        """The table after the run: the planted bytes with each measured width stored."""
        image = bytearray(self.planted)
        entries = self.expected_log(case, claim)
        for position in range(len(entries) // 2):
            argument = entries[2 * position + 1][1]     # each iteration's measure entry
            offset = position * STRIDE if claim == "store_at_record_start" else STORE_IN_RECORD + position * STRIDE
            width = measure_mix(argument, case[2])
            image[offset:offset + 4] = width.to_bytes(4, "little")
        return bytes(image)

    def verify(self, case, claim=None):
        handles, _, _, _, sentinel = case
        self.plant(case)
        machine = self.machine
        entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
        problems = []
        machine.call(FUNC, limit=200_000, regs={"ESI": sentinel})
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            problems.append("did not return to the stub")
        want_esi = 0 if claim == "esi_not_restored" else sentinel
        if (machine.mu.reg_read(UC_X86_REG_ESI) & M32) != (want_esi & M32):
            got = s32(machine.mu.reg_read(UC_X86_REG_ESI))
            problems.append(f"ESI {got:#x}, want {s32(want_esi):#x}")
        if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
            problems.append("stack not back at its entry")
        want_log = self.expected_log(case, claim)
        if self.log != want_log:
            for index, (got, want) in enumerate(zip(self.log, want_log)):
                if got != want:
                    problems.append(f"call {index}: {got[0]}({got[1]:#x}), want {want[0]}({want[1]:#x})")
                    break
            else:
                problems.append(f"{len(self.log)} calls, want {len(want_log)}")
        image = bytes(machine.mu.mem_read(HANDLE_BASE, REGION))
        want_image = self.expected_image(case, claim)
        for index in range(REGION):
            if image[index] != want_image[index]:
                problems.append(f"table byte {index:#x} is {image[index]:#02x}, want {want_image[index]:#02x}")
                break
        for index, handle in enumerate(handles):          # each record's low word survives its width store
            got = int.from_bytes(machine.mu.mem_read(HANDLE_BASE + index * STRIDE, 2), "little")
            if got != (handle & 0xFFFF):
                problems.append(f"record {index} low word clobbered")
                break
        return problems


def fixed_cases():
    def case(handles, seed=7):
        salt = (seed * 0x9E3779B1 + 0x12345) & M32
        return (list(handles), salt, (salt ^ 0xA5A5A5A5) & M32, (salt * 0xC2B2AE3D + 3) & M32,
                ((seed << 24) ^ 0xC0FFEE01) & M32)

    return [
        case([0x1111 + 2 * i for i in range(COUNT)]),                       # plain low handles, zero high halves
        case([0xDEAD0000 | (0xBEEF + i) for i in range(COUNT)], seed=3),    # busy high halves: the leak dominates
        case([0] * COUNT, seed=5),                                          # every handle null
        case([0xFFFF - i for i in range(COUNT)], seed=11),                  # low word at its top
        case([0x4E20 + i * 0x111 for i in range(COUNT)], seed=13),          # resolver's own table boundaries
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        style = rng.randrange(3)
        handles = []
        for _ in range(COUNT):
            if style == 0:
                value = rng.randrange(0x10000)                 # low word only, like real label IDs
            elif style == 1:
                value = rng.randrange(0x100000000)             # any dword
            else:
                value = rng.choice((0, 0xFFFF, 0x4E20, 0x2710)) | (rng.randrange(0x10000) << 16)
            handles.append(value & M32)
        salt = rng.randrange(0x100000000)
        cases.append((handles, salt, (salt ^ rng.randrange(0x100000000)) & M32,
                      rng.randrange(0x100000000), rng.randrange(0x100000000)))
    return cases


CLAIMS = ("count_off_by_one", "handles_shifted_one_record", "full_dword_handle",
          "measure_raw_handle", "store_at_record_start", "esi_not_restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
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
    rig = Rig(machine)
    saved = bytes(machine.mu.mem_read(HANDLE_BASE, REGION))
    try:
        rng = random.Random(args.seed)
        cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))
        for number, case in enumerate(cases):
            problems = rig.verify(case)
            if problems:
                raise SystemExit(f"case {number}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} char_label_widths")

        if args.mutation_check:
            for claim in CLAIMS:
                caught = None
                for number, case in enumerate(cases):
                    problems = rig.verify(case, claim)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL {claim} not caught")
                print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
            print("mutants ok")
    finally:
        machine.mu.mem_write(HANDLE_BASE, saved)


if __name__ == "__main__":
    main()