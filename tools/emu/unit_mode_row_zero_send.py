# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x54da10 row-zero unit mode send of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python unit_mode_row_zero_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0054DA10

`FUN_0054da10` (0x54da10..0x54da4e, two stack words at [EBP+8] and [EBP+0xc], `EDX` a unit,
`RET 0x8`), measured at the disassembly:

    EAX = [EBP+0xc] / PUSH ESI / PUSH EDI / EDI = [EBP+8] / ESI = EDX
    PUSH EAX / PUSH EDI / CALL 0x548350              ; unit_mode_send_still (RET 0x8)
    PUSH 0 / PUSH EDI / CALL 0x537860                ; client_player_unit(client, 0) (RET 0x8)
    CMP ESI,EAX / JNZ done                           ; not the client's own player: stop here
    PUSH 0 / PUSH 0xaf / PUSH ESI / CALL 0x625480    ; unit_stat_value(unit, 0xaf, 0) (RET 0xc)
    PUSH ESI / PUSH EAX / MOV EDX,0xaf / MOV ECX,ESI / CALL 0x548520   ; scmd_stat_update (ret 8)
    done: POP EDI / POP ESI / POP EBP / RET 0x8      ; EAX is the last call's answer

player-frontier.md lines 107..110 read it: row 0 of `unit_mode_send`'s table `0x7319e8` (game-calls.tsv
maps `007319e8 -> 0054da10` as data; the dispatcher is `FUN_005484b0`), row 0's `FUN_0054da10` calls
`unit_mode_send_still` (`0x54da1f`) and `FUN_00537860` is the client's cached player-unit accessor
(items.md line 564). d2d cites no line.

## The oracle

All four callees are hooked: the still send logs its registers and both stack words, the player-unit
accessor logs (client, force) and answers a planted value, the stat reader logs (unit, id, layer) and
answers a planted stat, and `scmd_stat_update` logs its registers and both stack words. What is observed
is the ordered event log and the body's own answer: the stat send's status when the player-unit answer
equals the unit, that answer otherwise. Named cases cover both paths; random builds vary them.
`--mutation-check` plants one defect at a time in the model and requires each to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x54DA10
SEND_STILL = 0x548350                     # unit_mode_send_still: RET 0x8, two stack words + registers
PLAYER_UNIT = 0x537860                    # client_player_unit: RET 0x8, (client, force) on the stack
STAT_VALUE = 0x625480                     # unit_stat_value: RET 0xc, three stack words
SCMD = 0x548520                           # scmd_stat_update: fastcall, ret 8
STAT_ID = 0xAF                            # the stat this row sends, pushed as id and EDX
CALL_LIMIT = 20000
NAME = "unit_mode_row_zero_send"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the answer as the disassembly says."""
    unit = spec["unit"]
    client = spec["client"]
    extra = spec["extra"]

    still_args = (wrap(client), wrap(extra))
    if claim == "send_still_words_swapped":
        still_args = (wrap(extra), wrap(client))
    events = [("still", wrap(spec["ecx"]), wrap(unit), still_args[0], still_args[1])]

    force = 1 if claim == "player_force_one" else 0
    events.append(("player_unit", wrap(client), wrap(force)))

    equal = spec["pu_result"] == unit
    if claim == "compare_inverted":
        equal = not equal
    if not equal:
        return tuple(events), wrap(spec["pu_result"])

    stat_id = 0xAE if claim == "stat_id_wrong" else STAT_ID
    layer = 1 if claim == "stat_layer_one" else 0
    events.append(("stat_value", wrap(unit), wrap(stat_id), wrap(layer)))

    value = 0 if claim == "scmd_value_is_zero" else spec["stat_value"]
    self_word = wrap(client) if claim == "scmd_self_is_client" else wrap(unit)
    events.append(("scmd", wrap(unit), wrap(stat_id), wrap(value), self_word))
    return tuple(events), wrap(spec["scmd_status"])


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        answers = {}

        def on_still(e):
            """the row's still send: registers and both stack words logged."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("still", wrap(ecx), wrap(edx), wrap(e.arg(0)), wrap(e.arg(1))))
            return 0

        def on_player_unit(e):
            """the player-unit accessor: (client, force) logged, the planted answer returned."""
            self.events.append(("player_unit", wrap(e.arg(0)), wrap(e.arg(1))))
            return answers["pu_result"] & 0xFFFFFFFF

        def on_stat_value(e):
            """the stat reader: (unit, id, layer) logged, the planted stat returned."""
            self.events.append(("stat_value", wrap(e.arg(0)), wrap(e.arg(1)), wrap(e.arg(2))))
            return answers["stat_value"] & 0xFFFFFFFF

        def on_scmd(e):
            """the scmd sender: its registers and both stack words logged, a planted status returned."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("scmd", wrap(ecx), wrap(edx), wrap(e.arg(0)), wrap(e.arg(1))))
            return answers["scmd_status"] & 0xFFFFFFFF

        machine.hook(SEND_STILL, on_still, 2)
        machine.hook(PLAYER_UNIT, on_player_unit, 2)
        machine.hook(STAT_VALUE, on_stat_value, 3)
        machine.hook(SCMD, on_scmd, 2)
        self.answers = answers

    def run(self, spec):
        """Call the body with the case's words and read its answer."""
        self.answers["pu_result"] = spec["pu_result"] & 0xFFFFFFFF
        self.answers["stat_value"] = spec["stat_value"] & 0xFFFFFFFF
        self.answers["scmd_status"] = spec["scmd_status"] & 0xFFFFFFFF
        self.events = []
        eax = self.machine.call(FUNC, spec["client"], spec["extra"],
                                ecx=spec["ecx"], edx=spec["unit"], limit=CALL_LIMIT,
                                require_return=True)
        return tuple(self.events), wrap(eax)


def prepare(spec):
    """The shared fields; pu_result derives from the case's equality choice."""
    spec.setdefault("client", 0x210)
    spec.setdefault("extra", 3)
    spec.setdefault("ecx", 0x77)
    spec.setdefault("unit", 0x9ABC)
    spec.setdefault("stat_value", 42)
    spec.setdefault("scmd_status", 0)
    if "pu_result" not in spec:
        spec["pu_result"] = spec["unit"] if spec.get("pu_eq", True) else (spec["unit"] ^ 0x5A5A5A5A) & 0xFFFFFFFF
    return spec


def build(rig, seed):
    """A random case on either path; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    unit = rng.getrandbits(32)
    spec = prepare({
        "client": rng.choice((0, rng.getrandbits(32))),
        "extra": rng.choice((-1, 0, rng.getrandbits(32))),
        "ecx": rng.getrandbits(32),
        "unit": unit,
        "pu_eq": rng.random() < 0.5,
        "stat_value": rng.getrandbits(32),
        "scmd_status": rng.choice((0, 1, 2, rng.getrandbits(32))),
    })
    model(spec)
    return spec


NAMED_CASES = (
    ("the unit is the client's own player: the stat send runs and its status is the answer",
     {"client": 0x3F10, "extra": -7, "ecx": 0x5A5ABCDA, "unit": 0x9ABC,
      "pu_eq": True, "stat_value": 33, "scmd_status": 2}),
    ("the unit is another player: the still send and the lookup run, then it stops",
     {"client": 0x3F10, "extra": 8, "ecx": 0x11, "unit": 0x9ABD,
      "pu_eq": False, "stat_value": 7, "scmd_status": 1}),
)


CLAIMS = ("compare_inverted", "stat_id_wrong", "stat_layer_one", "scmd_value_is_zero",
          "scmd_self_is_client", "player_force_one", "send_still_words_swapped")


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