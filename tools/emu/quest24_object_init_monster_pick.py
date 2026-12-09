# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058e830 (Objects.txt InitFn slot 79: draws a MonStats class for quest 0x24) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest24_object_init_monster_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058e830

FUN_0058e830 is reached only through the Objects.txt `InitFn` dispatch: table
0x731bc0, slot 79 (the last one that passes the `< 0x50` gate), called at
0x54f6f9 from FUN_0054f5d0 (add_object; ECX a stack block holding the object,
its record, the game and the room — function-ids.md's row for 0x731bc0). It
reads one field of that block:

    ctx = *block                       ; the context pointer at the block's first word
    rec = FUN_00543640(ctx, 0x24)      ; the quest record for kind 0x24, Eve of Destruction
                                       ; (quests.md's table; a null record would fault on the
                                       ; next load and no traced caller passes one)
    data = rec + 0x18                  ; its data block

If data + 0xa0 is already set, the function stops there. Otherwise it draws at
most ten MonStats class ids (v in [1, count), from the seed block reached through
rec + 4 and then + 0x10f4 plus 0x18 — the same LCG rule as state_step_chance_round
and FUN_005869f0), storing each draw into data + 0xa4 and checking row v of the
MonStats table ([[0x744304] + 0xa78], stride 0x1a8, count at + 0xa80): its byte
+ 0xe (the SwitchAI column) masked by [0x6CE280] (0x40 in stock). The first row
carrying that bit sets data + 0xa0 and ends the draws. After the loop, a flag
still clear gets set to 1 there and data + 0xa4 is forced back to 0; either way
FUN_005537D0(ctx, 0, 0, FUN_0058E180) fires — the quest_prisoner_packet handler
(names.tsv 0x58e120; the C++ port sends that packet carrying quest 0x24 and the
data + 0xa4 word).

The model below re-implements only the observable contract: which flag byte,
which stored word, how far the LCG advanced, and the event call's arguments.
Five mutants stand against it. Each case builds its own fake world (context,
quest system, record, data block, seed block, MonStats rows) and makes one
machine call with the block pointer in ECX; only FUN_005537D0 is hooked, so
lookup, the seed getter and the rng run game.exe's real code.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58E830
EVENT = 0x5537D0
HANDLER = 0x58E180          # the pushed handler FUN_0058E180 (d2d_quest_prisoner_packet)
QUEST_KIND = 0x24           # Eve of Destruction (quests.md's table)
MULT = 0x6AC690C5
ROW_SIZE = 0x1A8            # MonStats row stride (collision.md)
MASK_ADDR = 0x6CE280        # the bit-table entry, 0x40 in stock
GAME_PTR = 0x744304         # absolute slot holding the game pointer
M32 = 0xFFFFFFFF
DRAW_CAP = 10               # CMP EDI, 0xa at 0x58e870


class CaseFailure(Exception):
    pass


def lcg_step(state):
    """One step of the D2 LCG; returns (new_state, emitted_u32)."""
    lo = state & M32
    hi = (state >> 32) & M32
    t = lo * MULT + hi
    return t & ((1 << 64) - 1), t & M32


def draw(state, lo, hi):
    """FUN_004BC500's contract: the value drawn and the state afterwards."""
    if hi <= lo:
        return lo, state                      # early return, no LCG step
    span = hi - lo
    state, emitted = lcg_step(state)
    if span & (span - 1) == 0:
        value = (emitted & (span - 1)) + lo
    else:
        value = emitted % span + lo
    return value, state


def run_case(machine, events, seed_state, count, hit_rows, flag_initial):
    """Build one fake world, call the real function, report what it touched.

    The event hook is installed once by main(); `events` is the log this call
    clears and later reads back.
    """
    ctx = machine.alloc(0x2000)               # context: +0x10f4 -> quest system
    qs = machine.alloc(64)                    # quest system: [0] -> first record
    rec = machine.alloc(0x200)                # the kind-0x24 record
    data = machine.alloc(0x200)               # its data block (+0xa0 flag, +0xa4 word)
    seed = qs + 0x18                          # FUN_005438b0 hands the rng this block
    rows = machine.alloc(max(count, 1) * ROW_SIZE)
    game = machine.alloc(0x2000)              # MonStats pointer/count source
    block = machine.alloc(16)                 # the init-fn argument block

    machine.w32(ctx + 0x10F4, qs)
    machine.w32(qs, rec)
    machine.w32(rec, QUEST_KIND)              # the kind word FUN_00543640 compares
    machine.w32(rec + 4, ctx)                 # the record's context back-pointer
    machine.w32(rec + 0xF4, 0)                # end of the record chain
    machine.w32(rec + 0x18, data)             # the data block
    machine.mu.mem_write(seed, struct.pack("<Q", seed_state))
    for r in hit_rows:
        if 0 <= r < count:
            machine.mu.mem_write(rows + r * ROW_SIZE + 0xE, b"\x40")
    machine.w32(game + 0xA78, rows)
    machine.w32(game + 0xA80, count)
    machine.w32(GAME_PTR, game)
    machine.w32(data + 0xA0, flag_initial & 0xFF)
    machine.w32(data + 0xA4, 0xDEADBEEF)      # sentinel: proves who wrote it
    machine.w32(block, ctx)

    events.clear()
    eax = machine.call(FUNC, ecx=block, limit=200_000)
    after = {
        "ctx": ctx,
        "flag": machine.mu.mem_read(data + 0xA0, 1)[0],
        "word": machine.r32(data + 0xA4),
        "state": struct.unpack("<Q", machine.read(seed, 8))[0],
        "events": list(events),
        "eax": eax,
    }
    return after


def simulate(count, seed_state, hits, mode=None):
    """Run the draw loop in Python; returns (flag, word, state, draws).

    `mode` carries a mutant's wrong claim: mask_bit_one / mask_row_plus_d read
    the wrong bit or byte of each row (so nothing ever matches), keeps_drawing_after_match
    ignores the stop on a hit and runs the ten draws through, fallback_keeps_last_draw
    claims the unmatched path leaves the last draw in the word instead of 0.
    """
    mask_wrong = mode in ("mask_bit_one", "mask_row_plus_d")
    state = seed_state
    word = None
    draws = 0
    for _ in range(DRAW_CAP):
        value, state = draw(state, 1, count)
        word = value
        draws += 1
        if mask_wrong:
            continue
        stop = (mode != "keeps_drawing_after_match") and hits is not None \
            and 0 <= value < count and value in hits
        if stop:
            return True, value, state, draws
    # the loop ended without a hit inside the mask rule: fallback runs
    if mode == "fallback_keeps_last_draw":
        return True, word, state, draws
    return True, 0, state, draws


def event_only_on_match(want_events, matched):
    return want_events if matched else []


def verify(machine, events, case, seed_state, mask, mode=None):
    count = case["count"]
    hits = set(case["hits"])
    flag0 = case["flag"]
    got = run_case(machine, events, seed_state, count, sorted(hits), flag0)
    if flag0:
        # the early-out leaves the data block and the LCG untouched
        if got["events"] or got["state"] != seed_state or got["word"] != 0xDEADBEEF:
            raise CaseFailure(f"flagged entry ran on anyway: {got}")
        return
    want_flag, want_word, want_state, _ = simulate(count, seed_state, hits, mode)
    if got["flag"] != (want_flag & 0xFF):
        raise CaseFailure(f"flag: got {got['flag']:#x} want {want_flag & 0xFF:#x}")
    if got["word"] != (want_word & M32):
        raise CaseFailure(f"word: got {got['word']:#x} want {want_word & M32:#x}")
    if got["state"] != want_state:
        raise CaseFailure(f"lcg state: got {got['state']:#018x} want {want_state:#018x}")
    # the event fires on each unflagged entry; its arguments are pinned too,
    # except in event_only_on_match where the mutant claims none without a hit
    want_events = [(got["ctx"], 0, HANDLER)] if mode != "event_only_on_match" else []
    if got["events"] != want_events:
        raise CaseFailure(f"events: got {got['events']} want {want_events}")


def make_cases():
    """Deterministic fixed cases plus a random tail; hit rows carry bit 0x40 sparsely."""
    rng = random.Random(0xC1A8)
    cases = [dict(flag=1, count=64, hits=[], tag="flagged")]
    for i in range(3):
        cases.append(dict(flag=0, count=64, hits=[], tag=f"nomatch{i}"))
    # the no-consumption edge: a span of 0 returns 1 without stepping the LCG
    cases.append(dict(flag=0, count=0, hits=[], tag="count0"))
    cases.append(dict(flag=0, count=1, hits=[0], tag="count1-hit"))   # v=1 sits outside [0,count)
    cases.append(dict(flag=0, count=2, hits=[1], tag="span1"))        # power-of-two span: each draw lands on v=1
    while len(cases) < 32:
        count = rng.randrange(0, 257)
        if rng.random() < 0.4 and count > 8:
            hits = [rng.randrange(0, count) for _ in range(max(1, count // 4))]
        else:
            hits = [rng.randrange(0, max(count, 1))] if rng.random() < 0.7 else []
        cases.append(dict(flag=0, count=count, hits=list(dict.fromkeys(hits)), tag="rand"))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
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
    mask = struct.unpack("<I", machine.read(MASK_ADDR, 4))[0]
    if mask == 0:
        raise SystemExit("[0x6ce280] reads 0; the gate bit is gone from this image")

    events = []

    def on_event(e):
        events.append((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1)))
        return 0

    machine.hook(EVENT, on_event, 2)

    rng = random.Random(args.seed)
    cases = make_cases()
    made = 0
    while made < args.count:
        case = cases[made % len(cases)]
        try:
            verify(machine, events, case, rng.randrange(1 << 64), mask)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({case['tag']}, count={case['count']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0058e830 quest24_object_init_monster_pick")

    if args.mutation_check:
        modes = ("mask_bit_one", "mask_row_plus_d", "keeps_drawing_after_match",
                 "fallback_keeps_last_draw", "event_only_on_match")
        for mode in modes:
            caught = False
            seed_rng = random.Random(args.seed + 7)
            for case in cases:
                try:
                    verify(machine, events, case, seed_rng.randrange(1 << 64), mask, mode=mode)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {mode} was not caught")
            print(f"caught FUN_0058e830.{mode}")
        print("mutants ok")


if __name__ == "__main__":
    main()