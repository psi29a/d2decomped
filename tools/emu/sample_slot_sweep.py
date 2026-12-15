# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sample slot sweep, FUN_004df890.

    cd tools/emu
    (ulimit -v 8000000; timeout 600 .venv/bin/python -u sample_slot_sweep.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004df890

The second sweep over the 16 sample slots at 0x7c8a78 described in
`tools/emu/sample_slot_lowest.py`, and the tail call of `d2d_sound_start_sound_ticks_due`
at 0x482c55. It takes no argument.

Each 32-byte slot holds a buffer object at +0 and the record playing it at +8.
Per slot the body:

  * reads the record, skipping the slot when it is null;
  * calls `sound_row` (FUN_00481860) with the record's +4 sound id and skips the
    slot when the row's +0x3e byte is set;
  * calls `sample_key_get` (FUN_00515710) on the buffer and skips the slot when
    the key comes back nonzero;
  * calls `sample_streaming` (FUN_00515C30) on the buffer, and when it returns
    nonzero releases the slot through FUN_004df7b0: `stream_samples_left`
    (FUN_005159B0) lands in the record's +0x41, `sample_stop` (FUN_00515EE0)
    runs on the buffer, then +0x30 becomes 2, +0x2c becomes 0 and the record
    word is cleared;
  * with the record still set, writes the same +0x30 and +0x2c and clears the
    record word.

The four sample helpers are hooked and FUN_004df7b0 runs natively, so the oracle
compares the call sequence, the 16 slot words left behind and the record fields
+0x2c, +0x30 and +0x41, plus EIP, ESP and EBX, EBP, ESI and EDI kept.
`--mutation-check` plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EDI,
                               UC_X86_REG_ECX)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DF890
SOUND_ROW = 0x481860
SAMPLE_KEY_GET = 0x515710
SAMPLE_STREAMING = 0x515C30
STREAM_SAMPLES_LEFT = 0x5159B0
SAMPLE_STOP = 0x515EE0

SLOT_BASE = 0x7C8A78                        # slot i sits at SLOT_BASE + i*0x20
SLOTS = 16
STRIDE = 0x20
BLOCK = 0x80                                # one buffer or record object
ROW_FLAG = 0x3E                             # row byte that leaves the slot alone
REC_ID = 0x04
REC_COUNTER = 0x2C                          # the record fields the sweep writes
REC_STATE = 0x30
REC_LEFT = 0x41
STATE_DONE = 2
JUNK = (0x11, 0x22, 0x33)                   # what the three fields start at
KEPT = ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_EBP, 0x41424344),
        (UC_X86_REG_ESI, 0x61626364), (UC_X86_REG_EDI, 0x71727374))
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Slot:
    """One slot of the world: a buffer object and the record playing it."""

    def __init__(self, machine, has_buf=False, has_rec=False, sound_id=0, key=0,
                 streaming=0, left=0):
        self.buf = machine.alloc(BLOCK) if has_buf else 0
        self.rec = machine.alloc(BLOCK) if has_rec else 0
        self.sound_id = sound_id & 0xFFFFFFFF
        self.key = key & 0xFFFFFFFF
        self.streaming = streaming & 0xFFFFFFFF
        self.left = left & 0xFFFFFFFF


def blank_slot():
    """A slot holding nothing at all."""
    slot = Slot.__new__(Slot)
    slot.buf, slot.rec = 0, 0
    slot.sound_id = slot.key = slot.streaming = slot.left = 0
    return slot


class Case:
    """A whole world: 16 slots and the row byte sound_row answers with."""

    def __init__(self, name, slots, row_flag=0, at=None):
        self.name = name
        self.slots = [blank_slot()] * SLOTS
        if isinstance(at, dict):
            for index, slot in at.items():
                self.slots[index] = slot
        else:
            for offset, slot in enumerate(slots):
                self.slots[offset if at is None else at] = slot
        self.row_flag = row_flag & 0xFF


class World:
    """The rig: the four sample helpers hooked, the release running natively."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.row = machine.alloc(BLOCK)
        machine.hook(SOUND_ROW, self.sound_row, 0)
        machine.hook(SAMPLE_KEY_GET, self.sample_key_get, 0)
        machine.hook(SAMPLE_STREAMING, self.sample_streaming, 0)
        machine.hook(STREAM_SAMPLES_LEFT, self.stream_samples_left, 0)
        machine.hook(SAMPLE_STOP, self.sample_stop, 0)

    def reset(self, case):
        """Build the world: the 16 slots, the records and the row byte."""
        machine = self.machine
        self.case = case
        self.calls = []
        machine.mu.mem_write(self.row, b"\0" * BLOCK)
        machine.mu.mem_write(self.row + ROW_FLAG, bytes([case.row_flag]))
        for index, slot in enumerate(case.slots):
            base = SLOT_BASE + index * STRIDE
            slot_view = machine.view("sample_slot", base)
            slot_view.key_ptr = slot.buf
            slot_view.record_ptr = slot.rec
            if slot.rec:
                machine.view("sample_record", slot.rec).match = slot.sound_id
                for offset, value in zip((REC_COUNTER, REC_STATE, REC_LEFT), JUNK, strict=True):
                    machine.w32(slot.rec + offset, value)

    def sound_row(self, machine):
        self.calls.append(("ROW", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.row

    def sample_key_get(self, machine):
        buf = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("KEY", buf))
        return self.answer(buf, "key")

    def sample_streaming(self, machine):
        buf = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("STREAM", buf))
        return self.answer(buf, "streaming")

    def stream_samples_left(self, machine):
        buf = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("LEFT", buf))
        return self.answer(buf, "left")

    def sample_stop(self, machine):
        self.calls.append(("STOP", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def answer(self, buf, field):
        """What this buffer was set up to answer with; a null buffer answers 0."""
        if buf == 0:
            return 0
        return next(getattr(s, field) for s in self.case.slots if s.buf == buf)


def entry_stack():
    """The ESP machine.call starts FUN_004df890 at: a return word, no arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def fresh_fields():
    """The three record fields as the rig leaves them before a slot is touched."""
    return {REC_COUNTER: JUNK[0], REC_STATE: JUNK[1], REC_LEFT: JUNK[2]}


def model(case, claim=None):
    """The recorded calls and the world the sweep leaves, from the case alone."""
    calls = []
    words = []                              # the 16 (buffer, record) pairs
    fields = {s.rec: fresh_fields() for s in case.slots if s.rec}
    for index in range(SLOTS):
        slot = case.slots[index]
        buf, rec = slot.buf, slot.rec
        if claim == "slot_count_short" and index == SLOTS - 1:
            words.append((buf, rec))            # the bound stops one slot early
            continue
        row_flag = case.row_flag
        if claim in ("row_flag_ignored", "row_flag_offset_wrong"):
            row_flag = 0
        if claim == "row_flag_inverted":
            row_flag = 0 if row_flag else 1
        key = slot.key
        if claim == "key_check_inverted":
            key = 0 if key else 1
        streaming = slot.streaming
        if claim == "streaming_call_dropped":
            streaming = 0
        elif claim == "streaming_inverted":
            streaming = 0 if streaming else 1
        if rec == 0 and claim != "null_record_processed":
            words.append((buf, rec))
            continue
        calls.append(("ROW", slot.sound_id))
        if row_flag:
            words.append((buf, rec))
            continue
        calls.append(("KEY", buf))
        if key:
            words.append((buf, rec))
            continue
        calls.append(("STREAM", buf))
        if streaming and claim != "release_dropped":
            rec = release(calls, fields, buf, rec, slot, claim)
        if rec:
            if claim != "counter_not_cleared":
                fields[rec][REC_COUNTER] = 0
            fields[rec][REC_STATE] = 0 if claim == "state_two_wrong" else STATE_DONE
            if claim != "slot_not_cleared":
                rec = 0
        words.append((buf, rec))
    return calls, words, fields


def release(calls, fields, buf, rec, slot, claim):
    """FUN_004df7b0 on the slot: the two helpers, then the record and the slot."""
    if buf:
        if rec:
            order = (("STOP", buf), ("LEFT", buf)) if claim == "stop_before_left" \
                else (("LEFT", buf), ("STOP", buf))
            calls.extend(order)
            target = rec - STRIDE if claim == "release_base_wrong" else rec
            fields.setdefault(target, fresh_fields())
            fields[target][REC_COUNTER if claim == "left_offset_wrong" else REC_LEFT] = slot.left
    if rec:
        if claim != "counter_not_cleared":
            fields[rec][REC_COUNTER] = 0
        fields[rec][REC_STATE] = 0 if claim == "state_two_wrong" else STATE_DONE
        if claim != "slot_not_cleared":
            return 0
    return rec


CLAIMS = (
    "slot_count_short",
    "null_record_processed",
    "row_flag_ignored",
    "row_flag_inverted",
    "row_flag_offset_wrong",
    "key_check_inverted",
    "streaming_call_dropped",
    "streaming_inverted",
    "release_dropped",
    "state_two_wrong",
    "counter_not_cleared",
    "slot_not_cleared",
    "left_offset_wrong",
    "stop_before_left",
    "release_base_wrong",
)


def make_slot(machine, has_buf=True, has_rec=True, **kw):
    return Slot(machine, has_buf, has_rec, **kw)


def fixed_cases(machine):
    """(Case): each branch of the sweep, the last slot and a busy world."""
    return [
        Case("empty_world", []),
        Case("one_live_slot", [make_slot(machine, sound_id=7, streaming=1, left=4)]),
        Case("row_flag_set", [make_slot(machine, sound_id=7, streaming=1)], 1),
        Case("key_nonzero", [make_slot(machine, sound_id=7, key=1)]),
        Case("not_streaming", [make_slot(machine, sound_id=7, key=0, streaming=0, left=4)]),
        Case("no_buffer", [make_slot(machine, has_buf=False, sound_id=7, streaming=1)]),
        Case("no_record", [make_slot(machine, has_rec=False, sound_id=7, streaming=1)]),
        Case("last_slot_live", [make_slot(machine, sound_id=9, streaming=1, left=2)], at=15),
        Case("two_live_slots", [make_slot(machine, sound_id=1, streaming=1, left=5),
                                make_slot(machine, sound_id=2, streaming=0)], 0),
        Case("streaming_two", [make_slot(machine, sound_id=3, key=0, streaming=2, left=6)]),
        Case("left_zero", [make_slot(machine, sound_id=4, key=0, streaming=1, left=0)]),
        Case("big_sound_id", [make_slot(machine, sound_id=0xFFFFFFFF, key=0, streaming=1)]),
    ]


def random_cases(rng, machine, count):
    """Random worlds that land on different slots with different answers."""
    cases = []
    for _ in range(count):
        picks = {}
        for _ in range(rng.randrange(0, 6)):
            index = rng.randrange(SLOTS)
            picks[index] = make_slot(machine, rng.random() < 0.8, rng.random() < 0.8,
                                     sound_id=rng.getrandbits(8),
                                     key=rng.choice((0, 0, 1, rng.getrandbits(32))),
                                     streaming=rng.choice((0, 0, 1, 2)),
                                     left=rng.getrandbits(16))
        cases.append(Case("random", (), rng.choice((0, 0, 1)), at=picks))
    return cases


def describe(case):
    live = [f"#{i}:buf={s.buf:#x},rec={s.rec:#x},id={s.sound_id},key={s.key},"
            f"str={s.streaming},left={s.left}"
            for i, s in enumerate(case.slots) if s.rec or s.buf]
    return f"row_flag={case.row_flag} " + " ".join(live)


def read_slots(machine):
    return [(machine.r32(SLOT_BASE + i * STRIDE), machine.r32(SLOT_BASE + i * STRIDE + 8))
            for i in range(SLOTS)]


def verify(machine, world, case, claim=None):
    """One real sweep against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    calls, want_words, want_fields = model(case, claim)
    machine.call(ADDR, limit=CALL_LIMIT,
                 regs={"ebx": KEPT[0][1], "ebp": KEPT[1][1],
                       "esi": KEPT[2][1], "edi": KEPT[3][1]})
    diffs = []
    if world.calls != calls:
        diffs.append(f"the calls were {world.calls}, the model wants {calls}")
    got_words = read_slots(machine)
    if got_words != want_words:
        diffs.append(f"the slots were {got_words}, the model wants {want_words}")
    for rec in sorted(want_fields):
        got = {offset: machine.r32(rec + offset) for offset in want_fields[rec]}
        if got != want_fields[rec]:
            diffs.append(f"record {rec:#x} fields were {got}, "
                         f"the model wants {want_fields[rec]}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != sp + 4:
        diffs.append(f"ESP left at {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in KEPT:
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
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
    world = World(machine)
    saved = machine.read(SLOT_BASE, SLOTS * STRIDE)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    try:
        for index, case in enumerate(cases):
            try:
                verify(machine, world, case)
            except (CaseFailure, RuntimeError) as exc:
                raise SystemExit(f"case {index} {case.name} failed: "
                                 f"{describe(case)}: {exc}") from None
            if args.count <= 16:
                print(f"case {index} {case.name} ok")
        print(f"ok: {len(cases)} cases for FUN_004df890 sample_slot_sweep")
        if args.mutation_check:
            for claim in CLAIMS:
                caught = None
                for index, case in enumerate(cases):
                    try:
                        verify(machine, world, case, claim)
                    except (CaseFailure, RuntimeError) as exc:
                        caught = f"case {index} {case.name}: {exc}"
                        break
                if caught is None:
                    raise SystemExit(f"UNCATCHED FUN_004df890.{claim}")
                print(f"caught FUN_004df890.{claim} — {caught}"[:190])
            print("mutants ok")
    finally:
        machine.mu.mem_write(SLOT_BASE, saved)


if __name__ == "__main__":
    main()