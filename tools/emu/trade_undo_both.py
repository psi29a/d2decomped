# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00567b00 (trade_undo_both) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python trade_undo_both.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00567b00

`FUN_00567b00` (0x567b00..0x567c62, RET 8) undoes a trade offer for two
players. ESI carries the game, EDI unit A, EBX unit B, and the stack holds
the two player data records: pd1 (A's) at [EBP+8], pd2 (B's) at [EBP+0xc].

    item_rebuild_scroll_skill_counts(game, A); (game, B)   # FUN_0055fa40, nstack 0
    unit_update(A, 1); unit_update(B, 1)                   # FUN_00621000, nstack 2
    if A: [A + 0xc8] |= 0x800000                           # the trade flag, null-guarded
    if B: [B + 0xc8] |= 0x800000
    [[pd1 + 0x5c] + 0xc] = 0                               # the backup's offer field
    [[pd2 + 0x5c] + 0xc] = 0
    trade_restore(game, A, 1); trade_restore(game, B, 1)   # FUN_005678f0, nstack 1
    client_get(A, 0x6e11d8, 0x991) -> scmd_0x79(client, 0, 0)   # lines 0x991..0x996
    client_get(A, 0x6e11d8, 0x992) -> scmd_0x79(client, 0, 1)
    client_get(B, 0x6e11d8, 0x993) -> scmd_0x79(client, 0, 0)
    client_get(B, 0x6e11d8, 0x994) -> scmd_0x79(client, 0, 1)
    client_get(A, 0x6e11d8, 0x995) -> scmd_0x77(client, 6)
    client_get(B, 0x6e11d8, 0x996) -> scmd_0x77(client, 6)
    [pd1 + 0x50] = 5; [pd2 + 0x50] = 5                     # the player data state
    item_rebuild_scroll_skill_counts(game, A); (game, B)   # a second pass
    event(game, A, 0xd, [game + 0xa8] + 1, 0, 0)           # FUN_005417d0, nstack 4
    event(game, B, 0xd, [game + 0xa8] + 1, 0, 0)

The return value is the last event send's answer. scmd_0x79 (FUN_0053cbe0)
takes the client in ECX, a u32 payload in EDX (0 at the four sites here) and
one stack word that becomes the packet byte at +1 (0, 1, 0, 1); scmd_0x77
(FUN_0053cab0) takes the client in ECX and the type in DL (6). A null unit
skips only the flag OR; it still flows into each hooked callee, and the
client getter answers CLIENT_NULL for it.

The rig carves the game block, the two units, the two player data records
and the two backup records out of one allocation, so the model names each
logged pointer. The observables are the ordered hook log, the result
(ret + EAX), the four written dwords (each unit's +0xc8, each record's +0xc,
each player data's +0x50), EAX and ESP. `--mutation-check` plants one defect
per run in the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

FUNC = 0x567B00
NAME = "trade_undo_both"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
REBUILD = 0x55FA40               # item_rebuild_scroll_skill_counts, no stack words
UNIT_UPDATE = 0x621000           # (unit, 1), two stack words
TRADE_RESTORE = 0x5678F0         # trade_restore, one stack word
CLIENT_GET = 0x5531C0            # (ECX unit, EDX file, line) -> client, one stack word
SCMD_79 = 0x53CBE0               # (ECX client, EDX payload, word), one stack word
SCMD_77 = 0x53CAB0               # scmd_0x77 (ECX client, DL type)
SEND_EVENT = 0x5417D0            # (ECX game, EDX unit, type, seed, 0, 0), four stack words
FILE_STR = 0x6E11D8              # the .\PLAYER\PlrTrade.cpp string the getter names
TRADE_FLAG = 0x800000
STATE_UNDO = 5
CLIENT_NULL = 0x71000000         # the client answer for a null unit
SENTINEL = 0x0C0FFEE0
LIMIT = 20000
KEYS = ("result", "log", "ac8", "bc8", "r1c", "r2c", "pd150", "pd250",
        "eax", "esp")
RET_REBUILD = 0x11
RET_UPDATE = 0x22
RET_RESTORE = 0x33
RET_SCMD79 = 0x44
RET_SCMD77 = 0x55
RET_EVENT = 0x66

# The block layout: one allocation, fixed slots, so the model can name them.
O_GAME, O_A, O_B = 0x000, 0x100, 0x200
O_PD1, O_PD2, O_R1, O_R2 = 0x300, 0x380, 0x400, 0x440


def parse(case, mutation, base):
    """The model: the log, the written dwords, EAX and the result."""
    (anull, bnull, frame, c8a, c8b, rec1c, rec2c,
     pd150, pd250, clienta, clientb, shared) = case
    A = 0 if anull else base + O_A
    B = 0 if bnull else base + O_B
    R1 = base + O_R1
    R2 = R1 if shared else base + O_R2

    # ab_swapped models the two units' roles exchanged; the rig logs A first.
    ra, rb = (B, A) if mutation == "ab_swapped" else (A, B)
    log = []
    log.append(("rebuild", ra))
    log.append(("rebuild", rb))
    if mutation != "unit_update_dropped":
        flag = 0 if mutation == "unit_update_flag_wrong" else 1
        log.append(("unit_update", ra, flag))
        log.append(("unit_update", rb, flag))

    ac8 = None if anull else (
        c8a if mutation == "flag_or_missing" else
        ((c8a | 0x400000) if mutation == "flag_or_wrong_value"
         else (c8a | TRADE_FLAG))) & M32
    bc8 = None if bnull else (
        c8b if mutation == "flag_or_missing" else
        ((c8b | 0x400000) if mutation == "flag_or_wrong_value"
         else (c8b | TRADE_FLAG))) & M32

    rarg = 0 if mutation == "restore_arg_wrong" else 1
    log.append(("restore", ra, rarg))
    log.append(("restore", rb, rarg))

    if mutation == "client_block_grouped":
        sends = [(A, 0x991, "scmd_79"), (A, 0x992, "scmd_79"),
                 (A, 0x995, "scmd_77"),
                 (B, 0x993, "scmd_79"), (B, 0x994, "scmd_79"),
                 (B, 0x996, "scmd_77")]
    else:
        sends = [(A, 0x991, "scmd_79"), (A, 0x992, "scmd_79"),
                 (B, 0x993, "scmd_79"), (B, 0x994, "scmd_79"),
                 (A, 0x995, "scmd_77"), (B, 0x996, "scmd_77")]
    line_off = -1 if mutation == "line_base_wrong" else 0
    words = iter([1, 0, 1, 0] if mutation == "scmd79_words_swapped"
                  else [0, 1, 0, 1])
    for unit, line, kind in sends:
        cb = clienta if mutation == "client_answers_ignored" else clientb
        answered = CLIENT_NULL if unit == 0 else (
            clienta if unit == A else cb)
        log.append(("client_get", unit, line + line_off))
        if kind == "scmd_79":
            payload = 1 if mutation == "scmd79_payload_wrong" else 0
            log.append(("scmd_79", answered, payload, next(words)))
        else:
            typ = 5 if mutation == "scmd77_type_wrong" else 6
            log.append(("scmd_77", answered, typ))

    r1c = rec1c if mutation == "backup_clear_dropped" else 0
    r2c = rec2c if mutation == "backup_clear_dropped" else 0

    state1 = 9 if mutation == "state_value_wrong" else STATE_UNDO
    state2 = pd250 if mutation == "state_second_dropped" else state1

    if mutation != "rebuild_pass_dropped":
        log.append(("rebuild", ra))
        log.append(("rebuild", rb))

    seed = frame if mutation == "event_seed_not_incremented" else (frame + 1) & M32
    etyp = 0xC if mutation == "event_type_wrong" else 0xD
    log.append(("event", ra, etyp, seed, 0, 0))
    if mutation != "event_second_dropped":
        log.append(("event", rb, etyp, seed, 0, 0))

    return {"result": ("ret", RET_EVENT), "log": tuple(log),
            "ac8": ac8, "bc8": bc8, "r1c": r1c, "r2c": r2c,
            "pd150": state1, "pd250": state2,
            "eax": RET_EVENT, "esp": None}


class Rig:
    """The emulated game with the seven callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        base = machine.alloc(0x1000)
        self.base = base
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        machine.hook(REBUILD, self.on_rebuild, 0)
        machine.hook(UNIT_UPDATE, self.on_unit_update, 2)
        machine.hook(TRADE_RESTORE, self.on_restore, 1)
        machine.hook(CLIENT_GET, self.on_client_get, 1)
        machine.hook(SCMD_79, self.on_scmd79, 1)
        machine.hook(SCMD_77, self.on_scmd77, 0)
        machine.hook(SEND_EVENT, self.on_event, 4)

    def on_rebuild(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("rebuild", unit))
        return RET_REBUILD

    def on_unit_update(self, machine):
        self.events.append(("unit_update", machine.arg(0), machine.arg(1)))
        return RET_UPDATE

    def on_restore(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("restore", unit, machine.arg(0)))
        return RET_RESTORE

    def on_client_get(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("client_get", unit, machine.arg(0)))
        return self.answers["client"].get(unit, CLIENT_NULL)

    def on_scmd79(self, machine):
        client = machine.mu.reg_read(UC_X86_REG_ECX)
        payload = machine.mu.reg_read(UC_X86_REG_EDX) & M32
        self.events.append(("scmd_79", client, payload, machine.arg(0)))
        return RET_SCMD79

    def on_scmd77(self, machine):
        client = machine.mu.reg_read(UC_X86_REG_ECX)
        typ = machine.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        self.events.append(("scmd_77", client, typ))
        return RET_SCMD77

    def on_event(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("event", unit, machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return RET_EVENT

    def run(self, case):
        (anull, bnull, frame, c8a, c8b, rec1c, rec2c,
         pd150, pd250, clienta, clientb, shared) = case
        machine = self.machine
        mu = machine.mu
        base = self.base
        self.events = []
        A = 0 if anull else base + O_A
        B = 0 if bnull else base + O_B
        PD1, PD2 = base + O_PD1, base + O_PD2
        R1 = base + O_R1
        R2 = R1 if shared else base + O_R2
        clients = {0: CLIENT_NULL}
        if not anull:
            clients[A] = clienta
        if not bnull:
            clients[B] = clientb
        self.answers = {"client": clients}
        machine.mu.mem_write(base, struct.pack("<I", SENTINEL) * (0x1000 // 4))
        machine.w32(base + O_GAME + 0xA8, frame & M32)
        if not anull:
            machine.w32(A + 0xC8, c8a & M32)
        if not bnull:
            machine.w32(B + 0xC8, c8b & M32)
        machine.w32(PD1 + 0x50, pd150 & M32)
        machine.w32(PD1 + 0x5C, R1)
        machine.w32(PD2 + 0x50, pd250 & M32)
        machine.w32(PD2 + 0x5C, R2)
        machine.w32(R1 + 0xC, rec1c & M32)
        if not shared:
            machine.w32(R2 + 0xC, rec2c & M32)
        machine.call(FUNC, PD1, PD2,
                     regs={"esi": base + O_GAME, "edi": A, "ebx": B},
                     limit=LIMIT)
        eax = mu.reg_read(UC_X86_REG_EAX)
        return {"result": ("ret", eax), "log": tuple(self.events),
                "ac8": None if anull else machine.r32(A + 0xC8),
                "bc8": None if bnull else machine.r32(B + 0xC8),
                "r1c": machine.r32(R1 + 0xC),
                "r2c": machine.r32(R2 + 0xC),
                "pd150": machine.r32(PD1 + 0x50),
                "pd250": machine.r32(PD2 + 0x50),
                "eax": eax,
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def case(anull=False, bnull=False, frame=0x1234, c8a=0x10, c8b=0x20,
         rec1c=0x11112222, rec2c=0x33334444, pd150=3, pd250=9,
         clienta=0x71000001, clientb=0x71000002, shared=False):
    return (anull, bnull, frame, c8a, c8b, rec1c, rec2c,
            pd150, pd250, clienta, clientb, shared)


def fixed_cases():
    """(the case tuple): the normal run, the null-unit guards, the frame
    edges, the flag and state starts, the shared backup record and the
    client answers."""
    return [
        case(),                                    # the plain undo of both players
        case(anull=True),                          # unit A null: the flag OR is skipped
        case(bnull=True),                          # unit B null
        case(anull=True, bnull=True),              # both units null
        case(frame=0),                             # the event seed starts at 1
        case(frame=0xFFFFFFFF),                    # the seed wraps to 0
        case(c8a=0, c8b=0),                        # the flag OR from zero
        case(c8a=TRADE_FLAG, c8b=TRADE_FLAG),      # the flag already set
        case(shared=True),                         # both player data share one record
        case(pd150=STATE_UNDO, pd250=STATE_UNDO),  # the state already 5
        case(clientb=0),                           # unit B's client reads 0
        case(rec1c=0, rec2c=0),                    # the offer fields already 0
        case(anull=True, pd150=0, pd250=0),        # A null, both states start 0
        case(frame=0x80000000),                    # a large frame count
        case(c8a=SENTINEL, c8b=SENTINEL),          # sentinel flag starts
        case(shared=True, anull=True, bnull=True), # shared record, both units null
        case(clienta=0x71000009, clientb=0x71000009),   # both clients equal
    ]


MUTATIONS = (
    "ab_swapped", "client_block_grouped", "scmd79_words_swapped",
    "scmd79_payload_wrong", "scmd77_type_wrong", "backup_clear_dropped",
    "state_value_wrong", "state_second_dropped", "rebuild_pass_dropped",
    "event_seed_not_incremented", "event_type_wrong", "event_second_dropped",
    "line_base_wrong", "unit_update_flag_wrong", "unit_update_dropped",
    "restore_arg_wrong", "flag_or_missing", "flag_or_wrong_value",
    "client_answers_ignored",
)


def random_case(rng):
    """Random frames, flag starts, record contents, states and client
    answers; a null unit occurs on one run in twelve."""
    return case(anull=rng.randrange(12) == 0, bnull=rng.randrange(12) == 0,
                frame=rng.getrandbits(32),
                c8a=rng.getrandbits(32), c8b=rng.getrandbits(32),
                rec1c=rng.getrandbits(32), rec2c=rng.getrandbits(32),
                pd150=rng.randrange(10), pd250=rng.randrange(10),
                clienta=rng.choice([0x71000001, 0x71000009, 0]),
                clientb=rng.choice([0x71000002, 0x71000009, 0]),
                shared=rng.randrange(5) == 0)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig.base)
        if got["result"][0] == "ret":
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["result"][0] == "ret" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()