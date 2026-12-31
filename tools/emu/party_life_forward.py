# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005406a0 (party_life_forward) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_life_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005406a0

FUN_005406a0 (0x005406a0..0x0054070d, 110 bytes) forwards a party member's
life to the other players. Fastcall with the game in ECX and the player in
EDX. It takes the player's client FUN_005531c0(player, 0x6e0b88, 0x24f)
and stops when FUN_00554630(player) is 0xffff. Otherwise it walks the
party member list FUN_00540290(game) from its +4 link; for each member id
[node] it finds the unit FUN_00552f60(game, 0, id) and, when that unit is
neither null nor the player, sends it FUN_0053cdf0(client, unit). The
callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 660
NAME = "party_life_forward"

FUNC = 0x005406A0
CLIENT_OF = 0x005531C0
PARTY_ID = 0x00554630
LIST_FIND = 0x00540290
UNIT_FIND = 0x00552F60
SEND = 0x0053CDF0

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.game = 0
        self.player = 0
        self.nodes = {}
        self.units = {}
        self.head = 0
        self.calls = []
        machine.hook(CLIENT_OF, self._client, 1)
        machine.hook(PARTY_ID, self._party, 0)
        machine.hook(LIST_FIND, self._list, 0)
        machine.hook(UNIT_FIND, self._unit, 1)
        machine.hook(SEND, self._send, 0)

    def _client(self, e):
        self.calls.append(("client", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.player,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0)))
        return self.case["client"]

    def _party(self, e):
        self.calls.append(("party", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.player))
        return self.case["party"]

    def _list(self, e):
        self.calls.append(("list", e.mu.reg_read(emu.UC_X86_REG_EAX) == self.game))
        return self.head if self.case["list"] else 0

    def _unit(self, e):
        ident = e.arg(0)
        self.calls.append(("unit", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), ident))
        kind = self.case["units"].get(str(ident), "other")
        if kind == "null":
            return 0
        if kind == "self":
            return self.player
        return self.units[ident]

    def _send(self, e):
        unit = e.mu.reg_read(emu.UC_X86_REG_EDX)
        ident = next(k for k, v in self.units.items() if v == unit)
        self.calls.append(("send", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.case["client"], ident))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.game = machine.alloc(0x40)
    rig.player = machine.alloc(0x40)
    rig.units = {}
    rig.nodes = {}
    ids = case["ids"]
    nodes = [machine.alloc(0x10) for _ in ids]
    for i, ident in enumerate(ids):
        machine.w32(nodes[i], ident)
        machine.w32(nodes[i] + 4, nodes[i + 1] if i + 1 < len(nodes) else 0)
        rig.units[ident] = machine.alloc(0x20)
    head = machine.alloc(0x10)
    machine.w32(head + 4, nodes[0] if nodes else 0)
    rig.head = head
    machine.call(FUNC, ecx=rig.game, edx=rig.player, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, skip_self=True, none_party=0xFFFF):
    calls = [("client", True, 0x6E0B88, 0x24F), ("party", True)]
    if case["party"] & 0xFFFF == none_party:
        return calls
    calls.append(("list", True))
    if not case["list"]:
        return calls
    for ident in case["ids"]:
        calls.append(("unit", True, 0, ident))
        kind = case["units"].get(str(ident), "other")
        if kind == "null":
            continue
        if kind == "self" and skip_self:
            continue
        calls.append(("send", True, ident))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "self_sent":
        return model(case, skip_self=False)
    if name == "party_fffe":
        return model(case, none_party=0xFFFE)
    if name == "line_24e":
        out = model(case)
        out[0] = ("client", True, 0x6E0B88, 0x24E)
        return out
    if name == "null_unit_sent":
        calls = [("client", True, 0x6E0B88, 0x24F), ("party", True)]
        if case["party"] & 0xFFFF == 0xFFFF:
            return calls
        calls.append(("list", True))
        if not case["list"]:
            return calls
        for ident in case["ids"]:
            calls.append(("unit", True, 0, ident))
            if case["units"].get(str(ident), "other") == "self":
                continue
            calls.append(("send", True, ident))
        return calls
    raise ValueError(name)


MUTATIONS = {
    "self_sent": "the player itself receives the update",
    "party_fffe": "party id 0xfffe treated as none",
    "line_24e": "client lookup uses line 0x24e",
    "null_unit_sent": "missing member unit still sent",
}

FIXED_CASES = [
    {"client": 0x1111, "party": 3, "list": 1, "ids": [1, 2, 3], "units": {"2": "self", "3": "null"}},
    {"client": 0x1111, "party": 0xFFFF, "list": 1, "ids": [1], "units": {}},
    {"client": 0x1111, "party": 0x1FFFF, "list": 1, "ids": [1], "units": {}},
    {"client": 0x2222, "party": 0, "list": 0, "ids": [1, 2], "units": {}},
    {"client": 0x2222, "party": 5, "list": 1, "ids": [], "units": {}},
    {"client": 0x2222, "party": 5, "list": 1, "ids": [4, 5], "units": {"4": "self"}},
    {"client": 0x2222, "party": 0xFFFE, "list": 1, "ids": [6], "units": {"6": "null"}},
]


def make_case(rng):
    ids = rng.sample(range(1, 40), rng.randrange(0, 5))
    units = {str(i): rng.choice(["other", "other", "self", "null"]) for i in ids}
    return {"client": rng.randrange(1 << 32), "party": rng.choice([0, 1, 5, 0xFFFF, 0x1FFFF, 0xFFFE]),
            "list": rng.choice([1, 1, 1, 0]), "ids": ids, "units": units}
def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
