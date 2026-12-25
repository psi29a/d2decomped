# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x52e440 per-client flush walk of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python game_flush_each_client.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0052e440

`FUN_0052e440` (0x52e440..0x52e468, plain `RET`, ECX the game) walks the game's client list and flushes it
once per client. net-join.md line 600 reads it; measured at the disassembly:

    EDI = ECX                          ; the game
    EAX = [EDI + 0x88]                 ; the first client
    TEST / JZ                          ; an empty list flushes nothing
    loop: ESI = [EAX + 0x4a8]          ; the next client, read before the call
          PUSH 1 / PUSH EDI            ; the game again — the client itself is not passed
          CALL FUN_0052e320(game, 1)   ; the flush; stdcall, RET 0x8
          EAX = ESI / JNZ loop         ; and its answer is overwritten by the walk anyway

So the call receives (game, 1) once per client on the list, the returned word is whatever the last `ESI` held
(0 at the terminator, and 0 from the empty-list path), and the planted blocks are only read: the body writes
nothing into them. Its caller is `FUN_005645e0` right after the frame send (net-join.md); d2d cites no line.

## The oracle

The single callee is hooked and answers with a planted status, so no socket state is touched. A case plants one
pattern-filled buffer holding the game at its start and up to four client slots on a fixed stride — each
client's next word at +0x4a8 as the walk reads it — with the head written into the game's +0x88; what is
observed is the returned word, the ordered event log and the whole buffer afterwards. Named cases cover an
empty list, one client, a three-client chain and distinct next words at the wrong offset to pin the stride;
random builds vary the count and the planted status. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x52E440
FLUSH = 0x52E320                   # the flush: stdcall (game, flag), RET 0x8 — two words to pop
GAME_SIZE = 0x90                   # the body reads the head at +0x88; the rest must survive
CLIENT_STRIDE = 0x4B0              # the next word sits at +0x4a8 inside each slot
NEXT_OFF = 0x4A8
HEAD_OFF = 0x88
CLIENT_BASE = 0x100                # the client slots start here, past a gap of pattern
PATTERN = 0xA5
CALL_LIMIT = 20000
NAME = "game_flush_each_client"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the buffer bytes as the disassembly says."""
    block = bytearray(spec["block"])
    base = spec["base"]

    def at(offset, size=4):
        return int.from_bytes(block[offset:offset + size], "little")

    head_off = HEAD_OFF - 4 if claim == "head_offset_wrong" else HEAD_OFF
    next_off = NEXT_OFF - 8 if claim == "next_offset_wrong" else NEXT_OFF
    flag = 0 if claim == "flag_zero" else 1
    events = []
    cursor = at(head_off)
    if cursor or claim == "empty_list_flushes":
        passed = "client" if claim == "client_passed" else "game"
        visits = 0
        while True:
            argument = cursor if passed == "client" else base
            events.append(("flush", wrap(argument), wrap(flag)))
            visits += 1
            nxt = at(CLIENT_BASE + (cursor - base - CLIENT_BASE) + next_off \
                     if cursor >= base + CLIENT_BASE else next_off)
            if claim == "first_client_only" and visits == 1:
                break
            if not nxt:
                break
            cursor = nxt
    answer = spec["status"] if claim == "status_passes_through" else 0
    return events, bytes(block), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"status": 0}

        def on_flush(current):
            """the flush: its two words logged and the planted status answered."""
            self.events.append(("flush", wrap(current.arg(0)), wrap(current.arg(1))))
            return box["status"]

        machine.hook(FLUSH, on_flush, 2)       # the real callee's RET 0x8
        self.box = box

    def place(self, spec):
        """Plant one buffer with the game at its start and the client chain inside it."""
        machine = self.machine
        count = spec["clients"]
        base = machine.alloc(CLIENT_BASE + count * CLIENT_STRIDE + 0x40)
        block = bytearray(PATTERN for _ in range(CLIENT_BASE + count * CLIENT_STRIDE + 0x40))
        head = base + CLIENT_BASE if count else 0
        for index in range(count):
            slot = base + CLIENT_BASE + index * CLIENT_STRIDE
            nxt = slot + CLIENT_STRIDE if index + 1 < count else 0
            block[slot - base + NEXT_OFF:slot - base + NEXT_OFF + 4] = nxt.to_bytes(4, "little")
        block[HEAD_OFF:HEAD_OFF + 4] = head.to_bytes(4, "little")
        machine.mu.mem_write(base, bytes(block))
        spec["base"] = base
        spec["block"] = bytes(block)

    def run(self, spec):
        """Call the body and read the buffer back."""
        machine = self.machine
        self.box["status"] = spec["status"] & 0xFFFFFFFF
        self.events = []
        answer = machine.call(FUNC, ecx=spec["base"], limit=CALL_LIMIT)
        size = CLIENT_BASE + spec["clients"] * CLIENT_STRIDE + 0x40
        return self.events, bytes(machine.mu.mem_read(spec["base"], size)), wrap(answer)


def prepare(spec):
    """The shared fields; place() resolves the real addresses."""
    spec.setdefault("clients", 1)
    spec.setdefault("status", 0)
    spec.setdefault("block", b"")
    spec.setdefault("base", 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"clients": rng.randrange(0, 5),
                    "status": rng.choice((-1, 0, 1, rng.getrandbits(32)))})
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("an empty list flushes nothing", {"clients": 0}),
    ("one client flushes once with the game and one", {"clients": 1, "status": -3}),
    ("a three-client chain flushes three times over the same game",
     {"clients": 3, "status": 2}),
)

CLAIMS = ("empty_list_flushes", "client_passed", "flag_zero", "next_offset_wrong", "head_offset_wrong",
          "first_client_only", "status_passes_through")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the buffer", "the answer")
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