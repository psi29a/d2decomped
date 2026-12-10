# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004776e0 of game.exe 1.14d, the two-dword driver set of 1, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python driver_copy_set_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004776e0

`FUN_004776e0` (`0x4776e0..0x4776ef`, 16 bytes, `DumpBytes 0x4776e0 0x4776f0`,
2026-12-08):

    004776e0  MOV EAX,0x1                    ; b8 01 00 00 00
    004776e5  MOV dword ptr [0x00712ccc],EAX ; a3 cc 2c 71 00
    004776ea  MOV dword ptr [0x007bb38c],EAX ; a3 8c b3 7b 00
    004776ef  RET                            ; c3

Five instructions and no callee: `EAX` takes the constant 1 and the two short
`MOV`s store it at `DAT_00712ccc` and at `DAT_007bb38c`; the plain `RET` pops the
caller's return word, so the ESP the call leaves is the entry ESP + 4. The
function reads nothing -- no stack word, no argument, no global -- and the only
memory it writes is those two dwords, so `EBX`, `ECX`, `EDX`, `ESI`, `EDI` and
`EBP` come back as they went in and `EAX` comes back 1 whatever `EAX` held on
entry. `DAT_00712ccc` is the light path's driver copy: `driver_option`
(`FUN_00477730`, names.tsv) returns it and `driver_is_3d` (`FUN_00477750`,
names.tsv) tests it against 3; video-drivers.md gives 1 as the window value the
option setters at `0x70f488` store. `XrefsTo 0x7bb38c` (2026-12-08) lists this one
write and no read of it.

`XrefsTo 0x4776e0` (2026-12-08) lists one call site, `0x44d766` in `FUN_0044d760`,
and `build/gaps/functions.tsv` (2026-12-08) counts 1 caller and 0 callees. That
caller is the 12-byte thunk `CMP byte ptr [ECX+0x8],0` / `JZ` / `JMP 0x4776e0` /
`RET` (`Disasm 0x44d760 0x44d770`, 2026-12-08): the jump is a tail jump, so this
function runs with the caller's `ECX` and reads neither it nor `[ECX+0x8]`. It has
no names.tsv row and is cited by address.

Watched memory is the 0x40-byte region of the image at `0x712cb0`
(`DAT_00712ccc` at +0x1c, with `DAT_00712cc8` and `DAT_00712cd0` beside it as
decoys) and the 0x40 bytes at `0x7bb370` (`DAT_007bb38c` at +0x1c), each compared
as bytes; the 0x40 bytes below the entry ESP, the 0x40 bytes at and above it
(whose first dword is the return word `emu.call` pushes), a heap buffer nothing may
touch, the six registers kept, `EAX`, the ESP after the `RET` and
`EIP == emu.RET_MAGIC`. The fixed cases put the two dwords on 0, on 1 (which is
what the function stores, so only the other slots and the registers show it) and on
the sign edges, and hand the function an incoming `EAX` that is 1 once and not 1
otherwise.

`--mutation-check` plants one defect at a time in the model: the stores
(`first_not_stored`, `second_not_stored`, `first_stores_zero`, `second_stores_zero`,
`second_at_sibling_offset`, `neighbour_written`), the answer (`eax_is_zero`,
`eax_is_incoming`), the registers (`ebx_not_kept`, `ecx_not_kept`, `edx_not_kept`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_kept`), the stack (`below_written`,
`return_word_cleared`, `above_written`, `esp_off_by_four`) and the sentinel
(`heap_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x4776E0
NAME = "driver_copy_set_one"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("b801000000a3cc2c7100a38cb37b00c3")
FIRST, SECOND = 0x712CCC, 0x7BB38C          # the two dwords the MOVs store
GLOBALS = (FIRST, SECOND)
STORED = 1                                  # the constant MOV EAX,0x1 gives
NEIGHBOUR = 0x712CD0                        # the dword above the first, a decoy
SIBLING = 0x7BB390                          # the dword above the second
NEAR_AT, FAR_AT, REGION = 0x712CB0, 0x7BB370, 0x40
WINDOW = 0x40                      # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC, no argument
ESP_AFTER_RET = ENTRY_ESP + 4     # the plain RET over the return word
EDGES = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def region_image(base, seed, values, stores=(), extra=()):
    """The 0x40 bytes around a global: the pattern with the two case dwords at the
    slots of the addresses that fall in this region, then each (address, value)
    the stores and the extra writes claim, from the case inputs."""
    data = bytearray(pattern(REGION, seed & 0x7F))
    for address, value in zip(GLOBALS, values, strict=True):
        offset = address - base
        if 0 <= offset <= REGION - 4:
            data[offset:offset + 4] = dword(value)
    for address, value in list(stores) + list(extra):
        offset = address - base
        if not 0 <= offset <= REGION - 4:
            raise ValueError(f"write at 0x{address:x} outside the region at 0x{base:x}")
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def near_image(seed, values, stores=(), extra=()):
    return region_image(NEAR_AT, seed, values, stores, extra)


def far_image(seed, values, stores=(), extra=()):
    return region_image(FAR_AT, (seed + 1) & 0x7F, values, stores, extra)


class Rig:
    """One emulator; each case re-rolls the two dwords, the incoming registers and
    the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(values, incoming, seed): set the state, call the function with no
        argument, and return what it did and left behind."""
        (values, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        machine.mu.mem_write(NEAR_AT, near_image(seed, values))
        machine.mu.mem_write(FAR_AT, far_image(seed, values))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, (seed + 3) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 4) & 0x7F))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "near": bytes(machine.read(NEAR_AT, REGION)),
            "far": bytes(machine.read(FAR_AT, REGION)),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(index, values):
    """The registers the case hands the function: the EAX on 1 for one case and
    off it for the others, and one distinct value per register."""
    eax = STORED if index == 2 else (0x5A5A5A5A + index * 0x01010101) & MASK
    return dict(eax=eax, ebx=0x0C000000 + index, ecx=0x20000000 + index,
                edx=0x60000000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(values, incoming, seed): the two dwords on 0, on 1 (the value stored, with
    an incoming EAX of 1 and one that is not), on the sign edges and on two values
    that differ, so a kept input, a stale EAX and a missing store all differ."""
    values_list = ((0, 0), (1, 1), (0xFFFFFFFF, 0xFFFFFFFF),
                   (0x80000000, 0), (0, 0x7FFFFFFF), (0x7FFFFFFF, 0x80000000),
                   (0x11111111, 0x22222222), (0xFFFFFFFF, 1))
    return [(values, incoming_of(index, values), index)
            for index, values in enumerate(values_list)]


def random_case(rng):
    """Two random dwords, one of them 0 or on an edge once out of five times, with
    random incoming registers, an EAX of 1 once out of five times."""
    values = []
    for _ in range(len(GLOBALS)):
        roll = rng.randrange(5)
        if roll == 0:
            values.append(0)
        elif roll == 4:
            values.append(rng.choice(EDGES))
        else:
            values.append(rng.getrandbits(32))
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    if rng.randrange(5) == 0:
        incoming["eax"] = STORED
    return (tuple(values), incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the two dwords take the constant 1, EAX takes it too and nothing else is
    written."""
    (values, incoming, seed) = case
    first, second = values
    near, far = {FIRST: STORED}, {SECOND: STORED}
    extra_near = ()
    if mutation == "first_not_stored":
        near.pop(FIRST)
    elif mutation == "second_not_stored":
        far.pop(SECOND)
    elif mutation == "first_stores_zero":
        near[FIRST] = 0
    elif mutation == "second_stores_zero":
        far[SECOND] = 0
    elif mutation == "second_at_sibling_offset":
        far = {SIBLING: STORED}
    elif mutation == "neighbour_written":
        extra_near = ((NEIGHBOUR, STORED),)
    eax = STORED
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_incoming":
        eax = incoming["eax"]
    kept = dict(ebx=incoming["ebx"], ecx=incoming["ecx"], edx=incoming["edx"],
                esi=incoming["esi"], edi=incoming["edi"], ebp=incoming["ebp"])
    for index, name in enumerate(("ebx", "ecx", "edx", "esi", "edi", "ebp")):
        if mutation == f"{name}_not_kept":
            kept[name] = 0x7A061C if index % 2 else 0
    below = bytearray(pattern(WINDOW, (seed + 3) & 0x7F))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(first)
    above = bytearray(pattern(WINDOW, (seed + 4) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "return_word_cleared":
        above[0:4] = dword(0)
    elif mutation == "above_written":
        above[4:8] = dword(second)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:0x10] + b"\x00" + scratch[0x11:]
    return {
        "near": near_image(seed, values, near.items(), extra_near),
        "far": far_image(seed, values, far.items()),
        "below": bytes(below),
        "above": bytes(above),
        "scratch": scratch,
        "eax": eax,
        "ebx": kept["ebx"],
        "ecx": kept["ecx"],
        "edx": kept["edx"],
        "esi": kept["esi"],
        "edi": kept["edi"],
        "ebp": kept["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("near", "far", "below", "above", "scratch", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("first_not_stored", "second_not_stored", "first_stores_zero",
             "second_stores_zero", "second_at_sibling_offset", "neighbour_written",
             "eax_is_zero", "eax_is_incoming", "ebx_not_kept", "ecx_not_kept",
             "edx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "below_written", "return_word_cleared", "above_written",
             "heap_written", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("near", "far", "below", "above", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()