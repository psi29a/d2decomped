#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The El rows of a monster swing (mana, life, stamina drain, stun, elements) as game.exe makes them.

Runs game.exe 1.14d under the emulator, from tools/emu:

    D2_MPQ_DIR=<mpq dir> D2_PATCH_INSTALLER=<LODPatch_114d.exe> python el_rows.py game MONSTATS.txt > game.txt
    python el_rows.py check game.txt ../../tests/monster_el_rows_cases.inc     # every committed test row against this run

`compare` and `inc` take a d2d dump of monster_stats, one line per typed El slot: `id difficulty level slot mode kind pct min max
dur` (ten fields; `equal_rows` reads the same). `cases` takes game output and MonStats instead, and prints `id difficulty level
hcIdx`. No driver for the dump is committed. `check` needs none.

`game`: for each difficulty (a fresh booted game each), each MonStats row with an El row (El1..El3: Mode, Type, Pct, MinD, MaxD,
Dur; types life mana stam stun, and fire ltng cold mag pois as a control) it spawns the real monster (FUN_00555230, class =
hcIdx, Blood Moor), zeroes the stat words 0x30..0x42 on its stat list (FUN_00627150), calls FUN_005a4f50 with the row's mode
(A1 4, A2 5, SC 7, S1 8) and reads the words back with FUN_00625480. A row with Pct below 100 rolls on the unit's seed
(0x5a5223): the call is repeated (at most 400 times) until a stat lands, and the number of calls that landed is printed.
Line: `diff id mode slot level calls landed | stat=value ...` (the nonzero stats of the first landing).
Not covered: rand El rows (the kind is a roll), a unique's mods, the expansion player bonus (one player), MissA skills.
"""
import csv
import os
import sys

import drlg
import monsters

MODE = {"A1": 4, "A2": 5, "SC": 7, "S1": 8}      # monmode.txt order: DT NU WL GH A1 A2 BL SC S1 S2 S3 S4
STATS = tuple(range(0x30, 0x43))
KIND = {"fire": 0, "ltng": 1, "cold": 2, "pois": 3, "mag": 4, "life": 5, "mana": 6, "stam": 7, "stun": 8}
D2D_KIND = {**KIND, "frze": 2}


def rows(path):
    r = list(csv.reader(open(path, encoding="latin-1"), delimiter="\t"))
    return [dict(zip(r[0], x)) for x in r[1:] if x and x[0] and x[0] != "Expansion"]


def num(s):
    try: return int(s)
    except ValueError: return 0


class G:
    def __init__(self, difficulty, seed=3, lid=2):
        e = self.e = drlg.boot()
        self.g = monsters.new_game(e, seed, difficulty)
        act = monsters.act_of(e, self.g, lid)
        lvl = drlg.find_level(e, e.r32(act + 0x48), lid)
        drlg.bring_up(e, lvl, seed, "list")
        self.rooms = []
        room1 = e.call(0x61a180, act)
        while room1:
            c = e.r32(room1 + 0x20)
            self.rooms.append((room1, *(e.s32(c + 4 * i) for i in range(4)), c + 0x24))
            room1 = e.r32(room1 + 0x7c)

    def unit(self, cls, k):
        room = self.rooms[k % len(self.rooms)]
        return self.e.call(0x555230, room[1] + room[3] // 2, room[2] + room[4] // 2, self.g, room[0], 1, 1, 0, ecx=1, edx=cls)

    def stat(self, u, s):
        return self.e.call(0x625480, u, s, 0)


def todo(mons):
    """One job per (row, mode): the typed El slots of that mode (a unit's slots land together in one call)."""
    out = []
    for m in mons:
        by_mode = {}
        for k in (1, 2, 3):
            t, mode = m.get(f"El{k}Type", ""), m.get(f"El{k}Mode", "")
            if (t in D2D_KIND or t == "rand") and mode in MODE:
                by_mode.setdefault(mode, []).append(k)
        out += [(m, mode, ks) for mode, ks in by_mode.items()]
    return out


def game(path):
    mons = rows(path)
    jobs = todo(mons)
    print(f"# rows with a typed El slot: {len(jobs)}")
    for diff in (0, 1, 2):
        g = G(diff)
        e = g.e
        for n, (m, mode, ks) in enumerate(jobs):
            u = g.unit(num(m["hcIdx"]), n)
            if not u:
                print(f"{diff} {m['Id']} spawn-failed"); continue
            lst = e.call(0x625760, u, 1)
            first, calls, landed = None, 0, 0
            pcts = [num(m[f"El{k}Pct" + ("", "(N)", "(H)")[diff]]) for k in ks]
            limit = 1 if all(p >= 100 or p <= 0 for p in pcts) else 400
            for _ in range(limit):
                for s in STATS: e.call(0x627150, lst, s, 0, 0)
                e.call(0x5a4f50, ecx=u, edx=MODE[mode])
                calls += 1
                got = {s: g.stat(u, s) for s in STATS if g.stat(u, s)}
                if got:
                    landed += 1
                    if first is None: first = got
            lvl = g.stat(u, 0xc)
            body = " ".join(f"{s:#x}={v}" for s, v in (first or {}).items())
            print(f"{diff} {m['Id']} {mode} {','.join(str(k - 1) for k in ks)} {lvl} {calls} {landed} | {body}")
        sys.stdout.flush()


def parse_game(path):
    out = []
    for ln in open(path):
        if ln.startswith("#") or "spawn-failed" in ln or not ln.strip(): continue
        head, _, body = ln.partition("|")
        diff, mid, mode, slot, lvl, calls, landed = head.split()
        stats = {int(t.split("=")[0], 16): int(t.split("=")[1]) for t in body.split()}
        out.append((int(diff), mid, mode, [int(x) for x in slot.split(',')], int(lvl), int(calls), int(landed), stats))
    return out


def expect(kind, lo, hi, dur, sh):
    """What a d2d El row (whole points) becomes as game.exe stat words when the words are `points << sh`."""
    lo, hi = lo << sh, hi << sh
    return {k: v for k, v in expect_all(kind, lo, hi, dur).items() if v}


def expect_all(kind, lo, hi, dur):
    if kind == 0: return {0x30: lo, 0x31: hi}
    if kind == 1: return {0x32: lo, 0x33: hi}
    if kind == 4: return {0x34: lo, 0x35: hi}
    if kind == 2: return {0x36: lo, 0x37: hi, 0x38: dur}
    if kind == 3: return {0x39: lo * 10, 0x3a: hi * 10, 0x3b: dur * 2}
    if kind == 5: return {0x3c: lo, 0x3d: hi}
    if kind == 6: return {0x3e: lo, 0x3f: hi}
    if kind == 7: return {0x40: lo, 0x41: hi}
    if kind == 8: return {0x42: dur}
    return {}


def compare(game_path, d2d_path):
    g = parse_game(game_path)
    d = {}
    for ln in open(d2d_path):
        t = ln.split()
        if len(t) != 10: continue
        mid, diff, lvl, slot, mode, kind, pct, lo, hi, dur = t
        d[(int(diff), mid, int(slot))] = (int(lvl), mode, int(kind), int(pct), int(lo), int(hi), int(dur))
    n = bad_lvl = bad_val = bad_pct = skipped = skipped_rand = h1_ok = h1_refuted = 0
    by_kind, by_form = {}, {}
    shown = 0
    for diff, mid, mode, slots, lvl, calls, landed, stats in g:
        rs = [r for r in (d.get((diff, mid, s)) for s in slots) if r]
        if not rs:
            print(f"NO d2d row: {diff} {mid} slots {slots}"); continue
        if any(r[2] == -3 for r in rs):
            skipped_rand += 1; continue          # a rand slot rolls its kind (rand(5) + 1, 0x5a52f1) and shares the stats
        if len(rs) > 1 and any(r[3] < 100 for r in rs):
            skipped += 1; continue          # slots that roll apart land apart: not one fixed record
        dl, dmode, kind, pct, lo, hi, dur = rs[0]
        n += 1
        wants = {}
        for sh in (0, 8):
            w = {}
            for r in rs:
                for st, v in expect(r[2], r[4], r[5], r[6], sh).items(): w[st] = w.get(st, 0) + v
            wants[sh] = w
        want = wants[0]
        if len(rs) > 1: kind = -len(rs)
        # decomp56 D1: slots 2 and 3 take slot 1's min / max / length (one FUN_006538a0 call); H1 builds that expectation
        r0 = d.get((diff, mid, 0))
        h1 = {}
        if r0 and slots[0] > 0:
            for r in rs:
                for st, v in expect(r[2], r0[4], r0[5], r0[6], 0).items(): h1[st] = h1.get(st, 0) + v
        ok = True
        if dl != lvl: bad_lvl += 1; ok = False
        elif stats == wants[0]:
            by_form[(kind, 0)] = by_form.get((kind, 0), 0) + 1
            if h1 and h1 != want and slots[0] > 0:       # slot 2 / 3 with its own numbers equal to the game's, and unlike slot 1's: H1 is false for it
                h1_refuted += 1
                if h1_refuted <= 6: print(f"H1 refuted: diff {diff} {mid} {mode} slots {slots}: game {stats}, own columns equal, slot 1's numbers would give {h1}")
        elif stats == wants[8]: by_form[(kind, 8)] = by_form.get((kind, 8), 0) + 1
        elif h1 and stats == h1: h1_ok += 1
        else:
            bad_val += 1; ok = False
            by_kind[kind] = by_kind.get(kind, 0) + 1
        if calls > 1 and abs(landed / calls - pct / 100) > 0.12: bad_pct += 1
        if not ok and shown < 40:
            shown += 1
            print(f"differ: diff {diff} {mid} {mode} slots {slots} kind {kind} level game {lvl} d2d {dl}: game {{{', '.join(f'{s:#x}={v}' for s, v in stats.items())}}} "
                  f"d2d points {lo}..{hi} dur {dur} (as points {{{', '.join(f'{s:#x}={v}' for s, v in want.items())}}})")
    print(f"rows equal by d2d kind and shift (words = points << shift): {dict(sorted(by_form.items()))}")
    print(f"rows on slot 2 or 3 where the own columns equal the game and slot 1's numbers would not (H1 refuted): {h1_refuted}")
    print(f"rows that differ but equal slot 1's numbers on slot 2 or 3 (decomp56 D1, hypothesis H1): {h1_ok}")
    print(f"skipped: several slots with a chance {skipped}, a rand slot {skipped_rand}")
    print(f"rows {n}: level differ {bad_lvl}, values differ {bad_val} (by d2d kind {by_kind}), landing rate off by more than 12 points {bad_pct}")
    return 1 if bad_lvl or bad_val else 0


def equal_rows(game_path, d2d_path):
    """The game rows a d2d line set reproduces exactly (level, stat words, chance rows by their one landing): for the test's .inc."""
    d = {}
    for ln in open(d2d_path):
        t = ln.split()
        if len(t) == 10:
            d[(int(t[1]), t[0], int(t[3]))] = (int(t[2]), t[4], int(t[5]), int(t[6]), int(t[7]), int(t[8]), int(t[9]))
    out = []
    for diff, mid, mode, slots, lvl, calls, landed, stats in parse_game(game_path):
        rs = [r for r in (d.get((diff, mid, s)) for s in slots) if r]
        if not rs and not stats and calls == 1:     # chance 0 on every slot: game.exe wrote nothing, d2d has no row
            out.append((diff, mid, mode, slots, lvl, stats)); continue
        if not rs or any(r[2] == -3 for r in rs) or (len(slots) > 1 and any(r[3] < 100 for r in rs)) or rs[0][0] != lvl: continue
        want = {}
        for r in rs:
            for st, v in expect(r[2], r[4], r[5], r[6], 0).items(): want[st] = want.get(st, 0) + v
        if want == stats and (stats or all(r[2] == -2 for r in rs)): out.append((diff, mid, mode, slots, lvl, stats))
    return out


def inc(game_path, d2d_path, monstats_path):
    hc = {m["Id"]: num(m["hcIdx"]) for m in rows(monstats_path)}
    for diff, mid, mode, slots, lvl, stats in equal_rows(game_path, d2d_path):
        words = " ".join(f"{s}:{v}" for s, v in sorted(stats.items())) or "-"
        print(f'"{mid} {hc[mid]} {diff} {lvl} {",".join(map(str, slots))} {words}",')


def cases(game_path, monstats_path):
    """`id difficulty level hcIdx`: d2d is asked for the MonStats row by index, as game.exe spawns by class (the Id lookup shifts
    one row early after MonStats' second cr_lancer8, docs/research/re/bugs.md)."""
    hc = {m["Id"]: num(m["hcIdx"]) for m in rows(monstats_path)}
    seen = set()
    for diff, mid, mode, slots, lvl, calls, landed, stats in parse_game(game_path):
        if (diff, mid) not in seen:
            seen.add((diff, mid)); print(mid, diff, lvl, hc[mid])


def check(game_path, inc_path):
    """Every row of the test's .inc against a fresh `game` run: same level, same stat words (`-`: none written)."""
    g = {(diff, mid, ",".join(map(str, slots))): (lvl, stats) for diff, mid, mode, slots, lvl, calls, landed, stats in parse_game(game_path)}
    rows = bad = 0
    for ln in open(inc_path):
        t = ln.strip().rstrip(",").strip('"').split()
        if len(t) < 6: continue
        rows += 1
        want = {} if t[5:] == ["-"] else {int(w.split(":")[0]): int(w.split(":")[1]) for w in t[5:]}
        if g.get((int(t[2]), t[0], t[4])) != (int(t[3]), want):
            bad += 1
            print("differs:", " ".join(t))
    print(f"{rows - bad} of {rows} rows equal")
    return 1 if bad else 0


def main():
    a = sys.argv[1:]
    if a[:1] == ["game"]: game(a[1])
    elif a[:1] == ["check"]: sys.exit(check(a[1], a[2]))
    elif a[:1] == ["cases"]: cases(a[1], a[2])
    elif a[:1] == ["compare"]: sys.exit(compare(a[1], a[2]))
    elif a[:1] == ["inc"]: inc(a[1], a[2], a[3])
    else: print(__doc__); sys.exit(2)


if __name__ == "__main__": main()
