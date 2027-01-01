# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00473770 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python player_level_flag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00473770

`FUN_00473770` (`0x473770..0x4737a0`, 49 bytes) takes no argument and `ret`s
plainly.  It walks a chain of four callees and turns the last one's `AL` into 0
or 1:

    EAX = FUN_00463de0()            ; the client's player; a plain RET
    ECX = 0
    if EAX == 0 -> EAX = ECX (0); RET
    PUSH EAX; CALL FUN_00620bb0     ; RET 0x4, the player's level
    PUSH EAX; CALL FUN_0061a1b0     ; RET 0x4, a unit of that level
    ESI = EAX
    PUSH ESI; CALL FUN_0061dba0     ; RET 0x4, its answer dropped
    PUSH ESI; CALL FUN_0061dc20     ; RET 0x4, the level's flag byte in AL
    NEG AL                          ; CF = (the byte was not 0)
    POP ESI; SBB EAX,EAX; NEG EAX   ; EAX = CF, so 1 or 0
    RET

`SBB EAX,EAX` rebuilds `EAX` from the carry alone, so the upper 24 bits of the
flag answer do not reach the result: only `AL` is tested.  `ESI` survives the
two calls that take it because it is callee-saved and the hooks only set `EAX`.

The four callees are hooked, so their bodies stay out of a case and each one's
answer is scripted: the player pointer, the level, the unit, the value `FUN_0061
dba0` gives (dropped) and the flag word whose `AL` decides.  The observables of
a case are the hook events with the dwords each was handed, the returned EAX,
EIP and the ESP after the `ret`.  `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x473770
PLAYER_GET = 0x463DE0           # plain RET: the client's player
LEVEL_OF = 0x620BB0             # RET 0x4: the player's level
UNIT_OF = 0x61A1B0              # RET 0x4: a unit of that level
PREPARE = 0x61DBA0              # RET 0x4: its answer is dropped
FLAG_BYTE = 0x61DC20            # RET 0x4: the level's flag byte in AL
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4         # no stack argument: only the return address
KEYS = ("events", "returned", "esp")


class Rig:
    """One emulator with the five callees hooked; each case scripts the five
    answers the chain reads."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.script = {}
        self.machine.hook(PLAYER_GET, self.step("player", False), 0)
        self.machine.hook(LEVEL_OF, self.step("level"), 1)
        self.machine.hook(UNIT_OF, self.step("unit"), 1)
        self.machine.hook(PREPARE, self.step("prepare"), 1)
        self.machine.hook(FLAG_BYTE, self.step("flag"), 1)

    def step(self, name, takes=True):
        """A hook that records the call with the dword it was handed and answers
        with the scripted value."""
        def run(machine):
            self.events.append((name, machine.arg(0)) if takes else (name,))
            return self.script[name]
        return run

    def run(self, case):
        """Call FUN_00473770 with the case's scripted answers; return what it did."""
        machine = self.machine
        self.events = []
        self.script = dict(zip(("player", "level", "unit", "prepare", "flag"), case))
        machine.call(FUNC, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_cases():
    """(player, level, unit, the prepare answer, the flag word): the null player,
    and flag words that put the byte and the upper bits on either side."""
    return [
        (0, 0x11111111, 0x22222222, 0x33333333, 0x44444444),   # no player: 0
        (0x0000ABCD, 0, 0, 0, 0x00000000),                     # the byte is 0
        (0x0000ABCD, 0, 0, 0, 0x00000001),                     # 1
        (0x0000ABCD, 0, 0, 0, 0x000000FF),                     # AL set, above clear
        (0x0000ABCD, 0, 0, 0, 0x0000FF00),                     # AL clear, above set
        (0x0000ABCD, 0, 0, 0, 0x80000000),                     # AL clear
        (0x0000ABCD, 0, 0, 0, 0x00000100),                     # AL clear
        (0x0000ABCD, 0, 0, 0, 0x7FFFFFFF),                     # AL = 0xff
        (0x0000ABCD, 0, 0, 0, 0xFFFFFFFE),                     # AL = 0xfe
        (0xFFFFFFFF, 0xFFFFFFFF, 0, 0, 0x00000002),
    ]


def random_case(rng):
    player = rng.choice([0, 0, rng.randrange(1, 1 << 32)])
    flag = rng.choice([0, 1, 0x100, 0xFF00, 0x8000_0000, rng.randrange(0, 1 << 32)])
    return (player, rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
            rng.randrange(0, 1 << 32), flag)


def model(case, mutation=None):
    """What FUN_00473770 should do, from the disassembly only."""
    player, level, unit, prepare, flag = case
    if player == 0 and mutation != "null_player_runs_the_chain":
        one = mutation == "null_path_returns_one"
        return {"events": (("player",),), "returned": 1 if one else 0,
                "esp": ENTRY_ESP + 4}
    handed = {"level": player, "unit": level, "prepare": unit, "flag": unit}
    if mutation == "level_gets_zero":
        handed["level"] = 0                                   # bug: the player lost
    elif mutation == "flag_gets_the_level":
        handed["flag"] = level                                 # bug: the wrong link
    order = ("level", "unit", "prepare", "flag")
    if mutation == "order_swapped":
        order = ("level", "unit", "flag", "prepare")
    if mutation == "chain_skips_prepare":
        order = tuple(name for name in order if name != "prepare")
    events = (("player",),) + tuple((name, handed[name]) for name in order)
    byte = flag & 0xFF
    if mutation == "result_is_the_byte":
        returned = byte                                        # bug: the byte itself
    elif mutation == "result_never_one":
        returned = 0                                            # bug: always 0
    elif mutation == "byte_test_is_upper_bits":
        returned = 1 if flag & 0xFFFF_FF00 else 0                # bug: the wrong half
    elif mutation == "prepare_answer_used":
        returned = 1 if prepare & 0xFF else 0                    # bug: the dropped value
    else:
        returned = 1 if byte else 0
    return {"events": events, "returned": returned, "esp": ENTRY_ESP + 4}


MUTATIONS = (
    "null_player_runs_the_chain", "null_path_returns_one", "chain_skips_prepare",
    "order_swapped", "level_gets_zero", "flag_gets_the_level",
    "result_is_the_byte", "result_never_one", "byte_test_is_upper_bits",
    "prepare_answer_used",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"(player_level_flag)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()