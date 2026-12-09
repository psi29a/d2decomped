# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5f10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_mouse_right_dispatch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5f10

`FUN_004a5f10` (`0x4a5f10..0x4a5f70`, 96 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. Two rows of the thirteen-row table at `.data` VA 0x6d60c0 point at it: kind 0 with 0x202
(right button down) and kind 0 with 0x205 (right button up).

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked              ; set: nothing runs below, and the record stays unmarked
    MOV    eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4
unmarked:                                    ; 0x4a5f2a
    PUSH   ebx
    PUSH   esi
    MOV    esi,[ebp+0x8]                     ; the record
    MOVZX  ebx,word ptr [esi+0xc]            ; its lower word, zero-extended into EBX
    PUSH   edi
    MOVZX  edi,word ptr [esi+0xe]            ; its upper word, zero-extended into EDI
    MOV    eax,edi                           ; the record's +0xe word, as that callee's argument
    CALL   0x004a5e60                        ; ui-module-frontier.md:119 lists it as keyconfig_open_windows' only caller
    PUSH   edi
    PUSH   ebx                               ; so the dispatcher sees the +0xc word first, like FUN_004a5980 does
    MOV    dword ptr ds:0x7c0280,0x0         ; zero here, where FUN_004a5980 stores 1 before its own dispatch
    CALL   0x004a4ad0                        ; the controls dispatcher (controls-mouse-handled.md)
    PUSH   esi                               ; the record, for the notify
    MOV    [esi+0x18],0x1                    ; handled
    MOV    [esi+0x1c],0x0                    ; no result
    CALL   0x00420290                        ; hands it back
    POP EDI / POP ESI / POP EBX / POP EBP / RET 0x4

So one exit leaves the record unmarked and calls nothing else; the other first runs `FUN_004a5e60` with the record's +0xe
word, then clears that flag word before handing the two cursor words to the dispatcher, and finishes the way its sibling
row does. The difference between this row and `FUN_004a5980` is therefore the extra call and a zero instead of a one for
the flag: which value of that word matters for the dispatch is not established by this trace beyond what the two rows
show side by side.

Inside `FUN_004a5e60`, on the listing at 0x4a5e60: it returns without touching state when `DAT_0x7c0288` is zero, and
otherwise runs `FUN_004a4a10` (controls_release_match) before calling `keyconfig_open_windows` (`FUN_004a5d00`) with three
zero words and the sound start with id 2 when the selected row is not a gap.

The observations of a case: the hook events with their arguments, the record block, `DAT_0x7c0280` (preset to a sentinel,
so "written 0" and "left alone" both show), EAX, ESI, EBP with ESP back where the call started.

`d2d` has no counterpart of this function: d2d routes its own mouse events (`apps/d2d/session/input.cpp`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A5F10
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
EDIT_PATH = 0x4A5E60          # takes the record's +0xe word in EAX; reaches keyconfig_open_windows (ui-module-frontier.md:119)
DISPATCH = 0x4A4AD0           # the controls dispatcher, ret 8 with two stack words
NOTIFY = 0x420290             # hands the record back

CONTROL_FLAG = 0x7C0280       # stored 0 here; the dispatcher reads it (controls-mouse-handled.md)
X_FIELD, Y_FIELD = 0xC, 0xE   # the record's two cursor words, zero-extended before they are pushed
HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C

REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call
EBP_IN = 0x7FFE_0000 + 0x3C   # the EBP the cases bring in, so POP EBP is observable

WORDS = (0x0041, 0x007F, 0x8000, 0xFFFF, 0xDEAD)   # words with and without their top bit set


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block and arms the two answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.leave, self.dispatch_answer = [], 0, 0x1234_5678
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(EDIT_PATH, self.on_edit_path, 0)
        self.machine.hook(DISPATCH, self.on_dispatch, 2)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.leave & 0xFFFFFFFF

    def on_edit_path(self, e):
        mu = self.machine.mu
        self.events.append(("edit_path", mu.reg_read(UC_X86_REG_EAX) & 0xFFFF_FFFF))
        return SENTINEL & 0xFFFFFFFF

    def on_dispatch(self, e):
        self.events.append(("dispatch", e.arg(0), e.arg(1)))
        return self.dispatch_answer & 0xFFFFFFFF

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    def run(self, case):
        """(leave, x_word, y_word, seed): preset the blocks and the flag, then call."""
        (leave, x_word, y_word, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.leave, self.dispatch_answer = [], leave & 0xFFFFFFFF, 0x1234_5678
        fill = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        struct.pack_into('<H', fill, GUARD + X_FIELD, x_word & 0xFFFF)
        struct.pack_into('<H', fill, GUARD + Y_FIELD, y_word & 0xFFFF)
        mu.mem_write(self.block, bytes(fill))
        machine.w32(CONTROL_FLAG, SENTINEL)          # so "written" is visible against the preset
        machine.call(FUNC, self.rec, regs={"esi": SENTINEL, "ebp": EBP_IN}, limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "flag": machine.r32(CONTROL_FLAG),
                "eax": mu.reg_read(UC_X86_REG_EAX), "esi": mu.reg_read(UC_X86_REG_ESI),
                "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP)}


def expect_block(x_word, y_word, seed):
    """The record block as the call should leave it: the two cursor words and nothing else."""
    data = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<H', data, GUARD + X_FIELD, x_word & 0xFFFF)
    struct.pack_into('<H', data, GUARD + Y_FIELD, y_word & 0xFFFF)
    return bytes(data)


def extend(word, mutation=None):
    """The value MOVZX produces here, with sign extension as its defect."""
    low = word & 0xFFFF
    if mutation == "words_sign_extended" and word & 0x8000:
        return low | 0xFFFF0000
    return low


def expect(rec, case, mutation=None):
    """What FUN_004a5f10 should leave behind, from the disassembly and the case only."""
    leave, x_word, y_word, seed = case
    block = bytearray(expect_block(x_word, y_word, seed))
    events = [("leave_flag",)]          # the gate call runs before the test, on either side of it

    def done(flag, eax):
        esi = SENTINEL                  # PUSH ESI then POP ESI, so it comes back as it went in
        ebp = 0 if mutation == "ebp_not_restored" else EBP_IN
        return {"events": tuple(events), "block": bytes(block), "flag": flag, "eax": eax,
                "esi": esi, "ebp": ebp}

    skips_gate = leave & 0xFFFFFFFF and mutation not in ("leave_test_inverted", "leave_flag_not_called")

    if skips_gate:
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return done(SENTINEL, rec)      # that exit runs MOV EAX,[EBP+0x8] before storing the zero

    x = extend(x_word, mutation)
    y = extend(y_word, mutation)
    tail = []
    if mutation == "dispatch_before_edit_path":
        if mutation != "dispatch_not_called":
            tail.append(("dispatch", y if mutation == "dispatch_args_swapped" else x,
                         x if mutation == "dispatch_args_swapped" else y))
        if mutation != "edit_path_not_called":
            tail.append(("edit_path", x if mutation == "edit_path_argument_is_x" else y))
    else:
        if mutation != "edit_path_not_called":
            tail.append(("edit_path", x if mutation == "edit_path_argument_is_x" else y))
        if mutation != "dispatch_not_called":
            tail.append(("dispatch", y if mutation == "dispatch_args_swapped" else x,
                         x if mutation == "dispatch_args_swapped" else y))
    events.extend(tail)

    if mutation == "flag_not_written":
        flag = SENTINEL & 0xFFFFFFFF
    elif mutation == "flag_set_one":
        flag = 1
    else:
        flag = 0
    struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                     SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD, SENTINEL if mutation == "result_not_written" else result)
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return done(flag, SENTINEL & 0xFFFFFFFF)


OBSERVABLES = ("events", "block", "flag", "eax", "esi", "ebp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped",
             "edit_path_not_called", "edit_path_argument_is_x", "dispatch_before_edit_path",
             "dispatch_not_called", "dispatch_args_swapped", "words_sign_extended",
             "flag_not_written", "flag_set_one", "handled_write_dropped", "result_stored_one",
             "result_not_written", "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """The leave flag either way and cursor words with their top bit set on both sides of the zero extension."""
    rng = random.Random(seed)
    out = [(1, 0x0041, 0x007F, 0), (0, 0x8000, 0xFFFF, 1), (0, 0x0041, 0x007F, 2),
           (0, 0x8000, 0x0041, 3), (0, 0x0041, 0x8000, 4)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.choice(WORDS) if rng.randrange(2) == 0 else rng.getrandbits(16),
                    rng.choice(WORDS) if rng.randrange(2) == 0 else rng.getrandbits(16), rng.getrandbits(8)))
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
    sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(rig.rec, case, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != sp_init:      # ret 4 over the frame and the argument
            problems.append(f"esp={got['esp']:08x} want={sp_init:08x}")
        if problems:
            return (f"case {number} leave={case[0]} x={case[1]:#x} y={case[2]:#x}: " + "; ".join(problems))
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_mouse_right_dispatch")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()