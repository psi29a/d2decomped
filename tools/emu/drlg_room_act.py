# SPDX-License-Identifier: GPL-3.0-or-later
r"""drlg_room_act against game.exe (FUN_0066c0b0).

    cd tools/emu
    (timeout 300 .venv/bin/python -u drlg_room_act.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0066c0b0

FUN_0066c0b0 (drlg.md's helper list: "the room's act") is a fastcall on the
room in ECX with a plain RET. It answers `[[[room+0x58]+0x1b4]` - the room's
level's act - and each of the two loads plus the final read has its own fatal
line: 0x42b for a null room, 0x42c for a null level, 0x42d for a null act.
All three push their line and jump into one shared chain: the probe call
FUN_00408090, the report call FUN_00408a60 with string 0x6cc837 (the caller's
ADD ESP,0xc pops for it), then exit(-1) through the thunk 0x681e09.

game.exe never returns from that chain, so here the exit hook raises and ends
the run: the observables are which line reached the probe, the report's words
and the exit code - a faithful stand-in for the exit itself. The fall-through
past exit is deliberately not modelled; it only runs under hooks.

drlg_room.py runs this address in its helper sweep with four suite-wide
mutations, none of which bends this function's own model; this oracle adds a
tagged model with per-function mutants and the named entry the gap map asks
for. Nine mutants - the three checks inverted, each fatal line's low byte
raised by one, the report string one byte up, and both offsets read four bytes
off (+0x5c for the level, +0x1b0 for the act) - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`.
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

FUNC = 0x66C0B0
ROOM_OFFSET = 0x58                   # the room's level pointer
ACT_OFFSET = 0x1B4                   # the level's act word
PROBE_F = 0x408090                   # the fatal chain's first call; RET 0
REPORT_F = 0x408A60                  # its report call; the caller pops for it
EXIT_F = 0x681E09                    # exit(-1)'s thunk
REPORT_STRING = 0x6CC837             # the chain's string constant
LINES = {"room": 0x42B, "level": 0x42C, "act": 0x42D}
CALL_LIMIT = 10000

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("room_check_inverted", 0x66C0B2, 0x75, 0x74),           # the room null test
    ("room_line_42c", 0x66C0B5, 0x2B, 0x2C),                 # the room fatals as the level's line
    ("report_string_plus_one", 0x66C0C0, 0x37, 0x38),        # the string pointer's low byte
    ("level_offset_5c", 0x66C0D5, 0x58, 0x5C),               # the level read four bytes off
    ("level_check_inverted", 0x66C0D8, 0x75, 0x74),          # the level null test
    ("level_line_42d", 0x66C0DB, 0x2C, 0x2D),                # the level fatals as the act's line
    ("act_offset_1b0", 0x66C0E3, 0xB4, 0xB0),                # the act read four bytes off
    ("act_check_inverted", 0x66C0E9, 0x75, 0x74),            # the act null test
    ("act_line_42e", 0x66C0EC, 0x2D, 0x2E),                  # the act fatals a line up
]


def _u32(value):
    return value & MASK


BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

ROOM_MEM = emu.HEAP + 0x10000       # the room block the fixture plants
LEVEL_MEM = emu.HEAP + 0x20000      # the level block the fixture plants
KEEP = 0xA5A5A5A5


class Halted(Exception):
    """The exit hook ended the run, the way game.exe's own exit would."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """Hooks the fatal chain's three callees; records each call and stops at
    the exit, as the real exit(-1) does."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(PROBE_F, self._probe, 0)     # its line word stays for ADD ESP,0xc
        machine.hook(REPORT_F, self._report, 0)   # the caller pops its words itself
        machine.hook(EXIT_F, self._exit, 1)       # consumes the -1, then ends the run

    def _probe(self, machine):
        self.log.append(("probe", _u32(machine.arg(0))))
        return KEEP

    def _report(self, machine):
        self.log.append(("report", _u32(machine.arg(0)), _u32(machine.arg(1)),
                         _u32(machine.arg(2))))
        return 0

    def _exit(self, machine):
        code = _u32(machine.arg(0))
        self.log.append(("exit", code))
        raise Halted(code)


def expected(cfg):
    """The call log and the final EAX: a transcription of the two loads and
    their three fatal lines."""
    if cfg["null_room"]:
        return {"log": [("probe", LINES["room"]),
                        ("report", REPORT_STRING, KEEP, LINES["room"]),
                        ("exit", _u32(-1))], "halt": True}
    act = 0 if cfg["null_act"] else cfg["act"]
    line = LINES["level"] if cfg["null_level"] else (LINES["act"] if cfg["null_act"] else None)
    if line is not None:
        return {"log": [("probe", line),
                        ("report", REPORT_STRING, KEEP, line),
                        ("exit", _u32(-1))], "halt": True}
    return {"log": [], "eax": act}


def build(machine, over):
    """Plant the room and level blocks; return the config the model replays."""
    cfg = {"null_room": False, "null_level": False, "null_act": False,
           "act": 0x610A}
    cfg.update(over)
    machine.mu.mem_write(ROOM_MEM, KEEP.to_bytes(4, "little") * 96)
    machine.mu.mem_write(LEVEL_MEM, KEEP.to_bytes(4, "little") * 224)
    if not cfg["null_room"]:
        machine.w32(ROOM_MEM + ROOM_OFFSET, 0 if cfg["null_level"] else LEVEL_MEM)
    machine.w32(LEVEL_MEM + ACT_OFFSET, 0 if cfg["null_act"] else cfg["act"])
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    before = (machine.read(ROOM_MEM, 384), machine.read(LEVEL_MEM, 896))
    want = expected(cfg)
    halted = None
    try:
        machine.call(FUNC, ecx=0 if cfg["null_room"] else ROOM_MEM,
                     limit=CALL_LIMIT)
    except Halted as stop:
        halted = stop.code
    except RuntimeError as err:            # no case here expects a fault
        raise CaseFailure(f"the run faulted ({err}) but the model returns") from None
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if "halt" in want:
        if halted is None:
            raise CaseFailure("the model halts at exit but the run returns")
        if _u32(halted) != _u32(-1):
            raise CaseFailure(f"exit code: got {halted:#x} want -1")
    else:
        if halted is not None:
            raise CaseFailure(f"the run halted at exit but the model returns "
                              f"{want['eax']:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                              f"want {BASE:#x}")
        if _u32(machine.mu.reg_read(UC_X86_REG_EAX)) != _u32(want["eax"]):
            raise CaseFailure(f"eax: got {_u32(machine.mu.reg_read(UC_X86_REG_EAX)):08x} "
                              f"want {_u32(want['eax']):08x}")
    for block, start in ((ROOM_MEM, 0), (LEVEL_MEM, 1)):
        after = machine.read(block, len(before[start]))
        if after != before[start]:
            raise CaseFailure(f"a word of {block:#x} changed")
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


# The act answering on its own, and each of the three null words halting on
# its own line.
FIXED = [
    ("act_returns", {"act": 0x610A}),
    ("null_room_halts", {"null_room": True, "act": 0x7BEE1}),
    ("null_level_halts", {"null_level": True, "act": 0x2CDEF}),
    ("null_act_halts", {"null_act": True}),
]


def random_case(rng):
    """Each slot independently nullable (a null room hides the rest), acts of
    every shape."""
    return {
        "null_room": rng.random() < 0.2,
        "null_level": rng.random() < 0.3,
        "null_act": rng.random() < 0.3,
        "act": rng.choice([1, _u32(-1), 0x80000000, rng.randrange(1 << 32)]),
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
    print(f"ok: {made} cases for FUN_{FUNC:08x} drlg_room_act")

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