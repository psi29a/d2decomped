# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00476af0 of game.exe 1.14d, the three-dword view state clear, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python view_state_globals_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00476af0

`FUN_00476af0` (`0x476af0..0x476b01`, 18 bytes, `DumpBytes 0x476af0 0x476b02`,
2026-12-08):

    00476af0  XOR EAX,EAX                     ; 33 c0
    00476af2  MOV dword ptr [0x007b9534],EAX  ; a3 34 95 7b 00
    00476af7  MOV dword ptr [0x007b9538],EAX  ; a3 38 95 7b 00
    00476afc  MOV dword ptr [0x007b8d20],EAX  ; a3 20 8d 7b 00
    00476b01  RET                             ; c3

Six instructions and no callee: `XOR EAX,EAX` gives the zero the three `MOV`s
store, and the plain `RET` pops the caller's return word, so the ESP the call
leaves is the entry ESP + 4. The function reads nothing -- no stack word, no
argument, no global -- and the only memory it writes is those three dwords, so
`EBX`, `ECX`, `EDX`, `ESI`, `EDI` and `EBP` come back as they went in while
`EAX` comes back 0 whatever `EAX` held on entry, and a case that finds the three
dwords already 0 stores the same zeros again.

`XrefsTo 0x476af0` (2026-12-08) lists one reference, the word at `0x4ccf04`
(`[UNCONDITIONAL_CALL] in (no func)`), and `build/gaps/functions.tsv` (2026-12-08)
counts 0 callers and 0 callees for it. The three dwords have no names.tsv row:
`XrefsTo 0x7b9534` (2026-12-08) lists reads at `0x476ac0` and `0x476c0c` and
writes at `0x476ab0` and `0x476af2`, `XrefsTo 0x7b8d20` reads at `0x476ad3` and
`0x476c1f` and writes at `0x476d8f`, `0x476e18` and `0x476afc`, and none of those
functions has a names.tsv row, so each is cited by address. The dword at
`0x7b953c`, which `view_create` (`FUN_00476b10`, names.tsv) asserts, lies in the
watched region beside the first two dwords.

Watched memory is the 0x40-byte region of the image at `0x7b9510` (`DAT_007b9534`
at +0x24 and `DAT_007b9538` at +0x28, with `DAT_007b953c`, `DAT_007b9540` and
`DAT_007b9544` beside them, so a write at another offset shows) and the 0x40 bytes
at `0x7b8d00` (`DAT_007b8d20` at +0x20, `0x7b8d24` above it as a decoy), each
compared as bytes; the 0x40 bytes below the entry ESP, the 0x40 bytes at and above
it (whose first dword is the return word `emu.call` pushes), a heap buffer nothing
may touch, the six registers kept, `EAX`, the ESP after the `RET` and
`EIP == emu.RET_MAGIC`. The fixed cases put the three dwords on 0 (a case with
nothing to store), on 1 and on `0xffffffff` together, one at a time on the sign
edge `0x80000000`, on the largest positive `0x7fffffff`, and on three values that
differ, each with an incoming `EAX` that is not 0.

`--mutation-check` plants one defect at a time in the model: the stores
(`first_not_stored`, `second_not_stored`, `third_not_stored`,
`first_takes_incoming`, `third_offset_is_sibling`, `neighbour_written`), the
answer (`eax_is_incoming`, `eax_is_first_global`), the registers
(`ebx_not_kept`, `ecx_not_kept`, `edx_not_kept`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_kept`), the stack (`below_written`, `return_word_cleared`,
`above_written`, `esp_off_by_four`) and the sentinel (`heap_written`).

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

FUNC = 0x476AF0
NAME = "view_state_globals_clear"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("33c0a334957b00a338957b00a3208d7b00c3")
FIRST, SECOND, THIRD = 0x7B9534, 0x7B9538, 0x7B8D20    # the three dwords the MOVs store
GLOBALS = (FIRST, SECOND, THIRD)
NEIGHBOUR = 0x7B953C                # the dword view_create asserts, a decoy beside them
SIBLING = 0x7B8D24                  # the dword above the third one
NEAR_AT, FAR_AT, REGION = 0x7B9510, 0x7B8D00, 0x40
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
    """The 0x40 bytes around a global: the pattern with the three case dwords at
    the slots of the addresses that fall in this region, then each (address,
    value) the stores and the extra writes claim, from the case inputs."""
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
    """One emulator; each case re-rolls the three dwords, the incoming registers
    and the sentinels."""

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


def incoming_of(index):
    """The registers the case hands the function: an EAX that is not 0 and a
    distinct value per register."""
    return dict(eax=(0x5A5A5A5A + index * 0x01010101) & MASK,
                ebx=0x0C000000 + index, ecx=0x20000000 + index,
                edx=0x60000000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(values, incoming, seed): the three dwords on 0, on 1 and on 0xffffffff
    together, one at a time on 0x80000000 and on 0x7fffffff, on the largest
    positive and on three values that differ, each with an incoming EAX that is
    not 0, so a kept input, a stale EAX and a missing store all differ."""
    values_list = ((0, 0, 0), (1, 1, 1), (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
                   (0x80000000, 0, 0), (0, 0x7FFFFFFF, 0), (0, 0, 0x80000000),
                   (0x7FFFFFFF, 0x80000000, 0xFFFFFFFF),
                   (0x11111111, 0x22222222, 0x33333333))
    return [(values, incoming_of(index), index)
            for index, values in enumerate(values_list)]


def random_case(rng):
    """Three random dwords, one of them 0 or on an edge once out of five times,
    with random incoming registers."""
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
    return (tuple(values), incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the three dwords go to 0, EAX goes to 0 and nothing else is written."""
    (values, incoming, seed) = case
    first, second, third = values
    near, far = {FIRST: 0, SECOND: 0}, {THIRD: 0}
    extra_near = ()
    if mutation == "first_not_stored":
        near.pop(FIRST)
    elif mutation == "second_not_stored":
        near.pop(SECOND)
    elif mutation == "third_not_stored":
        far.pop(THIRD)
    elif mutation == "first_takes_incoming":
        near[FIRST] = incoming["eax"]
    elif mutation == "third_offset_is_sibling":
        far = {SIBLING: 0}
    elif mutation == "neighbour_written":
        extra_near = ((NEIGHBOUR, 0),)
    eax = 0
    if mutation == "eax_is_incoming":
        eax = incoming["eax"]
    elif mutation == "eax_is_first_global":
        eax = first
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

MUTATIONS = ("first_not_stored", "second_not_stored", "third_not_stored",
             "first_takes_incoming", "third_offset_is_sibling", "neighbour_written",
             "eax_is_incoming", "eax_is_first_global", "ebx_not_kept",
             "ecx_not_kept", "edx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "below_written", "return_word_cleared",
             "above_written", "heap_written", "esp_off_by_four")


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