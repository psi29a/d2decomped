# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041e3c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scomp_method_0x80.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041e3c0

`FUN_0041e3c0` (`0x41e3c0..0x41e3f7`, 56 bytes) is the `{0x80, FUN_0041e3c0}`
entry of the `{mask, function}` table at `0x6cfe9c` that
`scomp_compress_dispatch` (`FUN_0041e570`, source-scomp-compress-dispatch.md)
walks. It is the 0x80 method's wrapper around the escape quantizer:

    PUSH EBP
    MOV EBP,ESP
    MOV EAX,[EBP + 0x10]           ; the out pointer, loaded before the slot changes
    PUSH ESI
    PUSH EDI
    MOV ESI,EDX                    ; the capacity cell's address
    MOV EDX,[EBP + 0x14]           ; the method-bit selector
    MOV EDI,ECX                    ; the destination (staged buffer)
    LEA ECX,[EBP + 0x10]           ; &the out-pointer stack slot
    CALL FUN_0041da30              ; storm_bits_widths -> [ECX] a byte, [EAX] a dword
    MOV EAX,[EBP + 0x10]           ; the reloaded slot word
    MOV ECX,[EBP + 0xc]            ; the bound item p3
    MOV EDX,[EBP + 0x8]            ; the source word pointer
    PUSH EAX                       ; the reloaded slot word, quantizer's shift byte
    MOV EAX,[ESI]                  ; capacity = *cell, read after widths ran
    PUSH 0x2                       ; quantizer count, fixed at 2
    PUSH ECX                       ; p3, the bound
    PUSH EDX                       ; source
    PUSH EAX                       ; capacity
    MOV EAX,EDI                    ; destination
    CALL FUN_0041da60              ; quantize_word_stream, RET 0x14
    POP EDI
    MOV [ESI],EAX                  ; the produced size goes back through the cell
    POP ESI
    POP EBP
    RET 0x10

The dispatcher reaches it with ECX = destination (the staged buffer), EDX = a
capacity cell read and written back in place, and four stack words: the source
word pointer, the bound item p3 (the dispatcher's count word), the out pointer
`&a5`, and the method-bit selector. The function first loads the out pointer
into EAX, then calls `storm_bits_widths` with the selector in EDX, the address of
the out-pointer stack slot in ECX and that slot's pointer in EAX: widths writes
one width byte into the low byte of the stack slot and the width dword through
the old pointer. The slot is then reloaded — low byte replaced by the width,
upper bytes still the old pointer — and `quantize_word_stream` is called with
five stack words: capacity read from `*cell` after widths (so an out pointer
aliasing the cell sees the width dword), the source pointer, p3, the count fixed
at 2, and the reloaded slot word as the shift byte. EAX carries the destination
and the answer is stored back through the cell before `RET 0x10`. The sibling
entry `FUN_0041e360` (storm-quantize-forward-1.md) has the same shape with the
count word set to 1. quantize-word-stream.md records both as the quantizer's
two callers.

`storm_bits_widths` (`FUN_0041da30`, source-bits.md) answers from its selector:
3 gives (6, 8), 1 and 2 give (4, 6), anything else (including 0) gives (5, 7).
The oracle hooks both callees so the arguments and writes are observed rather
than run. Fixed cases cover both aliased and separate capacity cells, all width
arms, an old pointer whose low byte differs from the width, and a large
selector; random draws vary every input. The stock body is checked byte for
byte first. `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function (not compared): d2d stores MPQ sectors
with StormLib's own compressors.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41E3C0
NAME = "scomp_method_0x80"
WIDTHS = 0x41DA30                   # storm_bits_widths: EDX the selector
QUANTIZE = 0x41DA60                 # quantize_word_stream: five words plus EAX
QUANTIZE_COUNT = 0x2                # the constant count word the entry pushes
QUANTIZE_ANSWER = 0x2A              # what the hooked quantizer returns
CALL_LIMIT = 10000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
RET_AT = SP_INIT - 20               # emu.call writes RET_MAGIC plus four words
AFTER_RET = RET_AT + 0x14           # the entry's RET 0x10 leaves ESP here
BELOW = 0xC                         # bytes of stack watched below RET_AT
FRAME = BELOW + 0x20                # the window: three pushes, four argument
                                    # words and the words above them
STOCK = ((FUNC, "558bec8b451056578bf28b55148bf98d4d"
                  "10e859f6ffff8b45108b4d0c8b5508508b"
                  "066a025152508bc7e871f6ffff5f89065e"
                  "5dc210", "body"),)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    for address, text, _ in STOCK:
        want = bytes.fromhex(text)
        if len(want) != 54:
            raise SystemExit(f"STOCK for FUN_{address:08x} is {len(want)} bytes")
        got = bytes(machine.read(address, len(want)))
        if got != want:
            raise SystemExit(f"FUN_{address:08x} does not carry the {len(want)} body "
                             f"the oracle rebuilds: {got.hex()}")


def widths_answer(selector):
    """What storm_bits_widths answers for a selector: (byte, dword)."""
    if selector == 3:
        return 6, 8
    if selector in (1, 2):
        return 4, 6
    return 5, 7


class Rig:
    """One emulator; each case builds the frame and calls FUN_0041e3c0."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.cell = self.machine.alloc(0x20)
        self.out = self.machine.alloc(0x20)
        self.source = self.machine.alloc(0x40)
        self.dest = self.machine.alloc(0x40)
        # emu.call puts RET_MAGIC at RET_AT and the dispatcher's four words
        # above it, so the entry's three pushes land at RET_AT - 0xC..RET_AT
        # and the out-pointer slot at [EBP + 0x10] = RET_AT + 0xC.
        self.base = RET_AT - BELOW
        self.slot = RET_AT + 0xC
        self.calls = []
        self.machine.hook(WIDTHS, self.on_widths, 0)
        self.machine.hook(QUANTIZE, self.on_quantize, 5)

    def on_widths(self, machine):
        """Record the selector and both output operands, perform the two writes."""
        mu = machine.mu
        selector = mu.reg_read(UC_X86_REG_EDX)
        slot = mu.reg_read(UC_X86_REG_ECX)
        out_ptr = mu.reg_read(UC_X86_REG_EAX)
        self.calls.append(("widths", selector, slot, out_ptr))
        byte, word = widths_answer(selector)
        mu.mem_write(slot, bytes([byte]))
        machine.w32(out_ptr, word)
        return 0

    def on_quantize(self, machine):
        """Record the five stack words and the destination, then answer."""
        words = tuple(machine.arg(index) for index in range(5))
        self.calls.append(("quantize", words, machine.mu.reg_read(UC_X86_REG_EAX)))
        return QUANTIZE_ANSWER

    def run(self, case):
        """(seed, cell_word, p3, alias, selector): plant and call the entry."""
        (seed, cell_word, p3, alias, selector) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(self.source, pattern(0x40, seed ^ 0x77))
        mu.mem_write(self.dest, pattern(0x40, seed ^ 0x99))
        mu.mem_write(self.out, pattern(0x20, seed ^ 0x33))
        mu.mem_write(self.cell, bytes(0x20))
        machine.w32(self.cell, cell_word)
        self.calls.clear()
        mu.mem_write(self.base, pattern(FRAME, seed ^ 0x5A))
        out_ptr = self.cell if alias else self.out
        # The dispatcher calls the entry with ECX the destination, EDX the
        # capacity cell and the four stack words source, p3, &a5, selector.
        machine.call(FUNC, self.source, p3, out_ptr, selector,
                     limit=CALL_LIMIT, ecx=self.dest, edx=self.cell)
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "calls": list(self.calls),
            "cell": bytes(machine.read(self.cell, 0x20)),
            "out": bytes(machine.read(self.out, 0x20)),
            "source": bytes(machine.read(self.source, 0x40)),
            "dest": bytes(machine.read(self.dest, 0x40)),
            "frame": bytes(machine.read(self.base, FRAME)),
        }


def model(rig, case, mutation=None):
    """What FUN_0041e3c0 should leave behind, from the disassembly and the case."""
    (seed, cell_word, p3, alias, selector) = case
    selector_eff = selector
    if mutation == "widths_selector_is_cell":
        selector_eff = cell_word
    elif mutation == "widths_selector_is_p3":
        selector_eff = p3
    byte, word = widths_answer(selector_eff)
    out_ptr = rig.cell if alias else rig.out
    slot_word = (out_ptr & 0xFFFFFF00) | byte
    if mutation == "slot_uses_old_pointer":
        slot_word = out_ptr & 0xFFFFFF00
    elif mutation == "shift_is_one":
        slot_word = 1
    capacity = word if alias else cell_word
    if mutation == "capacity_before_widths":
        capacity = cell_word
    source_arg = rig.dest if mutation == "source_is_dest" else rig.source
    bound = p3
    if mutation == "bound_is_source":
        bound = rig.source
    elif mutation == "bound_is_cell":
        bound = cell_word
    count_arg = QUANTIZE_COUNT
    if mutation == "count_is_one":
        count_arg = 1
    elif mutation == "count_is_three":
        count_arg = 3
    dest = rig.source if mutation == "destination_is_source" else rig.dest
    calls = []
    if mutation != "widths_call_dropped":
        calls.append(("widths", selector_eff, rig.slot, out_ptr))
    calls.append(("quantize", (capacity, source_arg, bound, count_arg, slot_word), dest))
    answer = 0 if mutation == "answer_zeroed" else QUANTIZE_ANSWER
    cell_after_widths = word if alias else cell_word
    final_cell = cell_after_widths if mutation == "cell_result_not_stored" else answer
    out_bytes = bytearray(pattern(0x20, seed ^ 0x33))
    if not alias and mutation != "out_dword_dropped":
        out_bytes[0:4] = dword(word)
    return {
        "eax": answer,
        "ebx": 0,
        "ebp": 0,
        "esi": 0,
        "edi": 0,
        "esp": AFTER_RET,
        "eip": emu.RET_MAGIC,
        "calls": calls,
        "cell": dword(final_cell) + bytes(0x20 - 4),
        "out": bytes(out_bytes),
        "source": pattern(0x40, seed ^ 0x77),
        "dest": pattern(0x40, seed ^ 0x99),
        "frame": frame(rig, seed, case, byte & 0xFF),
    }


def frame(rig, seed, case, byte):
    """The stack window the entry leaves behind."""
    (_seed, _cell_word, p3, alias, selector) = case
    out_ptr = rig.cell if alias else rig.out
    block = bytearray(pattern(FRAME, seed ^ 0x5A))
    block[BELOW - 0x0C:BELOW - 0x08] = dword(0)                  # PUSH EDI
    block[BELOW - 0x08:BELOW - 0x04] = dword(0)                  # PUSH ESI
    block[BELOW - 0x04:BELOW] = dword(0)                         # PUSH EBP
    block[BELOW:BELOW + 4] = dword(emu.RET_MAGIC)                # the return address
    block[BELOW + 4:BELOW + 8] = dword(rig.source)               # [EBP + 0x8]
    block[BELOW + 8:BELOW + 12] = dword(p3)                      # [EBP + 0xc]
    slot = BELOW + 12                                            # [EBP + 0x10]
    block[slot:slot + 4] = dword((out_ptr & 0xFFFFFF00) | byte)  # low byte replaced
    block[BELOW + 16:BELOW + 20] = dword(selector)               # [EBP + 0x14]
    return bytes(block)


def fixed_cases():
    """(seed, cell_word, p3, alias, selector): every widths arm and both cells."""
    return [(0x11, 0x40, 3, False, 1), (0x22, 0x40, 3, True, 3),
            (0x33, 0x55, 9, False, 0), (0x44, 0x55, 9, False, 4),
            (0x55, 0x55, 9, False, 2), (0x66, 0x1234, 7, True, 1),
            (0x77, 0x80, 5, False, 3)]


def random_case(rng):
    """A capacity cell, bound, alias and selector that move."""
    return (rng.getrandbits(8), rng.getrandbits(16),
            rng.choice([0, 1, 2, 3, 5, 8, rng.getrandbits(8)]),
            rng.random() < 0.25,
            rng.choice([0, 1, 2, 3, 4, rng.getrandbits(8)]))


def describe(key, got, want):
    if key in ("cell", "out", "source", "dest", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"calls[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        want = model(rig, case, mutation)
        got = rig.run(case)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


OBSERVABLES = ("eax", "ebx", "ebp", "esi", "edi", "esp", "calls",
               "cell", "out", "source", "dest", "frame")

MUTATIONS = ("widths_call_dropped", "widths_selector_is_cell",
             "widths_selector_is_p3", "slot_uses_old_pointer",
             "capacity_before_widths", "out_dword_dropped",
             "bound_is_source", "bound_is_cell",
             "count_is_one", "count_is_three", "source_is_dest",
             "answer_zeroed", "cell_result_not_stored",
             "destination_is_source", "shift_is_one")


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
