# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_004fd5d0 (widget_entry_hit_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python widget_entry_hit_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd5d0

FUN_004fd5d0 takes one stack dword P; the widget W sits at [P]. It is stored as the slot at
+W0x24 of the kind-2 and kind-13 controls that char-create-table.md describes (FUN_004fd6c0
and FUN_004fd770 both write it there), so XrefsTo only ever finds data references.

The first dword at [W] must be 2 or the assert trio fires with id 0x159. Next [W+8] is ANDed
against the two globals DAT_006CE270 / DAT_006CE268 (the same masks slot_store_at_index.py
uses); either result of zero returns straight away with EAX 0. The point it tests comes from
further fields: Y = DAT_007D55A4 - [W+0xc], X = ([W+0x18] - [W+0x10]) + DAT_007D55A8.

If [W+0x48] is zero, or the first entry's callback pointer at +0x10 is null, it goes to the
tail without walking. Otherwise it steps a stride-0x14 entry array while each entry's +0x10
callback stays non-null and tests four signed comparisons against that entry's fields:
Y >= [e], X >= [e+4] - [e+0xc], Y < [e] + [e+8], X < [e+4]. The first entry whose rectangle
contains the point has its callback called with P, and its answer is returned.

With no hit (or no walk) it falls back to the pointer at [W+0x34] — param_6 of
FUN_004fd6c0 — calling it with P when set, and answering 0 otherwise.

## The oracle

Each case writes its own globals, widget and entry array, so the arithmetic is the real thing
under test; callbacks live in reused stub slots that record the pushed pointer and answer a
per-case sentinel (entry answers are unique per index, one fixed value for the fallback),
which pins both which callback ran and what came back. Modes cover a wrong marker (the abort
path with 0x159), a mask gate miss, a single-entry hit inside an array of misses, a zero-hit
array with the fallback set, a zero-hit array with a null fallback, and the no-walk shapes
(null array head or a null first callback). Mutants `gate_returns_one`, `hit_missed`,
`fallback_skipped` and `first_entry_skipped` plant a gate that answers one, a hit read as a
miss, a fallback the model expects to skip calling and a walk that starts at entry 1; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FD5D0
MASK_A = 0x6CE270
MASK_B = 0x6CE268
DIM_X = 0x7D55A8         # the +4-into-the-first-word global, as in slot_store_at_index.py
DIM_Y = 0x7D55A4
NOTED_AT = 0x408090      # receives the pushed assert id on the abort path
PRINT_FATAL = 0x408A60   # inert printer on the same path; no-op keeps the game out of it
EXIT_HERE = 0x681E09     # the -1 exit thunk; the hook raises instead of leaving
ENTRY_STRIDE = 0x14      # entries are 20 bytes: v0, v4, v8, vC, callback at +0x10
BAD_MARKER_ID = 0x159
FB_ANSWER = 0xFACE_1234  # the single value the fallback slot answers
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached the assert path instead of returning."""

    def __init__(self, code):
        self.code = code


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ids = []            # assert ids the abort path pushed into NOTED_AT
        self.entry_calls = []    # pointers handed to each entry callback
        self.fb_calls = []       # pointers handed to the fallback callback
        self.cb_slots = []       # reused stub slots, four per case at most
        self.cb_used = 0

    def install(self):
        m = self.machine

        def noted(e):
            self.ids.append(_u32(e.arg(0)))     # the pushed 0x159 on the abort path
            return 0

        m.hook(NOTED_AT, noted, 0)

        def print_fatal(e):
            return 0                            # stay out of the real printer

        m.hook(PRINT_FATAL, print_fatal, 0)

        def die(e):
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 1)

    def begin_case(self):
        """Start a case's callback allocation back at the first reusable slot."""
        self.cb_used = 0

    def new_cb(self, answer, log):
        """A callable stub slot: records its one pushed argument, then answers.

        Slots are reused across cases: the stub map has 4,096 addresses and a
        --count 5000 run would otherwise register more callbacks than that."""
        m = self.machine
        if self.cb_used < len(self.cb_slots):
            a = self.cb_slots[self.cb_used]
        else:
            a = emu.STUB + 16 * (len(m.slots) + 1)
            self.cb_slots.append(a)
        self.cb_used += 1
        m.slots[a] = (f"cb_{a:x}", lambda e: ((log.append(_u32(e.arg(0))), answer)[1], 1))
        return a


def point(machine, w):
    """The signed (Y, X) pair the disasm computes from the widget and the globals."""
    y = _s32(_u32(machine.r32(DIM_Y) - machine.r32(w + 0xc)))
    x = _s32(_u32((machine.r32(w + 0x18) - machine.r32(w + 0x10)) + machine.r32(DIM_X)))
    return y, x


def hit_index(machine, w, rect_words):
    """Which entry rectangle contains the point in Python, or -1."""
    y, x = point(machine, w)
    for i, (v0, v4, v8, vc) in enumerate(rect_words):
        if y >= v0 and x >= v4 - vc and y < v0 + v8 and x < v4:
            return i
    return -1


def entry_rects(machine, entries):
    """Python-side (v0, v4, v8, vc) per entry, read back from the entry block."""
    return [(_s32(machine.r32(e)), _s32(machine.r32(e + 4)),
             _s32(machine.r32(e + 8)), _s32(machine.r32(e + 0xc)))
            for e, *_rest in entries]


def build(machine, seed, rig):
    """One widget plus its entry array; the mode picks which path runs."""
    rng = random.Random(seed)
    rig.begin_case()
    mode = seed % 6
    dim_x = rng.choice((-4096, -256, 0, 17, 4096))
    dim_y = rng.choice((-4096, -11, 0, 1024, 4096))
    machine.w32(DIM_X, _u32(dim_x))
    machine.w32(DIM_Y, _u32(dim_y))

    widget = _u32(machine.alloc(0x50))
    marker = 2
    if mode == 0:                               # wrong marker: the abort path
        while True:
            m = rng.randrange(1 << 32)
            if m != 2:
                marker = m
                break

    field8 = rng.randrange(1 << 32)
    base_a = _u32(field8 | rng.randrange(1 << 32))    # shares at least one bit with field8
    base_b = _u32(field8 | rng.randrange(1 << 32))
    if mode == 1:                                   # disjoint bits on one side: the gate
        base_a = _u32(~field8 & rng.randrange(1 << 32))
    machine.w32(MASK_A, base_a)
    machine.w32(MASK_B, base_b)

    if mode == 2:                                   # a single-entry hit among misses
        n = 1 + rng.randrange(3)
    elif mode in (3, 4):                            # zero-hit arrays
        n = 1 + rng.randrange(3)
    else:                                           # modes 0, 1 and the no-walk shapes
        n = rng.randrange(3) if mode == 5 else rng.randrange(2)
    block = _u32(machine.alloc(n * ENTRY_STRIDE)) if n else 0
    entries = []
    for i in range(n):
        e = block + i * ENTRY_STRIDE
        v0 = rng.randrange(-64, 64)
        v4 = rng.randrange(-64, 64)
        h = 1 + rng.randrange(8)                    # positive height keeps the interval sane
        w_ = 1 + rng.randrange(16)
        entries.append((e, v0, v4, h, w_))
        machine.w32(e, _u32(v0))
        machine.w32(e + 4, _u32(v4))
        machine.w32(e + 8, _u32(w_))
        machine.w32(e + 0xc, _u32(h))

    fb = 0                                          # mode 4 keeps the fallback null
    if mode != 4:
        fb = rig.new_cb(FB_ANSWER, rig.fb_calls)

    for i, (e, *_rest) in enumerate(entries):        # unique answers pin which entry ran
        if mode == 5 and i == 0:
            continue                                 # the null first callback stops the walk
        machine.w32(e + 0x10, _u32(rig.new_cb(0xE1_0000 + i, rig.entry_calls)))

    rects = entry_rects(machine, entries)
    want = {0: "marker", 1: "gate", 2: "hit", 3: "miss_fb", 4: "miss_null",
            5: "nowalk"}[mode]

    def set_fields():
        machine.w32(widget, _u32(marker))
        machine.w32(widget + 8, field8)
        machine.w32(widget + 0xc, rng.randrange(-64, 64))
        machine.w32(widget + 0x10, rng.randrange(-64, 64))
        machine.w32(widget + 0x18, rng.randrange(-64, 64))
        machine.w32(widget + 0x34, _u32(fb))
        machine.w32(widget + 0x48, _u32(block) if n else 0)

    def model_ok():
        idx = hit_index(machine, widget, rects)
        if want == "marker" or want == "gate" or want == "nowalk":
            return True                               # these paths ignore the coordinates
        if want == "hit":
            return idx == cfg_k
        return idx == -1

    cfg_k = rng.randrange(n) if n else 0
    for _ in range(4096):
        set_fields()
        if want == "hit" and n:                      # solve entry k's rectangle onto the point
            e, v0, v4, h, w_ = entries[cfg_k]
            y_t = v0 + rng.randrange(w_)             # inside [v0, v0+w_) ...
            x_t = v4 - rng.randrange(1, h + 1)       # ... and inside [v4-h, v4)
            machine.w32(widget + 0xc, _u32(_s32(dim_y - y_t)))
            machine.w32(widget + 0x18,
                        _u32(_s32(_s32(x_t - dim_x) + machine.r32(widget + 0x10))))
        if model_ok():
            break

    cell = _u32(machine.alloc(8))
    machine.w32(cell, widget)
    return dict(machine=machine, widget=widget, cell=cell, mode=mode, marker=marker,
                entries=entries, block=block, n=n, fb=_u32(fb), k=cfg_k)


def walk_happens(machine, cfg):
    """Mirror of the two head tests: array present and first callback non-null."""
    if not cfg["n"]:
        return False
    return _u32(machine.r32(cfg["block"] + 0x10)) != 0


def verify(machine, rig, cfg, claim=None):
    rig.ids.clear()
    rig.entry_calls.clear()
    rig.fb_calls.clear()
    widget = _u32(cfg["widget"])

    def run():
        return machine.call(FUNC, _u32(cfg["cell"]), limit=CALL_LIMIT)

    if cfg["mode"] == 0:                              # wrong marker: the abort path
        try:
            got = run()
        except Fatal as err:
            if err.code != BAD_MARKER_ID:
                raise CaseFailure(f"raised 0x{err.code:x} want 0x159") from None
            if rig.entry_calls or rig.fb_calls:
                raise CaseFailure("a callback ran on the abort path") from None
            return
        raise CaseFailure(f"marker case returned 0x{got:08x} instead of the assert path")

    try:
        got = run()
    except Fatal as err:
        raise CaseFailure(f"returned via the assert path 0x{err.code:x}") from None
    got = _u32(got)

    if cfg["mode"] == 1:                               # mask gate miss: zero, no callbacks
        want_got = 1 if claim == "gate_returns_one" else 0
        if got != _u32(want_got):
            raise CaseFailure(f"eax=0x{got:08x} want {want_got}")
        if rig.entry_calls or rig.fb_calls:
            raise CaseFailure("a callback ran past the gate")
        return

    rects = entry_rects(machine, cfg["entries"])
    idx = hit_index(machine, widget, rects)
    if not walk_happens(machine, cfg):                 # null head or null first callback
        idx = -1
    if claim == "hit_missed" and idx >= 0:             # read a real hit as if nothing matched
        idx = -1
    if claim == "first_entry_skipped" and idx == 0:    # the walk is claimed to start at entry 1
        idx = -1

    fb_set = _u32(machine.r32(widget + 0x34)) != 0
    want_got = FB_ANSWER if (idx < 0 and fb_set) else 0
    if claim == "fallback_skipped" and idx < 0 and fb_set:
        want_got = 0                                   # plant a fallback that is not called for its value

    if idx >= 0:
        e = cfg["entries"][idx][0]
        if _u32(machine.r32(e + 0x10)) == 0:
            raise CaseFailure("the hitting entry has no callback")
        want_got = _u32(0xE1_0000 + idx)               # the unique answer of that slot
        if rig.entry_calls != [_u32(cfg["cell"])]:
            raise CaseFailure(f"entry callbacks: {rig.entry_calls}")
        if rig.fb_calls:
            raise CaseFailure("the fallback ran next to a hit") from None
    elif fb_set:
        if claim == "fallback_skipped":
            if got != _u32(want_got):                  # the mutant expects zero; the game pays out
                raise CaseFailure(f"eax=0x{got:08x} want {want_got}")
        elif rig.fb_calls != [_u32(cfg["cell"])]:
            raise CaseFailure(f"fallback calls: {rig.fb_calls}")
    elif rig.fb_calls:
        raise CaseFailure("the fallback ran with no pointer set")

    if got != _u32(want_got):
        raise CaseFailure(f"eax=0x{got:08x} want {want_got}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261259)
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
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made, rig)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004fd5d0 widget_entry_hit_dispatch")

    if args.mutation_check:
        claims = ("gate_returns_one", "hit_missed", "fallback_skipped", "first_entry_skipped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # each mode recurs within six seeds
                cfg = build(machine, args.seed + 9000 + probe, rig)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004fd5d0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()