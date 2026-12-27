# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x409a60 pool block requeue of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python pool_block_move_to_front.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00409A60

`FUN_00409a60` (0x409a60..0x409aa2, fastcall `EAX` a pool block and `EDX` its pool — the block's
`+0x14`, per the call setup in `pool_free_block` at 0x409b4c — plain `RET`), measured at the
disassembly:

    ECX = [EAX+0xc]                        ; the block's back neighbour, if any
    JZ done                                 ; none: return, nothing changes
    ESI = [ECX+8]                           ; that neighbour's slot count
    CMP ESI,[EDX+0x1c] / JL done            ; below the pool's per-block limit: leave it be
    ESI = [EAX+0x10]                        ; the block's forward neighbour
    [ECX+0x10] = ESI                        ; the neighbour skips the block
    if ESI != 0: [[forward]+0xc] = ECX      ; the next block takes it as its back neighbour
    else:        [EDX+0x2c] = ECX           ; with none, the pool tail becomes the neighbour
    T = [EDX+0x28]                          ; the pool's current front block
    [EAX+0x10] = T / [T+0xc] = EAX          ; the block links in front of it
    [EDX+0x28] = EAX / [EAX+0xc] = 0        ; and becomes the new front, its back cleared

The pool fields are those frontier-ring.md reads for `pool_block_take` (the `+0x28` current block,
the `+0x2c` tail, a block's count at `+8`, its links at `+0xc`/`+0x10`) and src-frontier.md line 22
names this call ("the count dropped under the block's lock"). d2d cites no line.

## The oracle

Each case plants a pool and four zeroed block records (the block itself, its back neighbour, an
optional forward neighbour and an optional extra front block), wires the chain fields and runs one
call; what is observed is every planted word of those records afterwards. Named cases cover the
no-back-neighbour, below-limit, equal-count-with-splice and tail-update paths; random builds vary
the counts around the limit and the shapes. `--mutation-check` plants one defect at a time in the
model and requires each to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x409A60
POOL_SIZE = 0x40                           # one allocation per record, four records plus the pool
LIMIT_FIELD = 0x1C                         # the pool's per-block slot limit
HEAD_FIELD = 0x28                          # the pool's current front block
TAIL_FIELD = 0x2C                          # the pool's tail
COUNT_FIELD = 0x8                          # a block's slot count
BACK_FIELD = 0xC                           # a block's back-neighbour link
FWD_FIELD = 0x10                           # a block's forward-neighbour link
CALL_LIMIT = 10000
NAME = "pool_block_move_to_front"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose planted words are not what the model says afterwards."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def initial_words(spec):
    """Every word the records hold before the call, from the case's shape."""
    pool = spec["pool"]
    block, back, forward, front = (spec[key] for key in ("block", "back", "forward", "front"))
    words = {
        pool + LIMIT_FIELD: spec["limit"],
        pool + HEAD_FIELD: spec["head_choice"],
        pool + TAIL_FIELD: block if spec["with_back"] else 0,
    }
    for address in (block, back, forward, front):
        for field in (COUNT_FIELD, BACK_FIELD, FWD_FIELD):
            words[address + field] = 0
    words[block + COUNT_FIELD] = spec["block_count"]
    words[back + COUNT_FIELD] = spec["back_count"]
    words[forward + COUNT_FIELD] = spec["forward_count"]
    words[front + COUNT_FIELD] = spec["front_count"]
    if spec["with_back"]:
        words[block + BACK_FIELD] = back
        words[back + FWD_FIELD] = block
        words[back + BACK_FIELD] = front
    if spec["with_forward"]:
        words[block + FWD_FIELD] = forward
        words[forward + BACK_FIELD] = block
    if spec["head_choice"] == front:
        words[front + FWD_FIELD] = back if spec["with_back"] else 0
    return words


def observed_cells(spec):
    """The planted words read back after the call."""
    cells = []
    for address in (spec["pool"], spec["block"], spec["back"], spec["forward"], spec["front"]):
        if address == spec["pool"]:
            cells.extend((address + LIMIT_FIELD, address + HEAD_FIELD, address + TAIL_FIELD))
        else:
            cells.extend((address + COUNT_FIELD, address + BACK_FIELD, address + FWD_FIELD))
    return cells


def model(spec, claim=None):
    """The planted words afterwards as the disassembly says."""
    words = initial_words(spec)
    pool = spec["pool"]
    block = spec["block"]

    back_off = BACK_FIELD if claim != "prev_next_swapped" else FWD_FIELD
    fwd_off = FWD_FIELD if claim != "prev_next_swapped" else BACK_FIELD
    neighbour = words.get(block + back_off, 0)
    next_block = words.get(block + fwd_off, 0)

    if neighbour:
        count_at = block + COUNT_FIELD if claim == "count_field_wrong" else neighbour + COUNT_FIELD
        count = wrap(words.get(count_at, 0))
        limit = wrap(words.get(pool + LIMIT_FIELD, 0))
        moves = (count < limit) if claim == "tail_check_inverted" else (count >= limit)
        if moves:
            words[neighbour + fwd_off] = next_block
            if next_block:
                words[next_block + back_off] = neighbour
            elif claim != "tail_update_skipped":
                words[pool + TAIL_FIELD] = neighbour
            head = words.get(pool + HEAD_FIELD, 0)
            words[block + fwd_off] = head
            if claim != "old_head_backlink_skipped":
                words[head + back_off] = block
            if claim != "head_not_updated":
                words[pool + HEAD_FIELD] = block
            if claim != "back_link_not_cleared":
                words[block + back_off] = 0

    return tuple(wrap(words.get(cell, 0)) for cell in observed_cells(spec))


class Rig:

    def __init__(self, machine):
        self.machine = machine

    def place(self, spec):
        """Plant the pool and the four block records with the case's chain."""
        machine = self.machine
        region = machine.alloc(5 * POOL_SIZE)
        spec["pool"] = region
        spec["block"] = region + POOL_SIZE
        spec["back"] = region + 2 * POOL_SIZE
        spec["forward"] = region + 3 * POOL_SIZE
        spec["front"] = region + 4 * POOL_SIZE
        spec["head_choice"] = spec[spec["head_choice_key"]]
        for address, value in initial_words(spec).items():
            machine.w32(address, value & 0xFFFFFFFF)

    def run(self, spec):
        """Call the body once and read the planted words back."""
        self.machine.call(FUNC, regs={"eax": spec["block"]}, edx=spec["pool"], limit=CALL_LIMIT)
        return tuple(
            wrap(int.from_bytes(self.machine.mu.mem_read(cell, 4), "little"))
            for cell in observed_cells(spec)
        )


def prepare(spec):
    """The shared fields."""
    spec.setdefault("with_back", True)
    spec.setdefault("with_forward", False)
    spec.setdefault("head_choice_key", "front")
    spec.setdefault("block_count", 3)
    spec.setdefault("back_count", 9)
    spec.setdefault("forward_count", 1)
    spec.setdefault("front_count", 2)
    spec.setdefault("limit", 6)
    return spec


def build(rig, seed):
    """A random case around the limit; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    with_back = rng.random() < 0.75
    limit = rng.choice((0, 4, 8, rng.getrandbits(31)))
    back_count = rng.choice((limit - 1, limit, limit + 1, rng.getrandbits(31) & 0x7FFFFFFF)) \
        if with_back else rng.getrandbits(31)
    head_key = rng.choice(("front", "back", "block"))
    spec = prepare({
        "with_back": with_back,
        "with_forward": rng.random() < 0.5,
        "head_choice_key": head_key,
        "block_count": rng.getrandbits(31),
        "back_count": back_count,
        "forward_count": rng.getrandbits(31),
        "front_count": rng.getrandbits(31),
        "limit": limit,
    })
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("a block with no back neighbour changes nothing", {"with_back": False}),
    ("a below-limit back neighbour leaves the chain alone",
     {"with_forward": True, "back_count": 5, "limit": 6}),
    ("an equal count splices the block out in front of the extra front block",
     {"with_forward": True, "head_choice_key": "front", "back_count": 6, "limit": 6}),
    ("the tail path makes the back neighbour the pool tail",
     {"with_back": True, "with_forward": False, "head_choice_key": "back",
      "back_count": 7, "limit": 6}),
)


CLAIMS = ("tail_check_inverted", "count_field_wrong", "prev_next_swapped", "tail_update_skipped",
          "head_not_updated", "back_link_not_cleared", "old_head_backlink_skipped")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got != wanted:
        raise CaseFailure(f"the planted words differ: got {got!r:.400}, want {wanted!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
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

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()