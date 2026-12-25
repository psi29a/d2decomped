# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fa520 mode handoff of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python driver_mode_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004FA520

`FUN_004fa520` (0x4fa520..0x4fa54b, `RET 0x10`, four stack words w0..w3), measured at the disassembly:

    [0x7d5590] = w1                        ; the mode word goes to its global first
    PUSH w3 / CALL FUN_005fe280            ; one word through a setter that RET 0x4 (its answer unused)
    PUSH w2 / PUSH w1 / PUSH 0x4f9a80 / PUSH w0
    CALL renderer_start                    ; FUN_004f52e0, RET 0x10: (instance, window procedure, mode,
                                           ; windowed) per video-drivers.md "Picking one"
    POP ESI / POP EBP / RET 0x10           ; its answer is the function's answer

video-drivers.md line 66 reads it ("hands the mode to FUN_004f52e0 (instance, the window procedure
FUN_004f9a80, mode, windowed)"); its caller per game-calls.tsv is `FUN_00405c30`, the mode picker.
d2d cites no line.

## The oracle

Both callees are hooked: the setter logs its word and answers a planted status the wrapper drops, and
`renderer_start` logs its four words and answers a second planted status that becomes the function's
answer; nothing else in game.exe state is touched except the global at 0x7d5590, read back after each run.
Named cases cover a plain forward and a zero fourth word; random builds vary every word and both statuses.
`--mutation-check` plants one defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x4FA520
SETTER = 0x5FE280                       # one stack word, RET 0x4
RENDERER_START = 0x4F52E0               # renderer_start: four words, RET 0x10
WIN_PROC = 0x4F9A80                     # the window procedure the wrapper pushes
MODE_GLOBAL = 0x7D5590                  # w1 lands here before anything else
SENTINEL = 0x5A5ABCDA                   # planted in the global before each run, to show the store
CALL_LIMIT = 20000
NAME = "driver_mode_forward"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, global or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events, the global and the answer as the disassembly says."""
    w0, w1, w2, w3 = spec["w0"], spec["w1"], spec["w2"], spec["w3"]

    if claim == "mode_windowed_swapped":
        mode_word, windowed_word = wrap(w2), wrap(w1)
    else:
        mode_word, windowed_word = wrap(w1), wrap(w2)
    proc = 0x4F9A84 if claim == "winproc_wrong" else WIN_PROC

    start = ("renderer_start", wrap(w0), wrap(proc), mode_word, windowed_word)
    setter = ("setter", wrap(w3))
    events = [start, setter] if claim == "setter_after_renderer" else [setter, start]
    if claim == "setter_skipped_on_zero" and w3 == 0:
        events = [start]

    if claim == "global_store_skipped":
        global_value = SENTINEL
    elif claim == "global_store_wrong_value":
        global_value = (w1 + 4) & 0xFFFFFFFF
    else:
        global_value = w1
    answer = spec["setter_status"] if claim == "answer_is_setter_status" else spec["status"]
    return events, wrap(global_value), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"status": 0, "setter_status": 0}

        def on_setter(e):
            """the setter: its word logged; the planted answer is dropped by the wrapper."""
            self.events.append(("setter", wrap(e.arg(0))))
            return box["setter_status"]

        def on_renderer_start(e):
            """renderer_start: its four words logged; the planted status becomes the answer."""
            args = [e.arg(i) for i in range(4)]
            self.events.append(("renderer_start", *(wrap(a) for a in args)))
            return box["status"]

        machine.hook(SETTER, on_setter, 1)               # RET 0x4: one word popped
        machine.hook(RENDERER_START, on_renderer_start, 4)   # RET 0x10: four words popped
        self.box = box

    def run(self, spec):
        """Call the wrapper and read the mode global back."""
        self.box["status"] = spec["status"] & 0xFFFFFFFF
        self.box["setter_status"] = spec["setter_status"] & 0xFFFFFFFF
        self.machine.w32(MODE_GLOBAL, SENTINEL)
        self.events = []
        answer = self.machine.call(FUNC, spec["w0"], spec["w1"], spec["w2"], spec["w3"],
                                   limit=CALL_LIMIT)
        global_value = int.from_bytes(self.machine.mu.mem_read(MODE_GLOBAL, 4), "little")
        return self.events, wrap(global_value), wrap(answer)


def prepare(spec):
    """The shared fields."""
    for field in ("w0", "w1", "w2", "w3", "status", "setter_status"):
        spec.setdefault(field, 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)

    def pick():
        return rng.choice((0, 1, -1, rng.getrandbits(32)))

    spec = prepare({field: pick() for field in ("w0", "w1", "w2", "w3")})
    spec["status"] = rng.choice((-1, 0, 7, rng.getrandbits(32)))
    spec["setter_status"] = rng.choice((-2, 0, 5, rng.getrandbits(32)))
    model(spec)
    return spec


NAMED_CASES = (
    ("a plain forward stores the mode and hands it on",
     {"w0": 0x1000, "w1": 3, "w2": 0x2000, "w3": 4, "status": 7, "setter_status": -2}),
    ("a zero fourth word still reaches the setter",
     {"w0": 0x1000, "w1": 1, "w2": 0x2000, "w3": 0, "status": 2, "setter_status": 9}),
)


CLAIMS = ("global_store_skipped", "global_store_wrong_value", "setter_after_renderer",
          "setter_skipped_on_zero", "mode_windowed_swapped", "winproc_wrong",
          "answer_is_setter_status")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the mode global", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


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