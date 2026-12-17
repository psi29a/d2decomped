# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00476ac0 of game.exe 1.14d, the view state gate fetch, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python view_state_gate_fetch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00476ac0

`FUN_00476ac0` (`0x476ac0..0x476ae1`, 33 bytes, `Disasm` on 2026-12-16):

    00476ac0  CMP dword ptr [0x007b9534],0x0
    00476ac7  JNZ 0x00476acc
    00476ac9  XOR EAX,EAX
    00476acb  RET
    00476acc  MOV EAX,[0x007b9538]
    00476ad1  MOV dword ptr [ECX],EAX
    00476ad3  MOV ECX,dword ptr [0x007b8d20]
    00476ad9  MOV dword ptr [EDX],ECX
    00476adb  MOV EAX,0x1
    00476ae0  RET

Eight instructions, no callee and no stack word. `DAT_007b9534` is a gate: at
zero the function returns EAX 0 with one write nowhere; otherwise it stores
`DAT_007b9538` through the ECX out-pointer, then loads `DAT_007b8d20` into ECX
and stores that through the EDX out-pointer, and returns EAX 1. The load at
`0x476ad3` happens after the first store, so an ECX out-pointer that lands on
the `DAT_007b8d20` slot changes what the second payload is, and ECX comes back
holding that loaded payload rather than the pointer it went in with; EDX, EBX,
ESI, EDI and EBP come back as they went in.

`XrefsTo 0x476ac0` on 2026-12-16 lists one reference, an unconditional call at
`0x45b4c5` inside `FUN_0045b440`, which has no names.tsv row; that caller hands
the function two stack-local out-pointers (`LEA ECX,[EBP-0x4]`, `LEA EDX,
[EBP-0x8]`) and adds the dwords it finds there to `DAT_007a520c` and
`DAT_007a5208` when EAX comes back non-zero. The three dwords have no names.tsv
row; `view_state_globals_clear` (FUN_00476af0) zeroes them, so each is cited by
address in view-state-clear.md.

Watched memory is the 0x40-byte image region at `0x7b9510` (the gate at +0x24
and the first payload at +0x28), the 0x40 bytes at `0x7b8d00` (the second
payload at +0x20, its sibling `0x7b8d24` as a decoy beside it), two 16-byte
scratch buffers standing for the out-pointers on the heap, and the 0x40 bytes
below the entry ESP and at it (whose first dword is the return word `emu.call`
pushes). Expectations are built from the case inputs before the run, with the
stores applied in program order. The fixed cases cover: gate zero with both
payloads non-zero; gate one with two different payloads into two buffers; the
sign edges on all three dwords; an alias where both out-pointers name one
buffer; ECX naming the gate slot itself; ECX naming the `DAT_007b8d20` slot, so
the load re-reads what the first store wrote; and a gate of 1 with a first
payload of 0. Random cases draw the gate, mostly non-zero, two payload values
that differ from each other, and one of the three pointer shapes.

`--mutation-check` plants one defect at a time in the model: the gate
(`gate_check_dropped`, `gate_test_inverted`, `gate_reads_first_payload_slot`),
the stores (`first_store_dropped`, `second_store_dropped`, `payloads_swapped`,
`second_read_is_sibling`, `load_before_first_store`), the answer
(`eax_always_one`, `eax_always_zero`), the registers (`ecx_kept_pointer`,
`edx_clobbers_too`, `ebx_not_kept`), the stack (`below_written`,
`above_written`, `return_word_cleared`, `esp_off_by_four`) and the sentinels
(`buffer_fill_replaced`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

FUNC = 0x476AC0
NAME = "view_state_gate_fetch"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("833d34957b0000750333c0c3a138957b008901"
                      "8b0d208d7b00890ab801000000c3")
GATE, PAY1, PAY2 = 0x7B9534, 0x7B9538, 0x7B8D20   # gate, first and second payload
SIBLING = 0x7B8D24                # the dword above the second one, a decoy
NEAR_AT, FAR_AT, REGION = 0x7B9510, 0x7B8D00, 0x40
NEAR_SEED, FAR_SEED = 5, 6         # the fixed pattern seeds of the two regions
BUF_SIZE = 16                     # each out-pointer names one of these buffers
WINDOW = 0x40                     # the watched stack region below, and at, the entry ESP
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC, no argument
ESP_AFTER_RET = ENTRY_ESP + 4     # the plain RET over the return word
EDGES = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)

MODE_SPLIT, MODE_ALIAS, MODE_IMAGE = "split", "alias", "image"


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def region_image(base, seed, values_at, stores=()):
    """The 0x40 bytes around a global: the pattern with the case dwords at the
    slots of the addresses that fall in this region, then each (address, value)
    store claimed by the model, applied in order."""
    data = bytearray(pattern(REGION, seed))
    for address, value in values_at.items():
        offset = address - base
        if not 0 <= offset <= REGION - 4:
            raise ValueError(f"value at 0x{address:x} outside the region at 0x{base:x}")
        data[offset:offset + 4] = dword(value)
    for address, value in stores:
        offset = address - base
        if not 0 <= offset <= REGION - 4:
            continue                      # a store that lands outside the image is invisible
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def buffer_image(seed):
    return pattern(BUF_SIZE, seed & 0x7F)


def junk_regs(seed):
    """The incoming junk registers: an EAX that is not 0 and one distinct value
    per register (ECX/EDX go through the pointer arguments instead)."""
    return {"eax": (0x5A5A5A5A + seed * 0x01010101) & MASK,
                "ebx": 0x0C000000 | seed, "esi": 0x40000000 | (seed * 7),
                "edi": 0x10000000 | (seed * 13), "ebp": 0x7FFE0000 | seed}


def pointers_for(mode, buf_a, buf_b):
    """The two out-pointer addresses a case hands ECX/EDX: ("split", off1, off2)
    points at two buffers at those dword offsets, ("alias", off) points both at
    one buffer, and the MODE_IMAGE cases carry their addresses directly."""
    if mode[0] == MODE_IMAGE:
        return mode[1], mode[2]
    if mode[0] == MODE_SPLIT:
        return buf_a + mode[1], buf_b + mode[2]
    return buf_a + mode[1], buf_a + mode[1]


class Rig:
    """One emulator; each case re-rolls the gate, the payloads and the
    out-pointers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.buf_a = machine.alloc(BUF_SIZE)
        self.buf_b = machine.alloc(BUF_SIZE)

    def run(self, case):
        """(gate, pay1, pay2, mode, seed): set the state, call with ECX/EDX as
        out-pointers and junk elsewhere, and return what it did and left behind."""
        (gate, pay1, pay2, mode, seed) = case
        machine = self.machine
        ecx_in, edx_in = pointers_for(mode, self.buf_a, self.buf_b)
        machine.mu.mem_write(NEAR_AT, region_image(NEAR_AT, NEAR_SEED, {GATE: gate, PAY1: pay1}))
        machine.mu.mem_write(FAR_AT, region_image(FAR_AT, FAR_SEED, {PAY2: pay2}))
        for buf in (self.buf_a, self.buf_b):
            machine.mu.mem_write(buf, buffer_image((seed + 2) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, (seed + 3) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 4) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in, limit=CALL_LIMIT, regs=junk_regs(seed))
        mu = machine.mu
        return {
            "near": bytes(machine.read(NEAR_AT, REGION)),
            "far": bytes(machine.read(FAR_AT, REGION)),
            "buf_a": bytes(machine.read(self.buf_a, BUF_SIZE)),
            "buf_b": bytes(machine.read(self.buf_b, BUF_SIZE)),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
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


def fixed_cases():
    """(gate, pay1, pay2, mode, seed): every shape the disassembly branches on,
    with payload values that differ from each other and from the region patterns."""
    return [
        # gate zero: one write nowhere, EAX 0, both pointers kept
        (0x00000000, 0xDEADBEEF, 0xFEEDFACE, (MODE_SPLIT, 4, 8), 11),
        # gate one, two different payloads into two buffers at the same offset
        (0x00000001, 0x11223344, 0x55667788, (MODE_SPLIT, 4, 4), 12),
        # sign edges on all three dwords together
        (0x80000000, 0x80000000, 0x7FFFFFFF, (MODE_SPLIT, 0, 4), 13),
        # both payloads equal and both out-pointers on one buffer: the last store wins
        (0xFFFFFFFF, 0x41414141, 0x41414141, (MODE_ALIAS, 8), 14),
        # ECX names the gate slot itself: the first store lands on the gate word
        (0x00000003, 0x0A0B0C0D, 0x0E0F1011, (MODE_IMAGE, GATE, PAY2), 15),
        # ECX names the second payload slot: the load at 0x476ad3 re-reads what
        # the first store just wrote, so the gate word ends up holding pay1
        (0x00000005, 0x22334455, 0x66778899, (MODE_IMAGE, PAY2, GATE), 16),
        # gate one with a first payload of zero: the wrong-slot gate mutant answers here
        (0x00000001, 0x00000000, 0x12345678, (MODE_SPLIT, 0, 0), 17),
    ]


def random_case(rng):
    """A random gate, mostly non-zero so the fetch path is the common one, two
    payload values that differ from each other, and one of the pointer shapes."""
    roll = rng.randrange(5)
    if roll == 0:
        gate = 0
    elif roll == 4:
        gate = rng.choice(EDGES)
    else:
        gate = rng.getrandbits(32) or 1
    pay1, pay2 = rng.getrandbits(32), rng.getrandbits(32)
    while pay2 == pay1:
        pay2 = rng.getrandbits(32)
    shape = rng.choice((MODE_SPLIT, MODE_ALIAS, MODE_IMAGE))
    if shape == MODE_SPLIT:
        mode = (MODE_SPLIT, 4 * rng.randrange(4), 4 * rng.randrange(4))
    elif shape == MODE_ALIAS:
        mode = (MODE_ALIAS, 4 * rng.randrange(3))       # offset 12 stays for the fill mutant
    else:
        slot = rng.choice((GATE, PAY1, PAY2))
        other = rng.choice((PAY2, GATE) if slot != PAY2 else (GATE, PAY1))
        mode = (MODE_IMAGE, slot, other)
    return (gate, pay1, pay2, mode, rng.getrandbits(8))


def model(case, mutation, buf_a, buf_b):
    """What the function should do, from the disassembly and the case inputs only:
    read the gate, then store the payloads through the pointers in program order,
    with the load of the second payload seeing what the first store left behind."""
    (gate, pay1, pay2, mode, seed) = case
    junk = junk_regs(seed)
    ecx_in, edx_in = pointers_for(mode, buf_a, buf_b)
    # step 1: the gate. A zero answer stores nothing and returns EAX 0.
    taken = gate != 0
    if mutation == "gate_check_dropped":
        taken = True
    elif mutation == "gate_test_inverted":
        taken = not taken
    elif mutation == "gate_reads_first_payload_slot":
        taken = pay1 != 0
    stores = []                       # ordered [address, value] store events
    loaded = None                     # what MOV ECX,[0x7b8d20] would fetch
    if taken:
        memory = {}                   # last-write-wins view of the stored dwords
        if mutation != "first_store_dropped":                # MOV EAX,[0x7b9538]; MOV [ECX],EAX
            memory[ecx_in] = pay1
            stores.append([ecx_in, pay1])
        if mutation == "load_before_first_store":            # defect: the load runs first
            loaded = pay2
        elif mutation == "second_read_is_sibling":           # defect: reads 0x7b8d24 instead
            # the slice of the 0x40-byte pattern at 0x24 is always four bytes long
            loaded = int.from_bytes(pattern(REGION, FAR_SEED)[SIBLING - FAR_AT:SIBLING - FAR_AT + 4], "little")
        else:
            loaded = memory.get(PAY2, pay2)                  # the load sees store 1's write
        if mutation != "second_store_dropped":               # MOV [EDX],ECX
            stores.append([edx_in, loaded])
        if mutation == "payloads_swapped" and len(stores) == 2:
            stores[0][1], stores[1][1] = stores[1][1], stores[0][1]
    eax = 1 if taken else 0
    if mutation == "eax_always_one":
        eax = 1
    elif mutation == "eax_always_zero":
        eax = 0
    ecx_out = (loaded if taken else ecx_in) if mutation != "ecx_kept_pointer" else ecx_in
    edx_out = loaded if (mutation == "edx_clobbers_too" and taken) else edx_in
    ebx_out = 0x7A061C if mutation == "ebx_not_kept" else junk["ebx"]

    def image(base, seed, values_at):
        return region_image(base, seed, values_at, [s for s in stores if base <= s[0] <= base + REGION - 4])

    buffers = {}
    for name, base in (("buf_a", buf_a), ("buf_b", buf_b)):
        data = bytearray(buffer_image((seed + 2) & 0x7F))
        for address, value in stores:
            if base <= address <= base + BUF_SIZE - 4:
                data[address - base:address - base + 4] = dword(value)
        if mutation == "buffer_fill_replaced" and not any(base <= s[0] <= base + BUF_SIZE - 4 for s in stores):
            data[BUF_SIZE - 4:BUF_SIZE] = dword(0x7A061C)
        buffers[name] = bytes(data)
    below = bytearray(pattern(WINDOW, (seed + 3) & 0x7F))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(pay1)
    above = bytearray(pattern(WINDOW, (seed + 4) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "return_word_cleared":
        above[0:4] = dword(0)
    elif mutation == "above_written":
        above[4:8] = dword(pay2)
    return {
        "near": image(NEAR_AT, NEAR_SEED, {GATE: gate, PAY1: pay1}),
        "far": image(FAR_AT, FAR_SEED, {PAY2: pay2}),
        "buf_a": buffers["buf_a"],
        "buf_b": buffers["buf_b"],
        "below": bytes(below),
        "above": bytes(above),
        "eax": eax,
        "ebx": ebx_out,
        "ecx": ecx_out,
        "edx": edx_out,
        "esi": junk["esi"],
        "edi": junk["edi"],
        "ebp": junk["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("near", "far", "buf_a", "buf_b", "below", "above", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("gate_check_dropped", "gate_test_inverted", "gate_reads_first_payload_slot",
             "first_store_dropped", "second_store_dropped", "payloads_swapped",
             "second_read_is_sibling", "load_before_first_store",
             "eax_always_one", "eax_always_zero",
             "ecx_kept_pointer", "edx_clobbers_too", "ebx_not_kept",
             "below_written", "above_written", "return_word_cleared",
             "esp_off_by_four", "buffer_fill_replaced")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("near", "far", "buf_a", "buf_b"):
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
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig.buf_a, rig.buf_b)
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