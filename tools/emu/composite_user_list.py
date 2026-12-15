# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00447bb0 (composite_user_list: sort the user list, then set the figure flags)
in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python composite_user_list.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00447bb0

FUN_00447bb0 takes no argument and works on four globals: the user list at
0x798f34, the count of shown users at 0x798f44, the selected user at 0x798f48 and the
player at 0x77bbd8.

It sorts first. The first record seeds the sorted list and each following record is
inserted into the sorted part, so a later higher-rank record can move ahead of it; the
rank of a record comes from its user flags at
+0x90: 4 for bit 2, else 3 for bit 8, else 2 for bit 1, else 1 for bit 4, else 0. A
record goes before the first sorted record of a lower rank and lands at the end when
none is, so equal ranks keep their order; the sorted head goes back to 0x798f34.

Then it walks the sorted list with an index from 0. The index inside 0x798f44..
0x798f44+0xb is a shown figure: FUN_005052b0 takes its composite (+0x9c) and a slot
word that starts at 0x46 and grows by 0x3c per shown record, and the flag word starts
from 0xf. Any other index gets the flag word from 0 alone and no slot call. The word
then takes bit 0x10 from the character flags' bit 3 at +0x8a, 0x20 from bit 2, 0x1000
from bit 5, and the title of character bits 8..12 as 0x40 and 0x80 (thresholds 4, 8
and 12, or 5, 10 and 15 with the expansion). A shown figure adds 0x100 at an odd
index; one outside the window adds 0x2000 when the player's byte at +0x3c2 differs
from the record's +0x94, or when the player's character bit 2 or bit 5 disagrees with
the record's +0xa0 and +0xa8. Bit 0x200 follows the user flags' bit 5 and 0x400 the
selected record. The 0x800 flag comes from the user flags meeting 0x9 (bit 0 or
bit 3): a shown record with user flag 0x1 and no other flags starts at 0x80f, not
0xf, and a hidden record with that flag also gets 0x800. FUN_00505360 stores the
word at the composite.

The oracle builds a list of fake records, sets the four globals, hooks the two setters
and checks the sorted order, the calls with their arguments, the head written back to
0x798f34 and the links the function leaves behind.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x447BB0
SLOT_SET = 0x5052B0
FLAGS_SET = 0x505360
G_HEAD = 0x798F34
G_COUNT = 0x798F44
G_SELECTED = 0x798F48
G_PLAYER = 0x77BBD8
M32 = 0xFFFFFFFF
RECORD_SIZE = 0xC0
PLAYER_SIZE = 0x400
OFF_CHAR = 0x8A
OFF_USER = 0x90
OFF_KIND = 0x94
OFF_COMPOSITE = 0x9C
OFF_HAS_INV = 0xA0
OFF_HAS_EXP = 0xA8
OFF_NEXT = 0xB0
PLAYER_CHAR = 0x1EF
PLAYER_KIND = 0x3C2
SLOT_START = 0x46
SLOT_STEP = 0x3C
SHOWN_WINDOW = 11
LIMIT = 2_000_000


class CaseFailure(Exception):
    pass


def _u32(value):
    return value & M32


def rank(flags):
    """The sort key of one record's user flags."""
    if flags & 2:
        return 4
    if flags & 8:
        return 3
    if flags & 1:
        return 2
    return 1 if flags & 4 else 0


def rank_claimed(rec, claim):
    flags = rec["user"]
    if claim == "rank_flag2_dropped" and flags & 2:
        flags &= ~2
    if claim == "rank_bit4_ignored":
        flags &= ~4
    if claim == "rank_flag1_dropped" and flags & 1:
        flags &= ~1
    if claim == "rank_zero":
        return 0
    value = rank(flags)
    if claim == "rank_order_swapped":
        value = {4: 4, 3: 2, 2: 3}.get(value, value)
    return value


def sort_order(keys, records, claim=None):
    """Insertion sort by descending rank; the first record seeds the sorted list."""
    if not keys:
        return []
    order = [keys[0]]
    for key in keys[1:]:
        place = 0
        while place < len(order):
            here = rank_claimed(records[order[place]], claim)
            there = rank_claimed(records[key], claim)
            if claim == "sort_ascending":
                break_or_go = there >= here
            elif claim == "sort_unstable":
                break_or_go = there < here
            else:
                break_or_go = there <= here
            if break_or_go:
                place += 1
            else:
                break
        order.insert(place, key)
    return order


def title(char_flags, claim=None):
    """The title code of the character flags' bits 8..12: 0..3."""
    level = (char_flags >> 8) & 0x1F
    if claim == "title_shifted":
        level = (char_flags >> 9) & 0x1F
    expansion = bool(char_flags & 0x20)
    if claim == "title_expansion_ignored":
        expansion = False
    high, middle, low = (15, 10, 5) if expansion else (12, 8, 4)
    if claim == "title_thresholds_swapped":
        high, middle, low = low, middle, high
    if level >= high:
        return 3
    if level >= middle:
        return 2
    return 1 if level >= low else 0


def mismatch(rec, player, claim=None):
    """Whether a record outside the shown window disagrees with the player."""
    out = 0
    if claim != "mismatch_hardcore_ignored" and player["kind"] != rec["kind"]:
        out = 1
    bit2 = player["char"] & 4
    has_inv = rec["has_inv"] != 0
    if claim != "mismatch_hasinv_ignored":
        out |= int(bool(bit2) != has_inv)
    bit5 = player["char"] & 0x20
    has_exp = rec["has_exp"] != 0
    if claim != "mismatch_expansion_ignored":
        out |= int(bool(bit5) != has_exp)
    if claim == "mismatch_hasinv_sense":
        out ^= int(bool(bit2) != has_inv)
    return out


def flags_word(rec, index, shown, selected, player, claim=None):
    """The flag word of one record, as the function builds it."""
    if shown:
        if claim == "shown_base_dropped":
            word = 0
        elif claim == "shown_rank_always":
            word = 0x80F
        else:
            word = (0x800 | 0xF) if (rec["user"] & 9) else (0xF & ~0x800)
    else:
        word = 0x800 if (rec["user"] & 9) else 0
        if claim == "outside_rank_always":
            word |= 0x800
    if rec["char"] & 8 and claim != "char_bit3_dropped":
        word |= 0x10
    if rec["char"] & 4 and claim != "char_bit2_dropped":
        word |= 0x20
    if rec["char"] & 0x20 and claim != "expansion_bit_dropped":
        word |= 0x1000
    code = title(rec["char"], claim)
    if claim == "title_low_bit_only":
        code &= 1
    if code & 1:
        word |= 0x40
    else:
        word &= ~0x40
    if code & 2:
        word |= 0x80
    else:
        word &= ~0x80
    if shown:
        odd = index & 1
        if claim == "odd_place_inverted":
            odd ^= 1
        if claim == "odd_place_always":
            odd = 1
        if odd:
            word |= 0x100
    else:
        if claim == "mismatch_bit_never":
            code = 0
        elif claim == "mismatch_bit_always":
            code = 1
        else:
            code = mismatch(rec, player, claim)
        if code:
            word |= 0x2000
    if rec["user"] & 0x20 and claim != "user_flag20_dropped":
        word |= 0x200
    if claim == "selected_always":
        word |= 0x400
    elif rec["index"] == selected:
        word |= 0x400
    else:
        word &= ~0x400
    return _u32(word)


def expected(cfg, claim=None):
    """The sorted keys, the calls and the head for one case."""
    records = cfg["records"]
    for index, rec in enumerate(records):
        rec["index"] = index
    order = sort_order(cfg["order"], records, claim)
    trace = []
    slot = SLOT_START
    if claim == "slot_start_wrong":
        slot = 0x40
    count = cfg["count"]
    for index, key in enumerate(order):
        rec = records[key]
        shown = count <= index < count + (SHOWN_WINDOW - (1 if claim == "shown_window_width"
                                                            else 0))
        if claim == "shown_window_from_zero":
            shown = index < SHOWN_WINDOW
        if claim == "shown_window_closed":
            shown = count <= index <= count + SHOWN_WINDOW
        if shown:
            trace.append(("slot", rec["composite"], slot))
            if claim != "slot_step_dropped":
                slot += SLOT_STEP
            if claim == "slot_step_outside_too":
                slot += SLOT_STEP
        trace.append(("flags", rec["composite"],
                      flags_word(rec, index, shown, cfg["selected"], cfg["player"], claim)))
    head = records[order[0]]["pointer"] if order else 0
    return order, trace, head


def record(char=0, user=0, kind=0, has_inv=0, has_exp=0):
    return dict(char=char, user=user, kind=kind, has_inv=has_inv, has_exp=has_exp)


def case(records, order, count=0, selected=None, player=None):
    return dict(records=[dict(r) for r in records], order=list(order), count=count,
                selected=selected, player=dict(player or dict(char=0, kind=0)))


def fixed_cases():
    """One case per shape: the empty list, the ranks, the window ends and the mismatch bits."""
    plain = [record(), record(user=1), record(user=4), record(user=8), record(user=2)]
    return [
        case([], []),
        case([record()], [0]),
        case(plain, list(range(5))),
        case(plain, [4, 3, 2, 1, 0]),
        case([record(user=2), record(user=2), record(user=8), record(), record(user=1)],
             [0, 1, 2, 3, 4]),
        case([record(user=4), record(user=1), record(user=8), record(user=2)] * 2,
             [7, 6, 5, 4, 3, 2, 1, 0], count=2),
        case(plain, list(range(5)), count=1, selected=3),
        case([record(char=0x08), record(char=0x04), record(char=0x20), record(char=0x100),
              record(char=0x1200)], [0, 1, 2, 3, 4], count=9),
        case([record(char=c) for c in (0, 0x400, 0x800, 0xC00, 0x1000, 0x1400, 0x1800,
                                       0x1C00, 0x200, 0x600, 0xA00, 0xE00, 0x1200, 0x1600,
                                       0x1A00, 0x1E00)], list(range(16))),
        case([record(char=c | 0x20) for c in (0, 0x200, 0x400, 0x800, 0xC00, 0x1000, 0x1400,
                                              0x1800, 0x1C00)], list(range(9)), count=3),
        case([record(kind=1), record(kind=2), record(has_inv=1), record(has_exp=1),
              record(kind=3, has_inv=1, has_exp=1)], [0, 1, 2, 3, 4], count=20,
             player=dict(char=4 | 0x20, kind=2)),
        case([record(has_exp=0), record(has_exp=1), record(kind=1, has_exp=0)], [0, 1, 2],
             count=20, player=dict(char=0x20, kind=0)),
        case([record(kind=1), record(kind=2)], [0, 1], count=20,
             player=dict(char=4, kind=1)),
        case([record(user=0x20), record(user=0x20 | 2)], [0, 1], selected=1),
        case([record(user=1), record(user=2), record(user=4), record(user=8)] * 3,
             list(range(12)), count=6, selected=11),
    ]


def random_case(rng):
    count = rng.randrange(0, 6)
    size = rng.randrange(1, 14)
    kinds = (0, 1, 2, 4, 8, 0x10, 0x20, 0x21, 0x24, 0x28, 0x100, 0x200, 0x400, 0x800,
             0xC00, 0x1000, 0x1200, 0x1A00, 0xE00)
    records = [record(char=rng.choice(kinds), user=rng.randrange(0, 0x40),
                      kind=rng.randrange(4), has_inv=rng.randrange(2),
                      has_exp=rng.randrange(2)) for _ in range(size)]
    order = list(range(size))
    rng.shuffle(order)
    selected = rng.randrange(size) if rng.random() < 0.7 else None
    return case(records, order, count=count, selected=selected,
                player=dict(char=rng.randrange(0, 0x100), kind=rng.randrange(3)))


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.ptr = {}
        self.slot = 0
        self.word = 0

    def install(self):
        m = self.machine

        def on_slot(e):
            self.ptr["slot"] = _u32(e.arg(0))
            self.slot = _u32(e.arg(1))
            self.trace.append(("slot", self.ptr["slot"], self.slot))
            return 0

        def on_flags(e):
            self.ptr["flags"] = _u32(e.arg(0))
            self.word = _u32(e.arg(1))
            self.trace.append(("flags", self.ptr["flags"], self.word))
            return 0

        m.hook(SLOT_SET, on_slot, 2)
        m.hook(FLAGS_SET, on_flags, 2)

    def build(self, cfg):
        m = self.machine
        records = cfg["records"]
        for rec in records:
            pointer = m.alloc(RECORD_SIZE)
            composite = m.alloc(0x20)
            rec["pointer"] = pointer
            rec["composite"] = composite
            m.w32(pointer + OFF_CHAR, _u32(rec["char"]))
            m.w32(pointer + OFF_USER, _u32(rec["user"]))
            m.w32(pointer + OFF_KIND, _u32(rec["kind"]))
            m.w32(pointer + OFF_COMPOSITE, composite)
            m.w32(pointer + OFF_HAS_INV, _u32(rec["has_inv"]))
            m.w32(pointer + OFF_HAS_EXP, _u32(rec["has_exp"]))
            m.w32(pointer + OFF_NEXT, 0)
        for left, right in zip(cfg["order"], cfg["order"][1:], strict=False):
            m.w32(records[left]["pointer"] + OFF_NEXT, records[right]["pointer"])
        player = m.alloc(PLAYER_SIZE)
        m.w32(player + PLAYER_CHAR, _u32(cfg["player"]["char"]))
        m.w32(player + PLAYER_KIND, _u32(cfg["player"]["kind"]))
        m.w32(G_HEAD, records[cfg["order"][0]]["pointer"] if cfg["order"] else 0)
        m.w32(G_COUNT, _u32(cfg["count"]))
        m.w32(G_SELECTED, records[cfg["selected"]]["pointer"]
              if cfg["selected"] is not None else 0)
        m.w32(G_PLAYER, player)

    def links(self):
        m = self.machine
        head = _u32(m.r32(G_HEAD))
        seen = []
        while head:
            seen.append(head)
            head = _u32(m.r32(head + OFF_NEXT))
            if len(seen) > len(self.ptr.get("all", [])) + 1:
                raise CaseFailure("link cycle")
        return seen

    def run(self, cfg, claim=None):
        self.build(cfg)
        self.ptr["all"] = [rec["pointer"] for rec in cfg["records"]]
        self.trace.clear()
        self.machine.call(FUNC, limit=LIMIT)
        want_order, want_trace, want_head = expected(cfg, claim)
        if list(self.trace) != list(want_trace):
            raise CaseFailure(f"trace\n  got  {list(self.trace)}\n  want {list(want_trace)}")
        got = self.links()
        want = [cfg["records"][key]["pointer"] for key in want_order]
        if got != want:
            raise CaseFailure(f"links\n  got  {[hex(v) for v in got]}\n  want {[hex(v) for v in want]}")
        if _u32(self.machine.r32(G_HEAD)) != want_head:
            raise CaseFailure(f"head 0x{_u32(self.machine.r32(G_HEAD)):08x} "
                              f"want 0x{want_head:08x}")


CLAIMS = ("rank_flag2_dropped", "rank_flag1_dropped", "rank_bit4_ignored", "rank_zero",
          "rank_order_swapped", "sort_ascending", "sort_unstable", "shown_window_from_zero",
          "shown_window_width", "shown_window_closed", "shown_base_dropped",
          "shown_rank_always", "outside_rank_always", "char_bit3_dropped", "char_bit2_dropped",
          "expansion_bit_dropped", "title_shifted", "title_expansion_ignored",
          "title_thresholds_swapped", "title_low_bit_only", "odd_place_inverted",
          "odd_place_always", "slot_start_wrong", "slot_step_dropped", "slot_step_outside_too",
          "mismatch_hardcore_ignored", "mismatch_hasinv_ignored", "mismatch_expansion_ignored",
          "mismatch_hasinv_sense", "mismatch_bit_never", "mismatch_bit_always",
          "user_flag20_dropped", "selected_always")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    rig.install()
    fixed = fixed_cases()
    cases = fixed + [random_case(random.Random(args.seed + i))
                     for i in range(max(args.count - len(fixed), 0))]

    for number, cfg in enumerate(cases):
        try:
            rig.run(cfg)
        except (CaseFailure, RuntimeError) as err:
            raise SystemExit(f"case {number} FUN_{FUNC:08x} n={len(cfg['records'])} "
                             f"count={cfg['count']}: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} composite_user_list")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, cfg in enumerate(cases):
                try:
                    rig.run(cfg, claim=claim)
                except (CaseFailure, RuntimeError):
                    caught = (number, cfg)
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            number, cfg = caught
            print(f"caught FUN_{FUNC:08x}.{claim} at case {number} (n={len(cfg['records'])})")
        print("mutants ok")


if __name__ == "__main__":
    main()