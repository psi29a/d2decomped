# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058f9c0 (the Act 5 record's +0xec intro-bit gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_intro_bit_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058f9c0

FUN_0058f9c0 is a record callback stored at +0xec by the quest-record constructor
FUN_0058fa20 (the same one that stores FUN_0058f8f0 at +0xa0, T251, and
FUN_0058f9b0 at +0xe8, T252). It takes a unit in ECX, an id in EDX and one stack
argument (the payload pushed through to player_data), and returns 1 only when the
three gates below pass:

* the quest-flags word it finds answers 0 for the bit test - FUN_0065c310(word, 1, 0)
  over the pointer at player_data + 0x10 + idx * 4, with idx = byte [unit+4] + 0x6d
  (so a word that answers exactly 1 fails the gate);
* the id in EDX equals 0x94;
* FUN_005723c0(payload, unit+4, 0x94) - the NPC intro bit test of T251's family -
  answers 0.

The oracle hooks the three callees with synthetic return values and checks the
gate result plus each argument the callees received: the player_data pointer and
its stack word, the flags-word pointer with quest 1 / bit 0 constants, and the
intro-test tuple (payload, index-source pointer, 0x94 on the stack).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58F9C0
PLAYER_DATA = 0x6221A0
BIT_TEST = 0x65C310
INTRO_TEST = 0x5723C0
GATE_ID = 0x94
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


def model(r_bit, id_edx, r_intro, claim=None):
    """The AL value game.exe should return for one configuration."""
    if r_bit == 1 and claim != "bit_result_ignored":
        return 0
    gate = GATE_ID if claim != "gate_id_swapped" else 0x93
    if id_edx != gate and claim != "id_gate_ignored":
        return 0
    if r_intro != 0 and claim != "intro_test_ignored":
        return 0
    return 1


class Rig:
    """One emulator; each call re-wires a fresh ctx/sub/base/flags set."""

    def __init__(self, machine):
        self.machine = machine
        self.pd_calls = []
        self.bit_calls = []
        self.intro_calls = []
        self.r_bit = 0
        self.r_intro = 0

    def wire(self, cfg):
        m = self.machine
        ctx = m.alloc(16)
        sub = m.alloc(0x80)
        base = m.alloc(256)
        flags = m.alloc(16)
        m.w32(ctx + 4, sub)
        idx = cfg["idx"]
        m.mu.mem_write(sub + 0x6D, bytes([idx]))
        m.w32(base + 0x10 + idx * 4, flags)
        cfg["ctx"], cfg["sub"], cfg["base"], cfg["flags"] = ctx, sub, base, flags
        self.ctx, self.base = ctx, base
        self.r_bit, self.r_intro = cfg["r_bit"], cfg["r_intro"]

    def run(self, payload, id_edx):
        self.pd_calls.clear()
        self.bit_calls.clear()
        self.intro_calls.clear()
        self.machine.call(FUNC, payload & 0xFFFFFFFF, 0x12345678, 0x9ABCDEF0,
                          ecx=self.ctx, edx=id_edx & 0xFFFFFFFF, limit=CALL_LIMIT)


def verify(machine, rig, cfg, claim=None):
    rig.wire(cfg)
    want = model(cfg["r_bit"], cfg["id"], cfg["r_intro"], claim)
    payload = machine.alloc(8)
    rig.run(payload, cfg["id"])
    got_ret = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFF

    want_pd = [(cfg["ctx"], payload)]
    if rig.pd_calls != want_pd:
        raise CaseFailure(f"cfg idx={cfg['idx']}: player_data calls {rig.pd_calls} "
                          f"want {want_pd}")
    want_bit = [(cfg["flags"], 1, 0)]
    if rig.bit_calls != want_bit:
        raise CaseFailure(f"cfg idx={cfg['idx']}: bit-test calls {rig.bit_calls} "
                          f"want {want_bit}")
    intro_expected = cfg["r_bit"] != 1 and cfg["id"] == GATE_ID
    if intro_expected:
        want_intro = [(payload, cfg["sub"], GATE_ID)]
        if rig.intro_calls != want_intro:
            raise CaseFailure(f"cfg idx={cfg['idx']}: intro-test calls {rig.intro_calls} "
                              f"want {want_intro}")
    elif rig.intro_calls:
        raise CaseFailure(f"cfg idx={cfg['idx']}: no intro test expected, got {rig.intro_calls}")
    if got_ret != want:
        raise CaseFailure(f"cfg {cfg!r}: eax={got_ret} want {want}")


def install(machine, rig):
    """Hook the three callees; each handler returns the configured synthetic value."""

    def on_player_data(e):
        rig.pd_calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return rig.base

    def on_bit_test(e):
        rig.bit_calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return rig.r_bit

    def on_intro_test(e):
        rig.intro_calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                e.arg(0)))
        return rig.r_intro

    machine.hook(PLAYER_DATA, on_player_data, 1)
    machine.hook(BIT_TEST, on_bit_test, 3)
    machine.hook(INTRO_TEST, on_intro_test, 1)


def make_cfgs():
    """Each combination of the three gates, plus random tails."""
    rng = random.Random(0x58F9)
    cfgs = []
    fixed_ids = (GATE_ID, 0x93, 0x96, 0x21)
    for r_bit in (0, 1, 2):
        for id_edx in fixed_ids:
            for r_intro in (0, 1):
                cfgs.append(dict(r_bit=r_bit, id=id_edx, r_intro=r_intro,
                                 idx=rng.randrange(256)))
    while len(cfgs) < 36:
        cfgs.append(dict(r_bit=rng.choice([0, 1, 2, rng.randrange(4)]),
                         id=rng.choice(list(fixed_ids) + [rng.randrange(256)]),
                         r_intro=rng.randrange(2), idx=rng.randrange(256)))
    return cfgs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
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
    install(machine, rig)

    cfgs = make_cfgs()
    made = 0
    while made < args.count:
        cfg = dict(cfgs[made % len(cfgs)])
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0058f9c0 quest_intro_bit_gate")

    if args.mutation_check:
        claims = ("bit_result_ignored", "id_gate_ignored", "intro_test_ignored",
                  "gate_id_swapped")
        for claim in claims:
            caught = False
            for cfg in cfgs:
                try:
                    verify(machine, rig, dict(cfg), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0058f9c0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()