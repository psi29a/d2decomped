# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004370C0 (bnet_account_settings), the Account Settings screen.

    cd tools/emu && .venv/bin/python bnet_account_settings.py --exe <game.exe> --mutation-check

# gaps-runs: 004370c0

No arguments, and no frame of its own: it calls the Battle.net client's
+0x68 member through DAT_0077abf0. A zero answer shows string 0x14e3 (the
disconnect message) through FUN_00524A30 and tail-jumps to frontend_back
with callback 0x4336c0; a nonzero answer tears the last screen down
(FUN_0043c4f0), registers records 0x135..0x138 (register_record) and puts
the strings 0x2b65..0x2b68 — "Account Settings" over three Font16 lines —
into their rows through FUN_004fc9b0 with three pushed zeros, then registers
the button records 0x139..0x13c, the last by tail jump (frontend-mainmenus.md
"Account Settings").

Every callee is a recorded stand-in; the client object and its +0x68 slot are
planted per run, so what the function read is what it must have used. Checks
game.exe only: d2d has no Battle.net account screens (bnet-login-screen.md).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "disconnect_not_shown",
    "wrong_disconnect_string",
    "back_callback_wrong",
    "teardown_not_called",
    "record_ids_shifted",
    "row_text_ids_swapped",
    "set_row_zeros_wrong",
    "handle_not_passed_to_rows",
    "final_record_missing",
    "esi_clobbered",
)

FUNC = 0x4370C0
NAME = "bnet_account_settings"
CLIENT_GLOBAL = 0x77ABF0          # DAT_0077abf0, the Battle.net client slot
QUERY_SLOT = 0x68                 # the client's gate member this function calls
QUERY_STUB = 0x4371BD             # int3 padding right after the function: its new body
BACK = 0x433450                   # frontend_back(ECX text handle, EDX callback); plain ret
TEARDOWN = 0x43C4F0               # tears down the last screen; fastcall
REGISTER = 0x42F430               # register_record(ECX id): returns the row handle
SET_ROW = 0x4FC9B0                # (ECX handle, EDX text; three stack zeros; ret 0xC)
RESOLVER = 0x524A30               # FUN_00524a30(ECX string id): the TBL string pointer
DISCONNECT_STRING_ID = 0x14E3     # "You were disconnected from battle.net..."
BACK_CALLBACK = 0x4336C0          # the TITLE callback frontend_back receives
ROW_RECORD_IDS = (0x135, 0x136, 0x137, 0x138)     # title over three Font16 lines
ROW_TEXT_IDS = (0x2B65, 0x2B66, 0x2B67, 0x2B68)   # "Account Settings" and the three
TRAILING_RECORD_IDS = (0x139, 0x13A, 0x13B, 0x13C)  # the buttons; the last by tail jump
EXTRA_STRING_ID = 0x14E2          # a neighbouring id, so a wrong one stays observable
HANDLE_BASE = 0x900               # what the register stand-in answers with
SENTINEL_SI = 0xE51E51E5          # ESI is pushed on the nonzero path and restored

ALL_STRING_IDS = (DISCONNECT_STRING_ID, EXTRA_STRING_ID) + ROW_TEXT_IDS


def base():
    """The stack top machine.call starts at; this function takes no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Rig:
    """Every callee recorded; register_record answers from a plain counter."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.texts = {}           # string id -> planted address
        self.case = None          # the case being verified
        self.registrations = 0    # register_record answers since the last reset
        machine.hook(QUERY_STUB, self.on_query, 0)
        machine.hook(BACK, self.on_back, 0)
        machine.hook(TEARDOWN, self.on_teardown, 0)
        machine.hook(REGISTER, self.on_register, 0)
        machine.hook(SET_ROW, self.on_set_row, 3)
        machine.hook(RESOLVER, self.on_resolve, 0)

    def on_query(self, machine):
        self.events.append(("query",))
        return self.case.query

    def on_back(self, machine):
        self.events.append(("back", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_teardown(self, machine):
        self.events.append(("teardown",))
        return 0

    def on_register(self, machine):
        identifier = machine.mu.reg_read(UC_X86_REG_ECX)
        handle = HANDLE_BASE + 4 * self.registrations
        self.registrations += 1
        self.events.append(("register", identifier))
        return handle

    def on_set_row(self, machine):
        self.events.append(("set_row", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def on_resolve(self, machine):
        identifier = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("resolve", identifier))
        return self.texts.get(identifier, 0)


class Case:
    """One run: the client's +0x68 answer and nothing else varies."""

    def __init__(self, query=1):
        self.query = query

    def plant(self, machine, rig):
        """The strings, a fresh client object and its gate slot."""
        for identifier in ALL_STRING_IDS:
            address = machine.alloc(0x20)
            text = f"str{identifier:x}".encode("latin-1") + b"\0"
            machine.mu.mem_write(address, text)
            rig.texts[identifier] = address


def plan(case, rig, mutation=None):
    """The events a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    events = [("query",)]
    registrations = 0

    def handle():
        return HANDLE_BASE + 4 * registrations

    if case.query == 0:
        if mutation != "disconnect_not_shown":
            string_id = EXTRA_STRING_ID if mutation == "wrong_disconnect_string" \
                else DISCONNECT_STRING_ID
            callback = 0x4336C4 if mutation == "back_callback_wrong" else BACK_CALLBACK
            events.append(("resolve", string_id))
            events.append(("back", rig.texts[string_id], callback))
        return events

    if mutation != "teardown_not_called":
        events.append(("teardown",))
    for index, (record_id, text_id) in enumerate(zip(ROW_RECORD_IDS, ROW_TEXT_IDS)):
        registered = record_id + 1 if mutation == "record_ids_shifted" else record_id
        resolved = text_id
        if mutation == "row_text_ids_swapped" and index == 2:
            resolved = ROW_TEXT_IDS[3]
        elif mutation == "row_text_ids_swapped" and index == 3:
            resolved = ROW_TEXT_IDS[2]
        events.append(("register", registered))
        events.append(("resolve", resolved))
        control = 0 if mutation == "handle_not_passed_to_rows" else handle()
        registrations += 1
        zeros = (1, 0, 0) if mutation == "set_row_zeros_wrong" else (0, 0, 0)
        events.append(("set_row", control, rig.texts[resolved], *zeros))
    for record_id in TRAILING_RECORD_IDS:
        if mutation == "final_record_missing" and record_id == TRAILING_RECORD_IDS[-1]:
            continue
        events.append(("register", record_id + 1 if mutation == "record_ids_shifted" else record_id))
        registrations += 1
    return events


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.texts = {}
    rig.registrations = 0
    rig.case = case
    case.plant(machine, rig)
    client = machine.alloc(0xC0)
    machine.w32(client + QUERY_SLOT, QUERY_STUB)
    machine.w32(CLIENT_GLOBAL, client)
    want = plan(case, rig, claim)
    machine.call(FUNC, regs={"esi": SENTINEL_SI}, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want)}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    expect = 0 if claim == "esi_clobbered" else SENTINEL_SI
    esi = mu.reg_read(UC_X86_REG_ESI)
    if esi != expect:
        diffs.append(f"ESI left at {esi:#x}, the model wants {expect:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(query=1),     # a live client: the Account Settings records are set up
        Case(query=0),     # a dead one: the disconnect message, then frontend_back
    ]


def random_cases(rng, count):
    """The gate answer of their own; nothing else about a run varies."""
    return [Case(query=rng.randrange(2)) for _ in range(count)][:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"client +0x68 answers {case.query}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()