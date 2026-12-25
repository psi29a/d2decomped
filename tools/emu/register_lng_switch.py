# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x451260 `lng` switch registration of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python register_lng_switch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00451260

`FUN_00451260` (0x451260..0x451288, plain `RET`) is the one entry of the init table at 0x6d5be0 that
app_args_init (`FUN_0044b6b0`, storm-cmd.md) runs; it registers the `-lng` command-line switch. Measured at
the disassembly, the eight pushed words are constants:

    PUSH 0 / PUSH 0 / PUSH 0                 ; the three trailing callback slots
    PUSH 0x104                               ; the value's size
    PUSH 0x7a0710                            ; DAT_007a0710, the switch's value buffer
    PUSH 0x6d5ef4                            ; the name "lng" (read here with Emu.cstr)
    PUSH -1                                  ; its id
    PUSH 0x20000                             ; the registration flags
    CALL FUN_006c4580                        ; register one definition; RET 0xc + pops: eight words, RET 0x20
    MOV EAX, 1 / RET                         ; the answer is one whatever registration returned

## The oracle

The single callee is hooked with its eight words logged and a planted status answered — including the name
decoded from the pushed pointer through the image's own bytes, so a wrong pointer shows as both a wrong word
and a wrong string — leaving the registry untouched. What is observed is the returned word (one, even when the
planted registration status differs) and the ordered event log. The body has no inputs beyond its constants,
so random builds vary only the planted registration status. Named cases pin the eight words and the forced
answer; `--mutation-check` plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x451260
REGISTER = 0x6C4580              # register one definition (storm-cmd.md); RET 0x20: eight words to pop
NAME_PTR = 0x6D5EF4              # "lng" in the image's read-only data
DEST_PTR = 0x7A0710              # DAT_007a0710, the switch's value buffer
WORDS = (0x20000, -1, NAME_PTR, DEST_PTR, 0x104, 0, 0, 0)   # as pushed: arg(0) is the last push
CALL_LIMIT = 20000
NAME = "register_lng_switch"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events or end state are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the answer as the disassembly says."""
    words = list(WORDS)
    if claim == "flags_word_wrong":
        words[0] = 0x30000
    if claim == "id_is_zero":
        words[1] = 0
    if claim == "name_pointer_plus_one":
        words[2] = NAME_PTR + 1
    if claim == "dest_size_swapped":
        words[3], words[4] = words[4], words[3]
    if claim == "trailing_words_four":
        words = words[:6]
    events = []
    if claim != "register_skipped":
        events.append(("register", *(wrap(word) for word in words), "lng"))   # Emu.cstr decodes latin-1
    answer = spec["reg_ret"] if claim == "return_callee_status" else 1
    return events, wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"ret": 0}

        def on_register(current):
            """register one definition: the eight words logged, the name decoded, the status answered."""
            words = [wrap(current.arg(index)) for index in range(8)]
            self.events.append(("register", *words, current.cstr(words[2] & 0xFFFFFFFF)))
            return box["ret"]

        machine.hook(REGISTER, on_register, 8)       # the real callee's RET 0x20: eight words
        self.box = box

    def run(self, spec):
        """One call; read nothing else — the body stores nothing itself."""
        machine = self.machine
        self.box["ret"] = spec["reg_ret"] & 0xFFFFFFFF
        self.events = []
        answer = machine.call(FUNC, limit=CALL_LIMIT)
        return self.events, wrap(answer)


def prepare(spec):
    """The shared fields."""
    spec.setdefault("reg_ret", 0)
    return spec


def build(rig, seed):
    """A case with a random planted registration status; the body's words are constants."""
    rng = random.Random(seed)
    spec = prepare({"reg_ret": rng.choice((-1, 0, 1, rng.getrandbits(32)))})
    model(spec)
    return spec


NAMED_CASES = (
    ("registration receives the eight constants and one comes back", {"reg_ret": -5}),
    ("a zero registration status still answers one", {"reg_ret": 0}),
)

CLAIMS = ("register_skipped", "flags_word_wrong", "id_is_zero", "name_pointer_plus_one",
          "dest_size_swapped", "trailing_words_four", "return_callee_status")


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
    parser.add_argument("--seed", default=20261223, type=int)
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