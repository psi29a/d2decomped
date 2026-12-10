# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044c5c0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python record_handled_break.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044c5c0

`FUN_0044c5c0` (`0x44c5c0..0x44c5dd`, 30 bytes) has an EBP frame and one stack
argument, a record pointer (the bytes from `DumpBytes 0x44c5c0 0x44c5de 0x1e`,
2026-12-08):

    0044c5c0  PUSH EBP                       ; 55
    0044c5c1  MOV EBP,ESP                    ; 8b ec
    0044c5c3  MOV EAX,[EBP+0x8]              ; 8b 45 08        the record
    0044c5c6  PUSH EAX                       ; 50              its argument word
    0044c5c7  MOV dword ptr [EAX+0x18],0x1   ; c7 40 18 01 00 00 00
    0044c5ce  MOV dword ptr [EAX+0x1c],0x0   ; c7 40 1c 00 00 00 00
    0044c5d5  CALL 0x00420290                ; e8 b6 3c fd ff  the record, one stack word
    0044c5da  POP EBP                        ; 5d
    0044c5db  RET 0x4                        ; c2 04 00        the argument, cleaned here

The two stores come after the `PUSH` and before the `CALL`, so the callee is
entered with both dwords already written and `EAX` still holding the record.
`0x420290` is the 9-byte thunk (`PUSH EBP` / `MOV EBP,ESP` / `POP EBP` /
`JMP 0x426e80`) to `break_cmd_add` (names.tsv 00426e80), which builds its own
frame, reads its argument at `[EBP+0x8]` and ends on `RET 0x4`, so the record is
cleaned by the callee and the hook takes 1 stack word. The value the function
gives back is that call's answer, the last write to `EAX`; `POP EBP` restores
`EBP` and `RET 0x4` drops the argument word the caller pushed. Nothing else is
written: the record's other dwords keep the bytes the case put there, the gate
dword `DAT_007a061c` the twin `FUN_0044c470` (`gated_record_setup`,
frontier-small-44.md) reads is not read here, and no heap block is touched.

XrefsTo (2026-12-08) lists no call site for `FUN_0044c5c0`.

The observables of a case: the hook event (the argument it reads, the ESP the
call left, the return address it pushed, `ECX`, `EDX`, `EAX`, `EBP` and the two
record dwords as they stand at the call), the record's dwords at `+0x18` and
`+0x1c` after the call, the whole 0x40-byte record buffer, the gate region, a
heap buffer nothing may touch, the 0x40-byte stack region under the entry ESP
(`RET_MAGIC`, the record `emu.call` leaves above it, the saved `EBP`, the pushed
record and the call site), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, the restored
`EBP`, the ESP after the `RET 0x4` and `EIP == emu.RET_MAGIC`. The gate is
watched as a 0x30-byte region, so a write to it or to a dword beside it shows.
The fixed cases put the two record dwords on 0 and on 1 in both orders and on
both sign edges, and the gate on 0 and on 1, so a stored 1, a stored 0, a store
at another offset and a store moved behind the call all differ.

`--mutation-check` plants one defect at a time in the model: the call
(`call_skipped`, `call_argument_is_zero`), the stores (`store_after_call`,
`field_18_not_stored`, `field_18_is_zero`, `field_1c_not_stored`,
`field_1c_is_one`, `field_18_at_plus_14`, `field_1c_at_plus_20`,
`record_guard_written`), the answer (`eax_is_zero`, `eax_is_record`), the
registers and ESP (`ebp_not_restored`, `esi_not_kept`, `ecx_is_record`,
`edx_is_zero`, `ebx_is_zero`, `edi_is_zero`, `esp_off_by_four`), the stack words
(`saved_ebp_missing`, `pushed_record_missing`, `call_word_missing`,
`ret_word_missing`), the gate region (`gate_cleared`) and the heap sentinel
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

FUNC = 0x44C5C0
NAME = "record_handled_break"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b450850c7401801000000c7401c00000000e8b63cfdff"
                      "5dc20400")
BREAK = 0x420290                 # the thunk to break_cmd_add: RET 0x4 at 0x426f1a
BREAK_STACK = 1
FIELD_18, FIELD_1C = 0x18, 0x1C
GATE = 0x7A061C                  # the dword the twin FUN_0044c470 reads, not this one
GATE_WATCH_AT, GATE_WATCH = 0x7A0600, 0x30
GATE_OFFSET = GATE - GATE_WATCH_AT
RECORD = 0x40                    # bytes of record the case fills with a pattern
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8           # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = SP_INIT           # the RET 0x4 over the return word and the argument
BELOW, FRAME = 0x20, 0x40        # the watched stack region under the entry ESP
OFF_RET, OFF_EBP, OFF_PUSH, OFF_CALL = BELOW, BELOW - 4, BELOW - 8, BELOW - 12
OFF_ARG_SLOT = BELOW + 4          # the record emu.call pushes above the entry ESP
SITE = 0x1A                       # the return address the CALL at 0x44c5d5 pushes


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the thunk hooked; each case re-rolls the answer and
    refills the record, the gate region and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(BREAK, self.on_break, BREAK_STACK)
        self.mutation = mutation
        self.record = machine.alloc(RECORD + 0x10)
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_break(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        record = machine.arg(0)
        self.events += (("break", record, esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(record + FIELD_18), machine.r32(record + FIELD_1C),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(gate, first18, first1c, eax, ebx, ecx, edx, esi, edi, ebp, answer,
        seed): set the state, call the function with the record as its argument,
        and return what it did and left behind."""
        (gate, first18, first1c, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
         ebp_in, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        record = self.record
        self.answer, self.events = answer, ()
        image = bytearray(pattern(GATE_WATCH, seed & 0x7F))
        image[GATE_OFFSET:GATE_OFFSET + 4] = dword(gate)
        machine.mu.mem_write(GATE_WATCH_AT, bytes(image))
        block = bytearray(pattern(RECORD, (seed + 1) & 0x7F))
        block[FIELD_18:FIELD_18 + 4] = dword(first18)
        block[FIELD_1C:FIELD_1C + 4] = dword(first1c)
        machine.mu.mem_write(self.record, bytes(block))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.call(FUNC, record, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "fields": (machine.r32(record + FIELD_18), machine.r32(record + FIELD_1C)),
            "record": bytes(machine.read(self.record, RECORD)),
            "gate": bytes(machine.read(GATE_WATCH_AT, GATE_WATCH)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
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
    """(gate, first18, first1c, eax, ebx, ecx, edx, esi, edi, ebp, answer,
    seed): the two record dwords on 0 and on 1 in both orders and on both sign
    edges, with the gate on 0, on 1 and on both sign edges, so a stored 1, a
    stored 0, a store at another offset and a read of the gate all differ."""
    pairs = ((0, 0), (1, 1), (0, 1), (1, 0), (0x80000000, 0x7FFFFFFF),
             (0xFFFFFFFF, 0xFFFFFFFF))
    return [(0, first, second, 0x11111111, 0x0B000000 + index, 0x0C000000 + index,
             0x20000000 + index, 0x60000000 + index, 0x40000000 + index,
             0x70000000 + index, 0x7FFE0000 + index * 4 + 7, index)
            for index, (first, second) in enumerate(pairs)] + [
        (gate, 0x11111111, 0x22222222, 0x33333333, 0x0D000000 + index,
         0x0E000000 + index, 0x21000000 + index, 0x61000000 + index,
         0x41000000 + index, 0x7FFE00F0 + index, 0x50000000 + index * 16 + 9,
         0x40 + index)
        for index, gate in enumerate((0, 1, 0x80000000, 0x7FFFFFFF, 0xFFFFFFFF))]


def random_case(rng):
    """The gate set four times out of five and a boundary value now and then;
    the two record dwords land on 0 or 1 once out of five times and on random
    values otherwise."""
    roll = rng.randrange(5)
    if roll == 0:
        gate = 0
    elif roll == 4:
        gate = rng.choice((1, 0x80000000, MASK))
    else:
        gate = rng.getrandbits(32)
    first = rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
    second = rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (gate, first, second, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def gate_image(gate, seed, left=None):
    """The watched region as the call should leave it: the pattern with the gate
    dword the case put there."""
    data = bytearray(pattern(GATE_WATCH, seed & 0x7F))
    data[GATE_OFFSET:GATE_OFFSET + 4] = dword(gate if left is None else left)
    return bytes(data)


def record_image(record, first18, first1c, seed, stores, guard=None):
    """The record as the call should leave it: the pattern with the two fields the
    case put there, then each (offset, value) the model claims was stored."""
    data = bytearray(pattern(RECORD, (seed + 1) & 0x7F))
    data[FIELD_18:FIELD_18 + 4] = dword(first18)
    data[FIELD_1C:FIELD_1C + 4] = dword(first1c)
    for offset, value in stores:
        data[offset:offset + 4] = dword(value)
    if guard is not None:
        data[guard:guard + 4] = dword(MASK)
    return bytes(data)


def frame_image(record, ebp_in, seed, called, drop=()):
    """The stack region as the call should leave it: the pattern before the call
    with the record emu.call leaves above the entry ESP, RET_MAGIC at the entry
    word, the saved EBP the frame pushes, and when the call ran the pushed record
    and the return address it left."""
    data = bytearray(pattern(FRAME, (seed + 3) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_ARG_SLOT, record), (OFF_EBP, ebp_in)]
    if called:
        writes += [(OFF_PUSH, record), (OFF_CALL, FUNC + SITE)]
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    return bytes(data)


def model(case, record, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is an input of the model, never a value read back from the hook."""
    (gate, first18, first1c, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
     ebp_in, answer, seed) = case
    called = mutation != "call_skipped"
    events = []
    if called:
        argument = 0 if mutation == "call_argument_is_zero" else record
        fields = (first18, first1c) if mutation == "store_after_call" else (1, 0)
        events.append(("break", argument, -12, FUNC + SITE, fields[0], fields[1],
                       ecx_in, edx_in, record, ENTRY_ESP - 4))
    stores = [(FIELD_18, 1), (FIELD_1C, 0)]
    if mutation == "field_18_not_stored":
        stores = [store for store in stores if store[0] != FIELD_18]
    elif mutation == "field_18_is_zero":
        stores = [(FIELD_18, 0), (FIELD_1C, 0)]
    elif mutation == "field_1c_not_stored":
        stores = [store for store in stores if store[0] != FIELD_1C]
    elif mutation == "field_1c_is_one":
        stores = [(FIELD_18, 1), (FIELD_1C, 1)]
    elif mutation == "field_18_at_plus_14":
        stores = [(0x14, 1), (FIELD_1C, 0)]
    elif mutation == "field_1c_at_plus_20":
        stores = [(FIELD_18, 1), (0x20, 0)]
    guard = 0x30 if mutation == "record_guard_written" else None
    eax = eax_in if not called else answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_record":
        eax = record if called else eax_in
    ecx = record if mutation == "ecx_is_record" else ecx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    frame = frame_image(record, ebp_in, seed, called)
    if mutation == "saved_ebp_missing":
        frame = frame_image(record, ebp_in, seed, called, drop=(OFF_EBP,))
    elif mutation == "pushed_record_missing":
        frame = frame_image(record, ebp_in, seed, called, drop=(OFF_PUSH,))
    elif mutation == "call_word_missing":
        frame = frame_image(record, ebp_in, seed, called, drop=(OFF_CALL,))
    elif mutation == "ret_word_missing":
        frame = frame_image(record, ebp_in, seed, called, drop=(OFF_RET,))
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    return {
        "events": tuple(events),
        "fields": tuple(dict(stores).get(offset, value)
                        for offset, value in ((FIELD_18, first18), (FIELD_1C, first1c))),
        "record": record_image(record, first18, first1c, seed, stores, guard=guard),
        "gate": gate_image(gate, seed, left=0 if mutation == "gate_cleared" else None),
        "scratch": scratch,
        "frame": frame,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": 0x7A061C if mutation == "esi_not_kept" else esi_in,
        "edi": edi,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "fields", "record", "gate", "scratch", "frame", "eax",
               "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_skipped", "call_argument_is_zero", "store_after_call",
             "field_18_not_stored", "field_18_is_zero", "field_1c_not_stored",
             "field_1c_is_one", "field_18_at_plus_14", "field_1c_at_plus_20",
             "record_guard_written", "eax_is_zero", "eax_is_record",
             "ebp_not_restored", "esi_not_kept", "ecx_is_record", "edx_is_zero",
             "ebx_is_zero", "edi_is_zero", "esp_off_by_four", "saved_ebp_missing",
             "pushed_record_missing", "call_word_missing", "ret_word_missing",
             "gate_cleared", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("record", "gate", "scratch", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key in ("events", "fields"):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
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
        want = model(case, rig.record, mutation)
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