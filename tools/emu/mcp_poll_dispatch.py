# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00449b70 (mcp_poll_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python mcp_poll_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00449b70

FUN_00449b70 takes no argument and returns through a bare `ret`. It reads
DAT_00798fb4, the realm connection, and returns 0 when that word is null.
Otherwise it passes the connection, a 0x400-byte stack buffer and 0x400 to
FUN_006bc120 (member_170_call_guarded, unnamed-frontier.md:542), keeps the
low 16 bits of the count that comes back, and sends the buffer and that count
to FUN_0044b190 when they are nonzero. FUN_0044b190 reads the buffer's first
byte as an id, takes the handler at 0x70ed00 + 4 * id for ids under 0x1a and
calls it. The poll returns 1 whatever the handler answered.

The dispatch runs game.exe's own code here: the oracle arms the table slots it
scripts and leaves the rest null, so the id bound and the table indexing are
the game's. The guarded read is hooked because it reaches the connection
object's vtable: it records the three words it was given, fills the buffer with
the scripted payload, and answers with the scripted count. The comparison covers
EAX, the call log, the connection word and the table after the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x449B70                # the poll itself
RECV = 0x6BC120                # fastcall + three stack words: (connection, buffer, size)
DISPATCH = 0x44B190            # runs for real: id = buffer[0], handler at TABLE + 4 * id

CONN_WORD = 0x798FB4           # DAT_00798fb4, the realm connection
TABLE = 0x70ED00               # the main dispatch table
BUFFER_SIZE = 0x400            # the stack buffer and the size passed with it
ID_MAX = 0x1A                  # ids under this one have a handler
PAYLOAD_FILL = 0x00            # what the buffer holds past the payload
MASK32 = 0xFFFFFFFF
MASK16 = 0xFFFF
LIMIT = 400


def wrap32(value):
    return value & MASK32


class Rig:
    """Scripts the connection word and the table, and hooks the guarded read."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.payload = b""
        self.count = 0
        self.answer = 0
        self.buffer = 0
        self.handler_addr = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.handler_addr] = ("mcp_reply_handler", self.on_handler)
        machine.hook(RECV, self.on_recv, 3)

    def set_case(self, case):
        """Point the shared stubs at one case without allocating new hook slots."""
        machine = self.machine
        self.log = []
        self.payload = bytes(case["payload"])
        self.count = case["count"]
        self.answer = case["answer"]
        self.buffer = 0
        machine.mu.mem_write(CONN_WORD, struct.pack("<I", case["conn"]))
        for slot in range(ID_MAX):
            machine.w32(TABLE + 4 * slot, 0)
        for slot in case["armed"]:
            machine.w32(TABLE + 4 * slot, self.handler_addr)

    def on_recv(self, e):
        connection = wrap32(e.arg(0))
        buffer = wrap32(e.arg(1))
        size = wrap32(e.arg(2))
        self.buffer = buffer
        self.log.append(("recv", connection, size))
        data = self.payload[:size]
        e.mu.mem_write(buffer, data + bytes([PAYLOAD_FILL]) * (size - len(data)))
        return self.count

    def on_handler(self, e):
        buffer = wrap32(e.mu.reg_read(UC_X86_REG_ECX))
        count = wrap32(e.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("handler", e.r32(buffer) & 0xFF, count, buffer == self.buffer))
        return (self.answer, 0)          # the dispatch calls it with no stack argument


def scenario(machine, case):
    """Nothing to build: the case is the connection word, the payload and the table."""
    if case["conn"]:
        case["conn_block"] = machine.alloc(0x20)
        case["conn"] = case["conn_block"]


def predict(case):
    """What must happen, from inputs only: (eax, calls)."""
    if not case["conn"]:
        return (0, [])
    log = [("recv", case["conn"], BUFFER_SIZE)]
    count = case["count"] & MASK16
    if count:
        first = case["payload"][0] if case["payload"] else PAYLOAD_FILL
        if first < ID_MAX and first in case["armed"]:
            log.append(("handler", first, count, True))
    return (1, log)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "null_connection_still_reads":
        return (1, [("recv", 0, BUFFER_SIZE)])
    answer, log = predict(case)
    if name == "size_is_one":
        log = [("recv", entry[1], 1) if entry[0] == "recv" else entry for entry in log]
    elif name == "id_bound_is_inclusive":
        count = case["count"] & MASK16
        first = case["payload"][0] if case["payload"] else PAYLOAD_FILL
        if count and first == ID_MAX and first in case["armed"]:
            log.append(("handler", first, count, True))
    elif name == "count_test_uses_the_dword":
        count = case["count"] & MASK16
        first = case["payload"][0] if case["payload"] else PAYLOAD_FILL
        if case["count"] and not count and first < ID_MAX and first in case["armed"]:
            log.append(("handler", first, count, True))
    elif name == "count_is_not_zero_extended":
        count = case["count"]
        log = [("handler", entry[1], count, entry[3]) if entry[0] == "handler" else entry
               for entry in log]
    elif name == "handler_gets_the_connection":
        log = [("handler", entry[1], entry[2], False) if entry[0] == "handler" else entry
               for entry in log]
    elif name == "dispatch_runs_before_the_read":
        log = [log[1], log[0]] if len(log) > 1 else log
    elif name == "returns_the_handler_answer":
        answer = case["answer"]
    return (answer, log)


MUTATIONS = {
    "null_connection_still_reads": "a null connection word still reaches the guarded read",
    "size_is_one": "the buffer size passed to the guarded read is 1",
    "id_bound_is_inclusive": "the id bound lets 0x1a through",
    "count_test_uses_the_dword": "the dispatch test looks at the whole count",
    "count_is_not_zero_extended": "the count reaches the handler as the full dword",
    "handler_gets_the_connection": "the handler is handed the connection instead of the buffer",
    "dispatch_runs_before_the_read": "the handler runs before the guarded read",
    "returns_the_handler_answer": "the poll returns what the handler answered",
}


def make_case(rng):
    payload = bytes(rng.randrange(0, 0x20) for _ in range(rng.randrange(0, 6)))
    armed = sorted({rng.randrange(0, ID_MAX) for _ in range(rng.randrange(0, 3))})
    return {"conn": 0 if rng.randrange(0, 8) == 0 else 1,
            "payload": payload,
            "armed": armed,
            "count": rng.choice([0, rng.randrange(1, 1 << 16), rng.randrange(1 << 16, 1 << 32)]),
            "answer": rng.randrange(0, 1 << 16)}


FIXED_CASES = [
    {"conn": 1, "payload": [0x02, 0x41, 0x42], "armed": [0x02], "count": 3, "answer": 0x2A},
    {"conn": 1, "payload": [ID_MAX, 0x11], "armed": [ID_MAX - 1, ID_MAX], "count": 4,
     "answer": 0x31},                                        # 0x1a has no handler
    {"conn": 1, "payload": [0x03], "armed": [0x03], "count": 0x10000, "answer": 0x41},
    {"conn": 1, "payload": [0x07], "armed": [0x07], "count": 0x00010005, "answer": 0x51},
    {"conn": 1, "payload": [], "armed": [], "count": 0, "answer": 0x61},
    {"conn": 0, "payload": [0x09], "armed": [0x09], "count": 2, "answer": 0x71},
]


def describe(outcome):
    eax, log = outcome
    return f"eax {eax:#010x}, calls {log}"


def compare(machine, case, want, got):
    diffs = []
    if got != want:
        diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    word = machine.r32(CONN_WORD)
    if word != case["conn"]:
        diffs.append(f"DAT_00798fb4 is {word:#010x}, want {case['conn']:#010x}")
    for slot in range(ID_MAX):
        entry = machine.r32(TABLE + 4 * slot)
        armed = slot in case["armed"]
        if bool(entry) != armed:
            diffs.append(f"the table slot {slot:#04x} is {entry:#010x}, "
                         f"want {'armed' if armed else 'null'}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are (eax, calls)."""
    value = machine.call(FUNC, limit=LIMIT)
    return (wrap32(value), list(rig.log))


def check_case(machine, case, rig):
    scenario(machine, case)
    want = predict(case)
    rig.set_case(case)
    diffs = compare(machine, case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    bent = mutated_predict(name, case)
    rig.set_case(case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return f"the real run gave {describe(got)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    rig = Rig(machine)
    for index, case in enumerate(cases):
        try:
            check_case(machine, case, rig)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} mcp_poll_dispatch")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()