# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052e9c0 (server_close_all_games) of game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python server_close_all_games.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052e9c0

FUN_0052e9c0 (`0x52e9c0..0x52ead7`, plain RET, both callers in main code —
`FUN_0044cf20` at `0x44d04d` and `FUN_0044efa0` at `0x44f2f9`, the latter under
a DAT_007a0610 test) walks the server's game-slot table and closes every open
game, in the disassembly seen on 2026-12-14:

    0. FUN_00564890 (Task.cpp, whose only caller is this function): the
       task-system teardown, before anything else.
    1. pointer P := DAT_00882d38 while P < 0x883d38 (the 1024-slot table the
       server startup clears), stepping by 4 and reading a dword key at P:
    2. key == 0 or -1: skip the slot.
    3. record := FUN_0052e860(key) (server_game_find_locked, fastcall ECX);
       a null record runs the line-0x1206 assert pair — FUN_00408090 with
       0x1206, then FUN_00408a60 with 0x6cc837 and its answer, then exit(-1) —
       which ends the process there.
    4. for each client C on the record's list (+0x88 head, next +0x4a8; net-join
       records hold a client's id at +0): queue packet B0 with [C+0] (the thin
       FUN_0053b220 wrapper), take the client's unit with FUN_00537860 (C and
       force 0, two stack words), name it with FUN_00538830 (ECX=C, plain RET),
       and call FUN_00532400 with the record in ECX, the unit in EDX and on the
       stack the name pointer followed by a 1 pushed before the name call that
       this function leaves there as its second argument (ret 8). Then when the
       record byte at +0x6a is 1 or 2: while FUN_00538fc0 (client_save_ready on
       C) answers nonzero, run FUN_0052e110 with the record pushed (it reads ESI
       = C itself; ret 4) and test the flag again. Then queue packet byte 0x06
       for [C+0] (the thin FUN_0053b240 wrapper) and run FUN_00539da0 with the
       record in ECX, the client id in EDX and a zero on the stack — net-join's
       "removes the client and saves it again".
    5. after the walk: a null +0x18 lock word runs the line-0x1064 assert pair
       instead of closing; otherwise leave that lock through the pointer table
       at 0x6cc214 and close the game with FUN_0052e770(key). The null-lock
       check cannot fire for a real find hit — server_game_find_locked asserts
       on +0x18 itself (net-join) — so the oracle scripts records with a null
       lock word to cover this path.

The function returns 0x883d38 on every non-fatal path: P advances by 4 from the
hardcoded start, and EAX survives the epilogue holding that end sentinel.

## The oracle

Every callee is replaced by a recorder appending to one flat event list; each
case also reports the returned EAX and whether exit(-1) ended emulation. A world
builder allocates the slot table, records and clients first, so the plan and
the run agree on the pointers the events carry. Fixed cases cover: the plain
two-key walk; a +0x6a spin that runs one tick before going false; keys
interleaved with 0 and -1 slots; a miss assert pair; the null-lock assert pair
after its client walk; and an empty client list. Random cases re-roll slot keys
at any offsets, record flags and lock words, list lengths 0..3, save-ready
answer sequences, and which key misses.

`--mutation-check` plants one wrong rule per defect: `empty_check_zero_only`,
`table_stride_8`, `flag_equals_one_only`, `save_ready_do_while`,
`leave_close_order_swapped`, `teardown_after_walk`. Fixed cases exist so each
mutant has a case that runs it; random cases add the rest.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52E9C0
NAME = "server_close_all_games"

SLOT_TABLE = 0x882D38        # the server's game-key table, read as pointers
TABLE_END = 0x883D38         # loop bound: P < TABLE_END, step 4 (1024 slots)
TASK_TEARDOWN = 0x564890     # Task.cpp teardown; its only caller is this function
FIND_LOCKED = 0x52E860       # server_game_find_locked(key): fastcall ECX, plain RET
B0_QUEUE = 0x53B220          # queues packet byte 0xb0 for the value in ECX
PLAYER_UNIT = 0x537860       # client_player_unit(client, force): two stack words
CLIENT_NAME = 0x538830       # ECX the client, plain RET -> pointer to its name
MSG_SEND = 0x532400          # (ECX record, EDX unit; stack: name ptr, 1), ret 8
SAVE_READY = 0x538FC0        # client_save_ready(client): fastcall ECX, plain RET
SAVE_TICK = 0x52E110         # reads ESI as the client; stack record, ret 4
Q6_QUEUE = 0x53B240          # queues packet byte 0x06 for the value in ECX
REMOVE_CLIENT = 0x539DA0     # (ECX record, EDX client id; one stack word)
CLOSE_GAME = 0x52E770        # closes the game for its key

ASSERT_CALLER = 0x408090     # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60      # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09      # ends emulation for real via Fatal below
ASSERT_LINE_MISS = 0x1206    # a null find result
ASSERT_LINE_NULL_LOCK = 0x1064  # a record whose +0x18 lock word is null
ERROR_FILE = 0x6CC837        # the file pointer the report reads
ASSERT_ANSWER = 0x1A1A1A1A   # what the assert hook hands back to the report

RECORD_SIZE = 0x90           # fields touched: +0x18 lock, +0x6a byte, +0x88 head
CLIENT_SIZE = 0x4B0          # fields touched: +0 id, +0x4a8 next


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


def _u32(v):
    return v & 0xFFFFFFFF


class World:
    """Allocated test data for one case; the plan and the run share it."""

    def __init__(self, m, case):
        self.m = m
        # the function walks [DAT_00882d38, 0x883d38) directly; fresh Emu per case, so
        # filling the whole region with -1 (the "empty" key) is safe to leave behind
        span = TABLE_END - SLOT_TABLE
        m.mu.mem_write(SLOT_TABLE, b"\xff" * span)
        self.rec_ptr = {}                                  # found key -> record address
        self.cli_ptr = {}                                  # client id -> node address
        self.unit = case["unit"]
        self.name_ptr = case["name_ptr"]
        for key in sorted(case["records"]):               # a fixed allocation order
            rec = case["records"][key]
            ptr = _u32(m.alloc(RECORD_SIZE))
            m.mu.mem_write(ptr, b"\x00" * RECORD_SIZE)
            self.rec_ptr[key] = ptr
            m.w32(ptr + 0x18, rec["lock_word"] & 0xFFFFFFFF)
            m.w32(ptr + 0x6a, rec["flag_byte"] & 0xFF)
            head = 0
            for cid in reversed(rec["clients"]):
                node = _u32(m.alloc(CLIENT_SIZE))
                m.mu.mem_write(node, b"\x00" * CLIENT_SIZE)
                m.w32(node + 0x00, cid & 0xFFFFFFFF)       # the client id at +0
                self.cli_ptr[cid] = node
                m.w32(node + 0x4A8, head)
                head = node
            m.w32(ptr + 0x88, head)                        # list head through +0x4a8
        for off, key in case["keys"]:
            m.w32(SLOT_TABLE + off * 4, key & 0xFFFFFFFF)


class Rig:
    """One emulator per case (the cross-call residue lesson from phase_colour_blend).

    prepare() allocates the world; run() points DAT_00882d38 at it, calls the
    function with every callee recorded, and reports.
    """

    def __init__(self, exe):
        self.exe = str(exe)
        self.machine = None
        self.events = []
        self.answers = {}

    def install(self, m, answers):
        events = self.events

        def task_teardown(e):
            events.append(("teardown",))
            return 0

        def find_locked(e):
            key = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            events.append(("find", key))
            record = answers["rec_ptr"].get(key, 0)
            return _u32(record)

        def b0_queue(e):
            events.append(("b0_queue", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
            return 0

        def player_unit(e):
            client, force = _u32(e.arg(0)), _u32(e.arg(1))
            events.append(("player_unit", client, force))
            return _u32(answers["unit"])

        def client_name(e):
            events.append(("name", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
            return _u32(answers["name_ptr"])

        def msg_send(e):
            events.append(("send", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                           _u32(e.mu.reg_read(emu.UC_X86_REG_EDX)),
                           _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def save_ready(e):
            client = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            seq = answers["ready"].get(client)
            answer = bool(seq and seq[0]) if seq is not None else False
            if seq:
                seq.pop(0)
            events.append(("save_ready", client, int(answer)))
            return 1 if answer else 0

        def save_tick(e):
            events.append(("save_tick", _u32(e.arg(0)),
                           _u32(e.mu.reg_read(emu.UC_X86_REG_ESI))))
            return 0

        def q6_queue(e):
            events.append(("q6_queue", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
            return 0

        def remove_client(e):
            events.append(("remove", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                           _u32(e.mu.reg_read(emu.UC_X86_REG_EDX)), _u32(e.arg(0))))
            return 0

        def close_game(e):
            events.append(("close", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
            return 0

        def assert_caller(e):
            events.append(("assert", _u32(e.arg(0))))
            return ASSERT_ANSWER

        def error_report(e):
            events.append(("error", _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def exit_process(e):
            raw = _u32(e.arg(0))
            value = raw - (1 << 32) if raw >= 0x80000000 else raw   # the only code seen: -1
            events.append(("exit", value))
            raise Fatal(value)

        def cs(kind, pop=1):
            def handler(e):
                events.append((kind, _u32(e.arg(0))))
                return (1, pop)
            return handler

        m.hook(TASK_TEARDOWN, task_teardown, 0)
        m.hook(FIND_LOCKED, find_locked, 0)
        m.hook(B0_QUEUE, b0_queue, 0)
        m.hook(PLAYER_UNIT, player_unit, 2)
        m.hook(CLIENT_NAME, client_name, 0)
        m.hook(MSG_SEND, msg_send, 2)
        m.hook(SAVE_READY, save_ready, 0)
        m.hook(SAVE_TICK, save_tick, 1)
        m.hook(Q6_QUEUE, q6_queue, 0)
        m.hook(REMOVE_CLIENT, remove_client, 1)
        m.hook(CLOSE_GAME, close_game, 0)
        m.hook(ASSERT_CALLER, assert_caller, 0)
        m.hook(ERROR_REPORT, error_report, 0)
        m.hook(EXIT_PROCESS, exit_process, 0)
        # the direct IAT calls and this function's table call both go through
        # these two import slots (Emu maps them into STUB at startup)
        for name in ("EnterCriticalSection", "LeaveCriticalSection"):
            a = next(a for a, (n, _) in m.slots.items() if n == name)
            kind = "enter" if name.startswith("Enter") else "leave"
            m.slots[a] = (name, cs(kind))

    def prepare(self, case):
        self.events.clear()
        self.machine = emu.Emu(self.exe)
        world = World(self.machine, case)
        # save_ready is called with the client node pointer, so its scripted
        # sequences hang off those addresses rather than the ids at [node]
        self.answers = {"rec_ptr": world.rec_ptr, "unit": case["unit"],
                        "name_ptr": case["name_ptr"],
                        "ready": {world.cli_ptr[cid]: list(seq)
                                  for cid, seq in case["ready_answers"].items()}}
        self.install(self.machine, self.answers)
        self.world = world
        return world

    def run(self):
        m = self.machine
        try:
            ret = _u32(m.call(FUNC, limit=5_000_000))
            fatal = None
        except Fatal as err:
            ret, fatal = 0, err.value
        if fatal is None and m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return ret, list(self.events), fatal


def plan(case, world, mutation=None):
    """The event list, returned EAX and fatal flag the real function must produce."""
    events = [("teardown",)] if mutation != "teardown_after_walk" else []
    fatal = None
    ready_left = {cid: list(seq) for cid, seq in case["ready_answers"].items()}
    p = SLOT_TABLE
    step = 8 if mutation == "table_stride_8" else 4

    while p < TABLE_END:
        key = _slot_key(case, (p - SLOT_TABLE) // 4)
        skip_zero_only = mutation == "empty_check_zero_only"
        if key == 0 or (key == -1 and not skip_zero_only):
            p += step
            continue
        events.append(("find", key))
        rec = case["records"].get(key)
        if rec is None:                                      # find returned null
            events += [("assert", ASSERT_LINE_MISS), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
            fatal = -1
            break
        flag_byte = rec["flag_byte"]
        spin_on = (flag_byte == 1) if mutation == "flag_equals_one_only" else flag_byte in (1, 2)
        for cid in rec["clients"]:
            node = world.cli_ptr[cid]
            events.append(("b0_queue", cid))
            events.append(("player_unit", node, 0))
            events.append(("name", node))
            events.append(("send", world.rec_ptr[key], world.unit, world.name_ptr, 1))
            if spin_on:
                if mutation == "save_ready_do_while":        # one tick before any check
                    events.append(("save_tick", world.rec_ptr[key], node))
                while True:
                    seq = ready_left.get(cid)
                    answer = bool(seq and seq[0])
                    if seq:
                        seq.pop(0)
                    events.append(("save_ready", node, int(answer)))
                    if not answer:
                        break
                    events.append(("save_tick", world.rec_ptr[key], node))
            events.append(("q6_queue", cid))                 # the 0x06 packet queue
            events.append(("remove", world.rec_ptr[key], cid, 0))  # save + remove client
        lock_word = rec["lock_word"]
        if lock_word and mutation != "leave_close_order_swapped":
            events.append(("leave", lock_word))
            events.append(("close", key))
        else:
            if lock_word == 0:                               # null-lock assert pair
                events += [("assert", ASSERT_LINE_NULL_LOCK), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
                fatal = -1
                break
            if mutation == "leave_close_order_swapped":
                events.append(("close", key))
                events.append(("leave", lock_word))
        p += step

    if mutation == "teardown_after_walk":
        events.append(("teardown",))
    return (0 if fatal is not None else TABLE_END), events, fatal


def _slot_key(case, index):
    for off, key in case["keys"]:
        if off == index:
            return key
    return -1


MUTATIONS = ("empty_check_zero_only", "table_stride_8", "flag_equals_one_only",
             "save_ready_do_while", "leave_close_order_swapped", "teardown_after_walk")


def check(exe, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig = Rig(str(exe))
    for number, case in enumerate(cases):
        world = rig.prepare(case)
        want = plan(case, world, mutation=mutation)
        got = rig.run()
        if got != want:
            return (f"case {number} FUN_{FUNC:08x}: ret {got[0]:#x}/{want[0]:#x} fatal "
                    f"{got[2]!r}/{want[2]!r}; {_first_diff(got[1], want[1])}")
    return None


def _first_diff(got, want):
    for i, (g, w) in enumerate(zip(got, want, strict=False)):
        if g != w:
            return f"event {i}: got {g}, want {w}"
    return f"length {len(got)} vs {len(want)}"


def fixed_cases():
    """Specs; each also drives at least one mutant toward disagreement."""
    return [
        # 1. plain two-key walk; the -1 slot exercises the empty check
        {"keys": [(0, 7), (5, -1), (9, 23)], "records": {
             7: {"flag_byte": 0, "clients": [101], "lock_word": 0xC0FFEE},
             23: {"flag_byte": 0, "clients": [], "lock_word": 0xC0FEED}},
         "ready_answers": {}, "unit": 0xAAAA1, "name_ptr": 0xBBBB2},
        # 2. a +0x6a = 2 spin that runs one tick before the flag goes false
        {"keys": [(0, 31)], "records": {
             31: {"flag_byte": 2, "clients": [41], "lock_word": 0xC0FFEE}},
         "ready_answers": {41: [True, False]}, "unit": 0xAAAA1, "name_ptr": 0xBBBB2},
        # 3. keys interleaved with 0 and -1 slots (empty_check_zero_only differs)
        {"keys": [(0, 0), (1, 51), (2, 0), (3, -1), (4, 61)], "records": {
             51: {"flag_byte": 0, "clients": [], "lock_word": 0xC0FFEE},
             61: {"flag_byte": 0, "clients": [], "lock_word": 0xC0FAAA}},
         "ready_answers": {}, "unit": 0xAAAA1, "name_ptr": 0xBBBB2},
        # 4. a miss on the first key ends in the 0x1206 assert pair
        {"keys": [(0, 71)], "records": {}, "ready_answers": {}, "unit": 0, "name_ptr": 0},
        # 5. a found record with a null +0x18 runs the 0x1064 pair after its walk
        {"keys": [(0, 81)], "records": {
             81: {"flag_byte": 0, "clients": [91], "lock_word": 0}},
         "ready_answers": {}, "unit": 0xAAAA1, "name_ptr": 0xBBBB2},
        # 6. an empty client list skips the inner loop; flag 3 never spins
        {"keys": [(0, 101), (1, 111)], "records": {
             101: {"flag_byte": 3, "clients": [], "lock_word": 0xC0FFEE},
             111: {"flag_byte": 0, "clients": [121], "lock_word": 0xC0FFEE}},
         "ready_answers": {121: [False]}, "unit": 0xAAAA1, "name_ptr": 0xBBBB2},
    ]


def random_case(rng):
    keys = []
    off = 0
    while rng.random() < 0.7 and len(keys) < 40:
        value = rng.choice((0, -1, rng.randrange(1, 0xFFFF)))
        keys.append((off, value))
        off += 1 + rng.randrange(0, 2)                     # strictly increasing offsets
    records = {}
    ready_answers = {}
    taken_cids = set()
    for _off, key in keys:
        if key in (0, -1) or key in records:
            continue
        clients = []
        while len(clients) < rng.randrange(0, 4):
            cid = rng.randrange(1, 0xFFFF)
            if cid not in taken_cids:
                clients.append(cid)
                taken_cids.add(cid)
        lock_word = 0 if rng.random() < 0.06 else rng.randrange(1, 0xFFFFFF)
        flag_byte = rng.choice((0, 0, 0, 1, 2, 3))
        records[key] = {"flag_byte": flag_byte, "clients": clients, "lock_word": lock_word}
        for cid in clients:
            seq = [rng.random() < 0.5 for _ in range(rng.randrange(0, 3))]
            ready_answers[cid] = seq
    return {"keys": keys, "records": records, "ready_answers": ready_answers,
            "unit": rng.randrange(1, 0xFFFFFF), "name_ptr": rng.randrange(1, 0xFFFFFF)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=3)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":

    main()