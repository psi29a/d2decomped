# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004865d0 (socket_filler_text) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python socket_filler_text.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004865d0

FUN_004865d0 (0x004865d0..0x0048663b, 108 bytes) takes the destination text
in ESI. It looks up string 0xf9e with FUN_00524a30. When the hovered item
DAT_007bcbf4 is not of item type 0x35 (FUN_00629bb0), it reports line 0xc43
and exits through FUN_00681e09. Otherwise FUN_004e6850(item, ESI, 0x200)
writes the filler text, FUN_00526700 appends string 0x2b48 and then the
string 0xf9e, and the answer is that last append's.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 655
NAME = "socket_filler_text"

FUNC = 0x004865D0
STRING_LOOKUP = 0x00524A30
ITEM_TYPE_CHECK = 0x00629BB0
FILLER_TEXT = 0x004E6850
WIDE_CAT = 0x00526700
FATAL_EXIT = 0x00681E09
CALL_SITE = 0x00408090
REPORT = 0x00408A60
HOVER_ITEM = 0x007BCBF4
RET_MAGIC = 0x7F000000 + 0x10000 - 16

STRINGS = {0xF9E: [0x41, 0x42], 0x2B48: [0x2C, 0x20]}


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.dest = 0
        self.item = 0
        self.fatal = False
        self.pool = machine.alloc(0x200)
        machine.hook(STRING_LOOKUP, self._lookup, 0)
        machine.hook(ITEM_TYPE_CHECK, self._type, 2)
        machine.hook(FILLER_TEXT, self._filler, 1)
        machine.hook(WIDE_CAT, self._cat, 0)
        machine.hook(FATAL_EXIT, self._fatal, 1)
        machine.hook(CALL_SITE, self._call_site, 0)
        machine.hook(REPORT, self._report, 0)

    def _call_site(self, engine):
        self.calls.append(("assertion line", engine.arg(0)))
        return 0x1234

    def _report(self, engine):
        self.calls.append(("assertion report", engine.arg(0), engine.arg(1)))
        return 0

    def _lookup(self, engine):
        ident = engine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("lookup", ident))
        slot = self.pool + 0x40 * (ident & 0xF)
        units = STRINGS.get(ident, [0x3F])
        data = b"".join(unit.to_bytes(2, "little") for unit in units) + b"\0\0"
        self.machine.mu.mem_write(slot, data)
        return slot

    def _type(self, engine):
        self.calls.append(("type", engine.arg(0) == self.item, engine.arg(1)))
        return self.case["is_type"]

    def _filler(self, engine):
        dest = engine.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("filler", engine.mu.reg_read(UC_X86_REG_ECX) == self.item, dest == self.dest,
                           engine.arg(0)))
        units = self.case["filler"]
        data = b"".join(unit.to_bytes(2, "little") for unit in units) + b"\0\0"
        self.machine.mu.mem_write(dest, data)
        return dest

    def read_wide(self, addr):
        units = []
        while True:
            raw = self.machine.read(addr + 2 * len(units), 2)
            unit = int.from_bytes(raw, "little")
            if unit == 0:
                return units
            units.append(unit)

    def _cat(self, engine):
        dest = engine.mu.reg_read(UC_X86_REG_ECX)
        source = engine.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("cat", dest == self.dest, tuple(self.read_wide(source))))
        joined = self.read_wide(dest) + self.read_wide(source)
        data = b"".join(unit.to_bytes(2, "little") for unit in joined) + b"\0\0"
        self.machine.mu.mem_write(dest, data)
        return dest

    def _fatal(self, engine):
        self.fatal = True
        self.calls.append(("fatal", engine.arg(0)))
        engine.w32(engine.mu.reg_read(UC_X86_REG_ESP), RET_MAGIC)
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.fatal = False
    rig.item = machine.alloc(0x20)
    rig.dest = machine.alloc(0x400)
    machine.mu.mem_write(rig.dest, b"\x11\0\x11\0" + bytes(0x40))
    machine.w32(HOVER_ITEM, rig.item)
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": rig.dest})
    return rig.fatal, answer == rig.dest, tuple(rig.read_wide(rig.dest)), rig.calls


def model(case, type_id=0x35, first=0x2B48, second=0xF9E):
    calls = [("lookup", 0xF9E), ("type", True, type_id)]
    if case["is_type"] == 0:
        calls.append(("assertion line", 0xC43))
        calls.append(("assertion report", 0x6CC837, 0x1234))
        calls.append(("fatal", 0xFFFFFFFF))
        return True, False, (0x11, 0x11), calls
    calls.append(("filler", True, True, 0x200))
    calls.append(("lookup", first))
    text = list(case["filler"])
    calls.append(("cat", True, tuple(STRINGS[first])))
    text += STRINGS[first]
    calls.append(("cat", True, tuple(STRINGS[second])))
    text += STRINGS[second]
    return False, True, tuple(text), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_34":
        return model(case, type_id=0x34)
    if name == "append_swapped":
        return model(case, first=0xF9E, second=0x2B48)
    if name == "type_inverted":
        altered = dict(case)
        altered["is_type"] = 0 if case["is_type"] else 1
        return model(altered)
    if name == "no_filler":
        fatal, same, text, calls = model(case)
        if not fatal:
            text = tuple(unit for unit in text if unit not in case["filler"])
        return fatal, same, text, calls
    raise ValueError(name)


MUTATIONS = {
    "type_34": "item type 0x34 checked instead of 0x35",
    "append_swapped": "strings 0xf9e and 0x2b48 appended in the opposite order",
    "type_inverted": "fatal path taken when the item is of type 0x35",
    "no_filler": "filler text not written before the appended strings",
}

FIXED_CASES = [
    {"is_type": 1, "filler": [0x51, 0x52]},
    {"is_type": 0, "filler": [0x51, 0x52]},
    {"is_type": 2, "filler": [0x53]},
    {"is_type": 1, "filler": []},
]


def make_case(rng):
    return {"is_type": rng.choice([0, 1, 1, 3]), "filler": [rng.randrange(0x60, 0x70) for _ in range(rng.randrange(0, 4))]}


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
