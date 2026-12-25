# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x52cbe0 client-id lookup wrapper of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python client_id_not_found.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0052CBE0

`FUN_0052cbe0` (0x52cbe0..0x52cc0b, plain `RET`, no stack arguments), measured at the disassembly:

    [EBP-4] = [0x749de0] ^ EBP                ; the /GS cookie
    LEA EDX,[EBP-0x14]                        ; an out buffer in the frame
    CALL FUN_00538b70                         ; fastcall (ECX the client id, EDX the buffer)
    NEG EAX / SBB EAX,EAX                     ; the lookup's 0 or 1 becomes 0 or -1
    XOR ECX,EBP / NEG EAX                     ; the cookie restored; the second NEG makes it 0 or +1
    CALL FUN_00681a48                         ; __security_check_cookie: leaves EAX alone when equal
    MOV ESP,EBP / POP EBP / RET               ; so the answer is 1 when the id was not found

net-join.md line 589 reads it ("1 when FUN_00538b70 doesn't find the id (or the id table is off),
else 0"); its caller is `FUN_0053f100` for C->S 0x6e. `FUN_00538b70` answers 1 with the table at
0x8846d8 clear, else walks the bucket list and answers 0 when a node's word equals the id (a copy of
0x10 bytes from node+0xd goes to EDX on that path). d2d cites no line.

## The oracle

The lookup is hooked, logging ECX and EDX and answering a planted result; the real cookie check stays in
place, so a wrapper that corrupted ECX would leave the frame instead of returning. What is observed is the
event log and the answer: 1 for any nonzero planted result, 0 for zero. The out-buffer address is pinned
arithmetically (it is [EBP-0x14] of a deterministic frame). Named cases cover found, not found, a negative
lookup result with an id above one byte, and a zero id; random builds vary both. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x52CBE0
LOOKUP = 0x538B70                      # fastcall (ECX id, EDX out buffer); plain RET, no stack words
OUT_OFF = 0x14                         # the wrapper passes [EBP-0x14] as EDX
CALL_LIMIT = 20000
NAME = "client_id_not_found"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def frame_sp():
    """The ESP the wrapper starts from: machine.call pushes only its return address."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def model(spec, claim=None):
    """The event and the answer as the disassembly says."""
    rid = spec["id"]
    result = spec["result"]

    if claim == "null_id_skips_lookup" and rid == 0:
        return [], wrap(0)

    off = 0x10 if claim == "output_offset_wrong" else OUT_OFF
    edx = 0 if claim == "output_pointer_missing" else wrap(frame_sp() - 4 - off)
    passed = (rid & 0xFF) if claim == "id_clipped" else rid
    events = [("lookup", wrap(passed), edx)]

    if claim == "result_passes_through":
        answer = result
    elif claim == "found_inverted":
        answer = 1 if result == 0 else 0
    elif claim == "second_neg_missing":
        answer = wrap(-1) if result != 0 else 0
    else:
        answer = 0 if result == 0 else 1
    return events, wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"result": 0}

        def on_lookup(e):
            """the lookup: ECX and EDX logged, the planted result answered."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("lookup", wrap(ecx), wrap(edx)))
            return box["result"]

        machine.hook(LOOKUP, on_lookup, 0)       # plain RET: nothing to pop
        self.box = box

    def run(self, spec):
        """Call the wrapper and read back what it observed."""
        self.box["result"] = spec["result"] & 0xFFFFFFFF
        self.events = []
        answer = self.machine.call(FUNC, ecx=spec["id"], limit=CALL_LIMIT)
        return self.events, wrap(answer)


def prepare(spec):
    """The shared fields."""
    spec.setdefault("id", 0)
    spec.setdefault("result", 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"id": rng.choice((0, 1, rng.getrandbits(8), rng.getrandbits(32))),
                    "result": rng.choice((0, 1, -5, rng.getrandbits(32)))})
    model(spec)
    return spec


NAMED_CASES = (
    ("a found lookup answers zero", {"id": 7, "result": 0}),
    ("a missing lookup answers one", {"id": 7, "result": 1}),
    ("a negative lookup answer still answers one", {"id": 0x1234, "result": -5}),
    ("a zero id still looks the table up", {"id": 0, "result": 1}),
)


CLAIMS = ("result_passes_through", "found_inverted", "second_neg_missing", "id_clipped",
          "output_offset_wrong", "output_pointer_missing", "null_id_skips_lookup")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the answer")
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