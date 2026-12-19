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
    MOV EAX,[EBP + 0x10]           ; the size cell's address, by value
    PUSH ESI
    PUSH EDI
    MOV ESI,EDX                    ; the size cell's address
    MOV EDX,[EBP + 0x14]           ; the selector word the dispatcher stages
    MOV EDI,ECX                    ; the source word pointer
    LEA ECX,[EBP + 0x10]           ; &the byte storm_bits_widths writes
    CALL FUN_0041da30              ; storm_bits_widths -> [ECX] a byte, [EAX] a dword
    MOV EAX,[EBP + 0x10]           ; the word at that slot
    MOV ECX,[EBP + 0xc]            ; the source word pointer
    MOV EDX,[EBP + 0x8]            ; the staged capacity
    PUSH EAX                       ; the slot's word, as the quantizer's p3
    MOV EAX,[ESI]                  ; the size cell's word, as the count n
    PUSH 0x2                       ; the shift byte
    PUSH ECX                       ; the source pointer
    PUSH EDX                       ; the capacity
    PUSH EAX                       ; n
    MOV EAX,EDI                    ; the destination
    CALL FUN_0041da60              ; quantize_word_stream, RET 0x14
    POP EDI
    MOV [ESI],EAX                  ; the produced size
    POP ESI
    POP EBP
    RET 0x10

The dispatcher reaches it as `fn(staged, &[EBP-0x8] preloaded with count-1,
src, count, &a5, a6; RET 0x10)`, so `[EBP+0x8]` is the staged buffer's capacity,
`[EBP+0xc]` the source word pointer, `[EBP+0x10]` the produced-size cell and
`[EBP+0x14]` the a5 word; ECX carries the source pointer and EDX the size cell's
address.  `emu.call` writes RET_MAGIC and then the four words, so the slot that
holds the return address sits at `SP_INIT - 20` and `[EBP + 0x10]` four words
above it. The sibling entry `FUN_0041e360` is the same shape with the shift byte
0x1, and quantize-word-stream.md records both as the quantizer's two callers.

`storm_bits_widths` (`FUN_0041da30`, names.tsv) answers from its EDX selector:
1 and 2 give 4 and 6, 3 gives 6 and 8, anything else 5 and 7. It stores the byte
at `[ECX]` and the dword at `[EAX]`, which are two different cells here: ECX is
`&[EBP+0x10]`, the produced-size slot, while EAX is the size cell's address that
the entry's first `MOV EAX,[EBP + 0x10]` put there. So the selector's byte lands
in the slot and its dword lands in the size cell, and the entry then reads the
slot back as the quantizer's first argument. The wrapper's own shift byte is the constant
0x2, so the widths call's shift never reaches the quantizer.

The oracle hooks both callees and lets the model compute the widths answer, so
the arguments are observed rather than run. Observables of a case: the widths
call's registers, the quantizer's five stack words and its EAX, the size cell's
word after the call, `ESI`/`EDI`/`EBP`/`ESP` across the `RET 0x10` and
`EIP == emu.RET_MAGIC`, plus the stack window the entry leaves behind. The stock
body is checked byte for byte first. `--mutation-check` plants one defect at a
time in the model.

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
SHIFT = 0x2                         # the shift byte this entry pushes
QUANTIZE_ANSWER = 0x2A              # what the hooked quantizer returns
CAPACITY = 0x40                     # the staged buffer's capacity
SIZE_WORD = 5                       # the count the size cell holds on entry
P3 = 3                              # the bound item the dispatcher hands over
CALL_LIMIT = 10000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
RET_AT = SP_INIT - 20                 # emu.call writes RET_MAGIC plus four words
AFTER_RET = RET_AT + 0x14             # the entry's RET 0x10 leaves ESP here
BELOW = 0xC                           # bytes of stack watched below RET_AT
FRAME = BELOW + 0x20                  # the window: three pushes, four argument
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


def widths_answer(selector, mutation=None):
    """What storm_bits_widths answers for a selector: (byte, dword).

    The mutation the model plants here is the one the run cannot see: the entry
    passes the dispatcher's a5 word in EDX, so a model that answers from the
    size cell's count instead would still match whenever the two agree.  The
    fixed cases keep them apart by carrying a count the a5 word never equals.
    """
    if mutation == "widths_selector_is_count":
        selector = SIZE_WORD          # the count the size cell holds
    if selector == 0 or selector > 2:
        return 5, 7
    if selector == 3:
        return 6, 8
    return 4, 6


class Rig:
    """One emulator; each case builds the frame and calls FUN_0041e3c0."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.size_cell = self.machine.alloc(0x20)
        self.source = self.machine.alloc(0x40)
        # emu.call puts RET_MAGIC at RET_AT and the dispatcher's four words
        # above it, so the entry's three pushes land at RET_AT - 0xC..RET_AT
        # and the produced-size slot at [EBP + 0x10] = RET_AT + 0xC.
        self.base = RET_AT - BELOW
        self.slot = self.base + BELOW + 0xC
        self.calls = []
        self.machine.hook(WIDTHS, self.on_widths, 0)
        self.machine.hook(QUANTIZE, self.on_quantize, 5)

    def on_widths(self, machine):
        """Record the selector and the two output pointers, then answer.

        The entry hands storm_bits_widths the a5 word in EDX, the byte out in
        ECX ([EBP+0x10]) and the dword out in EAX, which the entry's first
        MOV loaded from that same slot: the size cell's address. The hook
        stands in for the body, so it stores the answer the model computes.
        """
        mu = machine.mu
        entry = dict(edx=mu.reg_read(UC_X86_REG_EDX), ecx=mu.reg_read(UC_X86_REG_ECX),
                     eax=mu.reg_read(UC_X86_REG_EAX))
        self.calls.append(("widths", entry["edx"], entry["ecx"], entry["eax"]))
        byte, word = widths_answer(entry["edx"])
        mu.mem_write(entry["ecx"], bytes([byte]))
        machine.w32(entry["eax"], word)
        return 0

    def on_quantize(self, machine):
        """Record the five stack words and the destination, then answer.

        The entry pushes in the order n, capacity, p3, shift, bits, so arg(0)
        is the last one pushed and the first argument of the callee.
        """
        words = tuple(machine.arg(index) for index in range(5))
        self.calls.append(("quantize", words, machine.mu.reg_read(UC_X86_REG_EAX)))
        return QUANTIZE_ANSWER

    def run(self, case):
        """(seed, count, p3, selector): set the cells up and call the entry."""
        (seed, count, p3, selector) = case
        machine = self.machine
        mu = machine.mu
        machine.w32(self.size_cell, count)
        mu.mem_write(self.source, pattern(0x40, seed))
        self.calls.clear()
        mu.mem_write(self.base, pattern(FRAME, seed ^ 0x5A))
        # The dispatcher calls the entry with ECX the staged buffer and EDX the
        # size cell's address; the four words are the ones it pushes. ESI is
        # left at zero, which is what the entry's own POP ESI restores there.
        machine.call(FUNC, CAPACITY, self.source, self.size_cell, selector,
                     limit=CALL_LIMIT,
                     regs={"ecx": self.source, "edx": self.size_cell})
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "calls": list(self.calls),
            "size_cell": bytes(machine.read(self.size_cell, 0x20)),
            "source": bytes(machine.read(self.source, 0x40)),
            "frame": bytes(machine.read(self.base, FRAME)),
        }


def model(rig, case, mutation=None):
    """What FUN_0041e3c0 should leave behind, from the disassembly and the case."""
    (seed, count, p3, selector) = case
    if mutation == "widths_selector_is_p3":
        selector = p3
    byte, word = widths_answer(selector, mutation)
    # The entry passes the a5 word in EDX, &the produced-size slot in ECX and
    # the size cell's address in EAX.
    calls = [("widths", selector, rig.slot, rig.size_cell)]   # EDX, ECX, EAX
    if mutation == "widths_call_dropped":
        calls = []
    elif mutation == "widths_selector_is_shift":
        calls = [("widths", word, rig.slot, rig.size_cell)]
    # The entry reads the size cell's word into EAX and pushes it as the
    # quantizer's first argument.  The hooked storm_bits_widths stored its dword
    # in that cell, so the word the entry reads back is the widths answer.
    count_word = word
    if mutation == "count_is_plus_one":
        count_word = word + 1
    elif mutation == "count_is_minus_one":
        count_word = word - 1
    elif mutation == "size_cell_word_ignored":
        count_word = count
    # The entry reads the staged capacity into EDX and the source pointer into
    # ECX, and pushes both.
    capacity = CAPACITY
    if mutation == "capacity_is_bits":
        capacity = word
    source_word = rig.source
    if mutation == "bound_is_the_count":
        source_word = count
    elif mutation == "bound_is_bits":
        source_word = word
    elif mutation == "bound_is_p3":
        source_word = p3
    push_shift = SHIFT
    if mutation == "shift_is_widths_shift":
        push_shift = word
    elif mutation == "shift_is_one":
        push_shift = 1
    # The fifth word is the produced-size slot's dword, which the entry loaded
    # with the size cell's address before the call and which storm_bits_widths
    # then overwrote its byte into.
    slot_dword = (rig.size_cell & ~0xFF) | byte
    if mutation == "slot_byte_is_p3":
        slot_dword = (rig.size_cell & ~0xFF) | p3
    elif mutation == "slot_dword_is_count":
        slot_dword = count
    # The entry pushes the count word, the capacity, the source pointer, the
    # shift byte and the slot's dword in that order before CALL FUN_0041da60, so
    # arg(0) is the count word and EAX carries the destination, which
    # MOV EDI,ECX took from the entry's ECX.
    calls.append(("quantize", (count_word, capacity, source_word, push_shift,
                               slot_dword), rig.source))
    return {
        "eax": QUANTIZE_ANSWER,
        "ebx": 0,
        "ebp": 0,
        "esi": 0,
        "edi": 0,
        "esp": AFTER_RET,
        "eip": emu.RET_MAGIC,
        "calls": calls,
        "size_cell": dword(QUANTIZE_ANSWER) + bytes(0x20 - 4),
        "source": pattern(0x40, seed),
        "frame": frame(rig, seed, selector, byte, word),
    }


def frame(rig, seed, selector, byte, word):
    """The stack window the entry leaves behind.

    The window starts BELOW bytes below the slot that holds the CALL's return
    address.  The entry pushes EBP, ESI and EDI first, so those three words sit
    at RET_AT - 0xC..RET_AT - 4 and hold the incoming registers, which emu.call
    zeroes.  The dispatcher's four words sit above the return address and the
    entry leaves them where it found them; the produced-size slot's first byte is
    the one storm_bits_widths stored there.
    """
    block = bytearray(pattern(FRAME, seed ^ 0x5A))
    block[BELOW - 0x0C:BELOW - 0x08] = dword(0)                  # PUSH EDI
    block[BELOW - 0x08:BELOW - 0x04] = dword(0)                  # PUSH ESI
    block[BELOW - 0x04:BELOW] = dword(0)                         # PUSH EBP
    block[BELOW:BELOW + 4] = dword(emu.RET_MAGIC)                # the return address
    block[BELOW + 4:BELOW + 8] = dword(CAPACITY)                 # [EBP + 0x8]
    block[BELOW + 8:BELOW + 12] = dword(rig.source)              # [EBP + 0xc]
    slot = BELOW + 12                                            # [EBP + 0x10]
    block[slot:slot + 4] = dword(rig.size_cell)
    block[slot] = byte                                           # the widths byte
    block[BELOW + 16:BELOW + 20] = dword(selector)               # [EBP + 0x14]
    return bytes(block)


def fixed_cases():
    """(seed, count, p3, selector): each widths arm and the count the cell holds."""
    return [(0x11, SIZE_WORD, P3, 1), (0x22, SIZE_WORD, P3, 2),
            (0x33, SIZE_WORD, P3, 3), (0x44, SIZE_WORD, P3, 0),
            (0x55, SIZE_WORD, P3, 4), (0x66, 1, P3, 1),
            (0x77, 8, P3, 2), (0x88, SIZE_WORD, 1, 3)]


def random_case(rng):
    """A count and a bound that move, and a selector over the widths arms."""
    return (rng.getrandbits(8), rng.choice([1, 2, 3, 5, 8, rng.randrange(1, 9)]),
            rng.choice([0, 1, 2, 3, 7, rng.getrandbits(8)]),
            rng.choice([0, 1, 2, 3, 4, rng.getrandbits(8)]))


def describe(key, got, want):
    if key in ("size_cell", "source", "frame"):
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
               "size_cell", "source", "frame")

MUTATIONS = ("widths_call_dropped", "widths_selector_is_count",
             "widths_selector_is_p3", "widths_selector_is_shift",
             "count_is_plus_one",
             "count_is_minus_one", "size_cell_word_ignored",
             "capacity_is_bits", "bound_is_the_count", "bound_is_bits",
             "bound_is_p3", "slot_byte_is_p3", "slot_dword_is_count",
             "shift_is_widths_shift", "shift_is_one")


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