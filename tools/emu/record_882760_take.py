# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x882760 record store of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python record_882760_take.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00524200

`FUN_00524200` (119 bytes, 0x524200..0x524277) takes an index in `ECX`, a source
pointer in `EDX` and a destination in its one stack word. It scales the index by
`0x5c` onto `0x882760` for a record whose fields the disassembly shows: five
dwords at `+0`, a cursor at `+0x14`, a counter at `+0x18` and a 0x40 byte buffer
at `+0x1c` (`0x1c + 0x40` is the `0x5c` stride). It adds `0x200` to the cursor,
raises the counter by 1 when the signed `JGE` after it reads the new cursor below
the old one, stores the new cursor, copies 0x40 bytes from the source into the buffer, calls
`FUN_00523af0` with the record, and copies the five leading dwords of the record
to the destination when the destination is not null.

    00524208  IMUL EAX,EAX,0x5c                  ; the index, the stride
    0052420b  ADD EAX,0x882760                   ; the record
    00524210  MOV ECX,[EAX + 0x14]               ; the cursor
    00524214  LEA EDI,[ECX + 0x200]
    0052421c  JGE 0x00524222                     ; no landing below, no counter
    0052421e  ADD dword ptr [EAX + 0x18],0x1
    00524226  LEA EDI,[EAX + 0x1c]               ; the buffer
    00524231  MOVSD.REP ES:EDI,ESI               ; 0x40 bytes in
    00524233  CALL 0x00523af0
    00524274  RET 0x4

`XrefsTo 0x524200` on 2026-12-09 lists four calls, `FUN_00522e10` at `0x522f81`,
`FUN_00522c30` at `0x522d04` and `0x522dec`, and `FUN_00523060` at `0x523144`.
`FUN_00523af0` runs further on and is not traced here; this oracle hooks it and
records the record pointer it is handed, so what this claims is the store: the
cursor, the counter, the buffer, the five dwords out and the frame the entry
leaves. The stub answers `0x5a5a5a5a`, which `EAX` then carries on the null
destination path.

The fixed cases walk ten index, cursor, counter and destination shapes, among
them a cursor whose `+0x200` lands below itself and a null destination; the
random cases draw random fields. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x524200
NAME = "record_882760_take"
CALLEE = 0x523AF0                        # further on and not traced here
TABLE = 0x882760
STRIDE = 0x5C
HEAD = 5                                 # the leading dwords copied out
CURSOR = 0x14
COUNTER = 0x18
BUFFER = 0x1C
FILL = 0x40                              # the bytes the store copies in
STEP = 0x200
ANSWER = 0x5A5A5A5A                      # what the hooked callee answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec538bd98bc36bc05c0560278800"
                      "8b4814578db9000200003bf97d0483401801")
STOCK_AT = FUNC
TAIL_AT = FUNC + 0x71
TAIL = bytes.fromhex("5f5b5dc20400")          # POP EDI, POP EBX, POP EBP, RET 0x4
MASK = 0xFFFFFFFF
SIGNED = 0x80000000
WINDOW = 0x20
EDGE = 0x10                              # the bytes read on either side
SOURCE = 0x40
DEST = 0x20
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def signed(value):
    """The signed reading of a dword, which the compare of the entry uses."""
    return value - 0x100000000 if value & SIGNED else value


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def record_of(index):
    return (TABLE + index * STRIDE) & MASK


def record_before(seed):
    """The 0x5c bytes of a record as the case writes them."""
    return pattern(STRIDE + 2 * EDGE, seed)[EDGE:EDGE + STRIDE]


def incoming_of(index, cursor, seed):
    """The registers the entry sees: the index in ECX, the source in EDX."""
    return {"eax": (cursor ^ (index << 3)) & MASK, "ebx": 0x0C000000 + seed,
            "ecx": index, "edx": 0x20000000 + seed, "esi": 0x30000000 + seed,
            "edi": 0x10000000 + seed, "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Ten shapes: plain cursors, cursors whose +0x200 lands below themselves,
    a null destination and a counter at the top of the range."""
    heads = ((0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555),
             (0, 0, 0, 0, 0), (MASK,) * 5, (0x0F0F0F0F, 0xF0F0F0F0, 1, 2, 3),
             (0x80000000, 0, 0, 0, 0x7FFFFFFF))
    shapes = ((0, 0x40000000, 0, True), (1, 0x40000000, 3, True),
              (2, 0x40000000, MASK, True), (3, 0x7FFFFF00, 0, True),
              (4, 0x7FFFFFFF, 1, True), (5, 0x80000000, 0, True),
              (6, 0, 0, False), (7, MASK, 0, True),
              (8, 0x00000100, 0x1234, True), (9, 0xC0000000, 7, True))
    return [(index, cursor, counter, heads[number % len(heads)], want_dest,
             incoming_of(index, cursor, number + 3), number + 3)
            for number, (index, cursor, counter, want_dest) in enumerate(shapes)]


def random_case(rng):
    """A random index, cursor, counter, five dwords and destination."""
    index = rng.randrange(0, 8)
    cursor = rng.getrandbits(32)
    counter = rng.getrandbits(32)
    head = tuple(rng.getrandbits(32) for _ in range(HEAD))
    want_dest = bool(rng.getrandbits(1))
    seed = rng.getrandbits(8)
    return (index, cursor, counter, head, want_dest,
            incoming_of(index, cursor, seed), seed)


def resolve(rig, raw):
    """Attach the record slot in the image and the two buffers the case writes."""
    (index, cursor, counter, head, want_dest, incoming, seed) = raw
    registers = dict(incoming)
    registers["edx"] = rig.source            # the source the entry copies from
    return (index, cursor, counter, head, want_dest, record_of(index) - EDGE,
            rig.source, rig.dest, registers, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the record after the store, the destination, the source it leaves and the
    frame."""
    (index, cursor, counter, head, want_dest, record, source, dest, incoming,
     seed) = case
    step = STEP
    if mutation == "step_is_0x100":
        step = 0x100
    elif mutation == "step_is_0x400":
        step = 0x400
    new = (cursor + step) & MASK
    bump = signed(new) < signed(cursor)
    if mutation == "carry_always":
        bump = True
    elif mutation == "carry_never":
        bump = False
    elif mutation == "carry_is_unsigned":
        bump = new < cursor
    after_counter = (counter + (1 if bump else 0)) & MASK

    after = bytearray(record_before(seed))
    struct.pack_into("<5I", after, 0, *[word & MASK for word in head])
    after[CURSOR:CURSOR + 4] = dword(new)
    after[COUNTER:COUNTER + 4] = dword(after_counter)
    after[BUFFER:BUFFER + FILL] = pattern(FILL, seed)
    if mutation == "cursor_not_stored":
        after[CURSOR:CURSOR + 4] = dword(cursor)
    elif mutation == "counter_not_bumped":
        after[COUNTER:COUNTER + 4] = dword(counter)
    elif mutation == "buffer_kept":
        after[BUFFER:BUFFER + FILL] = record_before(seed)[BUFFER:BUFFER + FILL]

    fills = pattern(FILL, seed)
    out = bytearray(pattern(DEST, (seed + 1) & 0x7F))
    wrote = want_dest
    if mutation == "destination_ignored":
        wrote = False
    elif mutation == "null_check_dropped":
        wrote = True
    if wrote:
        taken = list(head)
        if mutation == "copy_takes_four_dwords":
            taken[4] = 0
        struct.pack_into("<5I", out, 0, *[word & MASK for word in taken])

    source_kept = fills
    if mutation == "source_written":
        source_kept = b"\x00" + fills[1:]

    kept = dict(incoming)
    if wrote:
        kept["eax"] = head[HEAD - 1]        # the last dword, which goes into EAX
        kept["ecx"] = dest
        kept["edx"] = head[HEAD - 2]        # the dword before it, in EDX
    else:
        kept["eax"] = ANSWER                 # the stub answer, nothing overwrites it
        kept["ecx"] = 0                      # the null destination
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x1C:0x20] = dword(incoming["ebp"])     # the PUSH EBP at the entry
    below[0x18:0x1C] = dword(incoming["ebx"])     # the PUSH EBX
    below[0x14:0x18] = dword(incoming["edi"])     # the PUSH EDI
    below[0x10:0x14] = dword(incoming["esi"])     # the PUSH ESI
    below[0x0C:0x10] = dword(record + EDGE)      # the PUSH EAX, the record
    below[0x08:0x0C] = dword(FUNC + 0x38)         # the return word the CALL left
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)             # the return word the CALL left
    above[4:8] = dword(dest if want_dest else 0)  # the argument the case pushes
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    esp = ENTRY_ESP + 8                 # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = pattern(STRIDE + 2 * EDGE, seed)
    edge_after = whole[EDGE + STRIDE:]
    if mutation == "record_written_past":
        edge_after = dword(MASK) + edge_after[4:]

    result = {"record": bytes(after), "before": whole[:EDGE],
              "after_edge": edge_after, "source": source_kept,
              "out": bytes(out), "below": bytes(below), "above": bytes(above),
              "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("record", "before", "after_edge", "source", "out",
               "below", "above", "esp") + REGISTERS

MUTATIONS = ("step_is_0x100", "step_is_0x400", "carry_always", "carry_never",
             "carry_is_unsigned", "cursor_not_stored", "counter_not_bumped",
             "buffer_kept", "destination_ignored", "null_check_dropped",
             "copy_takes_four_dwords", "source_written", "record_written_past",
             "below_caller_written",
             "above_caller_written", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("record", "before", "after_edge", "source", "out", "below",
               "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the callee hooked; each case re-rolls the record, the
    source, the destination and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CALLEE, self.record_call, 1)
        self.source = machine.alloc(SOURCE)
        self.dest = machine.alloc(DEST)

    def record_call(self, machine):
        """Take the record the store hands over and answer a fixed word."""
        self.seen.append(machine.arg(0))
        return ANSWER

    def run(self, case):
        """(index, cursor, counter, head, want_dest, ...): write the record, the
        source and the destination, call the store and read back what it did."""
        (index, cursor, counter, head, want_dest, slot, source, dest,
         incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        whole = bytearray(pattern(STRIDE + 2 * EDGE, seed))
        struct.pack_into("<5I", whole, EDGE, *[word & MASK for word in head])
        whole[EDGE + CURSOR:EDGE + CURSOR + 4] = dword(cursor)
        whole[EDGE + COUNTER:EDGE + COUNTER + 4] = dword(counter)
        mu.mem_write(slot, bytes(whole))
        mu.mem_write(source, pattern(SOURCE, seed))
        mu.mem_write(dest, pattern(DEST, (seed + 1) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, dest if want_dest else 0, limit=CALL_LIMIT,
                     regs=dict(incoming))
        result = {"record": bytes(mu.mem_read(slot + EDGE, STRIDE)),
                  "before": bytes(mu.mem_read(slot, EDGE)),
                  "after_edge": bytes(mu.mem_read(slot + EDGE + STRIDE, EDGE)),
                  "source": bytes(mu.mem_read(source, SOURCE)),
                  "out": bytes(mu.mem_read(dest, DEST)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "calls": list(self.seen)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} index=0x{case[0]:x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
        if got["calls"] != [record_of(case[0])]:
            return (f"case {number} FUN_{FUNC:08x} handed the callee "
                    f"{[hex(v) for v in got['calls']]} want "
                    f"{record_of(case[0]):#x}")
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()