"""events_run_missile_timers — game.exe 1.14d, FUN_00541240 (222 bytes).

    cd tools/emu && .venv/bin/python events_run_missile_timers.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00541240

One of the five class runners `FUN_005414d0` pumps each frame (game-frontier.md
records siblings `events_run_class0` at 0x540f60 and `events_run_class3` at
0x541160): EAX the event-node list, ECX the game (its +0xa8 word is the
current frame), EBX the event block whose +0xa18 word is the loop cursor, one
stack word selecting the mode, RET 4. This runner's null-callback default is
`FUN_005adcc0`, the missile-timer step (missiles.md:1286); the other four run
the unit, monster, object and item tables.

Reading (Disasm 0x541240 0x541340, 2026-12-19):

- The stack word picks the mode: non-zero runs only the nodes whose frame
  word (+4) equals the game's +0xa8 and drops each processed node; zero runs
  the whole list and drops a processed node only when its flag bit 3 (0x8) is
  set. A null list answers straight away.
- Per processed node the block cursor takes the node's +0x1c successor, the
  node's flag word gains bit 0 (`OR` 1 at 0x541278/0x5412cf), the node runs —
  its +0x2c callback with ECX the game, EDX the node's +0x8 owner and the
  three pushed words byte at [+0], [+0x14] and [+0x18]; a null callback falls
  through to `FUN_005adcc0` (ECX the game, EDX the owner, one stack word),
  which missiles.md:1286 documents as the timer step with its argument
  ignored — then bit 0 is cleared (`AND` 0xfffe at 0x5412a4/0x5412fb) and the
  node is dropped or kept per the mode.
- The loop re-reads the cursor from [EBX+0xa18] each turn, so a node's
  successor must already sit there; `FUN_00540cd0` (the drop) reads the
  node in ESI itself (its head bytes are `movzx eax,[esi+2]`). The function
  answers nothing: EAX is whatever the last callee left.

The oracle plants an object with a frame word, an event block of 0xa20 bytes
and up to four chained nodes with distinctive type/flag/frame/owner/argument
words, calls the function once per case through machine.call, and hooks the
three callees — the node callback (a real address stood in for), the timer
default and the drop. It claims the ordered call log with each node's own
identity words, the final flag word of every node (bit 0 cleared by design),
the cleared cursor slot and EIP/ESP at RET_MAGIC.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x541240
STOCK = bytes.fromhex("558bec837d08005657")
assert len(STOCK) == 9, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 5000
BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
OBJ_MEM = emu.HEAP + 0x61000                 # the game stand-in, its frame word at +0xa8
BLOCK_MEM = emu.HEAP + 0x62000               # the event block, the cursor slot at +0xa18
NODES = emu.HEAP + 0x63000                   # the node chain, 0x30 bytes each
OBJ_FRAME = 0xA8                             # the game's current-frame word
CURSOR = BLOCK_MEM + 0xA18                   # the loop cursor slot
DROP = 0x540CD0              # the node drop: reads the node in ESI, no stack words
DEFAULT = 0x5ADCC0           # the missile-timer default: one stack word it ignores (RET 4)
CALLBACK = 0x620BB0          # a real address stood in for the node's +0x2c callback
#                       (unit_roomtype, called by nothing here): ECX, EDX and three words


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with its three callees hooked: each
    logs the identity words it receives and answers 0 — the function uses no
    answer, so what the log proves is who was called with what."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(CALLBACK, self._callback, 3)
        machine.hook(DEFAULT, self._default, 1)
        machine.hook(DROP, self._drop, 0)

    def _callback(self, e):
        """The node's own callback: ECX the game, EDX the owner word, then the
        three pushed words — byte at [+0] first."""
        self.log.append(("callback", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                         _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
        return 0

    def _default(self, e):
        """FUN_005adcc0: ECX the game, EDX the owner word, one stack word."""
        self.log.append(("default", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
        return 0

    def _drop(self, e):
        """FUN_00540cd0: the node in ESI, nothing on the stack."""
        self.log.append(("drop", _u32(e.mu.reg_read(UC_X86_REG_ESI))))
        return 0


def build(machine, rig, seed, **overrides):
    """Plant the game stand-in with its frame word (and a different word at
    +0xa4) and the zeroed event block."""
    rng = random.Random(seed)
    cfg = {"mode": rng.choice((0, 1)),
           "frame": rng.choice((3, 9, 0x2A, 0xBEEF, 0xFFFFFFF4)),
           "other_word": rng.choice((0, 7, 0x2A, 0xFFFF, 0xFACE)),
           "n_nodes": rng.randint(1, 4),
           "nodes": [{"type": rng.choice((0, 1, 5, 0xB, 0xFE)),
                      "flags": rng.choice((0, 1, 8, 9, 0xFFFF, 0x2A)),
                      "frame_off": rng.choice((0, -1, 1, -2, 2, 0x100)),
                      "owner": rng.choice((0xA11CE000, OBJ_MEM + 4, 0, 0xB0B0B0B0)),
                      "arg1": rng.choice((0, 3, 0xCAFE, 0xFFFFFFF1, 0x7FFFFFFF)),
                      "arg2": rng.choice((0, 4, 0xBEEF, 0xFACE, 0x80000001)),
                      "cb": rng.choice((CALLBACK, CALLBACK, 0))}
                     for _ in range(4)]}
    cfg.update(overrides)
    machine.mu.mem_write(OBJ_MEM, pattern(0x200, seed))
    machine.w32(OBJ_MEM + OBJ_FRAME, _u32(cfg["frame"]))
    machine.w32(OBJ_MEM + 0xA4, _u32(cfg["other_word"]))
    machine.mu.mem_write(BLOCK_MEM, bytes(0xA20))
    return dict(cfg)


def plant(machine, cfg):
    """Write the node chain into memory, each node a full 0x30 image with its
    distinctive words; the chain ends at a null successor."""
    for i in range(cfg["n_nodes"]):
        node = cfg["nodes"][i]
        base = NODES + 0x30 * i
        image = bytearray(0x30)
        image[0] = node["type"] & 0xFF
        flags = _u32(node["flags"]) & 0xFFFF
        image[2:4] = (flags.to_bytes(2, "little"))
        succ = NODES + 0x30 * (i + 1) if i + 1 < cfg["n_nodes"] else 0
        for off, value in ((4, _u32(cfg["frame"]) + node["frame_off"]),
                           (8, _u32(node["owner"])), (0x14, _u32(node["arg1"])),
                           (0x18, _u32(node["arg2"])), (0x1C, succ),
                           (0x2C, _u32(node["cb"]))):
            image[off:off + 4] = value.to_bytes(4, "little")
        machine.mu.mem_write(base, bytes(image))
    return [NODES + 0x30 * i for i in range(cfg["n_nodes"])]


def expected(cfg, claim):
    """Replay the mode gate, the filter and the per-node run from the planted
    inputs alone. Returns (log, final_flags)."""
    log = []
    frame = _u32(cfg["frame"])
    timed = cfg["mode"] != 0
    if claim == "untimed_filter_applied" and not timed:
        timed = True
    word = _u32(cfg["other_word"]) if claim == "timed_frame_word_wrong" else frame
    final = [_u32(node["flags"]) & 0xFFFF for node in cfg["nodes"]]
    for i, node in enumerate(cfg["nodes"][:cfg["n_nodes"]]):
        head = NODES + 0x30 * i
        if timed:
            keep = _u32(frame + node["frame_off"]) == word
            if claim == "timed_filter_dropped":
                keep = True
        else:
            keep = True
        if not keep:
            continue
        owner = _u32(node["owner"])
        a1, a2 = _u32(node["arg1"]), _u32(node["arg2"])
        if node["cb"]:
            if claim == "dispatch_args_swapped":
                a1, a2 = a2, a1
            ecx = BLOCK_MEM if claim == "callback_receives_block" else OBJ_MEM
            log.append(("callback", ecx, owner, _u32(node["type"]), a1, a2))
        elif claim == "default_owner_from_arg1":
            log.append(("default", OBJ_MEM, a1, _u32(node["type"])))
        else:
            log.append(("default", OBJ_MEM, owner, _u32(node["type"])))
        drop = timed or node["flags"] & 8 != 0
        if claim == "timed_drop_gated_by_bit3":
            drop = node["flags"] & 8 != 0
        elif claim == "untimed_drop_never":
            drop = False
        elif claim == "untimed_always_drops":
            drop = True
        if drop:
            log.append(("drop", head))
        flags = _u32(node["flags"]) | 1
        final[i] = flags if claim == "running_flag_not_cleared" else flags & 0xFFFE
    return log, final[:cfg["n_nodes"]]


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    heads = plant(machine, cfg)
    want_log, want_flags = expected(cfg, claim)
    eax_head = _u32(heads[0]) if heads else 0
    machine.call(FUNC, _u32(cfg["mode"]), ecx=OBJ_MEM, limit=CALL_LIMIT,
                 regs={"eax": eax_head, "ebx": BLOCK_MEM})
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    if _u32(machine.r32(CURSOR)) != 0:
        raise CaseFailure(f"the cursor slot ended at {machine.r32(CURSOR):#x}")
    if rig.log != want_log:
        first = next((i for i in range(min(len(rig.log), len(want_log)))
                      if rig.log[i] != want_log[i]), None)
        raise CaseFailure(f"call log differs at entry {first}: got {rig.log} want {want_log}")
    for i, want in enumerate(want_flags):
        got = _u32(machine.r32(heads[i] + 2)) & 0xFFFF
        if got != want:
            raise CaseFailure(f"node {i} flag word: got {got:#x} want {want:#x}")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


CALL = CALLBACK
FIXED = [
    ("null_head_timed", {"mode": 1, "n_nodes": 0}),
    ("null_head_untimed", {"mode": 0, "n_nodes": 0}),
    ("timed_all_match", {"mode": 1, "frame": 9, "other_word": 0x2A, "n_nodes": 3,
                        "nodes": [{"type": 5, "flags": 0, "frame_off": 0, "owner": 0xA11CE000,
                                   "arg1": 3, "arg2": 4, "cb": CALL}] * 3}),
    ("timed_mixed_frames", {"mode": 1, "frame": 9, "other_word": 7, "n_nodes": 3,
                            "nodes": [{"type": 5, "flags": 0, "frame_off": off,
                                       "owner": 0x1000 + i, "arg1": 3, "arg2": 4,
                                       "cb": CALL}
                                      for i, off in enumerate((-1, 0, 1))]}),
    ("untimed_all_run", {"mode": 0, "frame": 9, "n_nodes": 3,
                        "nodes": [{"type": 1, "flags": 0, "frame_off": off,
                                   "owner": 0xB0B0B000 + i, "arg1": 6, "arg2": 7,
                                   "cb": CALL}
                                  for i, off in enumerate((-5, 4, 0))]}),
    ("untimed_bit3_drops", {"mode": 0, "frame": 9, "n_nodes": 2,
                            "nodes": [{"type": 2, "flags": 8, "frame_off": 3,
                                       "owner": 0xC10C0000, "arg1": 8, "arg2": 9, "cb": CALL},
                                      {"type": 2, "flags": 0x2A, "frame_off": -3,
                                       "owner": 0xD0D0D0D0, "arg1": 9, "arg2": 8, "cb": CALL}]}),
    ("default_timed", {"mode": 1, "frame": 3, "other_word": 0, "n_nodes": 2,
                       "nodes": [{"type": 0xFE, "flags": 0x8000, "frame_off": 0,
                                  "owner": 0xE1E1E1E1, "arg1": 0xFACE, "arg2": 0xBEEF,
                                  "cb": 0},
                                 {"type": 3, "flags": 9, "frame_off": 1,
                                  "owner": 0xF2F2F2F2, "arg1": 0xCAFE, "arg2": 0xFFFFFFF1,
                                  "cb": 0}]}),
    ("default_untimed_drop", {"mode": 0, "frame": 3, "n_nodes": 2,
                              "nodes": [{"type": 0xFE, "flags": 8, "frame_off": -1,
                                         "owner": 0xA5A5A5A5, "arg1": 0xFACE,
                                         "arg2": 0xBEEF, "cb": 0},
                                        {"type": 1, "flags": 0, "frame_off": 0,
                                         "owner": OBJ_MEM + 8, "arg1": 0x7FFFFFFF,
                                         "arg2": 0x80000001, "cb": CALL}]}),
    ("flag_low_bits_planted", {"mode": 0, "frame": 3, "n_nodes": 1,
                               "nodes": [{"type": 0xB, "flags": 0xFFFF, "frame_off": 2,
                                          "owner": 0x7FFFFFFF, "arg1": 0xFFFFFFF1,
                                          "arg2": 0x80000001, "cb": CALL}]}),
]


CLAIMS = [
    "timed_filter_dropped", "timed_frame_word_wrong", "timed_drop_gated_by_bit3",
    "untimed_filter_applied", "untimed_drop_never", "untimed_always_drops",
    "running_flag_not_cleared", "default_owner_from_arg1", "dispatch_args_swapped",
    "callback_receives_block",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261219)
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
        cfg = build(machine, rig, 500_500 + index * 83, **over)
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
    print(f"ok: {made} cases for FUN_00541240 events_run_missile_timers")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_500 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {500_500 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_500 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00541240.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()