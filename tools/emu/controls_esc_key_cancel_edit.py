# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a5c70 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_esc_key_cancel_edit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a5c70

`FUN_004a5c70` (`0x4a5c70..0x4a5cf2`, 132 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. Two rows of the thirteen-row table at `.data` VA 0x6d60c0 point at it: kind 3 (key down)
with code 0x1b = VK_ESC, and kind 3 with code 0x20.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked              ; this exit sits before the PUSH ESI below
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4
unmarked:                                    ; 0x4a5c8a
    CMP dword ptr ds:0x724728,0x0            ; controls.md:131 calls this word the re-arm state of Enter, Delete and Esc
    PUSH ESI
    MOV esi,[ebp+0x8]                        ; the record, kept for both exits below
    JE  armed                                ; a press with that word at zero sets it to 1 and does nothing else
    TEST [esi+0xc],0x40000000                ; bit 30 of lParam: controls.md:196 reads it as the auto-repeat bit
    JNE marked                               ; a repeat skips all three calls
    CALL 0x00469d50                          ; restores the key-config copy at 0x7a6b18, then tail-calls FUN_004694a0
    MOV edx,0x1 ; PUSH 0 ; LEA ecx,[edx+0xa] ; CALL 0x00455f20   ; ECX = 0xb, EDX = 1: close UI 0xb
    MOV edx,0x1 ; XOR ecx,ecx  ; CALL 0x0047e090                ; ECX = 0, EDX = 1: back to the menu (controls.md:144)
    PUSH 0 ; PUSH 0 ; XOR edx,edx ; PUSH 0
    LEA ecx,[edx+0x1]                        ; ECX = 1, EDX = 0: the sound start with id 1
    CALL 0x004b9a00
    JMP marked
armed:                                       ; 0x4a5cd2
    MOV dword ptr ds:0x724728,0x1
marked:                                      ; 0x4a5cdc
    PUSH esi ; [esi+0x18],1 / [esi+0x1c],0   ; handled, no result
    CALL 0x00420290                          ; hands the record back
    POP ESI ; POP EBP / RET 0x4

So this row is the ESC key's share of the Cancel action: controls.md:144 says Cancel restores the copy, closes UI 0xb and
goes back to the menu with `FUN_0047e090(0, 1)`, and the three calls here are that pair plus a restore. The listing shows
the same three instructions in order at the address 0x4a5040, the Cancel button's own handler; only the sound is missing there.

The observations of a case: the hook events with each callee's arguments, the record block, the word at `DAT_0x724728`
read back, and EAX, EBP with ESP where `ret 4` leaves it. `FUN_00469d50` is hooked at its entry, so the tail call it makes
to `FUN_004694a0` does not run either; what this oracle covers is the row's own decisions and call sequence.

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
FUNC = 0x4A5C70
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
KEY_RESTORE = 0x469D50        # restores the key-config copy at 0x7a6b18 (controls.md:20), then tail-calls FUN_004694a0
UI_CLOSE = 0x455F20           # ECX an UI id, EDX plus one stack word
MENU_CALL = 0x47E090          # closes the UIs listed in 0x713058 and remembers those it closed (menu.md:19)
SOUND_START = 0x4B9A00        # ret 0xc: ECX an id, EDX plus three stack words
NOTIFY = 0x420290             # hands the record back

ARM_WORD = 0x724728           # controls.md:131: the re-arm state of Enter, Delete and Esc
REPEAT_BIT = 0x40000000       # bit 30 of lParam, controls.md:196

CLOSE_UI_ID = 0xB             # UI 0xb is the controls screen (controls.md:144)
CLOSE_EDX = 1                 # what EDX holds for that call
CLOSE_ARG = 0                 # the one stack word it pushes
MENU_ECX, MENU_EDX = 0, 1     # back to the menu (controls.md:144)
SOUND_ID = 1                  # what ECX holds for that call
ARM_ON_FIRST_PRESS = 1        # what ARM_WORD becomes when it was zero

HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C
REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block and arms the three inputs."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.gate = [], 0
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(KEY_RESTORE, self.on_key_restore, 0)
        self.machine.hook(UI_CLOSE, self.on_ui_close, 1)
        self.machine.hook(MENU_CALL, self.on_menu_call, 0)
        self.machine.hook(SOUND_START, self.on_sound_start, 3)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.gate & 0xFFFFFFFF

    def on_key_restore(self, e):
        self.events.append(("restore",))
        return SENTINEL & 0xFFFFFFFF

    def on_ui_close(self, e):
        mu = self.machine.mu
        self.events.append(("close", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def on_menu_call(self, e):
        mu = self.machine.mu
        self.events.append(("menu", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_sound_start(self, e):
        mu = self.machine.mu
        self.events.append(("sound", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    def run(self, case):
        """(gate, arm word, lParam, seed): preset the inputs, then call."""
        (gate, arm, lparam, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate = [], gate & 0xFFFFFFFF
        mu.mem_write(self.block, pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        machine.w32(self.rec + 0xC, lparam & 0xFFFFFFFF)
        machine.w32(ARM_WORD, arm & 0xFFFFFFFF)
        machine.call(FUNC, self.rec, regs={"ebp": SENTINEL}, limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "arm": machine.r32(ARM_WORD),
                "eax": mu.reg_read(UC_X86_REG_EAX), "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esp": mu.reg_read(UC_X86_REG_ESP)}


def gate_blocks(case, mutation=None):
    """Whether the function takes the unmarked exit: the leave flag read and non-zero."""
    if mutation == "leave_flag_not_called":
        return False                       # that call is not made, so its value gates nothing
    return (case[0] & 0xFFFFFFFF) != 0 and mutation != "leave_test_inverted"


def rearm(case, mutation=None):
    """Whether this call takes the branch that sets DAT_0x724728 and stops there."""
    if gate_blocks(case, mutation):
        return None                       # the leave flag's own exit
    matches = (case[1] & 0xFFFFFFFF) == 0
    if mutation == "arm_check_dropped":
        return False                      # the comparison gates nothing on that defect
    if mutation == "arm_test_inverted":
        return not matches
    return matches


def repeat_skips(case, mutation=None):
    """Whether the auto-repeat test skips the three calls on this press."""
    set_ = (case[2] & 0xFFFFFFFF) & REPEAT_BIT != 0
    if mutation == "repeat_bit_test_dropped":
        return False                       # the bit is read and then ignored
    if mutation == "repeat_bit_test_inverted":
        return not set_
    return set_


def pair_runs(case, mutation=None):
    """Whether this call reaches the restore, the two closings and the sound."""
    return rearm(case, mutation) is False and not repeat_skips(case, mutation)


def expected_events(case, mutation=None):
    """The hook events this function should emit, from the disassembly and the case only."""
    events = [("leave_flag",)]
    if rearm(case, mutation) is None:
        return tuple(events)                # the leave flag's own exit emits nothing further

    if pair_runs(case, mutation):
        action = [("restore",),
                  ("close", CLOSE_UI_ID if mutation != "ui_close_id_is_zero" else 0,
                   CLOSE_EDX if mutation != "ui_close_edx_is_zero" else 0, CLOSE_ARG)]
        if mutation == "order_puts_menu_first":
            action = [action[0], ("menu", MENU_ECX, MENU_EDX), action[1]]
        if mutation != "restore_skipped":
            events.extend([action[0]])
        if mutation != "ui_close_skipped":
            events.append(action[1])
        if mutation != "menu_skipped":
            events.append(("menu", MENU_ECX if mutation != "menu_args_swapped" else MENU_EDX,
                           MENU_EDX if mutation != "menu_args_swapped" else MENU_ECX))
        if mutation != "sound_not_called":
            events.append(("sound", 0 if mutation == "sound_id_is_zero" else SOUND_ID, 0, 0, 0, 0))
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return tuple(events)


def expected_arm(case, mutation=None):
    """What DAT_0x724728 holds after the call."""
    arm = case[1] & 0xFFFFFFFF
    if rearm(case, mutation) is not True:
        return arm                          # this branch writes nothing, so the word stays as it was
    if mutation == "arm_write_dropped":
        return SENTINEL & 0xFFFFFFFF
    if mutation == "arm_set_zero_on_first_press":
        return 0
    return ARM_ON_FIRST_PRESS & 0xFFFFFFFF


SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000


def sp_init_expected():
    """Where ret 4 over the frame and the argument leaves ESP."""
    return SP_INIT


def expect(rec, case, mutation=None):
    """What FUN_004a5c70 should leave behind, from the disassembly and the case only."""
    (gate, arm, lparam, seed) = case
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<I', block, GUARD + 0xC, lparam & 0xFFFFFFFF)   # the case sets that dword itself
    events = expected_events(case, mutation)

    if rearm(case, mutation) is None:
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                         SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return {"events": events, "block": bytes(block), "arm": expected_arm(case, mutation),
                "eax": rec, "ebp": SENTINEL, "esp": sp_init_expected()}

    struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD,
                     SENTINEL if mutation == "result_not_written" else result & 0xFFFFFFFF)
    return {"events": events, "block": bytes(block), "arm": expected_arm(case, mutation),
            "eax": SENTINEL & 0xFFFFFFFF, "ebp": 0 if mutation == "ebp_not_restored" else SENTINEL,
            "esp": sp_init_expected()}


OBSERVABLES = ("events", "block", "arm", "eax", "ebp", "esp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped",
             "arm_check_dropped", "arm_test_inverted", "arm_set_zero_on_first_press", "arm_write_dropped",
             "repeat_bit_test_dropped", "repeat_bit_test_inverted",
             "restore_skipped", "ui_close_skipped", "ui_close_id_is_zero", "ui_close_edx_is_zero",
             "menu_skipped", "menu_args_swapped", "order_puts_menu_first",
             "sound_not_called", "sound_id_is_zero", "handled_write_dropped", "result_stored_one",
             "result_not_written", "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """Both decisions crossed with the gate, plus a third word value and random lParam words."""
    rng = random.Random(seed)
    out = [(0, 0, 0, 0), (0, 1, 0, 1), (0, 0, REPEAT_BIT, 2), (0, 1, REPEAT_BIT, 3),
           (1, 0, 0, 4), (1, 1, REPEAT_BIT, 5), (0, SENTINEL, 0, 6), (0, SENTINEL, REPEAT_BIT, 7)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.choice([0, 1, rng.getrandbits(32)]),
                    rng.choice([0, REPEAT_BIT, rng.getrandbits(32) & ~REPEAT_BIT]), rng.getrandbits(8)))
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
            return f"case {number} gate={case[0]} arm={case[1]:#x} lparam={case[2]:#x}: " + "; ".join(problems)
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_esc_key_cancel_edit")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()