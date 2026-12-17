# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045f730 (unit_packet_enqueue) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_packet_enqueue.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0045f730

FUN_0045f730 (`0x45f730..0x45f79b`, 108 bytes) is the queue tail of the packet
handler `FUN_0045f7b0`: an S -> C packet for a known unit that waits for the frame
(net-packets.md:52). EDI the unit, EBX a byte length — the caller takes it from a
word of its own frame and zero-extends it — and one stack word, RET 0x4: the
address of `length` bytes to copy into the unit's queue.

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI
    MOV ECX,EDI ; CALL 0x464770             ; unit_get_server_cmd, unit +0xd8
    TEST ESI,ESI ; JZ grow                  ; a null record grows the queue too
    MOV EAX,[ESI+4] ; ADD EAX,1 ; CMP EAX,[ESI] ; JNZ keep
                                            ; the queued count plus one against
                                            ; the capacity: equal falls through
    grow: MOV EAX,EDI ; CALL 0x45f610       ; net-packets.md:975's growth; its
      answer replaces the current record
    keep: MOV EAX,[0x7a5230]                ; DAT_007a5230, the cached slot size
          CMP EBX,EAX ; JLE ok              ; a length over the slot is fatal
            PUSH 0x127f ; CALL 0x408090     ; assert_caller_address, line 4735
            PUSH EAX ; PUSH 0x6cc837 ; CALL 0x408a60 ; AppError("", answer)
            ADD ESP,0xc ; PUSH -1 ; CALL 0x681e09 ; the game's exit does not return;
                                            the oracle hooks it and lets the code on
    ok:   MOV EDX,[ESI+4] ; MOV ECX,[EBP+8]
          IMUL EDX,EAX ; ADD EDX,[ESI+0xc]  ; dest = buffer + count * multiplier
          PUSH EBX ; PUSH ECX ; PUSH EDX ; CALL 0x6829c0
          ADD ESP,0xc                       ; the range copy of gamedata-record-copy.md:21,
                                            ; dest pushed last so it is arg(0)
          ADD [ESI+4],1                     ; the queued count goes up by one
          POP ESI ; POP EBP ; RET 4

The growth (EAX and EDI the unit at the call; with no record it allocates a zeroed
16-byte record, then a buffer of slot × (count + 5) with the old contents copied,
net-packets.md:975) and the copy (`0x6829c0`, which receives `(dest, source, size)`;
the caller pushes `size`, then `source`, then `dest`, and the callee pops nothing,
gamedata-record-copy.md:21; it bounds-checks the pair first, 0x6829d0..0x6829da) are hooked, logged with each argument
and — for the copy — performed by the hook itself. The assert trio answers scripted
values; the exit hook's answer becomes EAX, which on the fatal branch is also the
multiplier: nothing reloads the slot-size word after that branch joins the enqueue
path. On the ordinary path the multiplier is DAT_007a5230, scripted before each
call. The record fields are the drain's (unit-packet-queue-drain.md): capacity +0,
queued count +4, buffer +0xc.

## The oracle

The unit, two queue records with planted buffers and a source block go into emu
memory, the slot-size word is scripted per case, the six callees are hooked and
logged, the call runs, and the model computes the log, EAX, ESP, the registers that
come back as they went in, the queued count left behind and the buffer bytes.

`--mutation-check` flips one expectation per defect, walking the fixed list first
so `--count 1` reaches it. No counterpart in d2d: the client's packet queue is not
ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45F730
GETTER = 0x464770           # unit_get_server_cmd, ECX the unit, plain RET
GROWER = 0x45F610           # the queue's growth, EDI the unit, plain RET
ASSERTER = 0x408090         # assert_caller_address; its pushed word stays for ADD ESP,0xc
APP_ERROR = 0x408A60        # AppError; likewise cleaned by the caller's ADD ESP,0xc
EXITER = 0x681E09           # exit(-1) through here does not return in the game
COPY = 0x6829C0             # the range copy: dest, source, size pushed, pops nothing
SLOT_SIZE = 0x7A5230        # DAT_007a5230, the cached slot size (net-packets.md:978)
ASSERT_LINE = 0x127F        # line 4735, pushed on the fatal path
STR_WORD = 0x6CC837         # the empty string AppError receives as its second word
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF
FILL_BYTE = 0xA5
BUF = 0x1000                # each planted buffer: room for count * multiplier + length
REC_SENTINEL = 0xDEADBEEF   # the record's unused +8 word
ESI_IN = 0x5A5AA5B1         # an ESI value to send and get back
EBP_IN = 0x5A5AA5A5

MUTATIONS = ("grow_condition_flipped", "null_grow_dropped", "capacity_grow_dropped",
             "slot_index_off_by_one", "size_gate_strict", "count_not_increased")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """An in-room enqueue, a null record, a filled queue, the fatal length, the
    boundary length and an empty copy."""
    return [
        # capacity far above the count: no growth, written at slot index 2
        {"null": False, "cap0": 8, "count0": 2, "cap1": 5, "count1": 3,
         "slot": 0x40, "length": 0x18},
        # a null record: the growth allocates and its answer is used from count 0
        {"null": True, "cap0": 0, "count0": 0, "cap1": 5, "count1": 0,
         "slot": 0x30, "length": 7},
        # count+1 equals the capacity: growth on a live record, write into its answer
        {"null": False, "cap0": 3, "count0": 2, "cap1": 6, "count1": 4,
         "slot": 0x20, "length": 9},
        # the length over the slot: the assert trio, then the exit answer multiplies
        {"null": False, "cap0": 6, "count0": 1, "cap1": 2, "count1": 1,
         "slot": 0x20, "length": 0x31},
        # the length equal to the slot: JLE keeps it on the ordinary path
        {"null": False, "cap0": 4, "count0": 0, "cap1": 2, "count1": 0,
         "slot": 0x18, "length": 0x18},
        # a count of zero and an empty copy: no byte moves, the count still grows
        {"null": False, "cap0": 9, "count0": 0, "cap1": 2, "count1": 0,
         "slot": 4, "length": 0},
    ]


def random_spec(rnd):
    """Random records: often null, sometimes exactly at capacity, mixed lengths."""
    cap0 = rnd.randrange(2, 12)
    count0 = cap0 - 1 if rnd.random() < 0.4 else rnd.randrange(0, cap0)
    cap1 = rnd.randrange(2, 9)
    return {
        "null": rnd.random() < 0.3,
        "cap0": cap0, "count0": count0,
        "cap1": cap1, "count1": rnd.randrange(0, cap1),
        "slot": rnd.choice([1, 2, 3, 8, 0x10, 0x20, 0x40, 0x80]),
        "length": rnd.choice([0, rnd.randrange(1, 0x90), rnd.randrange(1, 0x90)]),
    }


def plant_record(machine, cap, count):
    """A 16-byte record with a planted buffer; +8 keeps an untouched sentinel."""
    rec = machine.alloc(16)
    buf = machine.alloc(BUF)
    machine.mu.mem_write(buf, bytes([FILL_BYTE]) * BUF)
    machine.w32(rec, cap)
    machine.w32(rec + 4, count)
    machine.w32(rec + 8, REC_SENTINEL)
    machine.w32(rec + 0xC, buf)
    return {"rec": rec, "cap": cap, "count": count, "buffer": buf,
            "bytes": bytearray(bytes([FILL_BYTE]) * BUF)}


def plant_source(machine, rnd, length):
    data = bytes(rnd.randbytes(length))
    src = machine.alloc(max(length, 1) + 64)
    if length:
        machine.mu.mem_write(src, data)
    return {"src": src, "data": data}


def build(machine, rnd, spec):
    """Plant a case's memory and script the slot-size word; returns the model input."""
    unit = machine.alloc(16)
    rec0 = None if spec["null"] else plant_record(machine, spec["cap0"], spec["count0"])
    rec1 = plant_record(machine, spec["cap1"], spec["count1"])
    src = plant_source(machine, rnd, spec["length"])
    answers = {"assert": rnd.getrandbits(32) | 1,
               "exit": rnd.randrange(1, 0x60),      # the multiplier on the fatal branch
               "copy": rnd.getrandbits(32) | 1}
    for rec in (r for r in (rec0, rec1) if r):
        worst = rec["count"] + 1                   # slot_index_off_by_one goes one further
        assert worst * max(spec["slot"], answers["exit"]) + spec["length"] <= BUF, \
            "planted buffer too small for the case"
    machine.w32(SLOT_SIZE, spec["slot"])
    return {"unit": unit, "rec0": rec0, "rec1": rec1, "src": src,
            "answers": answers, "slot": spec["slot"], "length": spec["length"]}


def model(case):
    """The hook log, the final EAX and the record state the call must leave."""
    log = [("get", case["unit"])]
    rec = case["rec0"]
    grew = rec is None if mutation == "grow_condition_flipped" and rec is not None \
        else (rec is None or rec["count"] + 1 == rec["cap"])
    dropped = (mutation == "null_grow_dropped" and rec is None) or \
        (mutation == "capacity_grow_dropped" and rec is not None
         and rec["count"] + 1 == rec["cap"])
    if grew:
        if not dropped:
            log.append(("grow", case["unit"], case["unit"]))
        rec = case["rec1"]
    length = case["length"]
    over = length >= case["slot"] if mutation == "size_gate_strict" else length > case["slot"]
    multiplier = case["slot"]
    if over:
        log.append(("assert", ASSERT_LINE))
        log.append(("app_error", (STR_WORD, case["answers"]["assert"])))
        log.append(("exit", MASK))
        multiplier = case["answers"]["exit"]
    index = rec["count"] + 1 if mutation == "slot_index_off_by_one" else rec["count"]
    offset = (index * multiplier) & MASK
    log.append(("copy", (rec["buffer"] + offset) & MASK, case["src"]["src"], length))
    want = bytearray(rec["bytes"])
    if length:
        want[offset:offset + length] = case["src"]["data"]
    final = rec["count"] if mutation == "count_not_increased" else rec["count"] + 1
    return log, case["answers"]["copy"], {"rec": rec, "count": final, "bytes": want}


class Rig:
    """One emulator with the six callees hooked; each case re-plants and re-rolls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.script = {}
        machine.hook(GETTER, self.get_record, 0)
        machine.hook(GROWER, self.grow, 0)
        machine.hook(ASSERTER, self.assert_caller, 0)
        machine.hook(APP_ERROR, self.report, 0)
        machine.hook(EXITER, self.exit_run, 1)
        machine.hook(COPY, self.range_copy, 0)

    def get_record(self, machine):
        mu = machine.mu
        self.log.append(("get", mu.reg_read(UC_X86_REG_ECX)))
        return self.script["rec0"]

    def grow(self, machine):
        mu = machine.mu
        self.log.append(("grow", mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EDI)))
        return self.script["rec1"]

    def assert_caller(self, machine):
        self.log.append(("assert", machine.arg(0)))
        return self.script["answers"]["assert"]

    def report(self, machine):
        self.log.append(("app_error", (machine.arg(0), machine.arg(1))))
        return 0

    def exit_run(self, machine):
        self.log.append(("exit", machine.arg(0)))
        return self.script["answers"]["exit"]

    def range_copy(self, machine):
        dest, src, size = (machine.arg(i) for i in range(3))
        self.log.append(("copy", dest, src, size))
        if size:
            machine.mu.mem_write(dest, machine.read(src, size))
        return self.script["answers"]["copy"]


def check_one(machine, state, spec):
    """Run one case and compare the log, EAX, ESP, the registers and the record."""
    rig = state["rig"]
    rnd = state["rnd"]
    case = build(machine, rnd, spec)
    rig.log = []
    rig.script = {"rec0": case["rec0"]["rec"] if case["rec0"] else 0,
                  "rec1": case["rec1"]["rec"], "answers": case["answers"]}
    expected_log, expected_eax, expected = model(case)
    machine.call(FUNC, case["src"]["src"], limit=CALL_LIMIT,
                 regs={"EDI": case["unit"], "EBX": spec["length"],
                       "ESI": ESI_IN, "EBP": EBP_IN})
    if tuple(rig.log) != tuple(expected_log):
        raise CaseFailure(f"spec {spec!r}: log {rig.log}, expected {expected_log}")
    mu = machine.mu
    eax = mu.reg_read(UC_X86_REG_EAX)
    if eax != expected_eax:
        raise CaseFailure(f"spec {spec!r}: EAX {eax:#x}, expected {expected_eax:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"spec {spec!r}: post-call ESP {esp:#x}")
    for name, reg, sent in (("EBX", UC_X86_REG_EBX, spec["length"]),
                            ("EDI", UC_X86_REG_EDI, case["unit"]),
                            ("ESI", UC_X86_REG_ESI, ESI_IN)):
        got = mu.reg_read(reg)
        if got != sent:
            raise CaseFailure(f"spec {spec!r}: {name} came back as {got:#x}, expected {sent:#x}")
    ebp = mu.reg_read(UC_X86_REG_EBP)
    if ebp != EBP_IN:
        raise CaseFailure(f"spec {spec!r}: EBP came back as {ebp:#x}")
    grew = any(entry[0] == "grow" for entry in rig.log)
    current = case["rec1"] if grew else (case["rec0"] or case["rec1"])
    want_rec = expected["rec"]
    if current is not want_rec:
        raise CaseFailure(f"spec {spec!r}: model used the other record")
    count = machine.r32(want_rec["rec"] + 4)
    if count != expected["count"]:
        raise CaseFailure(f"spec {spec!r}: queued count {count}, expected {expected['count']}")
    if machine.r32(want_rec["rec"]) != want_rec["cap"] or \
            machine.r32(want_rec["rec"] + 8) != REC_SENTINEL or \
            machine.r32(want_rec["rec"] + 0xC) != want_rec["buffer"]:
        raise CaseFailure(f"spec {spec!r}: the record's other words changed")
    left = machine.read(want_rec["buffer"], BUF)
    if bytes(left) != bytes(expected["bytes"]):
        raise CaseFailure(f"spec {spec!r}: the buffer's bytes moved somewhere else")
    if spec["length"] and machine.read(case["src"]["src"], spec["length"]) \
            != case["src"]["data"]:
        raise CaseFailure(f"spec {spec!r}: the source block changed")
    return len(rig.log)


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state, spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_0045f730 unit_packet_enqueue")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()