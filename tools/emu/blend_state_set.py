# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006b1f40 (blend_state_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python blend_state_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1f40

FUN_006b1f40 (`0x6b1f40..0x6b2013`, fastcall ECX the kind, plain `ret`)
sets the blend state and keeps the cache at `0x970e58`:

    006b1f40  MOV EAX,[0x970e58]              ; the blend cache
    006b1f45  TEST EAX,EAX / JZ 0x6b1f54      ; a 0 cache: run on
    006b1f4c  CMP ESI,EAX / JZ 0x6b2012       ; the cache holds the kind: the no-op
    006b1f54  LEA EAX,[ESI-1] / CMP EAX,3
    006b1f5a  JA 0x6b200c                     ; kinds outside 1..4: only the store
    006b1f60  JMP dword ptr [EAX*4 + 0x6b2014]
              ; the table (read from the PE image, 2026-12-18) holds
              ; 0x6b1f67, 0x6b1f8d, 0x6b1fb3, 0x6b1fd9, and each entry runs
              ; three calls through the device [0x970e78]'s vtable slot +0x58
              ; (the object first on the stack, the slot callee pops):
              ;   kind 1: (obj, 0x1b, 0) (obj, 0x13, 2) (obj, 0x14, 1)
              ;   kind 2: (obj, 0x1b, 1) (obj, 0x13, 2) (obj, 0x14, 2)
              ;   kind 3: (obj, 0x1b, 1) (obj, 0x13, 1) (obj, 0x14, 3)
              ;   kind 4: (obj, 0x1b, 1) (obj, 0x13, 5) (obj, 0x14, 6)
    006b200c  MOV [0x970e58],ESI              ; the store, on every path that ran on
    006b2012  POP ESI / RET

EAX at the `RET`: the cache word on the no-op, `kind - 1` on the store-only
path, and whatever the last device call leaves on the run path (the hook
decides it here; the stock slot's answer is outside the function).

Callers (`XrefsTo 0x6b1f40` on 2026-12-18): eighteen call sites in twelve
functions, the sprite and tile blitters (video-drivers.md). The floor tile
`FUN_006b9170` passes 1 with alpha 0xff else 4 (names.tsv, smack_floor_tile.py);
the draw-mode mapper `FUN_006b6680` runs the mapping video-drivers.md:529
describes ("the same mapping as `FUN_0050abf0`, with mode 6 alpha 0xff").
The sibling state setters are `filter_state_set` (`FUN_006b2030`, cache
`0x970e5c`) and the colour state helper `FUN_006b1ea0` (cache `0x970e54`,
the word this oracle watches beside the blend cache).

## The oracle

The device is a planted object with a planted vtable whose +0x58 slot is a
hooked sink; the two cache globals and the two words beside them are planted
per run. The call runs and the model replays the cache test, the kind gate,
the three device calls and the store against the ordered call log, the cache
words and the EAX the two deterministic paths leave.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B1F40
STOCK = bytes.fromhex("a1580e970085c0568bf174083bf00f84be000000"
                      "8d46ff83f8030f87ac000000")
CACHE = 0x970E58          # the blend state cache
CACHE_NEIGHBOUR = 0x970E54  # the colour state cache beside it (watched, untouched)
DEV_WORD = 0x970E78       # the device object pointer
DEV_NEIGHBOUR = 0x970E7C  # a word the function leaves alone (the offset mutant reads it)
SLOT = 0x58               # the device vtable slot the three calls go through
SENTINEL = 0x2A           # the word planted at CACHE_NEIGHBOUR
CALL_LIMIT = 20000

SEQ = {1: ((0x1B, 0), (0x13, 2), (0x14, 1)),
       2: ((0x1B, 1), (0x13, 2), (0x14, 2)),
       3: ((0x1B, 1), (0x13, 1), (0x14, 3)),
       4: ((0x1B, 1), (0x13, 5), (0x14, 6))}


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                   # (kind, arguments) in call order
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        self.dev = _u32(machine.alloc(0x10))
        vt = _u32(machine.alloc(0xA0))
        self.sink = _u32(machine.alloc(0x10))
        machine.w32(self.dev, vt)
        machine.w32(vt + SLOT, self.sink)
        machine.hook(self.sink, self._dev, 3)

    def _dev(self, e):
        self.log.append(("dev", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
        return 0


def watched():
    """The dwords the model compares: the two caches and the two device words."""
    return [CACHE, CACHE_NEIGHBOUR, DEV_WORD, DEV_NEIGHBOUR]


def build(machine, rig, seed, **overrides):
    """Plant the caches and the device words for one run."""
    rng = random.Random(seed)
    cfg = {"kind": rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 0xFFFFFFFF, 0x80000000)),
           "cache": rng.choice((0, 0, 0, 1, 2, 3, 4, 7, 0xFFFFFFFF))}
    cfg.update(overrides)
    machine.w32(CACHE, _u32(cfg["cache"]))
    machine.w32(CACHE_NEIGHBOUR, SENTINEL)
    machine.w32(DEV_WORD, rig.dev)
    machine.w32(DEV_NEIGHBOUR, _u32(rig.dev + 0x40))
    return dict(cfg, dev=rig.dev, dev2=_u32(rig.dev + 0x40))


def expected(cfg, claim, state):
    """Replay the cache test, the gate, the calls and the store, one defect planted."""
    log = []
    kind = _u32(cfg["kind"])
    cache = state[CACHE]

    if claim == "cache_zero_counts_as_hit":
        hit = cache == kind or cache == 0
    elif claim == "cache_hit_ignored":
        hit = False
    elif claim == "cache_hit_inverted":
        hit = cache != kind and cache != 0
    else:
        hit = cache != 0 and cache == kind
    eax = None                       # the run path: the last callee's answer
    if not hit:
        dev = _u32(state[DEV_NEIGHBOUR]) if claim == "dev_word_wrong" else _u32(cfg["dev"])
        index = _u32(kind) if claim == "range_off_by_one" else _u32(kind - 1)
        if index <= 3:
            state_no = index + 1
            if claim == "s2_s3_swapped" and state_no in (2, 3):
                state_no = {2: 3, 3: 2}[state_no]
            first, second, tail = SEQ[state_no]
            if claim == "s1_1b_arg" and state_no == 1:
                first = (0x1B, 1)
            if claim == "s2_13_arg" and state_no == 2:
                second = (0x13, 5)
            if claim == "s3_13_arg" and state_no == 3:
                second = (0x13, 2)
            if claim == "s4_tail_arg" and state_no == 4:
                tail = (0x14, 1)
            if claim == "tail_arg_wrong":
                tail = (0x14, 2)
            calls = [first, second, tail]
            if claim == "calls_reordered":
                calls = [second, first, tail]
            for num, arg in calls:
                if claim == "first_call_dropped" and (num, arg) == first:
                    continue
                if claim == "second_call_dropped" and (num, arg) == second:
                    continue
                if claim == "third_call_dropped" and (num, arg) == tail:
                    continue
                num_out = 0x15 if claim == "tail_id_wrong" and (num, arg) == tail else num
                log.append(("dev", dev, num_out, arg))
        else:
            eax = kind if claim == "range_path_eax_kind" else _u32(kind - 1)
        if claim == "store_dropped":
            pass
        elif claim == "store_off_by_one":
            state[CACHE] = _u32(kind + 1)
        elif claim == "cache_word_wrong":
            state[CACHE_NEIGHBOUR] = kind    # the port stores the wrong global
        else:
            state[CACHE] = kind
    elif claim == "no_op_eax_zeroed":
        eax = 0
    else:
        eax = cache
    return log, _u32(eax) if eax is not None else None


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    addresses = watched()
    before = {a: machine.r32(a) for a in addresses}
    eax = machine.call(FUNC, ecx=_u32(cfg["kind"]), limit=CALL_LIMIT)

    state = dict(before)
    want, want_eax = expected(cfg, claim, state)
    if rig.log != want:
        raise CaseFailure(f"call log: got {rig.log} want {want}")
    for address in addresses:
        got = machine.r32(address)
        if got != state[address]:
            raise CaseFailure(f"word {address:08x}: got {got:08x} want {state[address]:08x}")
    if want_eax is not None and _u32(eax) != want_eax:
        raise CaseFailure(f"eax: got {_u32(eax):08x} want {want_eax:08x}")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("state_one", {"kind": 1, "cache": 0}),
    ("state_two", {"kind": 2, "cache": 0}),
    ("state_three", {"kind": 3, "cache": 0}),
    ("state_four", {"kind": 4, "cache": 0}),
    ("cache_hit_one", {"kind": 1, "cache": 1}),
    ("cache_hit_four", {"kind": 4, "cache": 4}),
    ("cache_miss", {"kind": 4, "cache": 1}),
    ("zero_kind", {"kind": 0, "cache": 0}),
    ("five_after_two", {"kind": 5, "cache": 2}),
    ("five_from_empty", {"kind": 5, "cache": 0}),
    ("wild_word", {"kind": 0xFFFFFFFF, "cache": 0xFFFFFFFF}),
    ("seven_to_two", {"kind": 2, "cache": 7}),
)

CLAIMS = ("cache_hit_ignored", "cache_hit_inverted", "cache_zero_counts_as_hit",
          "store_dropped", "store_off_by_one", "cache_word_wrong",
          "range_off_by_one", "first_call_dropped", "second_call_dropped",
          "third_call_dropped", "calls_reordered", "tail_id_wrong", "tail_arg_wrong",
          "s1_1b_arg", "s2_13_arg", "s3_13_arg", "s4_tail_arg", "s2_s3_swapped",
          "dev_word_wrong", "no_op_eax_zeroed", "range_path_eax_kind")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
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

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, rig, 613_077 + index * 83, **over)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, rig, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_006b1f40 blend_state_set")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 613_077 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {613_077 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 613_077 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006b1f40.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()