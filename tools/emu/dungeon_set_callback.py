# SPDX-License-Identifier: GPL-3.0-or-later
r"""dungeon_set_callback against game.exe (FUN_0061af60).

    cd tools/emu
    (timeout 300 .venv/bin/python -u dungeon_set_callback.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0061af60

FUN_0061af60 (drlg.md's routine list: "stores the callback at +0x4c") takes
two stack words - the dungeon and the callback - and RETs 8. A null dungeon
walks the fatal chain for line 0x67f (the probe call, the report call with
string 0x6cc837, then exit(-1)); a non-null one stores the callback at
dungeon+0x4c and returns the dungeon in EAX. The three callees of the fatal
chain are hooked here: exit never returns in game.exe, so its hook's return
value stands in for what the store would run into had the chain fallen
through - the callback then lands at that address plus 0x4c and comes back
in EAX. That fall-through is observable only under hooks; game.exe exits
inside the chain itself.

dungeon_accessors.py runs this address too, as part of its accessor sweep
with five suite-wide mutations, none of which bends this function's own
model; this oracle adds a tagged model with per-function mutants and the
named entry the gap map asks for.

Six mutants - the null check inverted, the fatal line's low byte 0x7f
becoming 0x80, the report string pointing one byte up, exit's code becoming
-2, the callback loaded from the first stack word, and the store landing at
+0x48 - each diverge on a fixed case (the self-check proves it) and are
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import pefile

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x61AF60
PROBE_F = 0x408090                   # the fatal chain's first call; RET 0
REPORT_F = 0x408A60                  # its report call; the caller pops for it
EXIT_F = 0x681E09                    # exit(-1)'s thunk; consumes its word
FATAL_LINE = 0x67F                   # DUNGEON/Dungeon.cpp's assert line
REPORT_STRING = 0x6CC837             # the chain's string constant
CALL_LIMIT = 10000

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("null_check_inverted", 0x61AF68, 0x75, 0x74),           # the JNZ skipping the chain
    ("fatal_line_680", 0x61AF6B, 0x7F, 0x80),                # the pushed line's low byte
    ("report_string_plus_one", 0x61AF76, 0x37, 0x38),        # the string pointer's low byte
    ("exit_code_minus_two", 0x61AF83, 0xFF, 0xFE),           # exit's argument
    ("callback_from_first_word", 0x61AF8B, 0x0C, 0x08),      # the store loads dungeon instead
    ("store_at_plus_48", 0x61AF8E, 0x4C, 0x48),              # the store's displacement
]


def _u32(value):
    return value & MASK


BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

DUNG_MEM = emu.HEAP + 0x10000       # the dungeon block the fixture plants
FALLTHROUGH_MEM = emu.HEAP + 0x20000  # what the exit hook answers with
KEEP = 0xA5A5A5A5


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """Hooks the fatal chain's three callees; records each call."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(PROBE_F, self._probe, 0)     # its line word stays for ADD ESP,0xc
        machine.hook(REPORT_F, self._report, 0)   # the caller pops its words itself
        machine.hook(EXIT_F, self._exit, 1)       # consumes the -1; falls through

    def _probe(self, machine):
        self.log.append(("probe", _u32(machine.arg(0))))
        return FALLTHROUGH_MEM

    def _report(self, machine):
        self.log.append(("report", _u32(machine.arg(0)), _u32(machine.arg(1)),
                         _u32(machine.arg(2))))
        return 0

    def _exit(self, machine):
        self.log.append(("exit", _u32(machine.arg(0))))
        return FALLTHROUGH_MEM


def expected(cfg):
    """The call log, the final EAX and where the callback lands."""
    if cfg["dungeon"] == 0:
        return {"log": [("probe", FATAL_LINE),
                        ("report", REPORT_STRING, FALLTHROUGH_MEM, FATAL_LINE),
                        ("exit", _u32(-1))],
                "eax": FALLTHROUGH_MEM,
                "store": (FALLTHROUGH_MEM + 0x4C, cfg["fn"])}
    return {"log": [], "eax": cfg["dungeon"],
            "store": (cfg["dungeon"] + 0x4C, cfg["fn"])}


def build(machine, over):
    """Plant the two fixture blocks; return the config the model replays."""
    cfg = {"dungeon": DUNG_MEM, "fn": 0xF1D5DA7A}
    cfg.update(over)
    machine.mu.mem_write(DUNG_MEM, KEEP.to_bytes(4, "little") * 64)
    machine.mu.mem_write(FALLTHROUGH_MEM, KEEP.to_bytes(4, "little") * 64)
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    before = (machine.read(DUNG_MEM, 256), machine.read(FALLTHROUGH_MEM, 256))
    want = expected(cfg)
    try:
        machine.call(FUNC, cfg["dungeon"], cfg["fn"], limit=CALL_LIMIT)
    except RuntimeError as err:            # no case here expects a fault
        raise CaseFailure(f"the run faulted ({err}) but the model returns") from None
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    if _u32(machine.mu.reg_read(UC_X86_REG_EAX)) != _u32(want["eax"]):
        raise CaseFailure(f"eax: got {_u32(machine.mu.reg_read(UC_X86_REG_EAX)):08x} "
                          f"want {_u32(want['eax']):08x}")
    store_addr, stored = want["store"]
    if _u32(machine.r32(store_addr)) != _u32(stored):
        raise CaseFailure(f"the word at {store_addr:#x}: got "
                          f"{_u32(machine.r32(store_addr)):#x} want {_u32(stored):#x}")
    for block, start in ((DUNG_MEM, 0), (FALLTHROUGH_MEM, 1)):
        after = machine.read(block, 256)
        for index in range(64):
            offset = 4 * index
            if block + 0x4C == store_addr and offset == 0x4C:
                continue                   # the callback's own word
            if after[offset:offset + 4] != before[start][offset:offset + 4]:
                raise CaseFailure(f"a word of {block:#x} changed at {offset:#x}")
    return cfg


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:08x} — the mutation table is stale")


# The store on its own, the store of a zero callback (stored like any other),
# and the null dungeon's whole fatal chain.
FIXED = [
    ("stores_callback", {"dungeon": DUNG_MEM, "fn": 0xF1D5DA7A}),
    ("stores_null_callback", {"dungeon": DUNG_MEM, "fn": 0}),
    ("null_dungeon_chain", {"dungeon": 0, "fn": 0x2ABCD001}),
]


def random_case(rng):
    """Null or planted dungeons with callbacks of every shape."""
    return {
        "dungeon": rng.choice([DUNG_MEM, DUNG_MEM, 0]),
        "fn": rng.choice([0, 1, _u32(-1), rng.randrange(1 << 32)]),
    }


def probe(exe, address, broken, over):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. Its emulators die on return, so only ever two are alive."""
    mutant = emu.Emu(str(exe))
    mrig = Rig(mutant)
    mutant.mu.mem_write(address, bytes([broken]))
    cfg = build(mutant, over)
    try:
        verify(mutant, mrig, cfg)
        return False
    except CaseFailure:
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    for name, over in FIXED:
        cfg = build(machine, over)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        cfg = build(machine, random_case(rng))
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}, case {made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} dungeon_set_callback")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = len(FIXED)
                while not caught and index < len(FIXED) + 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + 9000 + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()