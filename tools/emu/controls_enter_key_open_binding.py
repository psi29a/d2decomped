# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5f70 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_enter_key_open_binding.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5f70

`FUN_004a5f70` (`0x4a5f70..0x4a5ff5`, 134 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. One row of the thirteen-row table at `.data` VA 0x6d60c0 points at it: kind 3 (key down)
with code 0xd = VK_RETURN.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked              ; this exit sits before the PUSH ESI below
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4
unmarked:                                    ; 0x4a5f8a
    CMP dword ptr ds:0x724728,0x0            ; controls.md:131 calls this word the re-arm state of Enter, Delete and Esc
    PUSH ESI
    MOV esi,[ebp+0x8]                        ; the record, kept for both exits below
    JE  armed                                ; a press with that word at zero sets it to 1 and does nothing else
    TEST [esi+0xc],0x40000000                ; bit 30 of lParam: controls.md:196 reads it as the auto-repeat bit
    JNE marked                               ; a repeat skips both calls
    MOV eax,ds:0x7c02b0                      ; the selection
    MOV edx,ds:0x724264                      ; the rows table (controls_list_down_key_move.md)
    LEA ecx,[eax+eax*4]                      ; row * 5
    CMP [edx+ecx*2],0x39                     ; that row's first dword against the gap marker
    JE  marked                               ; a gap row: both calls are skipped, and the word stays put
    CALL 0x004a5d00                          ; keyconfig_open_windows (ui-module-frontier.md:119 for its only caller)
    PUSH 0 ; PUSH 0 ; XOR edx,edx ; PUSH 0
    LEA ecx,[edx+0x2]                        ; ECX = 2, EDX = 0: the sound start with id 2
    CALL 0x004b9a00
    MOV dword ptr ds:0x724728,0x0            ; and it arms again, which is what controls.md:131 describes for Enter
    JMP marked
armed:                                       ; 0x4a5fd5
    MOV dword ptr ds:0x724728,0x1
marked:                                      ; 0x4a5fdf
    PUSH esi ; [esi+0x18],1 / [esi+0x1c],0   ; handled, no result
    CALL 0x00420290                          ; hands the record back
    POP ESI ; POP EBP / RET 0x4

So this row shares the re-arm word with `FUN_004a5bf0` (the delete rows) and `FUN_004a5c70` (the escape row), and adds two
things of its own: it refuses to act when the selected row is a gap, and it writes that word back to zero after acting. The
two together make the word toggle on every press that acts, which is how controls.md:131's "after an edit ends with Enter"
sentence reads from the listing.

The observations of a case: the hook events, the record block, the word at `DAT_0x724728` read back, and EAX, ESI, EBP with
ESP where `ret 4` leaves it. `FUN_004a5d00` is hooked at its entry, so what it opens stays out of this oracle's scope.

`d2d` has no counterpart of this function: d2d routes its own key events (`apps/d2d/session/input.cpp`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A5F70
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
OPEN_BINDING = 0x4A5D00       # keyconfig_open_windows; its own body is not claimed here
SOUND_START = 0x4B9A00        # ret 0xc: ECX an id, EDX plus three stack words
NOTIFY = 0x420290             # hands the record back

ARM_WORD = 0x724728           # controls.md:131: the re-arm state of Enter, Delete and Esc
ROWS_POINTER = 0x724264       # the rows table this function reads through
SELECTION = 0x7C02B0          # DAT_0x7c02b0, the selected row
REPEAT_BIT = 0x40000000       # bit 30 of lParam, controls.md:196

GAP_CODE = 0x39               # that table's marker for a row that is not selectable
ARM_ON_FIRST_PRESS = 1        # what ARM_WORD becomes on the branch that only re-arms
ARM_AFTER_ACTING = 0          # and what it becomes once this row has acted

HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C
REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call

ROW_COUNT = 8                 # how many rows the stand-in table holds
ROW_BYTES = 10                # ten bytes a row: LEA ecx,[eax+eax*4] then [edx+ecx*2] reads selection * 10


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block and arms the four inputs."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.table = self.machine.alloc(ROW_COUNT * ROW_BYTES + 32)
        self.events, self.gate = [], 0
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(OPEN_BINDING, self.on_open_binding, 0)
        self.machine.hook(SOUND_START, self.on_sound_start, 3)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.gate & 0xFFFFFFFF

    def on_open_binding(self, e):
        self.events.append(("open",))
        return SENTINEL & 0xFFFFFFFF

    def on_sound_start(self, e):
        mu = self.machine.mu
        self.events.append(("sound", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    def fill_table(self, codes):
        """A stand-in rows table: each row's first dword is a code, its tail keeps padding bytes."""
        blob = bytearray(pattern(ROW_COUNT * ROW_BYTES + 32, 3))
        for index, value in enumerate(codes[:ROW_COUNT]):
            struct.pack_into('<I', blob, index * ROW_BYTES, int(value) & 0xFFFFFFFF)
        self.machine.mu.mem_write(self.table, bytes(blob))

    def run(self, case):
        """(gate, arm word, lParam, selection, seed): preset the inputs, then call."""
        (gate, arm, lparam, selection, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate = [], gate & 0xFFFFFFFF
        mu.mem_write(self.block, pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        machine.w32(self.rec + 0xC, lparam & 0xFFFFFFFF)
        machine.w32(ARM_WORD, arm & 0xFFFFFFFF)
        machine.w32(SELECTION, selection & 0xFFFFFFFF)
        machine.w32(ROWS_POINTER, self.table)
        machine.call(FUNC, self.rec, regs={"ebp": SENTINEL}, limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "arm": machine.r32(ARM_WORD),
                "eax": mu.reg_read(UC_X86_REG_EAX), "esi": mu.reg_read(UC_X86_REG_ESI),
                "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP)}


def gate_blocks(case, mutation=None):
    """Whether the function takes the unmarked exit: the leave flag read and non-zero."""
    if mutation == "leave_flag_not_called":
        return False                       # that call is not made, so its value gates nothing
    return (case[0] & 0xFFFFFFFF) != 0 and mutation != "leave_test_inverted"


def only_rearms(case, mutation=None):
    """Whether this call takes the branch that sets DAT_0x724728 to 1 and stops."""
    if gate_blocks(case, mutation):
        return None
    matches = (case[1] & 0xFFFFFFFF) == 0
    if mutation == "arm_check_dropped":
        return False
    if mutation == "arm_test_inverted":
        return not matches
    return matches


def repeat_skips(case, mutation=None):
    """Whether the auto-repeat test skips this press."""
    set_ = (case[2] & 0xFFFFFFFF) & REPEAT_BIT != 0
    if mutation == "repeat_bit_test_dropped":
        return False                       # the bit is read and then ignored
    if mutation == "repeat_bit_test_inverted":
        return not set_
    return set_


def acts_on_selection(case, tables, mutation=None):
    """Whether this call reaches the open and the sound: a fresh press with no repeat and a selectable row."""
    if only_rearms(case, mutation) is not False:
        return False
    if repeat_skips(case, mutation):
        return False
    code = read_row(case, tables, mutation)
    marker = 0x38 if mutation == "gap_marker_is_thirty_eight" else GAP_CODE
    if code == marker and mutation != "gap_check_dropped":
        return False
    return True


def read_row(case, tables, mutation=None):
    """The dword the code compares with the gap marker: rows[selection]."""
    factor = 2 if mutation == "row_index_unscaled" else ROW_BYTES
    offset = (case[3] & 0xFFFFFFFF) * factor
    table = tables.get(id(case))
    if table is None or offset + 4 > len(table):
        return SENTINEL & 0xFFFFFFFF
    return int.from_bytes(table[offset:offset + 4], "little", signed=False)


def expected_events(case, tables, mutation=None):
    """The hook events this function should emit, from the disassembly and the case only."""
    events = [("leave_flag",)]
    if only_rearms(case, mutation) is None:
        return tuple(events)
    if acts_on_selection(case, tables, mutation):
        if mutation != "open_not_called":
            events.append(("open",))
        if mutation != "sound_not_called":
            events.append(("sound", 0 if mutation == "sound_id_is_zero" else 2, 0, 0, 0, 0))
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return tuple(events)


def expected_arm(case, tables, mutation=None):
    """What DAT_0x724728 holds after the call."""
    arm = case[1] & 0xFFFFFFFF
    branch = only_rearms(case, mutation)
    if branch is None:
        return arm
    if branch:
        if mutation == "arm_write_dropped":
            return SENTINEL & 0xFFFFFFFF
        if mutation == "arm_set_zero_on_first_press":
            return 0
        return ARM_ON_FIRST_PRESS
    if not acts_on_selection(case, tables, mutation):
        return arm
    if mutation == "arm_reset_missing":
        return arm
    if mutation == "arm_reset_set_one":
        return ARM_ON_FIRST_PRESS
    return ARM_AFTER_ACTING


SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000


def sp_init_expected():
    """Where ret 4 over the frame and the argument leaves ESP."""
    return SP_INIT


def expect(rec, case, tables, mutation=None):
    """What FUN_004a5f70 should leave behind, from the disassembly and the case only."""
    (gate, arm, lparam, selection, seed) = case
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<I', block, GUARD + 0xC, lparam & 0xFFFFFFFF)   # the case sets that dword itself
    events = expected_events(case, tables, mutation)

    if only_rearms(case, mutation) is None:
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                         SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return {"events": events, "block": bytes(block), "arm": expected_arm(case, tables, mutation),
                "eax": rec, "ebp": SENTINEL, "esp": sp_init_expected()}

    struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD,
                     SENTINEL if mutation == "result_not_written" else result & 0xFFFFFFFF)
    return {"events": events, "block": bytes(block), "arm": expected_arm(case, tables, mutation) & 0xFFFFFFFF,
            "eax": SENTINEL & 0xFFFFFFFF, "ebp": 0 if mutation == "ebp_not_restored" else SENTINEL,
            "esp": sp_init_expected()}


OBSERVABLES = ("events", "block", "arm", "eax", "ebp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped",
             "arm_check_dropped", "arm_test_inverted", "arm_set_zero_on_first_press", "arm_write_dropped",
             "repeat_bit_test_dropped", "repeat_bit_test_inverted", "gap_check_dropped",
             "gap_marker_is_thirty_eight", "row_index_unscaled", "open_not_called", "sound_not_called",
             "sound_id_is_zero", "arm_reset_missing", "arm_reset_set_one", "handled_write_dropped",
             "result_stored_one", "result_not_written", "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """Both decisions crossed with the gate, a gap row and a real row at the selection, plus random words."""
    rng = random.Random(seed)
    out = [(0, 0, 0, 0, 0), (0, 1, 0, 1, 1), (0, 0, REPEAT_BIT, 2, 2), (0, 1, REPEAT_BIT, 3, 3),
           (1, 0, 0, 4, 4), (1, 1, REPEAT_BIT, 5, 5), (0, SENTINEL, 0, 6, 6), (0, SENTINEL, REPEAT_BIT, 7, 7)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.choice([0, 1, rng.getrandbits(32)]),
                    rng.choice([0, REPEAT_BIT, rng.getrandbits(32) & ~REPEAT_BIT]),
                    rng.randrange(ROW_COUNT), rng.getrandbits(8)))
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


def check(rig, cases, mutation=None):
    """Run each case and return a message on the first difference, else None."""
    for number, case in enumerate(cases):
        rig.fill_table([GAP_CODE if index % 2 == 0 else 7 + index for index in range(ROW_COUNT)])
        tables = {id(case): bytes(rig.machine.mu.mem_read(rig.table, ROW_COUNT * ROW_BYTES + 32))}
        got = rig.run(case)
        want = expect(rig.rec, case, tables, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != SP_INIT:      # ret 4 over the frame and the argument
            problems.append(f"esp={got['esp']:08x} want={SP_INIT:08x}")
        if problems:
            return (f"case {number} gate={case[0]} arm={case[1]:#x} lparam={case[2]:#x} sel={case[3]}: "
                    + "; ".join(problems))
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
    difference = check(rig, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_enter_key_open_binding")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()