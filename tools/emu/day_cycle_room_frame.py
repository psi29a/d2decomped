# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061bfc0 (day_cycle_room_frame) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python day_cycle_room_frame.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061bfc0

Two stack words, RET 8 (lighting.md:39): the per-client-frame day cycle
for a room. The first word is never read itself; it goes through ECX to
the environment getter FUN_0061aa60. A non-zero room answers its level
through FUN_0061a1b0 (room_level_id) and that level the act through
FUN_006427f0 (level_act_index); a null room skips both and stays at
level 0. The environment is then stepped (FUN_0061bee0), given its
intensity (FUN_0061bb80, level in ECX and the act in EDI) and blended
(FUN_0061bce0, the environment record in EBX and the act on the stack);
level 120 stamps the colour bytes f5 f0 ff at +0x18..+0x1a of the
environment. The function answers whether the environment's field +4
changed across the call. env_light.py runs only FUN_0061bb80 as real code
and names this frame around it; nothing else executes this body, so this
is its first claim. The five callees are hooked as event recorders and
none of them is claimed here.

Mutants, each on the model side only: a null room still looked up; the
change flag always true; always false; the colour stamp gated on level
0x79; the intensity's ECX/ESI arguments swapped in the log; the blend's
stack word reported as the level instead of the act. Each must fail some
case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61BFC0
M32 = 0xFFFFFFFF

ENV_GET, LEVEL_OF, ACT_OF = 0x61AA60, 0x61A1B0, 0x6427F0
STEP, INTENSITY, BLEND = 0x61BEE0, 0x61BB80, 0x61BCE0

ENV = 0x2A100000                      # the environment block this oracle scripts itself in main()
ENV_SIZE = 0x38                       # the field +4 and the colour bytes at +0x18
STAMP_LEVEL = 0x78                    # level 120: its fixed colour f5 f0 ff


class Rig:
    """Hooks the five callees as event recorders; feeds scripted answers."""

    def __init__(self, machine):
        self.calls = []
        self.level = 0                # what room_level_id answers
        self.act = 0                  # what level_act_index answers
        self.step_value = None        # a new field +4 the step writes
        machine.hook(ENV_GET, self.env_getter, 0)
        machine.hook(LEVEL_OF, self.level_of, 1)
        machine.hook(ACT_OF, self.act_of, 1)
        machine.hook(STEP, self.step, 0)
        machine.hook(INTENSITY, self.intensity, 0)
        machine.hook(BLEND, self.blend, 1)

    def reg(self, machine, register):
        return machine.mu.reg_read(register) & M32

    def env_getter(self, machine):
        self.calls.append(("env_of", self.reg(machine, UC_X86_REG_ECX)))
        return ENV

    def level_of(self, machine):
        self.calls.append(("level_of", machine.arg(0)))
        return self.level

    def act_of(self, machine):
        self.calls.append(("act_of", machine.arg(0)))
        return self.act

    def step(self, machine):
        where = self.reg(machine, UC_X86_REG_EAX)
        self.calls.append(("step", where))
        if self.step_value is not None:
            machine.w32(where + 4, self.step_value)
        return 0

    def intensity(self, machine):
        self.calls.append(("intensity", self.reg(machine, UC_X86_REG_ECX),
                           self.reg(machine, UC_X86_REG_ESI), self.reg(machine, UC_X86_REG_EDI)))
        return 0

    def blend(self, machine):
        self.calls.append(("blend", self.reg(machine, UC_X86_REG_EBX), machine.arg(0)))
        return 0


def expect(case, rig, null_room_looks_up=False, always_changed=False, never_changed=False,
           stamp_level_79=False, intensity_swapped=False, blend_word_is_level=False):
    """The (calls, environment bytes, eax) a case must leave; each flag is one mutant."""
    calls = [("env_of", case["owner"])]
    room = case["room"]
    level = 0
    if room != 0 or null_room_looks_up:
        calls.append(("level_of", room))
        level = rig.level
    act = rig.act
    calls.append(("act_of", level))

    before = bytearray(case["start"])
    old = int.from_bytes(before[4:8], "little")
    calls.append(("step", ENV))
    after = bytearray(before)
    if rig.step_value is not None:
        new = rig.step_value & M32
    else:
        new = old
    after[4:8] = new.to_bytes(4, "little")
    gate = STAMP_LEVEL + 1 if stamp_level_79 else STAMP_LEVEL
    if level == gate:
        after[0x18:0x1B] = bytes((0xF5, 0xF0, 0xFF))
    calls.append(("intensity", level, ENV, act) if not intensity_swapped
                 else ("intensity", ENV, level, act))
    calls.append(("blend", ENV, level if blend_word_is_level else act))

    changed = old != int.from_bytes(after[4:8], "little")
    eax = 1 if (always_changed or changed) and not never_changed else 0
    return calls, bytes(after), eax


def scenario(machine, case, rig):
    """Seed the environment block and this run's scripted answers."""
    machine.mu.mem_write(ENV, case["start"])
    rig.level = case["level"]
    rig.act = case["act"]
    rig.step_value = case["step_value"]


FIXED_CASES = [
    # A null room: no level lookup, act 0 everywhere, nothing changed, no stamp.
    {"owner": 0x2A102000, "room": 0, "level": 5, "act": 3, "step_value": None,
     "start": bytes(((i * 17) & 0xFF) | 0x80 for i in range(ENV_SIZE))},
    # A room at level 120: the colour stamped and the step's new value answers 1.
    {"owner": 0x2A102000, "room": 0x2A103000, "level": STAMP_LEVEL, "act": 4,
     "step_value": 0x1234ABCD,
     "start": bytes(((i * 19) & 0xFF) | 0x40 for i in range(ENV_SIZE))},
    # A room at another level: the step writes nothing, the answer stays 0.
    {"owner": 0x2A102000, "room": 0x2A103000, "level": 5, "act": 3, "step_value": None,
     "start": bytes(((i * 23) & 0xFF) | 0xC0 for i in range(ENV_SIZE))},
]


def make_case(rng):
    """A scripted world: an owner word, a room or none, levels either side of the stamp
    one, and a step that writes or leaves the field."""
    return {"owner": rng.choice((0, 0x2A102000, rng.getrandbits(31))),
            "room": rng.choice((0, 0x2A103000, rng.getrandbits(31) | 1)),
            "level": rng.choice((0, 4, STAMP_LEVEL, STAMP_LEVEL + 1, rng.randrange(0x80))),
            "act": rng.randrange(6),
            "step_value": rng.choice((None, None, rng.getrandbits(32))),
            "start": bytes(rng.getrandbits(8) for _ in range(ENV_SIZE))}


def verify(machine, rig, case, bend=None):
    """Run the real function and diff the event log, the environment and EAX."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    scenario(machine, case, rig)
    rig.calls.clear()
    got_eax = machine.call(ADDR, case["owner"], case["room"], limit=5_000) & M32
    want_calls, want_env, want_eax = expect(case, rig, **(bend or {}))
    problems = []
    if rig.calls != want_calls:
        first = next((index for index in range(max(len(rig.calls), len(want_calls)))
                      if index >= len(rig.calls) or index >= len(want_calls)
                      or rig.calls[index] != want_calls[index]), None)
        problems.append(f"calls {rig.calls}, the model says {want_calls} (first at {first})")
    got_env = machine.read(ENV, ENV_SIZE)
    if got_env != want_env:
        diff = [index for index in range(ENV_SIZE) if got_env[index] != want_env[index]]
        problems.append(f"environment differs at {diff[:6]}")
    if got_eax != want_eax:
        problems.append(f"eax {got_eax}, the model says {want_eax}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET 8")
    return problems


MUTATION_BENDS = {
    "null_room_still_looked_up": {"null_room_looks_up": True},
    "change_flag_always_true": {"always_changed": True},
    "change_flag_always_false": {"never_changed": True},
    "stamp_gated_on_0x79": {"stamp_level_79": True},
    "intensity_arguments_swapped": {"intensity_swapped": True},
    "blend_word_is_the_level": {"blend_word_is_level": True},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = [dict(fixed) for fixed in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} day_cycle_room_frame")

    if args.mutation_check:
        for name, bend in MUTATION_BENDS.items():
            caught = None
            for index, case in enumerate(cases):
                problems = verify(machine, rig, case, bend)
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {name} not caught")
            print(f"caught FUN_{ADDR:08x}.{name} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()