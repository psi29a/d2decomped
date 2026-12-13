# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0052fee0 (client_current_game) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_current_game.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052fee0

FUN_0052fee0 (0x52fee0..0x52ff14, 53 bytes) takes ECX a client id — its three
call sites pass one: FUN_0053f3d0 logs it as "Client %d" and answers 0 with
"[ProcessClientMessage] Client %d is not in any game", FUN_005389a0 compares
it against the ids on its game's client list (ping/pong), FUN_005306e0 logs it
as a [JOIN 3] clientid. It hands the id to FUN_0052b610 (qs_client_value, one
pushed word) and gives that answer to FUN_0052e860 in ECX: the game-table
lookup that answers with a record whose own lock it entered, or 0. A record
must list this client (FUN_005381c0, game_has_client_id: ECX the record, EDX
the id) to be returned — EAX then holds the locked record and the caller
unlocks it later; a miss unlocks that record through FUN_0052da90 first, and
0 comes back. A zero lookup answer skips the test and the unlock.

All four callees are hooked here, so this checks FUN_0052fee0's own flow: the
call order, the key the lookup gets, which record and id the membership test
and the unlock receive, and what lands in EAX. Records are synthetic blocks;
the scripted replies decide which branch runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x52fee0                           # client_current_game: ECX a client id
GET_VALUE = 0x52b610                      # qs_client_value: one pushed word (the id)
GAME_LOOKUP = 0x52e860                    # the game-table lookup: ECX the key
HAS_ID = 0x5381c0                         # game_has_client_id: ECX record, EDX id
UNLOCK = 0x52da90                         # unlock a record: ECX the record


class CaseFailure(Exception):
    pass


def make_rec(machine):
    block = machine.alloc(0x20)
    machine.mu.mem_write(block, b"\x11" * 0x20)
    return block


class World:
    """Records each hooked callee's arguments; replies are scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                    # one tuple per hooked call
        self.value_reply = 0               # what qs_client_value answers
        self.lookup_reply = 0              # what the game-table lookup answers
        self.has_reply = 0                 # game_has_client_id's answer bit
        machine.hook(GET_VALUE, self._value, 1)
        machine.hook(GAME_LOOKUP, self._lookup, 0)
        machine.hook(HAS_ID, self._has, 0)
        machine.hook(UNLOCK, self._unlock, 0)

    def _reg(self, e, reg):
        return e.mu.reg_read(reg) & 0xFFFFFFFF

    def _value(self, e):
        self.calls.append(("value", e.arg(0)))
        return self.value_reply & 0xFFFFFFFF

    def _lookup(self, e):
        self.calls.append(("lookup", self._reg(e, UC_X86_REG_ECX)))
        return self.lookup_reply & 0xFFFFFFFF

    def _has(self, e):
        self.calls.append(("has", self._reg(e, UC_X86_REG_ECX), self._reg(e, UC_X86_REG_EDX)))
        return self.has_reply & 1

    def _unlock(self, e):
        self.calls.append(("unlock", self._reg(e, UC_X86_REG_ECX)))
        return 0


def real_flow(case):
    """The (call log, EAX) the stock entry produces for one case."""
    calls = [("value", case["cid"])]
    calls.append(("lookup", case["key"]))
    rec = case["rec"]
    if rec == 0:
        return calls, 0                     # no record: no test, no unlock
    cid = case["cid"]
    calls.append(("has", rec, cid))
    if case["has"]:
        return calls, rec & 0xFFFFFFFF      # the locked record is handed back
    calls.append(("unlock", rec))
    return calls, 0


def mutated_flow(case, mutation):
    """The same for a bent model; `mutation` must diverge on some fixed case."""
    cid, key, rec = case["cid"], case["key"], case["rec"]
    calls = [("value", cid)]
    used_key = cid if mutation == "lookup_with_client_id" else key
    calls.append(("lookup", used_key))
    if rec == 0:
        return calls, 0                     # even here a miss answers zero
    has = case["has"]
    if mutation == "has_result_inverted":   # the membership answer is flipped
        has = not has
    if mutation == "no_has_check":          # every found record passes the test
        has = True
    calls.append(("has", rec, cid))
    if has:
        if mutation == "return_zero_on_hit":  # a hit throws the record away
            return calls, 0
        return calls, rec & 0xFFFFFFFF
    unlock_rec = cid if mutation == "unlock_with_client_id" else rec
    calls.append(("unlock", unlock_rec))
    return calls, 0


def check_case(world, case, mutation=None):
    world.calls = []
    world.value_reply = case["key"]
    world.lookup_reply = case["rec"]
    world.has_reply = int(case["has"])
    want = mutated_flow(case, mutation) if mutation else real_flow(case)
    eax = world.machine.call(ADDR, ecx=case["cid"], limit=200)
    got = (list(world.calls), eax & 0xFFFFFFFF)
    if world.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    diffs = []
    if got[0] != want[0]:
        diffs.append(f"calls: got {got[0]}, model says {want[0]}")
    if got[1] != (want[1] & 0xFFFFFFFF):
        diffs.append(f"EAX: got {got[1]:#x}, model says {want[1] & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
# spec: cid the incoming id, key what qs_client_value answers, rec the lookup's
# record (0 for a miss), has the membership answer.
FIXED_CASES = [
    # a hit: the record returns locked; key differs from cid so a swapped key shows
    # (build_case replaces a None rec with a fresh block)
    {"cid": 7, "key": 0x1234, "rec": None, "has": True},
    # a miss on the test: the record is unlocked and zero returns
    {"cid": -2 & 0xFFFFFFFF, "key": 9, "rec": None, "has": False},
    # the lookup itself misses: nothing else runs, zero returns
    {"cid": 3, "key": 0, "rec": 0, "has": True},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("lookup_with_client_id", "the lookup runs on the client id instead of qs_client_value's answer"),
    ("no_has_check", "a found record is returned without the membership test"),
    ("unlock_with_client_id", "the unlock receives the client id instead of the record"),
    ("return_zero_on_hit", "a hit answers zero instead of the record"),
    ("has_result_inverted", "the membership answer is inverted before branching"),
]


def build_case(machine, spec):
    case = dict(spec)
    case["rec"] = make_rec(machine) if spec["rec"] is None else 0
    return case


def random_case(rng):
    cid = rng.getrandbits(32)
    key = rng.getrandbits(32)
    rec = 0 if rng.random() < 0.4 else rng.randrange(0x1000, 0xF0000000) // 0x20 * 0x20
    return {"cid": cid, "key": key, "rec": rec, "has": rng.random() < 0.5}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = [build_case(machine, spec) for spec in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(build_case(machine, random_case(rng)))

    for case_index, case in enumerate(cases):
        try:
            check_case(world, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build_case(machine, spec)
            try:
                check_case(world, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()