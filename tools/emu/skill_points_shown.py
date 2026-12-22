# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004AA900 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_points_shown.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004AA900

`FUN_004AA900` (`skill_points_shown`, names.tsv) is 32 bytes and takes no
argument:

    CALL 0x463dd0            ; the client's own player (names.tsv:707)
    TEST EAX,EAX
    JZ   0x4aa91a            ; no player -> DAT_007c0c3c
    PUSH 0x36
    PUSH EAX
    CALL 0x639df0            ; that unit in state 0x36
    TEST EAX,EAX
    MOV  EAX,1               ; set on the way out of the test either way
    JNZ  0x4aa91f
    MOV  EAX,[0x7c0c3c]      ; DAT_007c0c3c when there is no player or no state
    RET

So the answer is 1 while the client's own player is in state 0x36, and the dword
at `DAT_007c0c3c` otherwise, that is with no player as well.  The state test is
called only when there is a player; `MOV EAX,1` runs before the `JNZ`, which is
why the state test's own answer never reaches EAX on its own.

Its one call site (`XrefsTo`, 2026-12-21) is `FUN_004ABC30` at 0x4abebb: a
nonzero answer skips the send, and a zero one sends C→S 0x3b — d2d's
`opcode::kSkillPoint`, `components/game/protocol.hpp:245` — with the skill in EDX
and then stores 0 in `DAT_007c0c3c` (0x4abecf).  A second reading of the same
three facts sits inline in `FUN_004AC200` at 0x4ac271..0x4ac295.

Both callees are hooked and their arguments recorded, so a case also shows which
functions ran, in which order, and with what: the player pointer the state test
is given and the constant 0x36 beside it.  `DAT_007c0c3c` is written per case and
read back after the call, since the function reads it but does not change it.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  `d2d` has no counterpart of this function; its caller's port
is `apps/d2d/session/update.cpp`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AA900
CLIENT_PLAYER = 0x463DD0      # the client's own player, [0x7a6a70]
STATE_TEST = 0x639DF0         # a unit in a state; two stack arguments
STATE_ID = 0x36               # PUSH 0x36 before the call
PENDING = 0x7C0C3C            # DAT_007c0c3c, the answer when there is no state
CALL_LIMIT = 10000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
PLAYER_ONE = 0x600000          # a player pointer this harness makes up
PLAYER_TWO = 0x61A400


class Rig:
    """One emulator with both callees hooked; every case sets its own answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.player = 0
        self.state_answer = 0
        self.calls = []
        self.machine.hook(CLIENT_PLAYER, self.client_player, 0)
        self.machine.hook(STATE_TEST, self.state_test, 2)

    def client_player(self, machine):
        self.calls.append(("player",))
        return self.player

    def state_test(self, machine):
        self.calls.append(("state", machine.arg(0), machine.arg(1)))
        return self.state_answer

    def run(self, player, state_answer, pending):
        """Call FUN_004AA900 and report its answer, the calls it made, the field
        it reads and the ESP its `ret` leaves behind."""
        machine = self.machine
        self.calls.clear()
        self.player, self.state_answer = player, state_answer
        machine.w32(PENDING, pending & 0xFFFFFFFF)
        returned = machine.call(FUNC, limit=CALL_LIMIT)
        return {
            "returned": returned,
            "calls": tuple(self.calls),
            "pending": machine.r32(PENDING),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(player, the state test's answer, DAT_007c0c3c).  Both sides of each test
    — a player or none, the state set or clear — and field values whose two
    halves differ, so a read of one byte or one word is observable."""
    return [
        (0, 0, 0),                                  # no player, nothing pending
        (0, 1, 0x0000ABCD),                         # no player, field set: the answer
        (PLAYER_ONE, 0, 0),                          # a player out of state 0x36
        (PLAYER_ONE, 1, 0),                          # in state 0x36: the answer is 1
        (PLAYER_TWO, 0, 0x12345678),                 # out of it with the field set
        (PLAYER_TWO, 0x10000, 0x12345678),           # a nonzero answer with an empty low word
        (PLAYER_ONE, 0xFFFFFFFF, 0x80000000),        # its top bit set
        (PLAYER_TWO, 0x80000000, 1),                 # the field is already 1
        (PLAYER_ONE, 2, 0xFFFFFFFE),                 # any other nonzero answer
    ]


def random_case(rng):
    player = rng.choice([0, PLAYER_ONE, PLAYER_TWO, rng.randrange(0x400000, 0x7A0000) | 1])
    state_answer = rng.choice([0, 1, 2, 0x10000, 0x10001, 0x80000000,
                               0xFFFFFFFF, rng.getrandbits(32)]) & 0xFFFFFFFF
    pending = rng.choice([0, 1, 0xABCD, 0x12345678, 0x80000000,
                          0xFFFFFFFE, rng.getrandbits(32)]) & 0xFFFFFFFF
    return (player, state_answer, pending)


def model(case, mutation=None):
    """What FUN_004AA900 should do, from the disassembly only."""
    player, state_answer, pending = case
    field = pending
    if mutation == "no_player_returns_zero":
        field = 0
    elif mutation == "pending_plus_one":
        field = pending + 1
    elif mutation == "pending_low_byte":
        field = pending & 0xFF

    calls = [("player",)]
    asked = player != 0 or mutation == "no_player_still_asks_state"
    if asked:
        state_id = {("state_constant_0x35"): 0x35, ("state_constant_0x37"): 0x37}.get(mutation, STATE_ID)
        calls.append(("state", 0 if mutation == "state_test_passed_zero" else player, state_id))

    in_state = (state_answer & 0xFFFF) != 0 if mutation == "state_result_low_word" \
        else state_answer != 0
    if not asked or mutation == "no_state_call":
        answer = field
    elif mutation == "state_set_returns_pending":         # the two answers exchanged
        answer = field if in_state else 1
    else:
        answer = 1 if in_state else field
    if mutation == "always_one":
        answer = 1
    elif mutation == "always_pending":
        answer = pending

    return {"returned": answer & 0xFFFFFFFF, "calls": tuple(calls), "pending": pending,
            "esp": SP_TOP + 4 if mutation == "ret_cleans_four" else SP_TOP}


MUTATIONS = (
    "no_player_returns_zero", "state_set_returns_pending", "always_one",
    "always_pending", "state_constant_0x35", "state_constant_0x37",
    "state_test_passed_zero", "no_state_call", "no_player_still_asks_state",
    "pending_low_byte", "pending_plus_one", "state_result_low_word",
    "ret_cleans_four",
)

KEYS = ("returned", "calls", "pending", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()