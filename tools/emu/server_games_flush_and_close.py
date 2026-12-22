# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x52fd90 periodic game sweep of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python server_games_flush_and_close.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0052fd90

`FUN_0052fd90` (0x52fd90..0x52fed8, RET 0x8) takes two stack words. net-host.md
records it as the client-queue flush at a 40 ms interval and net-join.md the
frame flush FUN_0052e320 ("one compressed frame per node") and the game close
FUN_0052e770, reached here at 0x52fe7c as "the empty-game close". XrefsTo on
2026-12-19 lists three call sites: two in FUN_0044cf20 and one in FUN_0044efa0;
neither caller has a names.tsv row yet.

Both imports QueryPerformanceCounter ([0x6cc25c], one pushed word) and
GetTickCount ([0x6cc260]) run before the gate, whatever the outcome. The body
runs when word one or word two is nonzero, else only when at least 40 ticks
passed since the tick word at [0x883d5c] — a throttled pass also stores the new
tick there. The sweep then walks the 1024-slot .?AUSGAMEDATA@@ table at
0x882d38: a slot of zero or -1 is skipped, any other value goes to
server_game_find_locked (names.tsv), and a found record has its +0x88 list
walked with one flush call per node. The record policy follows net-join.md's
"empty game closes after 300000 ms" (0x493e0 ticks): a set +0x8c clears the
+0x1dc0 stamp and only unlocks; an outdated stamp unlocks and closes; otherwise
a +0xa8 level word inside (0x5dc, 0x1d4c) unlocks and closes while one outside
only unlocks. server_record_unlock runs on the found record either way. The
answer is zero unless a record was found; then it is the low word of a second
QueryPerformanceCounter pair's elapsed count. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu


FUNC = 0x52FD90
NAME = "server_games_flush_and_close"
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
N_STACK_WORDS = 2                              # RET 0x8
CALL_LIMIT = 100_000
TABLE = 0x882D38                               # the .?AUSGAMEDATA@@ handle table, 1024 slots
TABLE_END = 0x883D38                           # its end word; the sweep stops before it
LAST_TICK_WORD = 0x883D5C                      # the tick of the previous throttled pass
THROTTLE = 0x28                                # 40 ticks, the 40 ms interval net-host.md records
STALE_MS = 0x493E0                             # 300000 ms — net-join.md's empty-game close
LEVEL_LOW = 0x5DC
LEVEL_HIGH = 0x1D4C
IAT_QPC = 0x6CC25C                             # QueryPerformanceCounter, stdcall with one word
IAT_TICK = 0x6CC260                            # GetTickCount
FLUSH = 0x52E320                               # the frame flush: RET 0x8 measured, pops two words
UNLOCK = 0x52DA90                              # server_record_unlock: plain RET, record in ECX
CLOSE = 0x52E770                               # the game close: plain RET, key in ECX
FIND = 0x52E860                                # server_game_find_locked: plain RET, key in ECX
REC_SIZE = 0x1E00                              # a record block covers its +0x1dc0 stamp word
NODE_SIZE = 0x4C0                              # a node block covers its +0x4a8 link word
REC_FILL = b"\xA5"                             # untouched record bytes keep this
NODE_FILL = b"\x3C"                            # untouched node bytes keep this
HANDLE_SKIP = 0xFFFF_FFFF                      # the table slot value that means "empty"
BASE_TICK = 0x0539_8F00                        # the fixed cases' scripted GetTickCount
IN_ESI = 0xE0DE_0002                           # the incoming ESI the exit POP restores
IN_EDI = 0xE0DE_0003                           # the incoming EDI, saved and POPped back
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def u32(value):
    return value & 0xFFFF_FFFF


def s32(value):
    value = u32(value)
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def game(slot, handle, flag8c=False, level=0x600, age=None, chain=0, miss=False):
    """One table entry: age ticks back from the +0x1dc0 stamp, None a fresh record."""
    return dict(slot=slot, handle=handle, flag8c=flag8c, level=level,
                age=age, chain=chain, miss=miss)


def fixed_cases():
    """Shapes over the gate, the table walk and the record policy."""
    cases = []

    def add(note, **kw):
        kw.setdefault("arg1", 0)
        kw.setdefault("arg2", 0)
        kw.setdefault("tick", BASE_TICK)
        kw.setdefault("last_tick", None)        # None means tick - THROTTLE*2
        kw.setdefault("games", [])
        kw.setdefault("raw_slots", [])
        kw.setdefault("counters", ((0x1111_1111, 0), (0x3333_3333, 0)))
        index = len(cases)
        cases.append(dict(index=index, note=note, canary=u32(0xE0DE_C0DE + index), **kw))

    add("a throttled pass over one outdated game with an out-of-range level",
        games=[game(0, 0xACE1_2345, level=0x2000, age=STALE_MS + 1)])
    add("both words zero under forty ticks: the sweep does not run",
        last_tick=u32(BASE_TICK - 39),
        games=[game(5, 0xAAAA_0002, flag8c=True, level=0x600, age=0x3E8)])
    add("elapsed exactly forty ticks still passes: a fresh stamp and the low level boundary",
        last_tick=u32(BASE_TICK - THROTTLE),
        games=[game(1, 0xBBBB_0003, level=LEVEL_LOW, age=None)])
    add("word one forces a pass without touching the tick word; the flag-8c record "
       "clears and only unlocks",
        arg1=9, last_tick=0xCAFE_0000,
        games=[game(9, 0xCCCC_0004, flag8c=True, level=0x600, age=0x123)])
    add("an empty table on a forced pass", arg1=7)
    add("slot order with a miss, a -1 slot and the found record in the last table slot",
        raw_slots=[(3, HANDLE_SKIP)],
        games=[game(7, 0xAAAA_0009, miss=True),
               game(1023, 0xDDDD_000A, level=0x999, age=None)])
    add("a three-node chain and borrowed counters",
        counters=((0x0000_00A5, 0), (0x0000_0125, 0)),
        games=[game(4, 0xEFEF_7777, level=0x600, age=None, chain=3)])
    add("a stamp exactly 300000 ticks old with the high level boundary",
        games=[game(2, 0xF0F0_1234, level=LEVEL_HIGH, age=STALE_MS)])
    add("an elapsed tick difference reads negative when signed",
        tick=0x4000_0000,
        games=[game(6, 0x1234_5678, level=0x2000, age=u32(-16))])
    add("a fresh stamp store against an out-of-range level closes nothing",
        games=[game(8, 0x2468_9ABC, level=0x100, age=None)])
    add("high-bit words wrap the tick arithmetic and still close an in-range game",
        tick=0xD000_0000, last_tick=0x2000_0000,
        games=[game(11, 0x7654_3210, level=0x600, age=0x10)])
    add("word two forces a pass; a miss leaves the answer at zero",
        arg2=1, raw_slots=[(0, HANDLE_SKIP)],
        games=[game(77, 0x5A5A_000B, miss=True)])
    return cases


def random_case(rng, index):
    arg1 = rng.choice((0, 0, rng.getrandbits(31) | 1))
    pool = list(range(1024))
    rng.shuffle(pool)
    taken = iter(pool)
    games = []
    handles = set()
    for _ in range(rng.randint(0, 3)):
        handle = u32(rng.getrandbits(24) * 64 + 8)
        while handle in handles:
            handle = u32(handle + 0x9E37)
        handles.add(handle)
        games.append(game(next(taken), handle, flag8c=rng.random() < 0.3,
                          level=rng.choice((rng.getrandbits(32), LEVEL_LOW, LEVEL_HIGH,
                                            LEVEL_LOW + 1, LEVEL_HIGH - 1,
                                            rng.randrange(LEVEL_LOW, LEVEL_HIGH))),
                          age=rng.choice((None, rng.randrange(0x10),
                                          rng.randrange(STALE_MS - 8, STALE_MS + 8),
                                          u32(rng.getrandbits(32)),
                                          u32(-rng.randrange(1, 64)))),
                          chain=rng.randint(0, 3), miss=rng.random() < 0.2))
    raw = [(next(taken), HANDLE_SKIP) for _ in range(rng.randint(0, 2))]
    lo_one = rng.getrandbits(32)
    return dict(index=index, note="random", canary=u32(0xE0DE_C0DE + index),
                arg1=arg1, arg2=rng.choice((0, rng.getrandbits(32))),
                tick=rng.getrandbits(32),
                last_tick=u32(rng.randrange(-THROTTLE * 4, THROTTLE * 4)),
                games=games, raw_slots=raw,
                counters=((lo_one, 0), (u32(lo_one + rng.randrange(1, 1 << 24)), 0)))


def game_words(case):
    """The two stack words: word one and word two."""
    return [u32(case["arg1"]), u32(case["arg2"])]


class Rig:
    """One emulator with the two imports, the flush and the three server helpers replaced."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.script = {}
        for iat, name, handler in ((IAT_QPC, "Counter", self.on_counter),
                                   (IAT_TICK, "Tick", self.on_tick)):
            stub = machine.r32(iat)              # the import's stub address from the image
            machine.slots[stub] = (name, handler)
        for addr, nstack, handler in ((FLUSH, 2, self.on_flush), (UNLOCK, 0, self.on_unlock),
                                      (CLOSE, 0, self.on_close), (FIND, 0, self.on_find)):
            machine.hook(addr, handler, nstack)

    def on_counter(self, e):
        lo, hi = self.script["counters"].pop(0)
        e.mu.mem_write(u32(e.arg(0)), struct.pack("<II", u32(lo), u32(hi)))
        self.log.append(("COUNTER",))
        return (1, 1)                            # stdcall: the callee pops its word

    def on_tick(self, e):
        self.log.append(("TICK",))
        return (u32(self.script["tick"]), 0)     # no arguments: nothing to pop

    def on_flush(self, e):
        node = u32(e.mu.reg_read(x86_const.UC_X86_REG_EAX))
        self.log.append(("FLUSH", u32(e.arg(0)), u32(e.arg(1)), node))
        return 0

    def on_unlock(self, e):
        self.log.append(("UNLOCK", u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))))
        return 0

    def on_close(self, e):
        self.log.append(("CLOSE", u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))))
        return 0

    def on_find(self, e):
        key = u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))
        self.log.append(("FIND", key))
        return u32(self.script["find"].get(key, 0))

    def plant(self, case):
        """The table, the records with their chains and the scripted counters."""
        m = self.m
        tick = u32(case["tick"])
        m.mu.mem_write(TABLE, b"\x00" * (TABLE_END - TABLE))   # the sweep walks each of them
        find = {}
        for slot, value in case["raw_slots"]:
            m.w32(u32(TABLE + 4 * slot), u32(value))
        for entry in case["games"]:
            handle = u32(entry["handle"])
            m.w32(u32(TABLE + 4 * entry["slot"]), handle)
            if entry["miss"]:
                continue                         # the handle stays out of the find map
            rec = u32(m.alloc(REC_SIZE))
            m.mu.mem_write(rec, REC_FILL * REC_SIZE)
            stamp = 0 if entry["age"] is None else u32(tick - entry["age"])
            m.w32(rec + 0x8C, 1 if entry["flag8c"] else 0)
            m.w32(rec + 0xA8, u32(entry["level"]))
            m.w32(rec + 0x1DC0, stamp)
            nodes = []
            for _ in range(entry["chain"]):
                node = u32(m.alloc(NODE_SIZE))
                m.mu.mem_write(node, NODE_FILL * NODE_SIZE)
                nodes.append(node)
            for index, node in enumerate(nodes):
                nxt = nodes[index + 1] if index + 1 < len(nodes) else 0
                m.w32(node + 0x4A8, u32(nxt))    # the link walks the chain and then ends
            m.w32(rec + 0x88, u32(nodes[0]) if nodes else 0)
            find[handle] = rec
        last_tick = u32(case["last_tick"]) if case["last_tick"] is not None \
            else u32(tick - THROTTLE * 2)
        m.w32(LAST_TICK_WORD, last_tick)
        self.script = {"tick": tick, "counters": [list(c) for c in case["counters"]],
                       "find": find}
        words = game_words(case)
        case["words"] = list(words)
        return words


def simulate(case, rig, mutation):
    """What the run should leave: the log, the state probes and the registers."""
    m = rig.m
    tick = u32(case["tick"])
    words = game_words(case)
    log = [("COUNTER",), ("TICK",)]              # both imports run before the gate on each path
    state = {}
    last = u32(m.r32(LAST_TICK_WORD))
    arg_forced = words[0] != 0 or words[1] != 0
    passes = True
    if not arg_forced:
        threshold = THROTTLE - 1 if mutation == "throttle_off_by_one" else THROTTLE
        passes = True if mutation == "throttle_check_skipped" \
            else u32(tick - last) >= threshold
    stored_tick = (not arg_forced and passes) or \
        (arg_forced and mutation == "global_updated_on_forced")
    state[u32(LAST_TICK_WORD)] = tick if stored_tick else last
    answer = 0
    found = False
    writes = {}                                   # words the record policy stores during the run

    def word(address, offset):
        key = (address, offset)
        return u32(writes[key]) if key in writes else u32(m.r32(u32(address + offset)))

    entries = [(entry["slot"], seq, entry) for seq, entry in enumerate(case["games"])]
    for slot, value in case["raw_slots"]:
        if value != 0 and (value != HANDLE_SKIP or mutation == "minus_one_not_skipped"):
            entries.append((slot, len(entries), dict(handle=value)))
    entries.sort(key=lambda entry: (entry[0], entry[1]))
    if arg_forced or passes:
        for _slot, _seq, entry in entries:
            if mutation == "table_misses_last_slot" and _slot >= 1023:
                continue                          # the walk stops before the last slot
            handle = u32(entry["handle"])
            rec = rig.script["find"].get(handle, 0)
            log.append(("FIND", handle))
            if rec == 0:
                continue
            found = True
            node = u32(m.r32(u32(rec + 0x88)))    # the flush list head
            while node != 0:
                nxt = u32(m.r32(u32(node + 0x4A8)))
                log.append(("FLUSH", rec, 1, node))
                if mutation == "chain_walk_stops_early":
                    break                         # one flush per record regardless
                node = nxt
            close_it = False
            flag_word = u32(word(rec, 0x1DC0)) if mutation == "flag8c_branch_inverted" \
                else u32(word(rec, 0x8C))
            if flag_word != 0:
                writes[(rec, 0x1DC0)] = 0          # the set word clears the stamp
            else:
                old = u32(word(rec, 0x1DC0))
                if old == 0 and mutation != "no_store_when_zero":
                    writes[(rec, 0x1DC0)] = tick   # the fresh stamp store
                    elapsed = 0
                elif old == 0:
                    elapsed = u32(tick)            # no store: the stamp still reads huge
                else:
                    elapsed = u32(tick - old)
                threshold = STALE_MS - 1 if mutation == "stale_threshold_off_by_one" else STALE_MS
                measured = s32(elapsed) if mutation == "stale_compare_signed" else elapsed
                close_it = measured > threshold
                if not close_it:
                    level = u32(m.r32(u32(rec + 0xA8)))
                    outside_low = level <= LEVEL_LOW if mutation != "level_boundaries_strict" \
                        else level < LEVEL_LOW
                    outside_high = level >= LEVEL_HIGH if mutation != "level_boundaries_strict" \
                        else level > LEVEL_HIGH
                    close_it = not (outside_low or outside_high)
            if close_it and mutation == "close_logged_before_unlock":
                log.append(("CLOSE", handle))
                log.append(("UNLOCK", rec))        # the two entries swap places
            else:
                log.append(("UNLOCK", rec))        # server_record_unlock runs either way
                if close_it:
                    log.append(("CLOSE", handle))
    for (address, offset), value in writes.items():
        state[u32(address + offset)] = u32(value)
    if found and mutation != "flag_never_set":
        lo_one, hi_one = u32(case["counters"][0][0]), u32(case["counters"][0][1])
        lo_two, hi_two = u32(case["counters"][1][0]), u32(case["counters"][1][1])
        answer = u32(hi_two - hi_one) if mutation == "counter_words_swapped" \
            else u32(lo_two - lo_one)
        log.append(("COUNTER",))                   # the second counter pair runs on this path
    return {"log": tuple(log), "state": state,
            "registers": {"eax": answer, "ebx": u32(case["canary"]),
                          "esi": IN_ESI, "edi": IN_EDI}}


def describe_log(got, want):
    """A short line naming the first differing log entry."""
    for number, (g, w) in enumerate(zip(got, want, strict=False)):
        if g != w:
            return f"entry {number}: got={g!r} want={w!r}"
    return f"{len(got)} logged calls, want {len(want)}"


def describe_state(got, want):
    """A short line naming the first differing state probe."""
    for address in sorted(want):
        if got.get(address) != want[address]:
            return (f"word at 0x{address:08x}: got=0x{got.get(address, 0):08x} "
                    f"want=0x{want[address]:08x}")
    return "the state probes agree"


def check(seed, count, machine, rig, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng, len(cases)))
    for number, case in enumerate(cases):
        rig.plant(case)
        want = simulate(case, rig, mutation)
        machine.call(FUNC, *case["words"],
                     regs={"ebx": u32(case["canary"]), "esi": IN_ESI, "edi": IN_EDI},
                     limit=CALL_LIMIT)
        got_log = tuple(tuple(entry) for entry in rig.log)
        rig.log.clear()
        want_log = tuple(want["log"])
        if got_log != want_log:
            return (f"case {number} {case['note']}: log: "
                    f"{describe_log(got_log, want_log)}")
        got_state = {address: u32(machine.r32(address)) for address in want["state"]}
        if got_state != want["state"]:
            return (f"case {number} {case['note']}: state: "
                    f"{describe_state(got_state, want['state'])}")
        for name, value in want["registers"].items():
            got = u32(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            if got != value:
                return (f"case {number} {case['note']}: {name}: got=0x{got:08x} "
                        f"want=0x{value:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != BASE:
            return f"case {number}: final ESP is 0x{esp:08x}, want 0x{BASE:08x}"
    return None


MUTATIONS = (
    "throttle_check_skipped",       # the elapsed count stops gating a both-zero call
    "global_updated_on_forced",     # the forced pass stores its tick too
    "throttle_off_by_one",          # 39 ticks would pass instead of 40
    "stale_threshold_off_by_one",   # 299999 ms would close instead of 300000
    "stale_compare_signed",         # a wrapped elapsed difference reads as fresh
    "no_store_when_zero",           # the fresh stamp is left at zero and reads as huge
    "flag8c_branch_inverted",       # the stamp word decides instead of the flag word
    "level_boundaries_strict",      # 0x5dc and 0x1d4c would fall outside
    "chain_walk_stops_early",       # one flush per record regardless of the chain
    "table_misses_last_slot",       # the walk stops before slot 1023
    "minus_one_not_skipped",        # the -1 slot reaches server_game_find_locked
    "flag_never_set",               # a found record still answers zero
    "counter_words_swapped",        # the answer reads the high words instead
    "close_logged_before_unlock",   # the close entry precedes its unlock
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2_GAME_EXE")
                              or Path(emu.data_path()) / "bin" / "game.exe")
    if not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    message = check(options.seed, options.count, machine, rig)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(options.seed, options.count, machine, rig, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()