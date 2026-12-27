#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052d350: the host's idle sweep over its client list.

    cd tools/emu && .venv/bin/python host_idle_timeout.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0052d350..0x0052d431, `RET 8`, two stack words: the host and an out word).

- `DAT_00730ffc` zero skips the whole sweep, out included. Otherwise the out word is cleared,
  `timeGetTime` runs once through `[0x6cc260]` and the walk starts at `[host + 0x88]`, following
  each client's `+0x4a8`.
- Per client: `client_flag_test(client, 4)`; when `now > client +0x3d8` and that answer is set, a
  gap above 10000 with `[client +0x500]` above 10 drops it. Otherwise a gap above 45000 drops it,
  unless `[client +0x504]` is 0.
- A drop runs only with `DAT_00883d50` set: `client_name(client)` feeds `client_player_unit` (which
  leaves the name word behind for the next call), whose answer and the name go to serialize, the out
  word becomes 1 and `FUN_0052caf0(host, client, 0)` runs. The walk continues either way.
- At the end, an out word of 1 runs `host_save_each_player(host)`.

Every callee is hooked with this case's answers and the clock answers from it, so the sweep's shape
is the claim: which clients are visited, in what order, what each call gets and what the out word
and EAX end up as.

# gaps-runs: 0052d350
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052D350

GATE_GLOBAL = 0x00730FFC                   # the sweep runs only while this is nonzero
REALM_TABLE = 0x00883D50
CLOCK_SLOT = 0x006CC260                    # timeGetTime, called through its import slot

HOST_LIST = 0x88
CLIENT_NEXT = 0x4A8
CLIENT_STAMP = 0x3D8
CLIENT_PACKETS = 0x500
CLIENT_STATE = 0x504
CLIENT_STRIDE = 0x510
NAME_VALUE = 0x7A0000                      # what the hooked client_name answers

FLAG_TEST = 0x00538670                     # client_flag_test: plain RET, EDX the mask
CLIENT_NAME = 0x00538830                   # thiscall -> a name pointer: plain RET
PLAYER_UNIT = 0x00537860                   # stack (client, force): RET 8
SERIALIZE = 0x00532400                     # host in ECX, unit in EDX; stack (name, word): RET 8
DISCONNECT = 0x0052CAF0                    # host in ECX, one stack word: RET 4
SAVE_EACH = 0x0052CA10                     # thiscall on the host: plain RET

FLAG_MASK = 4
IDLE_LIMIT = 0x2710                        # 10000
STALE_LIMIT = 0xAFC8                       # 45000
PACKET_LIMIT = 0xA
CALL_LIMIT = 50000

CLAIMS = (
    "gate_ignored",
    "clock_read_twice",
    "walk_start_is_the_second_client",
    "next_pointer_offset_wrong",
    "flag_mask_is_bit_zero",
    "clock_comparison_flipped",
    "idle_limit_is_the_stale_one",
    "packet_count_gate_dropped",
    "state_word_gate_inverted",
    "realm_gate_ignored",
    "player_unit_first_word_zeroed",
    "serialize_name_word_zeroed",
    "player_unit_force_is_one",
    "serialize_unit_from_the_flag_test",
    "disconnect_stack_word_one",
    "out_word_not_cleared",
    "save_each_runs_without_a_drop",
)


class CaseFailure(Exception):
    pass


def model(case, claim=None):
    """The call log, the out word and EAX at the exit."""
    log = []
    eax = [0]

    def ask(name, args, answer):
        """Record one call with its arguments and answer as words; its answer is what EAX holds."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        log.append(entry)
        eax[0] = entry[-1]
        return entry[-1]

    out = case["out"] & 0xFFFFFFFF
    if not case["gate"] and claim != "gate_ignored":
        return log, out, eax[0]

    out = 0                                             # the entry writes 0 over it
    if claim == "out_word_not_cleared":
        out = case["out"] & 0xFFFFFFFF
    reads = 2 if claim == "clock_read_twice" else 1
    now = None
    for _ in range(reads):
        now = ask("clock", (), case["tick"]) & 0xFFFFFFFF

    clients = case["clients"]
    if claim == "walk_start_is_the_second_client":
        clients = clients[1:]
    elif claim == "next_pointer_offset_wrong":
        clients = clients[1:] + clients[:1]
    for client in clients:
        address = client["address"] & 0xFFFFFFFF
        mask = 0 if claim == "flag_mask_is_bit_zero" else FLAG_MASK
        flagged = ask("flag_test", (address, mask), client["flag_answer"]) != 0
        stamp = client["stamp"] & 0xFFFFFFFF
        stale = now > stamp if claim != "clock_comparison_flipped" else now <= stamp
        gap = (now - stamp) & 0xFFFFFFFF
        if not stale:
            continue                                    # the clock is not past its stamp: the next one
        idle_limit = STALE_LIMIT if claim == "idle_limit_is_the_stale_one" else IDLE_LIMIT
        packets = client["packets"] & 0xFFFFFFFF
        packed_over = claim == "packet_count_gate_dropped" or packets > PACKET_LIMIT
        by_idle = flagged and gap > idle_limit and packed_over
        state_word = client["state"] & 0xFFFFFFFF
        keeps = (state_word == 0) if claim != "state_word_gate_inverted" else (state_word != 0)
        drop = by_idle or gap > STALE_LIMIT or not keeps
        eax[0] = client["flag_answer"] & 0xFFFFFFFF if by_idle else gap

        if not drop:
            continue
        if not case["realm"] and claim != "realm_gate_ignored":
            continue                                    # no game-server interface: the next one

        name_answer = case["name_answer"] & 0xFFFFFFFF
        name = ask("name", (address,), name_answer)
        force = 1 if claim == "player_unit_force_is_one" else 0
        first_word = 0 if claim == "player_unit_first_word_zeroed" else address
        unit = ask("player_unit", (first_word, force), client["unit_answer"])
        serialize_unit = unit if claim != "serialize_unit_from_the_flag_test" else (client["flag_answer"] & 0xFFFFFFFF)
        name_word = 0 if claim == "serialize_name_word_zeroed" else name
        ask("serialize", (case["host"], serialize_unit, name_word, 0), client["serialize_answer"])
        disconnect_word = 1 if claim == "disconnect_stack_word_one" else 0
        ask("disconnect", (case["host"], address, disconnect_word), client["disconnect_answer"])
        out = 1

    if out or claim == "save_each_runs_without_a_drop":
        ask("save_each", (case["host"],), case["save_answer"])
    return log, out, eax[0]


def install(machine, state):
    """Answer every callee and the clock from the client this case is walking."""

    def note(name, args, answer):
        """Append one recorded call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        state["log"].append(entry)
        return entry[-1]

    def current(field):
        """A scripted word of the client the walk is on; its own script says which one that is."""
        clients = state["clients"]
        if not clients:
            return 0
        return clients[state["index"]][field] & 0xFFFFFFFF

    def on_flag_test(callee):
        """client_flag_test runs once per visited client, so it also says which one that is."""
        index = min(state["visit"], len(state["clients"]) - 1)
        state["index"] = index
        answer = current("flag_answer")
        state["visit"] += 1
        args = (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX))
        return note("flag_test", args, answer)

    machine.hook(FLAG_TEST, on_flag_test, 0)

    def on_client_name(callee):
        """client_name is asked about the client being visited and answers that one's name."""
        answer = state["name_answer"] & 0xFFFFFFFF
        return note("name", (callee.mu.reg_read(UC_X86_REG_ECX),), answer)

    machine.hook(CLIENT_NAME, on_client_name, 0)

    def on_player_unit(callee):
        """client_player_unit's two stack words are the client and its force flag."""
        return note("player_unit", (callee.arg(0), callee.arg(1)), current("unit_answer"))

    machine.hook(PLAYER_UNIT, on_player_unit, 2)

    def on_serialize(callee):
        """Serialize takes the host and the unit in registers and reuses the word left behind."""
        args = (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX), callee.arg(0), callee.arg(1))
        return note("serialize", args, current("serialize_answer"))

    machine.hook(SERIALIZE, on_serialize, 2)

    def on_disconnect(callee):
        """The drop's disconnect: the host in ECX, the client in EDX and one stack word."""
        args = (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX), callee.arg(0))
        return note("disconnect", args, current("disconnect_answer"))

    machine.hook(DISCONNECT, on_disconnect, 1)
    machine.hook(SAVE_EACH, lambda callee: note("save_each", (callee.mu.reg_read(UC_X86_REG_ECX),),
                                                state["save_answer"] & 0xFFFFFFFF), 0)

    def on_clock(callee):
        """timeGetTime answers this case's tick; its answer is what the sweep compares against."""
        return note("clock", (), state["tick"])

    machine.slots[machine.r32(CLOCK_SLOT)] = ("clock", lambda callee: (on_clock(callee), 0))


def fixed_cases():
    """Hand-picked cases: the gate off, an empty list, both limits from each side and a drop among many."""
    base = {"gate": 1, "realm": 1, "host": 0x200, "out": 0x77, "tick": 100000, "save_answer": 5,
            "name_answer": NAME_VALUE}

    def client(stamp, packets, state_word, flag=1, unit=0x300, serialize=6, disconnect=7):
        """One scripted client of the host's list; its address comes from the layout."""
        return {"address": 0, "stamp": stamp, "packets": packets, "state": state_word,
                "flag_answer": flag, "unit_answer": unit, "serialize_answer": serialize,
                "disconnect_answer": disconnect}

    return [
        dict(base, gate=0, clients=[]),                                          # the sweep is off, out untouched
        dict(base, clients=[]),                                                  # an empty list: only the clock
        dict(base, tick=100, clients=[client(5000, 0, 0)]),                       # the clock is behind its stamp
        dict(base, tick=11000, clients=[client(1000, 11, 0)]),                    # a gap of exactly 10000: kept
        dict(base, tick=11001, clients=[client(1000, 11, 0)]),                    # a gap past 10000 and packets over 10
        dict(base, tick=11001, clients=[client(1000, 10, 0)]),                    # the same gap with ten packets: kept
        dict(base, tick=11001, clients=[client(1000, 20, 0, flag=0)]),             # unflagged skips the idle rule
        dict(base, tick=20001, clients=[client(1000, 0, 1, flag=0)]),              # the state word alone drops it
        dict(base, tick=46000, clients=[client(1000, 0, 1)]),                     # 45000: the word still decides
        dict(base, tick=46001, clients=[client(1000, 0, 0)]),                     # a gap past 45000 drops it
        dict(base, realm=0, tick=46001, clients=[client(1000, 0, 0)]),            # no game-server table: nothing drops
        dict(base, tick=46001, clients=[client(1000, 0, 0, flag=0, unit=0x301, serialize=8, disconnect=9),
                                        client(1000, 0, 0)]),                     # a drop among two clients
        dict(base, tick=46001, clients=[client(1000 + index, 0, 0) for index in range(3)]),   # three of them
    ]


def random_cases(count, seed):
    """Random gates, realms and client lists with stamps around both limits."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        tick = rng.choice((0, 1000, 10000, 10001, 45000, 45001, rng.randrange(0x20000)))
        size = rng.randrange(0, 4)
        clients = [{"address": 0x400 + index * CLIENT_STRIDE,
                    "stamp": rng.choice([tick, tick - 1, tick - 9999, tick - 10000, tick - 10001,
                                         tick - 44999, tick - 45000, tick - 45001, rng.randrange(0x20000)]),
                    "packets": rng.choice([0, 1, 9, 10, 11, rng.randrange(0x20)]),
                    "state": rng.choice([0, 1, rng.randrange(4)]),
                    "flag_answer": rng.choice((0, 1)), "unit_answer": rng.randrange(0x400),
                    "serialize_answer": rng.randrange(0x10), "disconnect_answer": rng.randrange(0x10)}
                   for index in range(size)]
        cases.append(dict(gate=rng.choice([1, 1, 0]), realm=rng.choice([1, 1, 0]), host=rng.choice([0x200, 0x300]),
                          out=rng.randrange(0x100), tick=tick, save_answer=rng.randrange(0x10),
                          name_answer=NAME_VALUE, clients=clients))
    return cases


def prepare(machine, state, case):
    """Lay the case's client list out in memory and point the host at it."""
    host = machine.alloc(0x100)
    machine.w32(host + HOST_LIST, 0)
    addresses = [machine.alloc(CLIENT_STRIDE) for _ in case["clients"]]
    for client, address in zip(case["clients"], addresses):
        client["address"] = address
        machine.w32(address + CLIENT_STAMP, client["stamp"])
        machine.w32(address + CLIENT_PACKETS, client["packets"])
        machine.w32(address + CLIENT_STATE, client["state"])
    for index, address in enumerate(addresses):
        nxt = addresses[index + 1] if index + 1 < len(addresses) else 0
        machine.w32(address + CLIENT_NEXT, nxt)
    if case["clients"]:
        machine.w32(host + HOST_LIST, case["clients"][0]["address"])
    state["host"] = host
    return host


def verify(machine, state, case, claim=None):
    """Run one case and diff its call log, the out word, EAX and the clock."""
    host = prepare(machine, state, case)
    case = {**case, "host": host}
    out_word = machine.alloc(4)
    machine.w32(out_word, case["out"])
    machine.w32(GATE_GLOBAL, case["gate"])
    machine.w32(REALM_TABLE, 0x1000 if case["realm"] else 0)
    state["log"].clear()
    state["visit"] = 0
    state.update(case)

    eax = machine.call(FUNC, host, out_word, limit=CALL_LIMIT)
    want_log, want_out, want_eax = model({**case, "host": host}, claim)
    diffs = []
    if state["log"] != want_log:
        for index, (got, want) in enumerate(zip(state["log"], want_log)):
            if got != want:
                diffs.append(f"call {index}: {got} want {want}")
                break
        else:
            diffs.append(f"log has {len(state['log'])} calls, the model wants {len(want_log)}")

    stored = machine.r32(out_word)
    if stored != want_out:
        diffs.append(f"out={stored:#x} want {want_out:#x}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for index, case in enumerate(cases):
        try:
            verify(machine, state, case, claim)
        except CaseFailure as failure:
            raise CaseFailure(f"{failure} [case {index}]") from None


def main():
    """Install the hooks, run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_0052d350 (host_idle_timeout)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"log": [], "tick_value": 0}
    install(machine, state)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_0052d350 (host_idle_timeout): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())