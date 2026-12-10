# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005aa180 (owner-equality and state-0xd gate, 0 vs 2) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python owner_state_d_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005aa180

FUN_005aa180 is a 52-byte gate with no stored pointer; its one xref is the callback
table slot at 0x73c860 among the 0x5a9xxx family. It takes one stack argument X and
passes the incoming ECX/EDX through untouched to FUN_00552fd0 (the owner lookup of
missiles.md: unit flag +0xc8 bit 10, then FUN_00552f60 on +0x98). The answer is 2
unless the whole chain holds: X non-null, the owner lookup non-null AND equal to X,
and FUN_00639df0(X, 0xd) - the state test of collision.md's convention - non-zero.
The state call pushes the lookup result (which equals X by then) and the state id
last-writer-first, so arg1 is the unit and arg2 the state 0xd.

The oracle hooks the owner lookup with a synthetic answer (recording the pass-through
registers) and the state test with a synthetic answer; it checks which calls happen,
their tuples and the returned dword.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AA180
OWNER_FETCH = 0x552FD0
STATE_TEST = 0x639DF0
STATE_D = 0xD
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.owner_calls = []
        self.state_calls = []
        self.owner = 0
        self.state = 0

    def install(self):
        def on_owner(e):
            self.owner_calls.append((e.mu.reg_read(UC_X86_REG_ECX),
                                     e.mu.reg_read(UC_X86_REG_EDX)))
            return self.owner

        def on_state(e):
            self.state_calls.append((e.arg(0), e.arg(1)))
            return self.state

        self.machine.hook(OWNER_FETCH, on_owner, 0)
        self.machine.hook(STATE_TEST, on_state, 2)

    def run(self, x, ecx_in, edx_in):
        self.owner_calls.clear()
        self.state_calls.clear()
        return _u32(self.machine.call(FUNC, x, ecx=ecx_in, edx=edx_in, limit=CALL_LIMIT))


def expected(cfg, claim=None):
    """(owner calls, state calls, returned dword) for the real run."""
    x = cfg["x"]
    owner_calls = []
    state_calls = []
    ret = 2
    if x != 0 or claim == "null_arg_proceeds":
        if claim == "pass_through_registers_set_to_x":
            owner_calls = [(x, x)]
        else:
            owner_calls = [(cfg["ecx_in"], cfg["edx_in"])]
        owner = cfg["owner"]
        chain = owner != 0 and (owner == x or claim == "owner_equality_ignored")
        if chain:
            state_id = STATE_D if claim != "state_test_state_wrong" else 0xE
            state_calls = [(owner, state_id)]
            state_ok = cfg["state"] != 0
            if claim == "state_result_ignored":
                state_ok = True
            ret = 0 if state_ok else 2
    return owner_calls, state_calls, _u32(ret)


def verify(machine, rig, cfg, claim=None):
    want_owner, want_state, want_ret = expected(cfg, claim)
    rig.owner = cfg["owner"]
    rig.state = cfg["state"]
    got = rig.run(cfg["x"], cfg["ecx_in"], cfg["edx_in"])
    if list(rig.owner_calls) != want_owner:
        raise CaseFailure(f"owner calls {rig.owner_calls} want {want_owner}")
    if list(rig.state_calls) != want_state:
        raise CaseFailure(f"state calls {rig.state_calls} want {want_state}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_cfg(machine, seed):
    rng = random.Random(seed)
    x = rng.choice([0, 0x30000000, rng.randrange(1 << 20)])
    owner = rng.choice([0, x, rng.randrange(1 << 20), x ^ 1])
    state = rng.choice([0, 1, -1])
    return dict(x=x, owner=owner, state=state,
                ecx_in=rng.randrange(1 << 20) or 7, edx_in=rng.randrange(1 << 20) or 9)


def fixed_cfgs(machine):
    """Hand-picked corners: null X, no owner, owner mismatch, the success chain with a
    clear state and with the state set, and pass-through registers distinct from X."""
    return [
        dict(x=0, owner=0x30000001, state=1, ecx_in=5, edx_in=6),        # null X: no calls at all
        dict(x=0x30000000, owner=0, state=1, ecx_in=7, edx_in=8),        # null owner: chain breaks
        dict(x=0x30000000, owner=0x30000001, state=1, ecx_in=9, edx_in=10),  # mismatch: no state call
        dict(x=0x30000000, owner=0x30000000, state=0, ecx_in=11, edx_in=12), # clear state -> 2
        dict(x=0x30000000, owner=0x30000000, state=1, ecx_in=13, edx_in=14), # full chain -> 0
        dict(x=0x30000000, owner=0x30000000, state=-1, ecx_in=0, edx_in=0),   # negative answer counts
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261210)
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
    rig.install()

    fixed = fixed_cfgs(machine)
    cfgs = list(fixed)
    seed = args.seed
    while len(cfgs) < args.count:
        cfgs.append(make_cfg(machine, seed + len(cfgs)))

    made = 0
    for cfg in cfgs[:args.count]:
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005aa180 owner_state_d_gate")

    if args.mutation_check:
        claims = ("null_arg_proceeds", "owner_equality_ignored", "state_test_state_wrong",
                  "state_result_ignored", "pass_through_registers_set_to_x")
        for claim in claims:
            caught = False
            for cfg in fixed + cfgs:
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005aa180.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()