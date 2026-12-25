# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4010d0 close of game.exe 1.14d's report file, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python crashy_report_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004010d0

`FUN_004010d0` (0x4010d0..0x4010f2, plain `RET`, thiscall) closes the report file and stores the object's
vtable word. Measured at the disassembly:

    ESI = ECX                          ; the object
    EAX = [ESI + 4]                    ; the file handle
    TEST EAX, EAX
    [ESI] = 0x6ff984                   ; the vtable word, stored whatever the handle is
    JZ                                  ; only a zero handle skips the close
    PUSH EAX / CALL fclose (0x681fdc)  ; its status stays in EAX; nothing here reads it
    ADD ESP, 4 / [ESI + 4] = 0         ; the handle clears and EAX carries the status out

The guard is a zero test: a high-bit handle such as -512 still closes. `FUN_00401070` installs the same
vtable word when it initialises the object, and the scalar deleting destructor `FUN_00401090`
(crashy::Report's, per crash-report.md) does this close plus an optional operator delete. The four callers
are `FUN_004082e0`, `FUN_00408660`, `FUN_006c9bf0` and `FUN_006c9c30`; d2d's crash reports are Sentry's, so
no d2d code ports this body (replaced.tsv keeps the row).

## The oracle

The single callee, fclose (`FUN_00681fdc`, the same import character-save-read.md reads), is hooked and
answers with a planted status, so no file or CRT state is touched. A case plants one 0x20-byte object behind
a pattern fill with an arbitrary word at +0 and a chosen handle at +4; what is observed is the returned word,
the ordered event log of every fclose call and the whole object afterwards. Named cases cover an open handle,
a closed object, a high-bit handle, a nonzero status passing back out, and a second call finding the handle
cleared; random builds vary all of it. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

FUNC = 0x4010D0
FCLOSE = 0x681FDC                # fclose, the body's only callee
VTABLE = 0x6FF984                # the word both FUN_00401070 and this body store
OBJ_SIZE = 0x20                  # more than the eight bytes the body touches; the rest must survive
PATTERN = 0xA5
CALL_LIMIT = 100000
NAME = "crashy_report_close"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the object bytes as the disassembly says, for one or two calls."""
    block = bytearray(spec["block"])
    events = []
    answer = 0
    for _call in range(spec.get("calls", 1)):
        handle_word = int.from_bytes(block[4:8], "little")
        if claim != "vtable_store_skipped_when_closed" or handle_word:
            stored = 0x6FF980 if claim == "vtable_value_wrong" else VTABLE
            block[0:4] = stored.to_bytes(4, "little")
        if handle_word or claim == "closed_handle_still_closed":
            argument = int.from_bytes(block[4:8], "little")
            if claim == "pushes_the_object":
                argument = spec["object"]
            repeats = 2 if claim == "double_close" else 1
            for _repeat in range(repeats):
                events.append(("fclose", wrap(argument)))
            answer = spec["status"]
            if claim != "handle_never_cleared":
                block[4:8] = (0).to_bytes(4, "little")
        else:
            answer = handle_word
    if claim == "status_clobbered" and events:
        answer = 0
    return events, bytes(block), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        status_box = [0]

        def on_fclose(current):
            """fclose: the stream word recorded and the planted status answered."""
            self.events.append(("fclose", wrap(current.arg(0))))
            return status_box[0]

        machine.hook(FCLOSE, on_fclose, 0)
        self.status_box = status_box

    def place(self, spec):
        """Plant the object behind its pattern fill."""
        machine = self.machine
        base = machine.alloc(OBJ_SIZE)
        machine.mu.mem_write(base, bytes(spec["block"]))
        spec["object"] = base
        spec["block_base"] = base

    def run(self, spec):
        """Call the body as many times as the case asks and read the object back."""
        machine = self.machine
        self.status_box[0] = spec["status"]
        self.events = []
        answer = 0
        for _call in range(spec.get("calls", 1)):
            answer = machine.call(FUNC, ecx=spec["object"], limit=CALL_LIMIT)
        return self.events, bytes(machine.mu.mem_read(spec["block_base"], OBJ_SIZE)), wrap(answer)


def prepare(spec):
    """The shared fields; place() gives the block a real address."""
    spec.setdefault("calls", 1)
    spec.setdefault("status", 0)
    spec.setdefault("handle", 0)
    spec.setdefault("block", bytes(PATTERN for _ in range(OBJ_SIZE)))
    block = bytearray(spec["block"])
    struct.pack_into("<I", block, 4, spec["handle"] & 0xFFFFFFFF)
    spec["block"] = bytes(block)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    handle = rng.choice((0, 0, rng.randrange(1, 0x400), rng.randrange(0x80000000, 0x100000000)))
    spec = prepare({"handle": handle,
                    "status": rng.choice((-1, 0, 1, 0x12345678, rng.randrange(-0x80000000, 0x100000000))),
                    "calls": rng.choice((1, 1, 1, 2))})
    model(spec)
    return spec


NAMED_CASES = (
    ("an open handle goes to fclose and clears", {"handle": 0x200, "status": 0}),
    ("a closed object stores the vtable and calls nothing", {"handle": 0, "status": -1}),
    ("a high-bit handle still closes", {"handle": 0xFFFFFE00, "status": 0}),
    ("the callee's status passes back in EAX", {"handle": 0x40, "status": -1}),
    ("a second call finds the handle cleared", {"handle": 0x80, "status": 0, "calls": 2}),
)

CLAIMS = ("vtable_store_skipped_when_closed", "vtable_value_wrong", "closed_handle_still_closed",
          "double_close", "pushes_the_object", "handle_never_cleared", "status_clobbered")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the object block", "the answer")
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