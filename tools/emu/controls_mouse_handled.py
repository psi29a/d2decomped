# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5980 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_mouse_handled.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5980

`FUN_004a5980` (`0x4a5980..0x4a59d0`, 80 bytes) takes one stack argument, a message record, and returns with
`ret 4`. It is registered for the two mouse codes of its table: kind 0 with 0x201 (left button down) and 0x204
(right button up).

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked              ; set: nothing runs, and the record stays unmarked
    MOV    eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4
unmarked:
    PUSH   esi
    MOV    esi,[ebp+0x8]                     ; the record
    MOVZX  ecx,word ptr [esi+0xe]            ; its lower word
    MOVZX  edx,word ptr [esi+0xc]            ; its upper word
    PUSH   ecx                               ; two stack words, cleaned by the callee (ret 8)
    PUSH   edx
    MOV    dword ptr ds:0x7c0280,0x1         ; what FUN_004a4ad0 reads on its way in
    CALL   0x004a4ad0                        ; the controls dispatcher (ui-small-frontier.md:35)
    PUSH   esi                               ; the record, for the notify
    MOV    [esi+0x18],0x1                    ; handled
    MOV    [esi+0x1c],0x0                    ; no result
    CALL   0x00420290                        ; hands it back
    POP ESI / POP EBP / RET 0x4

So one exit leaves the record unmarked and calls nothing else; the other runs the dispatcher with the two cursor
words, then marks handled, clears the result and notifies. The dispatcher's arguments are EDX's word first at
`[ebp+8]`, so a swap there shows up as its own pair of observed values.

The observations of a case: the hook events with their arguments, the record block, `DAT_0x7c0280` (preset to a
sentinel, so both "written 1" and "left alone" are visible), and EAX, ESI, EBP with ESP back at where the call
started.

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
FUNC = 0x4A5980
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
DISPATCH = 0x4A4AD0           # the controls dispatcher, ret 8 with two stack words
NOTIFY = 0x420290             # hands the record back

CONTROL_FLAG = 0x7C0280       # written 1 here; the dispatcher reads it (FUN_004a4ad0 at 0x4a4b7f and others)
X_FIELD, Y_FIELD = 0xC, 0xE   # the record's two cursor words, zero-extended before they are pushed
HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C

REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call
EBP_IN = 0x7FFE_0000 + 0x3C   # the EBP the cases bring in, so POP EBP is observable

WORDS = (0x0041, 0x007F, 0x8000, 0xFFFF, 0xDEAD)   # words with and without their top bit set


class Rig:
    """One emulator; each case refills the record block, the flag and the two answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.leave, self.dispatch_answer = [], 0, 0x1234_5678
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(DISPATCH, self.on_dispatch, 2)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.leave & 0xFFFFFFFF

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


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def expect_block(x_word, y_word, seed):
    """The record block as the call should leave it: the two cursor words and nothing else."""
    data = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<H', data, GUARD + X_FIELD, x_word & 0xFFFF)
    struct.pack_into('<H', data, GUARD + Y_FIELD, y_word & 0xFFFF)
    return bytes(data)


def expect(rec, case, mutation=None):
    """What FUN_004a5980 should leave behind, from the disassembly and the case only."""
    leave, x_word, y_word, seed = case
    block = bytearray(expect_block(x_word, y_word, seed))
    events = [("leave_flag",)]          # the gate call runs before the test, on either side of it

    def done(flag, eax, mutation=None):
        # PUSH ESI at 0x4a599a saves the incoming ESI and POP ESI restores it.
        esi = 0 if mutation == "esi_not_restored" else SENTINEL
        ebp = 0 if mutation == "ebp_not_restored" else EBP_IN
        return {"events": tuple(events), "block": bytes(block), "flag": flag, "eax": eax,
                "esi": esi, "ebp": ebp}

    skips_gate = leave & 0xFFFFFFFF and mutation not in ("leave_test_inverted", "leave_flag_not_called")

    if skips_gate:
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "unmarked_write_dropped" else 0)
        # That exit runs MOV EAX,[EBP+0x8] before it stores the zero, so the record comes back in EAX.
        return done(SENTINEL, rec, mutation)

    x = (x_word & 0xFFFF) | 0xFFFF0000 if mutation == "words_sign_extended" and x_word >> 15 else x_word & 0xFFFF
    y = (y_word & 0xFFFF) | 0xFFFF0000 if mutation == "words_sign_extended" and y_word >> 15 else y_word & 0xFFFF
    first, second = (y, x) if mutation == "dispatch_args_swapped" else (x, y)
    if mutation != "dispatch_not_called":
        events.append(("dispatch", first, second))

    flag = SENTINEL if mutation in ("flag_not_written", "flag_set_zero") else 1
    struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                     SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD, SENTINEL if mutation == "result_not_written" else result)
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return done(flag, SENTINEL & 0xFFFFFFFF, mutation)


OBSERVABLES = ("events", "block", "flag", "eax", "esi", "ebp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped", "dispatch_not_called",
             "dispatch_args_swapped", "words_sign_extended", "flag_not_written", "flag_set_zero",
             "handled_write_dropped", "result_stored_one", "result_not_written", "notify_dropped",
             "esi_not_restored", "ebp_not_restored")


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
    if field in ("block",):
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_mouse_handled")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()