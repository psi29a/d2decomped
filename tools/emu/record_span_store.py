# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x882760 record span store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python record_span_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00524140

`FUN_00524140` (85 bytes, 0x524140..0x524195) takes a record pointer in `EBX`, a
count in `EAX` and a source pointer in its one stack word. It scales the count by
8 onto the cursor at `+0x14` of the record, raises the counter at `+0x18` by 1
when the signed `JGE` reads the new cursor below the old one and by the count shifted
29 places with the sign kept, after that, stores the new cursor, and when the signed count reaches `0x40` it
runs `count >> 6` rounds: each round copies 0x40 bytes from the advancing source
into the buffer at `+0x1c`, calls `FUN_00523af0` with the record and adds `0x40`
to the stack word. The record fields are the ones `FUN_00524200` shows: five
dwords at `+0`, the cursor, the counter and a 0x40 byte buffer, `0x1c + 0x40`
being the `0x5c` stride.

    00524144  MOV ECX,[EBX + 0x14]               ; the cursor
    00524147  LEA EDX,[ECX + EAX*0x8]            ; the count, eight bytes each
    0052414a  CMP EDX,ECX
    0052414c  JGE 0x00524152                     ; no landing below, no counter
    0052414e  ADD dword ptr [EBX + 0x18],0x1
    00524154  SAR ECX,0x1d                       ; the count, 29 places down
    00524157  ADD dword ptr [EBX + 0x18],ECX
    0052415a  CMP EAX,0x40
    00524160  JL 0x0052418f                      ; below 0x40, no rounds
    00524162  SHR EAX,0x6                        ; the rounds
    0052417c  MOVSD.REP ES:EDI,ESI               ; 0x40 bytes into +0x1c
    0052417e  CALL 0x00523af0
    00524183  ADD dword ptr [EBP + 0x8],0x40     ; the source moves on
    00524192  RET 0x4

`XrefsTo 0x524140` on 2026-12-09 lists no call, so the callers reach it through
a pointer. `FUN_00523af0` runs further on and is not traced here; this oracle
hooks it and records the record pointer of each round, so what this claims is the
span store: the cursor, the counter, the buffer of the last round, the stack word
it moves and the frame the entry leaves. The stub answers `0x5a5a5a5a`, which
`EAX` then carries.

The fixed cases walk ten count shapes, among them the counts below `0x40`, a
negative count and a cursor whose `+8` reads below itself signed; the random
cases draw counts up to `0x400`, so at most sixteen rounds run.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x524140
NAME = "record_span_store"
CALLEE = 0x523AF0                        # further on and not traced here
STRIDE = 0x5C
CURSOR = 0x14
COUNTER = 0x18
BUFFER = 0x1C
FILL = 0x40                              # the bytes one round copies in
STEP = 8                                 # bytes the cursor gains per count
THRESHOLD = 0x40
ROUND = 6                                # count >> 6 rounds
ANSWER = 0x5A5A5A5A                      # what the hooked callee answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec518b4b148d14c13bd17d04"
                      "834318018bc8c1f91d014b1883f8408953147c2d")
STOCK_AT = FUNC
TAIL_AT = FUNC + 0x4d
TAIL = bytes.fromhex("5f5e8be55dc20400")          # POP EDI, POP ESI, frame, RET 0x4
MASK = 0xFFFFFFFF
SIGNED = 0x80000000
WINDOW = 0x20
EDGE = 0x10                              # the bytes read on either side
SOURCE = 0x400                           # room for sixteen rounds
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def signed(value):
    """The signed reading of a dword, which the two compares of the entry use."""
    return value - 0x100000000 if value & SIGNED else value


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere; the
    0x40-byte blocks differ, so a copy of the wrong block shows too."""
    return bytes((((i * 7 + seed + (i >> 6)) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def record_before(seed):
    """The 0x5c bytes of a record as the case writes them."""
    return pattern(STRIDE + 2 * EDGE, seed)[EDGE:EDGE + STRIDE]


def incoming_of(seed, count):
    """The registers the entry sees: the record in EBX, the count in EAX."""
    return {"eax": count, "ebx": 0x0C000000 + seed, "ecx": 0x20000000 + seed,
            "edx": 0x30000000 + seed, "esi": 0x40000000 + seed,
            "edi": 0x10000000 + seed, "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Ten count shapes: the rounds, the counts below the threshold, a negative
    count and cursors whose +8 reads below themselves signed."""
    counts = (0x40, 0x80, 0xC0, 0x3F, 0x30, 0, MASK, 0x80000000, 0xC0000000,
              0x100)
    cursors = (0x40000000, 0x40000000, 0x40000000, 0x40000000, 0x40000000,
               0x7FFFFFC0, 0x00000000, 0x00000000, 0x00000000, 0x7FFFFFF8)
    return [(counts[number], cursors[number], 0x1234 + number,
             (0x11111111 * (number + 1), 0x22222222, 0x33333333, 0x44444444,
              0x55555555), incoming_of(number + 1, counts[number]), number + 1)
            for number in range(len(counts))]


def random_case(rng):
    """A random count up to the sixteen-round cap and a random cursor."""
    count = rng.choice((rng.randrange(0, THRESHOLD), rng.randrange(THRESHOLD, 0x400),
                        SIGNED | rng.getrandbits(31)))
    cursor = rng.getrandbits(32)
    counter = rng.getrandbits(32)
    head = tuple(rng.getrandbits(32) for _ in range(5))
    seed = rng.getrandbits(8)
    return (count, cursor, counter, head, incoming_of(seed, count), seed)


def resolve(rig, raw):
    """Attach the record slot on the heap and the source the entry copies from."""
    (count, cursor, counter, head, incoming, seed) = raw
    registers = dict(incoming)
    registers["ebx"] = rig.record + EDGE       # the record the entry is given
    return (count, cursor, counter, head, rig.record + EDGE, rig.source,
            registers, seed)


def rounds_of(count, mutation=None):
    """The rounds the entry runs: zero below the threshold, else count >> 6."""
    if signed(count) < THRESHOLD:
        return 0
    shift = ROUND
    if mutation == "rounds_shift_is_5":
        shift = 5
    elif mutation == "rounds_shift_is_7":
        shift = 7
    return (count & MASK) >> shift


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the record after the span store, the source word it moves, the registers and
    the frame."""
    (count, cursor, counter, head, record, source, incoming, seed) = case
    step = STEP
    if mutation == "step_is_4":
        step = 4
    elif mutation == "step_is_16":
        step = 16
    new = (cursor + count * step) & MASK
    bump = signed(new) < signed(cursor)
    if mutation == "carry_always":
        bump = True
    elif mutation == "carry_never":
        bump = False
    elif mutation == "carry_is_unsigned":
        bump = new < cursor
    sign = signed(count) >> 29              # SAR by 0x1d, of the register value
    if mutation == "sign_not_added":
        sign = 0
    elif mutation == "sign_shift_is_31":
        sign = signed(count) >> 31
    after_counter = (counter + (1 if bump else 0) + sign) & MASK

    rounds = rounds_of(count, mutation)
    after = bytearray(record_before(seed))
    struct.pack_into("<5I", after, 0, *[word & MASK for word in head])
    after[CURSOR:CURSOR + 4] = dword(new)
    after[COUNTER:COUNTER + 4] = dword(after_counter)
    if rounds:
        block_index = 0 if mutation == "buffer_is_the_first_block" else rounds - 1
        after[BUFFER:BUFFER + FILL] = pattern(SOURCE, seed)[block_index * FILL:(block_index + 1) * FILL]
    if mutation == "cursor_not_stored":
        after[CURSOR:CURSOR + 4] = dword(cursor)
    elif mutation == "counter_not_bumped":
        after[COUNTER:COUNTER + 4] = dword(counter)
    elif mutation == "buffer_kept":
        after[BUFFER:BUFFER + FILL] = record_before(seed)[BUFFER:BUFFER + FILL]

    moved = (source + rounds * FILL) & MASK
    if mutation == "source_not_moved":
        moved = source

    kept = dict(incoming)
    kept["eax"] = ANSWER if rounds else count   # the callee answer, or the count as it came
    kept["ecx"] = 0 if rounds else (sign & MASK)   # MOVSD.REP counts the dwords down
    kept["edx"] = new                       # MOVSD leaves EDX alone
    if mutation == "ecx_is_the_cursor":
        kept["ecx"] = cursor
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x1C:0x20] = dword(incoming["ebp"])     # the PUSH EBP at the entry
    below[0x18:0x1C] = dword(incoming["ecx"])     # the PUSH ECX, then the round counter
    if rounds:
        below[0x14:0x18] = dword(incoming["esi"])     # the PUSH ESI
        below[0x10:0x14] = dword(incoming["edi"])     # the PUSH EDI
        below[0x0C:0x10] = dword(record)              # the PUSH EBX, the record
        below[0x08:0x0C] = dword(FUNC + 0x43)         # the return word the CALL left
        below[0x18:0x1C] = dword(0)                   # the round counter, ran out
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)             # the return word the CALL left
    above[4:8] = dword(moved)                     # the stack word, moved by the rounds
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
              "after_edge": edge_after, "rounds": rounds, "calls": [record] * rounds,
              "below": bytes(below), "above": bytes(above), "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("record", "before", "after_edge", "calls", "below", "above",
               "esp") + REGISTERS

MUTATIONS = ("step_is_4", "step_is_16", "carry_always", "carry_never",
             "carry_is_unsigned", "sign_not_added", "cursor_not_stored",
             "counter_not_bumped", "buffer_kept", "source_not_moved",
             "sign_shift_is_31",
             "rounds_shift_is_5", "rounds_shift_is_7", "ecx_is_the_cursor",
             "buffer_is_the_first_block",
             "record_written_past", "below_caller_written",
             "above_caller_written", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("record", "before", "after_edge", "below", "above"):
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
    source and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CALLEE, self.record_call, 1)
        self.record = machine.alloc(STRIDE + 2 * EDGE)
        self.source = machine.alloc(SOURCE)

    def record_call(self, machine):
        """Take the record the round hands over and answer a fixed word."""
        self.seen.append(machine.arg(0))
        return ANSWER

    def run(self, case):
        """(count, cursor, counter, head, record, source, ...): write the record
        and the source, call the entry and read back what it did."""
        (count, cursor, counter, head, record, source, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        block = record - EDGE
        self.seen = []
        whole = bytearray(pattern(STRIDE + 2 * EDGE, seed))
        struct.pack_into("<5I", whole, EDGE, *[word & MASK for word in head])
        whole[EDGE + CURSOR:EDGE + CURSOR + 4] = dword(cursor)
        whole[EDGE + COUNTER:EDGE + COUNTER + 4] = dword(counter)
        mu.mem_write(block, bytes(whole))
        mu.mem_write(source, pattern(SOURCE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, source, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"record": bytes(mu.mem_read(record, STRIDE)),
                  "before": bytes(mu.mem_read(block, EDGE)),
                  "after_edge": bytes(mu.mem_read(record + STRIDE, EDGE)),
                  "calls": list(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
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
                return (f"case {number} FUN_{FUNC:08x} count=0x{case[0]:x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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