# SPDX-License-Identifier: GPL-3.0-or-later
r"""packet_item_unit_create against game.exe (FUN_004c0ff0).

    cd tools/emu && .venv/bin/python packet_item_unit_create.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c0ff0

FUN_004c0ff0 is the item-unit constructor used by the saved-item packet
handlers (items.md "Remaining UNIT/Item.cpp routines", units.md which units go
where): it builds one unit from a packet data block and returns its pointer, or
0 when reading the bitstream fails. Inputs: EAX an optional parsed descriptor
(null selects the saved-header path), EBX an object block whose +2 is a
direction byte (minus 13 below, as ESI throughout), whose +4 is the unit id and
whose +0xd is a data-block pointer; three stack words (a location word, a gate
word, a stamp word) with `RET 0xc`.

Flow, from the disassembly (XrefsTo plus the callee tails measured 2026-12-18):

- With EAX null, saved_item_header_60 FUN_0062e410 runs on the +0xd block
  (four words) and its header lands in a stack slot that then stands in as the
  descriptor; with EAX non-null that memory is used. The descriptor supplies the
  id word at +0, the byte at +8 and the flag word at +0xc.
- unit_create FUN_004661c0 runs (ECX the +4 id, four stack words: the location
  word, the gate word, the constant 4 and the descriptor byte); its new unit
  pointer is kept in a frame slot.
- item_read_bitstream FUN_0062e430 then reads (unit, the +0xd block, ESI, two
  zeros, 0x60, an error word on the stack) and writes a status word there.
  Non-zero: unit_remove_table_a FUN_00465ee0 removes the id from table A type 4
  and the function answers 0.
- With a clean read: a mask test FUN_006287a0 checks descriptor +0xc against 2;
  when that bit is set, FUN_006280d0 flags the new unit (three words) and, with
  a non-zero stamp word, FUN_006280a0 checks a requirement (four words); a zero
  answer there releases through FUN_00478680 (EDX the id, CL 0x37). Either way
  the answer is the new unit pointer.

Callee cleanup counts re-measured on the same date: saved_item_header_60 and
unit_create RET 0x10, item_read_bitstream RET 0x1c, the mask test RET 8,
FUN_006280d0 RET 0xc, FUN_006280a0 RET 0x10; the two release helpers take their
inputs in registers only. The name below is the one the tracing agent chose;
items.md already describes this twin of FUN_004c0f20 as "parallel item-unit
constructor".

## Oracle

Every callee is replaced and records its words plus the register inputs each
call site leaves behind: ESI (the direction byte minus 13), ECX/EDX on the
register-only releases. The saved-header stand-in writes scripted descriptor
words into the stack slot, so a case with no parsed descriptor still exercises
the descriptor reads at +0, +8 and +0xc; the bitstream stand-in writes the
scripted status word there (the slot starts untouched), which is what selects
the table-A removal path. The model predicts that event list and EAX before
anything runs. Six fixed cases cover the null-descriptor full flow with a
release, a parsed descriptor whose flag bit is set with a non-zero requirement
answer, a status-word failure, a clear flag bit, a zero stamp word after the
flags call and a null descriptor with a non-zero requirement answer; random
cases re-roll the direction byte (including values that wrap below 13), the
descriptor choice, every stack word and each scripted answer. Nine planted
defects - `null_desc_header_dropped`, `direction_offset_wrong`,
`type_word_wrong`, `status_check_inverted`, `flag_bit_wrong`,
`requirement_goes_first`, `stamp_gate_ignored`, `release_answer_inverted` and
`release_id_lost` - each diverge on a fixed case (the self-check proves it) and
are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C0FF0            # packet_item_unit_create: three stack words, RET 0xc
SAVED_HEADER = 0x62E410    # saved_item_header_60 forwarder: four words, ret 0x10
UNIT_CREATE = 0x4661C0     # unit_create: ECX id, four words, ret 0x10
BITSTREAM = 0x62E430       # item_read_bitstream: seven words, ret 0x1c
MASK_TEST = 0x6287A0       # a0 & a1 over two words, ret 8
FLAGS_SET = 0x6280D0       # flags the new unit: three words, ret 0xc
REQUIREMENT = 0x6280A0     # requirement check: four words, ret 0x10
TABLE_REMOVE = 0x465EE0    # unit_remove_table_a: ECX id, EDX type, no stack words
PACK_RELEASE = 0x478680    # the release packer: CL a byte, EDX the id
STR_PTR = 0x6DAB78         # the pushed string constant of the requirement call
NEW_UNIT = 0x1DEADC0C      # the scripted unit_create answer
TYPE_WORD = 4              # unit_create's third stack word
BYTES_WORD = 0x60          # item_read_bitstream's sixth stack word
RELEASE_CL = 0x37          # the CL byte of the release call
FLAGS_BIT = 2              # descriptor +0xc bit that opens the flags path
REQ_MASK = 0x10            # requirement mask argument
LIMIT_INSTR = 20_000

# Where the frame lives: machine.call writes three stack words and the harness
# marker below its base; EBP, the descriptor slot and the status word sit under
# that.
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE_SP - 16                     # the ESP at FUNC entry
SCRATCH = ENTRY_SP - 4 - 0x1c               # EBP-0x1c, the saved-header slot
ERR_WORD = ENTRY_SP - 8                     # EBP-4, the bitstream status word


class CaseFailure(Exception):
    pass


CLAIMS = ("null_desc_header_dropped", "direction_offset_wrong",
          "type_word_wrong", "status_check_inverted", "flag_bit_wrong",
          "requirement_goes_first", "stamp_gate_ignored",
          "release_answer_inverted", "release_id_lost")

# (descriptor choice, direction byte, location word, gate word, stamp word,
#  header words for the null path, parsed-descriptor fields, id, status word,
#  requirement answer).
FIXED = [
    ("null_desc_full_flow",
     dict(desc=None, dirb=0x1A, loc=0xA1A10001, gate=0x55AE, stamp=0xD3D30003,
          hd_id=0x5A5A0001, hd_byte=0x21, hd_flag=0x0002, obj_id=0x11223344,
          status=0, req=0),
     "a null descriptor goes through the header stand-in, then flags and releases"),
    ("flag_bit_set_req_ok",
     dict(desc="fields", dirb=0x20, loc=0xA1A10002, gate=0x55AF, stamp=0xD3D30004,
          hd_id=0x5A5A0002, hd_byte=0x22, hd_flag=0x8002, obj_id=0x11223345,
          d_word0=0xB4B40002, d_byte=0x23, d_flag=0x0002,
          status=0, req=0x1F001F00),
     "a non-zero requirement answer keeps the unit without a release"),
    ("status_word_failure",
     dict(desc="fields", dirb=0x30, loc=0xA1A10003, gate=0x55B0, stamp=0xD3D30005,
          hd_id=0x5A5A0003, hd_byte=0x24, hd_flag=0x0002, obj_id=0x11223346,
          d_word0=0xB4B40003, d_byte=0x25, d_flag=0x8002,
          status=1, req=0),
     "a non-zero status word removes the unit from table A and answers 0"),
    ("flag_bit_clear_skips_flags",
     dict(desc="fields", dirb=0x40, loc=0xA1A10004, gate=0x55B1, stamp=0xD3D30006,
          hd_id=0x5A5A0004, hd_byte=0x26, hd_flag=0x8002, obj_id=0x11223347,
          d_word0=0xB4B40004, d_byte=0x27, d_flag=0x8100,
          status=0, req=0),
     "a clear +0xc bit stops after the bitstream read"),
    ("stamp_zero_after_flags",
     dict(desc="fields", dirb=0x1D, loc=0xA1A10005, gate=0x55B2, stamp=0,
          hd_id=0x5A5A0005, hd_byte=0x28, hd_flag=0x0002, obj_id=0x11223348,
          d_word0=0xB4B40005, d_byte=0x29, d_flag=0x0002,
          status=0, req=0),
     "a zero stamp word skips the requirement check"),
    ("null_desc_req_nonzero",
     dict(desc=None, dirb=0x2B, loc=0xA1A10006, gate=0x55B3, stamp=0xD3D30007,
          hd_id=0x5A5A0006, hd_byte=0x2A, hd_flag=0x0002, obj_id=0x11223349,
          status=0, req=0xA1B0C0DE),
     "a null descriptor with a non-zero requirement answer keeps the unit"),
]


def layout(machine, spec):
    """The object block and, when the descriptor is parsed, its memory; returns
    (obj, obj + 0xd, desc). The call sites push the address of the +0xd field,
    never the block itself."""
    obj = machine.alloc(0x40)
    buf = bytearray(0x40)
    buf[2] = spec["dirb"] & 0xFF
    buf[4:8] = (spec["obj_id"] & 0xFFFFFFFF).to_bytes(4, "little")
    block = machine.alloc(8)
    buf[0xD:0x11] = block.to_bytes(4, "little")   # the +0xd data-block pointer
    machine.mu.mem_write(obj, bytes(buf))
    desc = None
    if spec["desc"] == "fields":
        desc = machine.alloc(0x20)
        machine.w32(desc + 0, spec["d_word0"])
        machine.w32(desc + 8, spec["d_byte"] & 0xFF)
        machine.w32(desc + 0xC, spec["d_flag"])
    return obj, block, desc


def plan(spec, obj_d, claim=None):
    """The event list and the answer the model predicts for one spec."""
    events = []
    dir_w = spec["dirb"] if claim == "direction_offset_wrong" \
        else (spec["dirb"] - 13) & 0xFFFFFFFF
    type_word = 5 if claim == "type_word_wrong" else TYPE_WORD
    if spec["desc"] is None:
        if claim != "null_desc_header_dropped":
            events.append(("saved_header", obj_d, dir_w, 0, SCRATCH))
        desc_id, desc_byte, flag_word = (spec["hd_id"], spec["hd_byte"], spec["hd_flag"])
    else:
        desc_id, desc_byte, flag_word = (spec["d_word0"], spec["d_byte"], spec["d_flag"])
    # the call sites load the two words with MOVZX word and push &obj[0xd]
    loc_word = spec["loc"] & 0xFFFF
    gate_word = spec["gate"] & 0xFFFF
    events.append(("unit_create", loc_word, gate_word, type_word, desc_byte,
                   spec["obj_id"], desc_id))
    events.append(("bitstream", NEW_UNIT, obj_d, dir_w, 0, 0, BYTES_WORD, ERR_WORD))
    if (spec["status"] != 0) == (claim != "status_check_inverted"):
        events.append(("table_remove", spec["obj_id"], TYPE_WORD))
        return events, 0
    # the mask test always runs; its answer opens the flags call, and only a
    # non-zero stamp word reaches the requirement check
    events.append(("mask_test", flag_word, 2))
    if flag_word & (4 if claim == "flag_bit_wrong" else FLAGS_BIT):
        flags_event = ("flags_set", NEW_UNIT, 2, 0)
        go_first = claim == "requirement_goes_first" and spec["stamp"] != 0
        if not go_first:
            events.append(flags_event)
        if spec["stamp"] or claim == "stamp_gate_ignored":
            req_event = ("requirement", NEW_UNIT, REQ_MASK, 0xFE, STR_PTR)
            release = []
            if spec["req"]:
                if claim == "release_answer_inverted":
                    release = [("pack_release", spec["obj_id"], RELEASE_CL)]
            else:
                release = [("pack_release",
                            0 if claim == "release_id_lost" else spec["obj_id"], RELEASE_CL)]
            events.append(req_event)
            if go_first:
                events.append(flags_event)
            events.extend(release)
    return events, NEW_UNIT


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.header = (0, 0, 0)      # the words the saved-header stand-in writes
        self.status = 0
        self.req_answer = 0
        machine.hook(SAVED_HEADER, self.on_saved_header, 4)
        machine.hook(UNIT_CREATE, self.on_unit_create, 4)
        machine.hook(BITSTREAM, self.on_bitstream, 7)
        machine.hook(MASK_TEST, self.on_mask_test, 2)
        machine.hook(FLAGS_SET, self.on_flags_set, 3)
        machine.hook(REQUIREMENT, self.on_requirement, 4)
        machine.hook(TABLE_REMOVE, self.on_table_remove, 0)
        machine.hook(PACK_RELEASE, self.on_pack_release, 0)

    def on_saved_header(self, e):
        # the pushes leave (block, direction word, zero, &slot) with the block
        # closest in; the stand-in writes the scripted descriptor words there
        slot = e.arg(3)
        self.events.append(("saved_header", e.arg(0), e.arg(1), e.arg(2), slot))
        self.machine.w32(slot, self.header[0])
        self.machine.w32(slot + 8, self.header[1] & 0xFF)
        self.machine.w32(slot + 0xC, self.header[2])
        return slot

    def on_unit_create(self, e):
        self.events.append(("unit_create", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return NEW_UNIT

    def on_bitstream(self, e):
        self.events.append(("bitstream", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                            e.arg(4), e.arg(5), e.arg(6)))
        self.machine.w32(e.arg(6), 1 if self.status else 0)
        return BYTES_WORD

    def on_mask_test(self, e):
        self.events.append(("mask_test", e.arg(0), e.arg(1)))
        return e.arg(0) & e.arg(1)

    def on_flags_set(self, e):
        self.events.append(("flags_set", e.arg(0), e.arg(1), e.arg(2)))
        return 0x7700

    def on_requirement(self, e):
        self.events.append(("requirement", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.req_answer

    def on_table_remove(self, e):
        self.events.append(("table_remove", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_pack_release(self, e):
        self.events.append(("pack_release", e.mu.reg_read(UC_X86_REG_EDX),
                            e.mu.reg_read(UC_X86_REG_ECX) & 0xFF))
        return 1


def random_case(rng):
    use_desc = rng.random() < 0.5
    flag_word = rng.choice([0, 1, 2, 3, 0x80, 0x82, 0xFFFE])
    return dict(
        desc="fields" if use_desc else None,
        dirb=rng.randint(1, 60),
        loc=rng.getrandbits(32), gate=rng.randrange(0, 0x10000),
        stamp=rng.choice([0, rng.getrandbits(32)]),
        hd_id=rng.getrandbits(32), hd_byte=rng.randrange(0, 64),
        hd_flag=flag_word if not use_desc else 0x0002,
        obj_id=rng.getrandbits(32),
        d_word0=rng.getrandbits(32), d_byte=rng.randrange(0, 64),
        d_flag=flag_word if use_desc else 0x0002,
        status=rng.choice([0, 0, 1]),
        req=rng.choice([0, rng.getrandbits(32)]),
    )


def check(machine, recorder, spec, claim=None):
    obj, _block, desc = layout(machine, spec)
    obj_d = obj + 0xD                             # the pushed &obj[0xd]
    recorder.header = (spec["hd_id"], spec["hd_byte"], spec["hd_flag"])
    recorder.status = spec["status"]
    recorder.req_answer = spec["req"]

    want_events, answer = plan(spec, obj_d, claim=claim)

    recorder.events.clear()
    machine.call(FUNC, spec["loc"], spec["gate"], spec["stamp"],
                 regs={"eax": 0 if desc is None else desc, "ebx": obj},
                 limit=LIMIT_INSTR)

    diffs = []
    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if got_eax != answer:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {answer:#010x}")
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != BASE_SP:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {BASE_SP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, claim=claim)
    except (CaseFailure, SystemExit) as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x4C0FF0)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                flag = spec["d_flag"] if spec["desc"] == "fields" else spec["hd_flag"]
                label = (f"random desc={spec['desc']} status={spec['status']} "
                         f"req={spec['req']:#x} flag={flag:#x}")
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} packet_item_unit_create")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()