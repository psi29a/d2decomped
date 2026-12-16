# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045fa40 (unit_packet_queue_drain) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_packet_queue_drain.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045fa40

FUN_0045fa40 (`0x45fa40..0x45fb33`, ECX the unit, plain `RET`) drains the
unit's queue of S -> C packets: the record `FUN_00464770` (`unit_get_server_cmd`,
unit +0xd8) reads, the one `FUN_0045f730` fills a slot into. Its three fields
are the capacity at +0, the queued count at +4 and the buffer at +0xc
(net-packets.md:978 on `FUN_0045f610`, which grows the capacity by five).

1. A null record returns 0 at once, the answer `FUN_00464770` gave. A count above the capacity is fatal: the
   string 0x1525, `FUN_00408a60` with the site the call left, then
   `FUN_00681e09(-1)`.
2. For each of the queued packets, at `buffer + DAT_007a5230 * i`:
   `FUN_0052b920(entry, slot, &size)` answers whether the packet's size is
   known (net-join.md:69) and writes it into the local word. A zero answer
   stops the drain where it stands, with the queue still filled, and returns 0.
3. The packet's first byte is the id. At 0xaf or above it is fatal (string
   0x1531): the client's table covers 0x00..0xae, the same 175 records
   `FUN_0045f610` scans for the slot size.
4. The record at `0x7114d0 + id * 12` holds the plain handler at +0, the size
   at +4 and the unit handler at +8 (network.md:141). A size that is not -1
   must equal the low word of the size just worked out, or it is fatal
   (string 0x1534).
5. The unit handler runs with ECX the unit and EDX the packet. A null handler
   is fatal (string 0x1536).
6. Then the buffer is zeroed over `count * slot` bytes through `FUN_00681ef0`
   (memset) and the count goes back to 0. The answer is the memset's own — the
   buffer — and 0 when the queue holds nothing.

## The oracle

The report, the fatal exit, the packet size and the eight handler stubs are
hooked and logged with every argument. The unit, the record, the buffer, the
slot size, the server's size table and the client's table entries are planted,
the call runs, and the model computes the log, the answer, whether the game
exited, and the buffer and count left behind.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: the client's packet queue is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45FA40
REPORT = 0x408A60              # FUN_00408a60: the file name, the site and the line
FATAL_EXIT = 0x681E09          # FUN_00681e09: exit(-1)
FILE_NAME = 0x6CC837           # DAT_006cc837, the log's file name
PACKET_SIZE = 0x52B920         # FUN_0052b920: the packet's size, 0 when unknown
CLIENT_TABLE = 0x7114D0        # 12 bytes an id: plain handler, size, unit handler
SERVER_SIZE = 0x730AE8         # one u32 an id: the server's size, 0 never sent
SLOT_SIZE = 0x7A5230           # the cached slot size (the largest size + 5)
HANDLER_POOL = emu.HEAP + 0x4000000   # eight stub slots, well past the bump allocator
HANDLER_COUNT = 8
HANDLER_STEP = 0x20
REPORT_SITE = 0x45FA6A         # the address the CALL at 0x45fa65 left
LINE_COUNT = 0x1525            # the queued count above the capacity
LINE_ID = 0x1531               # an id past the client table
LINE_SIZE = 0x1534             # the size the packet does not carry
LINE_HANDLER = 0x1536          # an id without a unit handler
CAPACITY_FIELD = 0x0
COUNT_FIELD = 0x4
BUFFER_FIELD = 0xC
UNIT_COMMAND = 0xD8            # unit +0xd8, the queue record
ID_RECORD = 12                 # bytes an id in the client table
ID_PLAIN = 0x0
ID_SIZE = 4
ID_UNIT = 8
LAST_ID = 0xAF                 # the client table's last id
SERVER_LAST_ID = 0xB5          # the server size table's last id
CALL_LIMIT = 20000
FILL = 0xA5


class Fatal(Exception):
    pass


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.by_entry = {}               # packet address -> its scripted slot
        self.unit = 0

    def install(self):
        m = self.machine

        def report(e):
            self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        def fatal(e):
            self.log.append(("exit", _u32(e.arg(0))))
            raise Fatal(_u32(e.arg(0)))

        def packet_size(e):
            entry = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            slot = self.by_entry[entry]
            m.w32(_u32(e.arg(0)), _u32(slot["out"]))
            self.log.append(("size", entry, _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                             _u32(slot["out"])))
            return 1 if slot["known"] else 0

        def handler(index):
            def run(e):
                self.log.append(("handler", index, _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                 _u32(e.mu.reg_read(UC_X86_REG_EDX))))
                return 0
            return run

        m.hook(REPORT, report, 0)
        m.hook(FATAL_EXIT, fatal, 0)
        m.hook(PACKET_SIZE, packet_size, 1)
        for index in range(HANDLER_COUNT):
            m.hook(HANDLER_POOL + index * HANDLER_STEP, handler(index), 0)


def make_slot(index, **over):
    """One queued packet: its id, the size its record declares, and the stubs."""
    size = over.pop("size", (5, 7, 17)[index % 3])
    slot = {"id": over.pop("id", (0x0C, 0x10, 0x24, 0x3E, 0x9A, 0xA7)[index % 6]),
            "size": size, "out": _u32(size), "known": True,
            "server": _u32(size),
            "handler": HANDLER_POOL + (index % HANDLER_COUNT) * HANDLER_STEP,
            "plain": HANDLER_POOL + ((index + 3) % HANDLER_COUNT) * HANDLER_STEP}
    slot.update(over)
    return slot


def queue(count, **over):
    return tuple(make_slot(index, **over) for index in range(count))


def build(machine, seed, **overrides):
    """A unit, its queue record and buffer, the slot size and both tables."""
    rng = random.Random(seed)
    cfg = {"stride": rng.choice((8, 16, 32)), "capacity": rng.choice((5, 10)),
           "slots": queue(rng.choice((0, 1, 2, 3))), "record_null": rng.random() < 0.1,
           "unit": _u32(machine.alloc(0x100))}
    cfg.update(overrides)

    record = _u32(machine.alloc(0x20))
    stride = _u32(cfg["stride"])
    room = stride * max(len(cfg["slots"]), 1)
    buffer = _u32(machine.alloc(room))
    machine.mu.mem_write(buffer, bytes([FILL]) * room)
    machine.w32(cfg["unit"] + UNIT_COMMAND, 0 if cfg["record_null"] else record)
    machine.w32(record + CAPACITY_FIELD, _u32(cfg["capacity"]))
    machine.w32(record + COUNT_FIELD, _u32(len(cfg["slots"])))
    machine.w32(record + BUFFER_FIELD, buffer)
    machine.w32(SLOT_SIZE, stride)
    for index, slot in enumerate(cfg["slots"]):
        entry = buffer + stride * index
        machine.mu.mem_write(entry, bytes([slot["id"] & 0xFF]) + bytes([0x11 + index]) * (stride - 1))
        machine.w32(SERVER_SIZE + 4 * slot["id"], _u32(slot["server"]))
        base = CLIENT_TABLE + ID_RECORD * slot["id"]
        machine.w32(base + ID_PLAIN, _u32(slot["plain"]))
        machine.w32(base + ID_SIZE, _u32(slot["size"]))
        machine.w32(base + ID_UNIT, _u32(slot["handler"]))
    original = bytes(machine.mu.mem_read(buffer, room))
    return dict(cfg, record=record, buffer=buffer, original=original)


def arm(rig, cfg):
    """Point the rig at the case's packets."""
    rig.unit = _u32(cfg["unit"])
    stride = _u32(cfg["stride"])
    rig.by_entry = dict((cfg["buffer"] + stride * index, slot)
                        for index, slot in enumerate(cfg["slots"]))


def _index(handler):
    return (handler - HANDLER_POOL) // HANDLER_STEP


def _fatal(log, line):
    """The report and the exit that follows it: the game does not come back."""
    log.append(("report", FILE_NAME, REPORT_SITE, _u32(line)))
    log.append(("exit", 0xFFFFFFFF))
    return (log, 0, "exit")


def expected(rig, cfg, claim):
    """The call log, the answer, how the call ends, and the queue left behind."""
    log = []
    count = len(cfg["slots"])
    state = {"zeroed": False, "count": _u32(count)}
    if cfg["record_null"] and claim != "null_record_drains":
        return log, 0, "return", state

    capacity = _signed(_u32(cfg["capacity"]))
    over = count > capacity
    if claim == "count_test_inclusive":
        over = count >= capacity
    if over and claim != "count_test_dropped":
        line = LINE_COUNT + (1 if claim == "report_line_shift" else 0)
        return _fatal(log, line) + (state,)

    stride = _u32(cfg["stride"])
    buffer = _u32(cfg["buffer"])
    walked = count
    if claim == "loop_count_short":
        walked = count - 1
    elif claim == "loop_count_zero":
        walked = 0
    for index in range(walked):
        slot = cfg["slots"][index]
        step = stride + 1 if claim == "entry_stride_wrong" else stride
        entry = buffer + step * index
        log.append(("size", entry, stride, _u32(slot["out"])))
        if not slot["known"] and claim != "size_zero_ignored":
            if claim == "early_exit_clears":
                break
            return log, 0, "return", state

        id_ = slot["id"]
        past = SERVER_LAST_ID if claim == "id_limit_server" else LAST_ID
        if id_ >= past and claim != "id_limit_dropped":
            line = LINE_ID + (1 if claim == "report_line_shift" else 0)
            return _fatal(log, line) + (state,)

        declared = _signed(_u32(slot["size"]))
        if declared != -1 or claim == "size_check_variable_ignored":
            got = _u32(slot["out"]) if claim == "size_check_wide" else _u32(slot["out"]) & 0xFFFF
            if got != _u32(slot["size"]) and claim != "size_check_dropped":
                line = LINE_SIZE + (1 if claim == "report_line_shift" else 0)
                return _fatal(log, line) + (state,)

        handler = slot["plain"] if claim == "table_field_wrong" else slot["handler"]
        if handler == 0 and claim != "handler_null_ignored":
            line = LINE_HANDLER + (1 if claim == "report_line_shift" else 0)
            return _fatal(log, line) + (state,)
        left, right = (entry, rig.unit) if claim == "handler_args_swapped" \
            else (rig.unit, entry)
        log.append(("handler", _index(handler), left, right))

    zeroed = count != 0 and claim != "clear_skipped"
    after = count if claim == "count_reset_dropped" else 0
    answer = _u32(cfg["buffer"]) if count else _u32(count)
    if claim == "return_zero":
        answer = 0
    return log, answer, "return", {"zeroed": zeroed, "count": _u32(after)}


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    want_log, want_ret, want_ended, want_state = expected(rig, cfg, claim)
    ended = "return"
    ret = 0
    try:
        ret = _u32(machine.call(FUNC, ecx=_u32(cfg["unit"]), limit=CALL_LIMIT))
    except Fatal:
        ended = "exit"
    if ended != want_ended:
        raise CaseFailure(f"ended: got {ended} want {want_ended}")
    if ended == "return" and ret != want_ret:
        raise CaseFailure(f"return: got {ret} want {want_ret}")
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")

    room = _u32(cfg["stride"]) * len(cfg["slots"])
    if room:
        want_bytes = bytes(room) if want_state["zeroed"] else cfg["original"]
        got_bytes = bytes(machine.mu.mem_read(_u32(cfg["buffer"]), room))
        if got_bytes != want_bytes:
            raise CaseFailure(f"buffer: differs from {'zeroed' if want_state['zeroed'] else 'original'} bytes")
    got_count = _u32(machine.r32(_u32(cfg["record"]) + COUNT_FIELD))
    if got_count != want_state["count"]:
        raise CaseFailure(f"count: got {got_count} want {want_state['count']}")
    return False


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("no_record", {"record_null": True, "slots": queue(1)}),
    ("over_capacity", {"record_null": False, "capacity": 5, "slots": queue(6)}),
    ("full_capacity", {"record_null": False, "capacity": 5, "slots": queue(5)}),
    ("empty", {"record_null": False, "slots": ()}),
    ("one_slot", {"record_null": False, "slots": queue(1)}),
    ("three_slots", {"record_null": False, "slots": queue(3)}),
    ("size_unknown_mid", {"record_null": False, "stride": 16,
                          "slots": (make_slot(0), make_slot(1, known=False), make_slot(2))}),
    ("id_past_table", {"record_null": False, "stride": 32, "slots": (make_slot(0, id=0xB0),)}),
    ("size_mismatch", {"record_null": False, "stride": 32, "slots": (make_slot(0, size=7, out=9),)}),
    ("variable_size", {"record_null": False, "capacity": 5,
                       "slots": (make_slot(0, size=-1, server=-1, out=9),)}),
    ("size_word_wide", {"record_null": False, "slots": (make_slot(0, size=5, out=0x10005),)}),
    ("handler_missing", {"record_null": False, "stride": 32, "slots": (make_slot(0, handler=0),)}),
    ("wide_stride", {"record_null": False, "capacity": 5, "stride": 32, "slots": queue(2)}),
)

CLAIMS = ("null_record_drains", "count_test_dropped", "count_test_inclusive",
          "loop_count_short", "loop_count_zero", "entry_stride_wrong",
          "size_zero_ignored", "early_exit_clears", "id_limit_dropped",
          "id_limit_server", "size_check_dropped", "size_check_variable_ignored",
          "size_check_wide", "handler_null_ignored", "table_field_wrong",
          "handler_args_swapped", "clear_skipped", "count_reset_dropped",
          "report_line_shift", "return_zero")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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
    for index, (_name, over) in enumerate(FIXED):
        cfg = build(machine, 704_219 + index * 91, **over)
        arm(rig, cfg)
        run_case(machine, rig, cfg, None)
        made += 1

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(rig, cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0045fa40 unit_packet_queue_drain")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 704_219 + probe * 91, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {704_219 + probe * 91})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 704_219 + probe * 91, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0045fa40.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()