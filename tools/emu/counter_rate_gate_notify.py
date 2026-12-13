# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_00581510 (counter_rate_gate_notify) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python counter_rate_gate_notify.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00581510

FUN_00581510 is a fastcall handler on an object P (EDX; ECX unused) — dispatched from a
data table at 0x6e19b8, which is why XrefsTo shows no code call site. The object points at
X = [P+0x14]; X holds the byte counter at +4 and a pointer Y at its own word 0 (the getter
FUN_00621b30 checks *P == 2, else id 0xe43, and answers *X — double dereference). Y carries
the rate word at +0x180. The handler steps that counter against the constant 2 that
FUN_00552ab0 (return_2) hands back, so each draw is deterministic and the body can run for
real; FUN_00552aa0 reads [Y+0x180]*2 as a pure function of memory.

The shape, with A = trunc(cnt / rate) (IDIV over the zero-extended counter byte):

- A >= 2: a second identical draw confirms it and the abort trio fires with id 0xdc.
- A < 2: cnt+1 is stored back as a byte at [X+4]; then diff = ([Y+0x180]*2 & 0xff) - cnt_old
  decides. diff < 0 stores that low byte over the counter and dies with id 0xe3 — the retry
  draw reads the same word, so rescue cannot fire on this branch.
- diff >= 0: the doubled-rate low byte L gates the tail. A counter above L, or one whose
  remainder against (L >> 1) is nonzero, skips to the tail; only a clean multiple calls
  FUN_00624690 with 2 - trunc(cnt_new / rate) first. The tail notifies via FUN_0064c040 and
  ORs bit 0 into [P+0xc4].

## The oracle

Cases build P -> X -> Y themselves and run the real code — both small accessors, the getter
and the body's arithmetic included — hooking only the two callees whose own bodies reach
state we do not control: FUN_00624690 records its pair (P, value) and answers 1,
FUN_0064c040 records its pointer and answers 0. Modes cover a wrong marker (0xe43), the rate
gate (0xdc), the negative-diff death after its byte store (0xe3), the two tail-only shapes
(counter above L; nonzero remainder) and the multiple path with its gamedata value.
Per case verify reads the counter byte, the poisoned flag word (expected to gain bit 0) and
both callback logs back from memory. Mutants `marker_returns_zero`, `counter_not_increased`,
`flag_bit_not_set` and `notify_skipped` plant a swallowed marker check, an unstepped counter,
an untouched flag word and a skipped notify; each is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x581510
GETTER = 0x621B30         # marker check + [P+0x14] double dereference; runs for real
NOTED_AT = 0x408090       # receives the pushed assert id on the abort paths
PRINT_FATAL = 0x408A60    # inert printer; no-op keeps the game out of it
EXIT_HERE = 0x681E09      # the -1 exit thunk; the hook raises instead of leaving
GAMEDATA_SET = 0x624690   # FUN_00624690: hooked, records (P, value), answers 1
NOTIFY = 0x64C040         # FUN_0064c040: hooked, records P, answers 0
POISON = 0xA5A5A5A4       # poisoned flag word with bit 0 clear, so the tail's OR is visible
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached an assert path instead of returning."""

    def __init__(self, code):
        self.code = code


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div(a, b):
    """IDIV's truncated-toward-zero quotient."""
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ids = []              # assert ids the abort paths pushed into NOTED_AT
        self.gamedata = []         # (P, value) pairs handed to FUN_00624690
        self.notify = []           # pointers handed to FUN_0064c040

    def install(self):
        m = self.machine

        def noted(e):
            self.ids.append(_u32(e.arg(0)))     # the pushed id (0xe43/0xdc/0xe3/...)
            return 0

        m.hook(NOTED_AT, noted, 0)

        def print_fatal(e):
            return 0                            # stay out of the real printer

        m.hook(PRINT_FATAL, print_fatal, 0)

        def die(e):
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 1)

        def gamedata_set(e):
            self.gamedata.append((_u32(e.arg(0)), _s32(_u32(e.arg(1)))))
            return 1

        m.hook(GAMEDATA_SET, gamedata_set, 2)

        def notify(e):
            self.notify.append(_u32(e.arg(0)))
            return 0

        m.hook(NOTIFY, notify, 1)


# rates whose doubled low byte L gives both tail shapes workable multiples; the
# no-walk modes may also land on the wrap-to-zero rates (64/128) safely
TAIL_RATES = (3, 4, -4, -8)


def build(machine, seed, rig):
    """One object P with its X and Y records; the mode picks which path runs."""
    rng = random.Random(seed)
    mode = seed % 6
    p = _u32(machine.alloc(0xc8))
    x = _u32(machine.alloc(0x10))
    y = _u32(machine.alloc(0x190))
    machine.w32(p, 2 if mode != 0 else 0)         # overwritten below with the real marker
    machine.w32(p + 0x14, x)
    machine.w32(x, y)                             # the getter's second dereference
    machine.w32(p + 0xc4, POISON)                 # poisoned flag word

    if mode == 0:                                 # wrong marker: the getter aborts with 0xe43
        while True:
            m = rng.randrange(1 << 32)
            if m != 2:
                machine.w32(p, _u32(m))
                break
    else:
        machine.w32(p, 2)

    def set_rate(v):
        machine.w32(y + 0x180, _u32(v))

    if mode == 1:                                 # A >= 2: positive small rate, big counter
        rate = rng.choice((1, 2))
        cnt = rng.randrange(4, 256)
        set_rate(rate)
    elif mode == 0:                               # wrong marker: the getter aborts before any read
        rate = None
        cnt = rng.randrange(0, 256)
    else:                                         # modes 2..5 solved in the shape loop below
        rate = None
        cnt = None

    # Modes 2..5 steer one of the shapes; redraw the (rate, counter) pair until the
    # mode's conditions hold, since some rate/counter combinations admit no solution.
    for _ in range(4096 if mode in (2, 3, 4, 5) else 0):   # modes 1 and 0 keep their pair
        if mode == 3:                                # counter above L once +1 lands: JA to the tail
            rate = rng.choice(TAIL_RATES + (128, -128))
            set_rate(rate)
            low = (rate * 2) & 0xFF
            if trunc_div(low, rate) < 2:             # A gate passes for cnt_old == low
                cnt = low
                break
        else:
            rate = rng.choice((-128, -64, -4, 4, 64, 128) if mode == 2 else TAIL_RATES)
            set_rate(rate)
            c = rng.randrange(0, 256)
            low = (rate * 2) & 0xFF
            if mode == 2:                            # diff < 0: the doubled low byte is under cnt_old
                if 0 < c and low < c and trunc_div(c, rate) < 2:
                    cnt = c
                    break
            elif mode in (4, 5):                     # clean multiple / nonzero remainder against L >> 1
                d = low >> 1
                if not d or trunc_div(c, rate) >= 2 or c > low:   # diff must stay non-negative
                    continue
                cnt_new = (c + 1) & 0xFF
                if cnt_new > low:
                    continue
                if (cnt_new % d == 0) != (mode == 4):
                    continue
                cnt = c
                break

    if cnt is None:
        raise AssertionError(f"build found no pair for mode {mode} seed {seed}")
    machine.w32(x + 4, _u32(cnt))
    return dict(machine=machine, p=p, x=x, y=y, mode=mode, rate=rate, cnt=cnt)


def verify(machine, rig, cfg, claim=None):
    rig.ids.clear()
    rig.gamedata.clear()
    rig.notify.clear()
    p = _u32(cfg["p"])

    def run():
        return machine.call(FUNC, edx=_u32(cfg["p"]), limit=CALL_LIMIT)

    rate = _s32(_u32(machine.r32(cfg["y"] + 0x180)))
    cnt_old = _u32(machine.r32(cfg["x"] + 4)) & 0xFF
    low = (rate * 2) & 0xFF

    def a_of(v):
        return trunc_div(v, rate)

    try:
        got = run()
    except Fatal as err:
        if cfg["mode"] == 0:
            if claim == "marker_returns_zero":
                raise CaseFailure("the marker check was swallowed instead of aborting") from None
            if err.code != 0xE43:
                raise CaseFailure(f"raised 0x{err.code:x} want 0xe43") from None
            return
        if cfg["mode"] == 1:
            if err.code != 0xDC:
                raise CaseFailure(f"raised 0x{err.code:x} want 0xdc") from None
            return
        if cfg["mode"] == 2:
            if err.code != 0xE3:
                raise CaseFailure(f"raised 0x{err.code:x} want 0xe3") from None
            stored = _u32(machine.r32(cfg["x"] + 4)) & 0xFF
            if stored != low:                      # the losing byte is stored before the death
                raise CaseFailure(
                    f"[X+4] holds {stored}, the doubled-rate low byte {low}") from None
            return
        raise CaseFailure(f"unexpected assert path 0x{err.code:x}") from None

    if a_of(cnt_old) >= 2:                         # the rate gate; no store, no tail
        want_got = 1 if claim == "marker_returns_zero" else 0
        if got != _u32(want_got):
            raise CaseFailure(f"eax=0x{got:08x} want {want_got}")
        return

    # A < 2 shapes below; a negative diff can only come from mode 2, which died above
    cnt_new = (cnt_old + 1) & 0xFF
    stored = _u32(machine.r32(cfg["x"] + 4)) & 0xFF
    want_byte = cnt_old if claim == "counter_not_increased" else cnt_new
    if stored != _u32(want_byte):
        raise CaseFailure(f"[X+4] holds {stored} want {want_byte}")

    entry_expected = cnt_new <= low and (low >> 1) and cnt_new % (low >> 1) == 0
    entry_value = 2 - a_of(cnt_new)                # 2 - trunc(cnt_new / rate), signed
    if entry_expected:
        if rig.gamedata != [(_u32(p), entry_value)]:
            raise CaseFailure(f"gamedata calls: {rig.gamedata}")
    elif rig.gamedata:
        raise CaseFailure(f"gamedata ran without a clean multiple: {rig.gamedata}")

    want_notify = [] if claim == "notify_skipped" else [_u32(p)]
    if rig.notify != want_notify:
        raise CaseFailure(f"notify calls: {rig.notify} want {want_notify}")

    flag = _u32(machine.r32(p + 0xc4))
    want_flag = POISON if claim == "flag_bit_not_set" else _u32(POISON | 1)
    if flag != _u32(want_flag):
        raise CaseFailure(f"[P+0xc4] holds 0x{flag:08x} want {want_flag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261271)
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
    print(f"ok: {made} cases for FUN_00581510 counter_rate_gate_notify")

    if args.mutation_check:
        claims = ("marker_returns_zero", "counter_not_increased", "flag_bit_not_set",
                  "notify_skipped")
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
            print(f"caught FUN_00581510.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()