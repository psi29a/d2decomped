# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5b90 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_right_key_latch_toggle.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5b90

`FUN_004a5b90` (`0x4a5b90..0x4a5be9`, 89 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. It is row 8 of the thirteen-row table at `.data` VA 0x6d60c0: kind 3 (key down),
code 0x27 = VK_RIGHT.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4      ; left unmarked, nothing else runs
unmarked:
    CMP dword ptr ds:0x7246d4,0x1            ; that word against 1
    JNE marked                               ; already the other value: no sound and no write
    PUSH 0 ; PUSH 0 ; XOR edx,edx ; PUSH 0  ; three stack words; the callee is ret 0xc
    LEA ecx,[edx+0x1]                        ; ECX = 1, EDX = 0: the sound start with id 1
    MOV dword ptr ds:0x7246d4,0x0            ; and it now holds 0, so the next press takes the other branch
    CALL 0x004b9a00
marked:
    MOV eax,[ebp+0x8] ; push eax
    [eax+0x18],1 / [eax+0x1c],0              ; handled, no result
    CALL 0x00420290                          ; hands the record back
    POP EBP / RET 0x4

So this row is the mirror of `FUN_004a5b30` (the left arrow): it tests the same word against 1 and writes 0, so together
the two rows move `DAT_0x7246d4` between 0 and 1. Both mark the record handled whether or not the word moved. The word is
read elsewhere at 0x4a4a62 and 0x4a4fb1; what those comparisons mean for the screen is not established by this trace.

The observations of a case: the hook events with the sound's arguments, the record block, `DAT_0x7246d4` read back
against a sentinel preset, and EAX, EBP with ESP back where the call started.

`d2d` has no counterpart of this function: d2d routes its own key events (`apps/d2d/session/input.cpp`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A5B90
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
SOUND_START = 0x4B9A00        # ret 0xc: ECX an id, EDX plus three stack words
NOTIFY = 0x420290             # hands the record back

FLAG_WORD = 0x7246D4          # compared with 1 here; read at 0x4a4fb1 and 0x4a4a62 as well
SOUND_ID = 1                  # what ECX holds for that call
FLAG_MATCHES, FLIP_TO = 1, 0        # the value tested against, and what the word becomes when it matches

HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C
REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block and arms the two answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.gate = [], 0
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(SOUND_START, self.on_sound_start, 3)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.gate & 0xFFFFFFFF

    def on_sound_start(self, e):
        mu = self.machine.mu
        self.events.append(("sound", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    def run(self, case):
        """(gate, flag_word, seed): preset the block and the word, then call."""
        (gate, flag, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate = [], gate & 0xFFFFFFFF
        mu.mem_write(self.block, pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        machine.w32(FLAG_WORD, flag & 0xFFFFFFFF)
        machine.call(FUNC, self.rec, regs={"ebp": SENTINEL}, limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "flag": machine.r32(FLAG_WORD),
                "eax": mu.reg_read(UC_X86_REG_EAX), "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esp": mu.reg_read(UC_X86_REG_ESP)}


def expect(rec, case, mutation=None):
    """What FUN_004a5b90 should leave behind, from the disassembly and the case only."""
    gate, flag, seed = case
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    events = [("leave_flag",)]

    if gate & 0xFFFFFFFF and mutation != "leave_test_inverted":
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                         SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return {"events": tuple(events), "block": bytes(block), "flag": flag & 0xFFFFFFFF,
                "eax": rec, "ebp": SENTINEL, "esp": sp_init_expected()}

    matches = ((flag & 0xFFFFFFFF) == FLAG_MATCHES) ^ (mutation == "latch_test_inverted")
    if mutation in ("latch_check_dropped", "leave_flag_not_called"):
        matches = True                       # the comparison gates nothing on those defects
    written = {"latch_stays_put": flag & 0xFFFFFFFF,
               "latch_written_as_matched": FLAG_MATCHES}.get(mutation, FLIP_TO)
    value = SENTINEL if mutation == "flag_write_dropped" else (written if matches else flag & 0xFFFFFFFF)

    struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD,
                     SENTINEL if mutation == "result_not_written" else result & 0xFFFFFFFF)
    if matches and mutation != "sound_not_called":
        events.append(("sound", 0 if mutation == "sound_id_is_zero" else SOUND_ID, 0, 0, 0, 0))
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return {"events": tuple(events), "block": bytes(block), "flag": value & 0xFFFFFFFF,
            "eax": SENTINEL & 0xFFFFFFFF, "ebp": 0 if mutation == "ebp_not_restored" else SENTINEL,
            "esp": sp_init_expected()}


SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000


def sp_init_expected():
    """Where ret 4 over the frame and the argument leaves ESP."""
    return SP_INIT


OBSERVABLES = ("events", "block", "flag", "eax", "ebp", "esp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped",
             "latch_check_dropped", "latch_test_inverted", "flag_write_dropped",
             "latch_written_as_matched", "latch_stays_put", "sound_not_called", "sound_id_is_zero",
             "handled_write_dropped", "result_stored_one", "result_not_written",
             "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """The latch at 1 and at 0 with a gate on each side, plus a third value it must leave alone."""
    rng = random.Random(seed)
    out = [(1, 1, 0), (1, 0, 1), (0, 1, 2), (0, 0, 3), (0, SENTINEL, 4)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.choice([0, 1, rng.getrandbits(32)]), rng.getrandbits(8)))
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
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(rig.rec, case, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != SP_INIT:
            problems.append(f"esp={got['esp']:08x} want={SP_INIT:08x}")
        if problems:
            return f"case {number} gate={case[0]} flag={case[1]:#x}: " + "; ".join(problems)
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_right_key_latch_toggle")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()