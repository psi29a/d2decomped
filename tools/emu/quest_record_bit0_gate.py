# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058fb50 (a record callback's bit-0 gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_record_bit0_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058fb50

FUN_0058fb50 is stored at record +0xec by the constructor FUN_0058fb80, which
mirrors the field layout of FUN_0058fa20 (the one storing quest_npc_intro_block_send
and quest_record_byte_clear). It takes an id in EDX and reads the second stack
argument ([ebp+0xc]) as a pointer to a quest-flags word; ECX is unused and the
first and third stack slots are ignored, `ret 0xc` popping the frame of three.

It returns 1 only when the id equals 0x9b AND FUN_0065c310(word, 0, 0) - the quest-0
bit-0 test of quests.md's convention - answers exactly 0; any other answer, or any
other id, returns 0 with the id gate failing before any bit-test call happens.

The oracle hooks FUN_0065c310 with a synthetic result and checks the gate output
plus the argument tuple (word pointer, quest 0, bit 0), including that no call
happens for ids other than 0x9b.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58FB50
BIT_TEST = 0x65C310
GATE_ID = 0x9B
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.bit_calls = []
        self.r_bit = 0


def install(machine, rig):
    """Hook the bit test; the handler returns the configured synthetic result."""

    def on_bit_test(e):
        rig.bit_calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return rig.r_bit

    machine.hook(BIT_TEST, on_bit_test, 3)


def model(id_edx, r_bit, claim=None):
    """The AL value game.exe should return for one configuration."""
    if id_edx != GATE_ID and claim != "id_gate_ignored":
        return 0
    if claim == "inverted_result":
        return 0 if r_bit == 0 else 1
    if r_bit != 0 and claim != "bit_result_ignored":
        return 0
    return 1


def run_case(machine, rig, word_ptr, id_edx):
    rig.bit_calls.clear()
    machine.call(FUNC, 0x12345678, word_ptr & 0xFFFFFFFF, 0x9ABCDEF0,
                 ecx=0, edx=id_edx & 0xFFFFFFFF, limit=CALL_LIMIT)


def verify(machine, rig, cfg, claim=None):
    rig.r_bit = cfg["r_bit"]
    want = model(cfg["id"], cfg["r_bit"], claim)
    word_ptr = machine.alloc(8)
    run_case(machine, rig, word_ptr, cfg["id"])
    got_ret = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFF

    if cfg["id"] == GATE_ID:
        want_calls = [(word_ptr, 0, 0)]
        if rig.bit_calls != want_calls:
            raise CaseFailure(f"cfg id=0x{cfg['id']:x}: bit-test calls {rig.bit_calls} "
                              f"want {want_calls}")
    elif rig.bit_calls:
        raise CaseFailure(f"cfg id=0x{cfg['id']:#x}: no bit test expected, got {rig.bit_calls}")
    if got_ret != want:
        raise CaseFailure(f"cfg {cfg!r}: eax={got_ret} want {want}")


def make_cfgs():
    """Each gate combination of the two ids families, plus random tails."""
    rng = random.Random(0x58FB)
    cfgs = []
    for id_edx in (GATE_ID, 0x9A, 0x21):
        for r_bit in (0, 1, 2):
            cfgs.append(dict(id=id_edx, r_bit=r_bit))
    while len(cfgs) < 32:
        cfgs.append(dict(id=rng.choice([GATE_ID, 0x9A, rng.randrange(256)]),
                         r_bit=rng.randrange(4)))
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
    print(f"ok: {made} cases for FUN_0058fb50 quest_record_bit0_gate")

    if args.mutation_check:
        claims = ("bit_result_ignored", "id_gate_ignored", "inverted_result")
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
            print(f"caught FUN_0058fb50.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()