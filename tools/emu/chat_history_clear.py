# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x43f4d0 chat history clear of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python chat_history_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0043f4d0

`FUN_0043f4d0` (0x43f4d0..0x43f505, plain `RET`, no arguments) empties the ten chat history lines and their
bookkeeping. chatdlg.md:327 read it minus one store; measured at the disassembly in full:

    EAX = 0x77b1d8                       ; the first of the ten 0x100-byte lines (chatdlg.md's history)
    loop: byte ptr [EAX] = 0             ; only each line's first byte — the rest survives
          EAX += 0x100 / CMP EAX, 0x77bbd8 / JL loop    ; ten stores, the stop address itself untouched
    dword ptr [0x70cd74] = -1            ; DAT_0070cd74, the line Tab last used (chatdlg.md:102)
    dword ptr [0x77bd50] = 0             ; DAT_0077bd50, the history count — chatdlg.md's row missed this one
    RET                                  ; EAX carries the stop address out

The caller is `FUN_00441b70` at 0x441db2; d2d cites no line for it.

## The oracle

Nothing is hooked: the body writes game.exe's own data segment, so each case plants a sentinel window around
the lines and the two bookkeeping dwords at chosen pre-call values, runs the call once and reads the window,
the dwords and the returned word back. What separates the sentinels from the cleared bytes is what shows a
store landing off the stride or one store too many. Named cases plant three sentinel flavours with non-zero
bookkeeping; random builds vary the flavour and the pre-call values. `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x43F4D0
LINES = 0x77B1D8                   # the ten history lines, one byte each cleared per line
STOP = 0x77BBD8                    # the loop's exclusive bound: that very byte survives
CURSOR_GLOBAL = 0x70CD74           # DAT_0070cd74, the Tab line cursor
COUNT_GLOBAL = 0x77BD50            # DAT_0077bd50, the history count
WINDOW_BASE = LINES - 0x10         # a margin before the first line so an early store shows
WINDOW_SIZE = (STOP + 0x20) - WINDOW_BASE
CALL_LIMIT = 20000
NAME = "chat_history_clear"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def sentinel(flavor, index):
    """The planted byte at a window position: flavour and position both matter."""
    return (flavor * 31 + index * 17 + 5) & 0xFF


def model(spec, claim=None):
    """The window bytes and the two dwords as the disassembly says."""
    window = bytearray(spec["window"])
    start = LINES + 4 if claim == "start_offset_wrong" else LINES
    step = 0x104 if claim == "stride_wrong" else 0x100
    inclusive = claim == "loop_bound_inclusive"
    address = start
    while address <= STOP if inclusive else address < STOP:
        window[address - WINDOW_BASE] = 0
        address += step
    cursor = spec["cursor"] if claim == "cursor_left_alone" else \
        (0 if claim == "cursor_set_to_zero" else wrap(-1))
    count = spec["count"] if claim == "count_left_alone" else 0
    answer = 0 if claim == "answer_clobbered" else STOP
    return bytes(window), wrap(cursor), wrap(count), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine

    def place(self, spec):
        """Plant the sentinel window and the bookkeeping dwords."""
        machine = self.machine
        window = bytearray(sentinel(spec["flavor"], index) for index in range(WINDOW_SIZE))
        spec["window"] = bytes(window)
        machine.mu.mem_write(WINDOW_BASE, bytes(window))
        machine.w32(CURSOR_GLOBAL, spec["cursor"] & 0xFFFFFFFF)
        machine.w32(COUNT_GLOBAL, spec["count"] & 0xFFFFFFFF)

    def run(self, spec):
        """One call; read the window and the dwords back."""
        machine = self.machine
        answer = machine.call(FUNC, limit=CALL_LIMIT)
        window = bytes(machine.mu.mem_read(WINDOW_BASE, WINDOW_SIZE))
        return (window, wrap(int.from_bytes(machine.mu.mem_read(CURSOR_GLOBAL, 4), "little")),
                wrap(int.from_bytes(machine.mu.mem_read(COUNT_GLOBAL, 4), "little")), wrap(answer))


def prepare(spec):
    """The shared fields."""
    spec.setdefault("flavor", 0)
    spec.setdefault("cursor", -1)
    spec.setdefault("count", 10)
    return spec


def build(rig, seed):
    """A case with random pre-call values; the body's stores are constants."""
    rng = random.Random(seed)
    spec = prepare({"flavor": rng.randrange(0, 256),
                    "cursor": rng.choice((-1, 0, rng.getrandbits(32))),
                    "count": rng.choice((0, 1, 10, rng.getrandbits(32)))})
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("the ten lines lose one byte each and the bookkeeping resets", {"flavor": 7, "cursor": 3, "count": 9}),
    ("a zeroed history still answers with the stop address", {"flavor": 0, "cursor": 0, "count": 0}),
    ("the bytes between the line starts survive", {"flavor": 201, "cursor": -7, "count": 255}),
)

CLAIMS = ("loop_bound_inclusive", "start_offset_wrong", "stride_wrong", "cursor_left_alone",
          "cursor_set_to_zero", "count_left_alone", "answer_clobbered")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the window", "the cursor dword", "the count dword", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs at this case: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()