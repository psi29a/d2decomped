# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sewer stairs update, FUN_005b85e0.

Run: cd tools/emu; .venv/bin/python -u q19_update_sewer_stairs_object.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005b85e0

The sewer stairs object update of a3q2.cpp (Khalim's Will), read in
quests-act3.md as Q19_UpdateSewerStairsObject and run from the sewer
lever's timer event (the one XrefsTo site, 0x544c89, in
`quest_object_event_dispatch` FUN_005449e0). ECX carries the event block:
+4 the game pointer and +0x18 the record. A plain `RET`.

The record's byte 0 is the gate: anything but 1 returns at once. Then
`FUN_00552f60` (the object lookup: ECX the game, EDX the type 2, the stack
word the record's +4 id) re-finds the stairs object. A 0 answer stores the
mode 2 at record +8 and returns 0. A found object gets `FUN_00624690`
(SetMode, stdcall: the object and the stored mode); when the stored mode is
already 2 nothing more happens and the answer is 2. Otherwise record +8
takes 2, `FUN_00640e90` (objects_row, stdcall: the index at object +4) gives
the row, and `FUN_005417d0` (the event queue, stdcall: ECX the game, EDX the
object and four stack words: the type 1, the frame, and two zeros) schedules
the stairs' operate event at (row +0xdc shrunk by 8) + game +0xa8. The value
left in EAX is the queue's answer on that path, 2 on the already-mode-2
path, 0 on a lookup miss, and the incoming EAX when the gate is closed.

The rig hooks the four callees and reads the record back after the run, so
the lookup quintuple, the SetMode pair, the row index, the queued frame and
the mode store are part of what the cases pin. Fixed cases cover the gate
open and closed, a missed lookup, an already-mode-2 record, a queue with a
zero answer, a row frame whose high bytes only the shift drops, a max id and
a gate of 2; more are random. `--mutation-check` plants defects in the model
and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B85E0
LOOKUP = 0x552F60                              # object lookup (game, type, id)
SETMODE = 0x624690                             # SetMode(object, mode)
OBJECTS_ROW = 0x640E90                         # objects_row(index)
QUEUE_EVENT = 0x5417D0                         # event queue (game, object, 1, frame, 0, 0)
QUEST_SIZE = 0x20                              # the event block
REC_SIZE = 0xC                                 # the record's three fields
GAME_SIZE = 0xC0                               # the game block (up to +0xa8)
OBJ_SIZE = 0x10                                # the object block
ROW_SIZE = 0xE0                                # the row block (up to +0xdc)
GUARD_SIZE = 4
GUARD_FILL = 0xC7
GAME_MARKER = 0x11111111                       # what the rig leaves at game +0xa4
SETMODE_RESULT = 0x31                          # what the hooked SetMode gives back
ENTRY_EAX = 0x42430000                         # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must restore
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must keep
LIMIT = 200
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One update: the gate, the lookup answer, the stored mode and the frame words."""

    def __init__(self, machine, gate=1, rec_id=0x770001, mode=0, found=True,
                 rowidx=5, row_frame=0x00123400, frame_base=0x50,
                 queue_result=0x77):
        self.quest = machine.alloc(QUEST_SIZE)
        self.record = machine.alloc(REC_SIZE + GUARD_SIZE)
        self.game = machine.alloc(GAME_SIZE)
        self.object = machine.alloc(OBJ_SIZE)
        self.row = machine.alloc(ROW_SIZE)
        self.gate = gate & 0xFF
        self.rec_id = rec_id & 0xFFFFFFFF
        self.mode = mode & 0xFFFFFFFF
        self.found = found
        self.rowidx = rowidx & 0xFFFFFFFF
        self.row_frame = row_frame & 0xFFFFFFFF
        self.frame_base = frame_base & 0xFFFFFFFF
        self.queue_result = queue_result & 0xFFFFFFFF
        self.arm(machine)

    def arm(self, machine):
        """Put the five blocks back the way the update starts from."""
        machine.w32(self.quest + 0x4, self.game)
        machine.w32(self.quest + 0x18, self.record)
        machine.mu.mem_write(self.record + REC_SIZE, bytes((GUARD_FILL,)) * GUARD_SIZE)
        machine.w32(self.record, self.gate)
        machine.w32(self.record + 4, self.rec_id)
        machine.w32(self.record + 8, self.mode)
        machine.w32(self.game + 0xA4, GAME_MARKER)
        machine.w32(self.game + 0xA8, self.frame_base)
        machine.w32(self.object + 4, self.rowidx)
        machine.w32(self.row + 0xDC, self.row_frame)

    def lookup_answer(self):
        return self.object if self.found else 0


def predict(case, claim=None):
    """The calls, the answer, the final mode and the queued frame."""
    calls = []
    gate = case.gate
    if claim == "gate_wrong":
        gate = 2 if case.gate != 2 else 0
    if gate != 1:
        return ("done", ENTRY_EAX, calls, case.mode, None)
    lookup_type = 1 if claim == "lookup_type_wrong" else 2
    lookup_id = case.mode if claim == "lookup_id_wrong" else case.rec_id
    calls.append(("lookup", case.game, lookup_type, lookup_id))
    if not case.found:
        mode_after = case.mode if claim == "lookup_zero_mode_untouched" else 2
        answer = ENTRY_EAX if claim == "answer_on_lookup_zero_wrong" else case.lookup_answer()
        return ("done", answer, calls, mode_after, None)
    if claim == "setmode_dropped":
        mode_seen = case.mode
    elif claim == "setmode_mode_wrong":
        mode_seen = 2
    elif claim == "setmode_args_swapped":
        calls.append(("setmode", case.mode, case.object))
        mode_seen = case.mode
    else:
        calls.append(("setmode", case.object, case.mode))
        mode_seen = case.mode
    if mode_seen == 2 and claim != "mode_guard_dropped":
        return ("done", 2, calls, 2, None)
    if claim == "mode_not_stored":
        mode_after = case.mode
    elif claim == "mode_stored_wrong":
        mode_after = 1
    else:
        mode_after = 2
    row_index = case.rec_id if claim == "row_index_wrong" else case.rowidx
    calls.append(("row", row_index))
    frame = case.row_frame
    if claim != "row_shift_missing":
        frame >>= 8
        if claim == "row_shift_16":
            frame >>= 8
    if claim == "frame_base_dropped":
        pass
    elif claim == "frame_base_offset_wrong":
        frame = (frame + GAME_MARKER) & 0xFFFFFFFF
    else:
        frame = (frame + case.frame_base) & 0xFFFFFFFF
    if claim == "queue_dropped":
        return ("done", ENTRY_EAX, calls, mode_after, None)
    queue_game, queue_object = case.game, case.object
    queue_type = 1
    if claim == "queue_type_wrong":
        queue_type = 2
    if claim == "queue_regs_swapped":
        queue_game, queue_object = queue_object, queue_game
    calls.append(("queue", queue_game, queue_object, queue_type, frame, 0, 0))
    answer = 2 if claim == "answer_wrong" else case.queue_result
    return ("done", answer, calls, mode_after, frame)


def run(machine, case):
    return machine.call(FUNC, limit=LIMIT,
                        regs={"ecx": case.quest, "eax": ENTRY_EAX, "ebx": KEEP_EBX,
                              "esi": KEEP_ESI, "edi": KEEP_EDI})


class World:
    """The rig: the four callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.hook(LOOKUP, self.on_lookup, 1)
        machine.hook(SETMODE, self.on_setmode, 2)
        machine.hook(OBJECTS_ROW, self.on_row, 1)
        machine.hook(QUEUE_EVENT, self.on_queue, 4)

    def reset(self, case):
        self.calls = []
        self.case = case
        case.arm(self.machine)

    def on_lookup(self, machine):
        self.calls.append(("lookup", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.lookup_answer()

    def on_setmode(self, machine):
        self.calls.append(("setmode", machine.arg(0), machine.arg(1)))
        return SETMODE_RESULT

    def on_row(self, machine):
        self.calls.append(("row", machine.arg(0)))
        return self.case.row

    def on_queue(self, machine):
        self.calls.append(("queue", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0),
                           machine.arg(1), machine.arg(2), machine.arg(3)))
        return self.case.queue_result


def verify(machine, world, case, claim=None):
    """One real update against the model, or against a bent model when claimed."""
    world.reset(case)
    _kind, answer, want_calls, want_mode, _frame = predict(case, claim)
    got = run(machine, case)
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    found = machine.r32(case.record + 8)
    if found != want_mode:
        diffs.append(f"the mode word at {case.record + 8:#x} is {found:#x}, "
                     f"the model wants {want_mode:#x}")
    gate_after = machine.mu.mem_read(case.record, 1)[0]
    if gate_after != case.gate:
        diffs.append(f"the gate byte is {gate_after:#x}, the model wants {case.gate:#x}")
    id_after = machine.r32(case.record + 4)
    if id_after != case.rec_id:
        diffs.append(f"the id word is {id_after:#x}, the model wants {case.rec_id:#x}")
    tail = machine.read(case.record + REC_SIZE, GUARD_SIZE)
    if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
        diffs.append(f"the guard tail is {tail.hex()}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = KEEP_EBX + 1 if claim == "ebx_clobbered" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_clobbered" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    ebp_want = 1 if claim == "ebp_clobbered" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "gate_wrong",
    "lookup_type_wrong",
    "lookup_id_wrong",
    "lookup_zero_mode_untouched",
    "setmode_dropped",
    "setmode_args_swapped",
    "setmode_mode_wrong",
    "mode_guard_dropped",
    "mode_not_stored",
    "mode_stored_wrong",
    "row_index_wrong",
    "row_shift_missing",
    "row_shift_16",
    "frame_base_dropped",
    "frame_base_offset_wrong",
    "queue_type_wrong",
    "queue_regs_swapped",
    "queue_dropped",
    "answer_wrong",
    "answer_on_lookup_zero_wrong",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                     # the queued path
        Case(machine, gate=0, mode=7),                                     # the gate closed
        Case(machine, found=False, mode=3),                                # the lookup misses
        Case(machine, mode=2),                                             # already mode 2
        Case(machine, mode=3, row_frame=0, frame_base=0x100,
             queue_result=0),                                              # a zero queue answer
        Case(machine, mode=1, row_frame=0xABCD1234, frame_base=0x90),      # the shift drops bytes
        Case(machine, rec_id=0xFFFFFFFF, queue_result=0),                  # a max id
        Case(machine, gate=2, mode=5),                                     # a gate of 2
    ]


def random_cases(rng, machine, count):
    """Random updates: the gate, the lookup, the mode and the frame words."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          gate=rng.choice((1, 1, 1, 0, 2, 3, 0xFF)),
                          rec_id=rng.choice((0, 0xFFFFFFFF, rng.randrange(0x10000))),
                          mode=rng.choice((0, 1, 2, 3, 0xFFFF, rng.randrange(0x100))),
                          found=rng.random() < 0.8,
                          rowidx=rng.randrange(0x40),
                          row_frame=rng.choice((0, 0xABCD1234, rng.randrange(1 << 24))),
                          frame_base=rng.choice((0, 0x50, rng.randrange(0x1000))),
                          queue_result=rng.choice((0, 1, 2, 0x77, rng.randrange(0x100)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"gate {case.gate}, id {case.rec_id:#x}, mode {case.mode:#x}, "
            f"found {case.found}, row frame {case.row_frame:#x}, "
            f"base {case.frame_base:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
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
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_005b85e0 q19_update_sewer_stairs_object")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_005b85e0.{claim}")
            print(f"caught FUN_005b85e0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()