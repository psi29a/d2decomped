# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x44aa50 one-byte MCP 0x12 send of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_send_packet_12.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044aa50

`FUN_0044aa50` (0x44aa50..0x44aa76, plain `RET`, the incoming ECX never read past one push) publishes a zero
and sends the realm's MCP 0x12 packet — the opcode of chatdlg.md's message of the day — with no payload. The
sibling `FUN_0044aa10` (bnet-send-request-ladder-data.md) shows the same shape for the 0x11 request. Measured
at the disassembly:

    PUSH ECX / PUSH 0 / CALL FUN_00449bf0     ; publish_arg_79929c takes the top word (the 0):
                                              ; [0x79929c] = 0, RET 4; the pushed ECX is filler below it
    MOV ECX, [0x798fb4]                       ; the realm connection, per mcp-connect.md
    PUSH 1 / LEA EAX,[EBP-1] / PUSH EAX / PUSH ECX
    MOV byte ptr [EBP-1], 0x12                ; a one-byte packet: opcode 0x12 only
    CALL FUN_006bc8a0(conn, &byte, 1)         ; the MCP send; its status is never read here
    MOV ESP, EBP / POP EBP / RET              ; EAX carries the send's status out

The one caller is `FUN_00441b70`; d2d has no counterpart (its Battle.net client is out of scope for now).

## The oracle

Both callees are hooked. The publish hook performs the real store to 0x79929c so the case can read that
global back; the send hook logs the context, reads the payload bytes off the stack and answers with a planted
status, so no socket is touched. A distinct value sits at 0x798fb8 to catch a context read from the wrong
word. What is observed is the returned word, the ordered event log and the published global after the call.
Named cases cover a planted status passing back, a zero context, an arbitrary incoming ECX changing nothing;
random builds vary all of it. `--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x44AA50
PUBLISH = 0x449BF0                   # publish_arg_79929c: [0x79929c] = the top stack word, RET 4
SEND = 0x6BC8A0                      # the MCP send of bnet-send-request-ladder-data.md: conn, buf, len
CTX_GLOBAL = 0x798FB4                # the realm connection; 0x798fb8 holds a distinct value on purpose
PUBLISHED_GLOBAL = 0x79929C
SENTINEL = 0xC0FFEE11                # what 0x79929c holds before each call unless publish runs
CALL_LIMIT = 20000
NAME = "bnet_send_packet_12"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events, the answer and the published global as the disassembly says."""
    events = []
    publish_arg = spec["ecx"] & 0xFFFFFFFF if claim == "publish_arg_is_ecx" else 0
    opcode = 0x13 if claim == "wrong_opcode" else 0x12
    length = 2 if claim == "packet_len_two" else 1
    payload = bytes([opcode] + [0x7B] * (length - 1))
    publish = ("publish", wrap(publish_arg))
    ctx_value = 0x0BADC0DE if claim == "ctx_plus_4" else spec["ctx"] & 0xFFFFFFFF
    send = ("send", wrap(ctx_value), payload, length)
    ordered = [send, publish] if claim == "send_before_publish" else [publish, send]
    events.extend(ordered if claim != "skip_publish_arg" else [entry for entry in ordered
                                                               if entry != publish])
    published = SENTINEL if claim == "skip_publish_arg" else wrap(publish_arg)
    answer = 0 if claim == "wrong_return_val" else spec["send_ret"]
    return events, wrap(answer), published


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"ctx": 0, "send_ret": 0}

        def on_publish(current):
            """publish_arg_79929c: the word logged and stored to 0x79929c, as the real one does."""
            value = wrap(current.arg(0))
            self.events.append(("publish", value))
            current.mu.mem_write(PUBLISHED_GLOBAL, (value & 0xFFFFFFFF).to_bytes(4, "little"))
            return value & 0xFFFFFFFF

        def on_send(current):
            """the MCP send: context, payload and length logged, the planted status answered."""
            self.events.append(("send", wrap(current.arg(0)),
                                bytes(current.mu.mem_read(current.arg(1), max(current.arg(2), 0))),
                                wrap(current.arg(2))))
            return box["send_ret"]

        machine.hook(PUBLISH, on_publish, 1)      # RET 4: one word to pop
        machine.hook(SEND, on_send, 3)            # the real callee pops its three words
        self.box = box

    def run(self, spec):
        """One call with the globals planted; read the published global back."""
        machine = self.machine
        self.box["ctx"] = spec["ctx"] & 0xFFFFFFFF
        self.box["send_ret"] = spec["send_ret"] & 0xFFFFFFFF
        machine.w32(CTX_GLOBAL, spec["ctx"] & 0xFFFFFFFF)
        machine.w32(CTX_GLOBAL + 4, 0x0BADC0DE)
        machine.w32(PUBLISHED_GLOBAL, SENTINEL)
        self.events = []
        answer = machine.call(FUNC, ecx=spec["ecx"], limit=CALL_LIMIT)
        published = wrap(int.from_bytes(machine.mu.mem_read(PUBLISHED_GLOBAL, 4), "little"))
        return self.events, wrap(answer), published


def prepare(spec):
    """The shared fields."""
    spec.setdefault("ctx", 0x11223344)
    spec.setdefault("ecx", 0x55)
    spec.setdefault("send_ret", 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"ctx": rng.choice((0, rng.getrandbits(32), rng.randrange(0x80000000, 0x100000000))),
                    "ecx": rng.getrandbits(32),
                    "send_ret": rng.choice((-1, 0, 1, rng.getrandbits(32)))})
    model(spec)
    return spec


NAMED_CASES = (
    ("the send's status passes back in EAX", {"send_ret": -1}),
    ("a zero context still sends", {"ctx": 0, "send_ret": 7}),
    ("an arbitrary incoming ECX changes nothing", {"ecx": 0xDEADBEEF, "send_ret": 3}),
)

CLAIMS = ("skip_publish_arg", "publish_arg_is_ecx", "wrong_opcode", "packet_len_two",
          "ctx_plus_4", "send_before_publish", "wrong_return_val")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted[:3]:
        return
    names = ("the event log", "the answer", "the published global")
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