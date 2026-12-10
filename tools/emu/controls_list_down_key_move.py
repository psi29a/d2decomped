# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5ab0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_list_down_key_move.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5ab0

`FUN_004a5ab0` (`0x4a5ab0..0x4a5b29`, 121 bytes by the padding that follows it) takes one stack argument, a message
record, and returns with `ret 4`. It is row 5 of the thirteen-row table at `.data` VA 0x6d60c0: kind 3 (key down),
code 0x28 = VK_DOWN.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4      ; left unmarked, nothing else runs
unmarked:
    PUSH esi ; ESI = [DAT_0x724264]          ; the active rows table (controls_init picks 0x724468 or 0x724268)
    PUSH edi ; EDI = DAT_0x7c02b0            ; the selection, kept so a change can be told later
    JMP  head                               ; a do-while whose test sits at its end
head:                                       ; 0x4a5ae0; the six bytes at 0x4a5ada are padding
    MOV ecx,0x1                             ; step by one row
    CALL 0x004a45c0                          ; moves the selection, clamped by the rows it is given
    EAX = DAT_0x7c02b0                       ; read back; that callee wrote the selection
    ECX = EAX*5 ; CMP [ESI+ECX*2],0x39       ; the row's first dword: 10 bytes a row, 0x39 is a list's gap
    JE  head                                ; a gap row: step again
    CMP edi,EAX                              ; did the selection move?
    POP esi / POP edi
    JNE moved
    ...                                      ; no sound when it did not
moved:
    PUSH 0 ; PUSH 0 ; XOR edx,edx ; PUSH 0 ; LEA ecx,[edx+0x1]
    CALL 0x004b9a00                          ; the sound start with id 1 (names.tsv rows for its callers)
    MOV eax,[ebp+0x8] ; push eax
    [eax+0x18],1 / [eax+0x1c],0              ; handled, no result
    CALL 0x00420290                          ; hands the record back
    POP EBP / RET 0x4

`FUN_004a45c0` is not traced here: its body belongs to the selection arithmetic of this screen (ui-small-frontier.md:37
cites it only to explain these leaves). The stand-in below applies one row per call and clamps at a limit the case
supplies, which is what its own clamping does for a count of one; what this oracle claims is the loop around it, the
gap-row test, the change test and the notify.

The observations of a case: the hook events (each step's count, each selection read), the record block and EAX, ESI,
EDI and EBP with ESP back where the call started.

`d2d` has no counterpart of this function: d2d moves its own list (`apps/d2d/panels/controls.cpp`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A5AB0
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
STEP = 0x4A45C0               # the selection's own move, stand-in here (its body is not claimed)
SOUND_START = 0x4B9A00        # ret 0xc: ECX an id, EDX plus three stack words
NOTIFY = 0x420290             # hands the record back

ROWS_POINTER = 0x724264       # the active rows table; controls_init writes 0x724468 or 0x724268 into it
SELECTION = 0x7C02B0          # DAT_0x7c02b0, the selection this function reads and keeps
GAP_CODE = 0x39               # a row's first dword that means "step past it"
HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C
ROW_SIZE = 10                 # bytes between two rows of that table

REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call


ROW_COUNT = 16               # how many rows the stand-in table holds, so an index past the case's list is readable


def padded(rows, limit):
    """The case's row codes with zeros up to the clamp plus one, so the loop's last read has a value."""
    return tuple(rows) + (0,) * max(0, min(limit + 1, ROW_COUNT) - len(rows))


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def table_bytes(rows, limit, seed):
    """The stand-in rows table as bytes: each row's first dword is a code, the rest is pattern."""
    table = bytearray(pattern(ROW_SIZE * ROW_COUNT, (seed + 5) & 0x7F))
    for index, value in enumerate(padded(rows, limit)):
        table[ROW_SIZE * index:ROW_SIZE * index + 4] = int(value).to_bytes(4, "little", signed=False)
    return bytes(table)


def gap_at(table, selection, mutation=None):
    """The dword the loop's compare reads at that selection, with a wrong scale as its defect."""
    stride = {"row_stride_is_five": 5}.get(mutation, ROW_SIZE)
    offset = selection * stride
    if offset + 4 > len(table):
        return None
    return int.from_bytes(table[offset:offset + 4], "little", signed=False)


class Rig:
    """One emulator; each case refills the record block and the rows table, and arms the stand-in."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.rows = self.machine.alloc(ROW_SIZE * 16)
        self.events, self.gap, self.limit, self.table = [], GAP_CODE, 0, b""
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(STEP, self.on_step, 0)
        self.machine.hook(SOUND_START, self.on_sound_start, 3)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.gate & 0xFFFFFFFF

    def on_step(self, e):
        """The stand-in: it moves the selection by its count and reports both, so the loop is traceable."""
        mu = self.machine.mu
        count = mu.reg_read(UC_X86_REG_ECX)
        selection = self.machine.r32(SELECTION)
        self.events.append(("step", count, selection))
        nxt = min(selection + abs(count), self.limit)
        self.machine.w32(SELECTION, nxt & 0xFFFFFFFF)
        return 0

    def on_sound_start(self, e):
        mu = self.machine.mu
        self.events.append(("sound", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    gate = 0

    def run(self, case):
        """(gate, rows, start, limit, seed): preset the blocks and the selection, then call."""
        (gate, rows, start, limit, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate, self.limit = [], gate & 0xFFFFFFFF, max(1, limit)
        fill = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        mu.mem_write(self.block, bytes(fill))
        self.table = table_bytes(rows, max(1, limit), seed)
        mu.mem_write(self.rows, self.table)
        machine.w32(ROWS_POINTER, self.rows)
        machine.w32(SELECTION, start & 0xFFFFFFFF)
        machine.call(FUNC, self.rec, regs={"esi": SENTINEL, "edi": SENTINEL + 1, "ebp": SENTINEL + 2},
                     limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "eax": mu.reg_read(UC_X86_REG_EAX), "esi": mu.reg_read(UC_X86_REG_ESI),
                "edi": mu.reg_read(UC_X86_REG_EDI), "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esp": mu.reg_read(UC_X86_REG_ESP)}


def block_image(seed):
    """The record block as the call should leave it: nothing written by this function's own store yet."""
    return pattern(REC_SIZE + 2 * GUARD, seed & 0x7F)


def expect(rec, rows, start, limit, seed, case, mutation=None):
    """What FUN_004a5ab0 should leave behind, from the disassembly and the case only."""
    gate = case[0] & 0xFFFFFFFF
    events = [("leave_flag",)]
    if gate and mutation != "leave_test_inverted":
        handled = SENTINEL if mutation == "unmarked_write_dropped" else 0
        block = bytearray(block_image(seed))
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD, handled & 0xFFFFFFFF)
        return {"events": tuple(events), "block": bytes(block), "eax": rec, "esi": SENTINEL,
                "edi": SENTINEL + 1, "ebp": SENTINEL + 2}

    selection = start & 0xFFFFFFFF
    table = table_bytes(rows, limit, seed)
    gap = 0x38 if mutation == "gap_code_is_one_lower" else GAP_CODE
    stops = 0
    while True:
        events.append(("step", 1 if mutation != "step_count_not_one" else 2, selection))
        if mutation == "loop_limit_not_applied":
            selection = min(selection + 1, 0x7FFFFFFF)
        else:
            selection = min(selection + abs(1 if mutation != "step_count_not_one" else 2), limit)
        stops += 1
        read = gap_at(table, selection, mutation)
        if stops > ROW_COUNT or read is None or read != gap:
            break

    moved = selection != (start & 0xFFFFFFFF)
    sound = []
    if mutation in ("sound_not_called",):
        sound = []
    elif mutation == "sound_id_is_zero":
        sound = [("sound", 0, 0, 0, 0, 0)]
    elif moved or mutation == "move_test_dropped":
        sound = [("sound", 1, 0, 0, 0, 0)]

    block = bytearray(block_image(seed))
    struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                     SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD,
                     SENTINEL if mutation == "result_not_written" else result & 0xFFFFFFFF)
    events.extend(sound)
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return {"events": tuple(events), "block": bytes(block), "eax": SENTINEL & 0xFFFFFFFF,
            "esi": 0 if mutation == "esi_not_restored" else SENTINEL,
            "edi": 0 if mutation == "edi_not_restored" else SENTINEL + 1,
            "ebp": 0 if mutation == "ebp_not_restored" else SENTINEL + 2}


OBSERVABLES = ("events", "block", "eax", "esi", "edi", "ebp")

MUTATIONS = ("leave_test_inverted", "unmarked_write_dropped", "loop_limit_not_applied",
             "gap_code_is_one_lower", "step_count_not_one", "row_stride_is_five",
             "sound_not_called", "sound_id_is_zero", "move_test_dropped",
             "handled_write_dropped", "result_stored_one", "result_not_written", "notify_dropped",
             "esi_not_restored", "edi_not_restored", "ebp_not_restored")


def cases(count, seed):
    """A gate either way, tables with gaps in them and a selection that starts off the first row."""
    rng = random.Random(seed)
    out = [(1, (0x39, 0x39, 0x7, 0), 0, 4, 0), (0, (0x39, 0x7, 0x39, 0x8), 0, 4, 1),
           (0, (0x7, 0x8, 0x9), 2, 4, 2), (0, (0x39, 0x39, 0x39, 0x8, 0x9), 0, 5, 3),
           (0, (0x7,), 0, 1, 4),
           # The selection starts on the clamp and the clamped row is real: the step cannot move it, so a
           # clamp that is not applied would move the selection and play the sound. Always in the sweep.
           (0, (0x7, 0x8, 0x9, 0xa), 3, 3, 5)]
    while len(out) < max(1, count):
        rows = [(GAP_CODE if rng.randrange(3) == 0 else rng.randrange(0x40)) for _ in range(rng.randint(1, 8))]
        limit = rng.randint(1, 6)
        # A run of gaps up to the clamp would never end, so the clamped row is always a real one.
        index = min(limit, len(rows) - 1)
        if rows[index] == GAP_CODE:
            rows[index] = 1 + rng.randrange(GAP_CODE - 1)     # a real row code, never the gap's own
        out.append((rng.randrange(2), tuple(rows), rng.randrange(len(rows)), limit, rng.getrandbits(8)))
    return out


def describe(field, got, want):
    if field == "block":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if field == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{field}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, rec, cases, mutation=None):
    sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(rig.rec, case[1], case[2], max(1, case[3]), case[4], case, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != sp_init:
            problems.append(f"esp={got['esp']:08x} want={sp_init:08x}")
        if problems:
            return (f"case {number} gate={case[0]} rows={tuple(hex(r) for r in case[1])} "
                    f"start={case[2]} limit={case[3]}: " + "; ".join(problems))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=64)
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
    sweep = cases(args.count, args.seed)
    difference = check(rig, rig.rec, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_list_down_key_move")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, rig.rec, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()