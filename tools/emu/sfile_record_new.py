# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00418f20 (sfile_record_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_record_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418f20

FUN_00418f20 (`0x418f20..0x418f94`, 112 bytes, three stack dwords at
[EBP+8]/[EBP+C]/[EBP+10], the object in ECX, `ret 0xc`) builds one SFile
handle record (`.?AUFILEREC@@`, storm-file.md):

1. `SMemAlloc` (`storm_mem_alloc`, FUN_00413020) runs with size = second
   argument + 0x158, file 0x7083c0, line -2 and the third argument ORed with
   8; a null block leaves ESI at 0.
2. On a real block seven words are written: zeros at +0, +4, +0x10c, +0x114,
   +0x12c and +0x138, and -1 at +0x110 (the archive-member marker for the OS
   file handle).
3. The first stack argument being nonzero, FUN_00417b80 (the list linker)
   runs with ECX = the object's saved value and the record (even when the
   block was null), the first argument and 0 on the stack; its answer is
   unused. EAX hands back the record or 0.

## The oracle

The fixed list covers a normal record, no link, a null allocation with and
without a first argument, and a zero third argument (the OR gives 8). Random
cases vary the size and flag arguments; the block comes back junk-filled so
every initialized word is observed against something else. Expectations are
computed from the inputs before the call; memory and the hook log are compared
afterwards.

`--mutation-check` flips one expectation per defect: `alloc_size_wrong`,
`flag_or_dropped`, `handle_marker_missing`, `fields_init_skipped`,
`link_skipped_on_null_block`, `link_args_swapped`, `returns_the_list_head`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x418F20
MEM_ALLOC = 0x413020        # storm_mem_alloc; hooked with a junk-filled fake block
LINKER = 0x417B80           # list linker; hooked, records ECX and the stack dwords
RECORD_SIZE = 0x158         # what the alloc size adds to the second argument
FILE_ARG = 0x7083C0         # the file name constant SMemAlloc is given
LINE_ARG = (-2 & 0xFFFFFFFF)
INIT_WORDS = (0, 4, 0x10C, 0x114, 0x12C, 0x138)   # dwords set to zero on a real block
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.script = {"block": 0}       # what MEM_ALLOC hands back for this case
        self.allocs = []                 # (size, file, line, flags) of MEM_ALLOC calls
        self.links = []                  # (ecx, record, list, mode) of LINKER calls

    def install(self):
        m = self.machine

        def mem_alloc(e):
            args = [_u32(e.arg(i)) for i in range(4)]
            self.allocs.append(tuple(args))
            block = _u32(self.script["block"])
            if block:
                # junk so every initialized word is observed against something else
                seed = (block >> 2) & 0x7FFFFFFF
                for i in range((RECORD_SIZE + 8) // 4):
                    m.w32(block + 4 * i, (seed + i * 0x9E3779B9) & 0xFFFFFFFE ^ 0x1)
            return block

        def link(e):
            ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            self.links.append((ecx, _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        m.hook(MEM_ALLOC, mem_alloc, 4)
        m.hook(LINKER, link, 3)


def build(machine, seed, **overrides):
    cfg = {"list_ptr": _u32(machine.alloc(0x10)), "size_arg": 0x100,
           "flags_arg": 0, "obj": _u32(machine.alloc(0x10)), "block_present": True}
    cfg.update(overrides)
    return cfg


def verify(machine, rig, cfg, claim=None):
    rig.allocs.clear()
    rig.links.clear()

    list_ptr = _u32(cfg["list_ptr"])
    size_arg = _u32(cfg["size_arg"])
    flags_arg = _u32(cfg["flags_arg"])
    obj = _u32(cfg["obj"])

    rig.script = {"block": _u32(machine.alloc(0x200)) if cfg["block_present"] else 0}
    block = _u32(rig.script["block"])
    pre = {off: machine.r32(block + off) for off in (*INIT_WORDS, 0x110)} if block else {}

    machine.call(FUNC, list_ptr, size_arg, flags_arg, ecx=obj, limit=CALL_LIMIT)
    eax = _u32(machine.mu.reg_read(UC_X86_REG_EAX))

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    # SMemAlloc's four arguments
    size_want = _u32(size_arg + RECORD_SIZE) if claim != "alloc_size_wrong" else size_arg
    flags_want = (flags_arg | 8) if claim != "flag_or_dropped" else flags_arg
    require("alloc call", rig.allocs, [(size_want, FILE_ARG, LINE_ARG, flags_want)])

    # the record's initialized words; a null block leaves them at junk
    if block:
        if claim == "fields_init_skipped":                       # bug: nothing is written
            for off, value in pre.items():
                require(f"word +{off:#x} untouched", machine.r32(block + off), value)
        else:
            for off in INIT_WORDS:
                require(f"word +{off:#x} zeroed", machine.r32(block + off), 0)
            marker = 0 if claim == "handle_marker_missing" else 0xFFFFFFFF
            require("handle marker at +0x110", machine.r32(block + 0x110), _u32(marker))

    # the linker runs whenever the first argument is nonzero, even on a null block
    linked = list_ptr != 0
    if claim == "link_skipped_on_null_block" and not block:
        linked = False                                           # bug: a null block skips it
    if linked:
        record = list_ptr if claim == "returns_the_list_head" else block
        swapped = claim == "link_args_swapped"
        first, second = (list_ptr, _u32(record)) if swapped else (_u32(record), list_ptr)
        want = [(obj, first, second, 0)]
    else:
        want = []
    require("link call", rig.links, want)

    # EAX hands back the record or zero; on a null allocation it stays 0
    returned = _u32(list_ptr) if claim == "returns_the_list_head" else block
    require("return value", eax, _u32(returned))


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (block {cfg.get('list_ptr')}): {err}") from None


FIXED = (
    ("normal", {}),
    ("no_link", {"list_ptr": 0}),
    ("null_block_linked", {"block_present": False}),
    ("null_block_no_link", {"block_present": False, "list_ptr": 0}),
    ("zero_flags", {"flags_arg": 0, "size_arg": 0x40}),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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

    made = 0
    for _name, over in FIXED:
        cfg = build(machine, 9_000_301 + made * 101, **over)
        run_case(machine, rig, cfg)
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        cfg = build(machine, args.seed + made)
        cfg["size_arg"] = rng.randrange(0x400)
        cfg["flags_arg"] = rng.randrange(0xFFFF) & ~8      # the OR must still set bit 3
        if rng.randrange(10) == 0:
            cfg["block_present"] = False
        run_case(machine, rig, cfg)
        made += 1
    print(f"ok: {made} cases for FUN_00418f20 sfile_record_new")

    if args.mutation_check:
        claims = ("alloc_size_wrong", "flag_or_dropped", "handle_marker_missing",
                  "fields_init_skipped", "link_skipped_on_null_block", "link_args_swapped",
                  "returns_the_list_head")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 9_000_301 + probe * 101, **FIXED[probe][1])
                else:
                    cfg = build(machine, args.seed + 8000 + probe)
                    if probe % 3 == 0:
                        cfg["block_present"] = False
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00418f20.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()