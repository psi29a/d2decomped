# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a6a0 (the item panel close) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_panel_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a6a0

FUN_0048a6a0 closes the item panel state (net-packets.md:677, the trade-close
timeout; ui_dispatch's screen closes call it too). It takes no arguments: it
zeroes DAT_007bce9c, DAT_007bcbf0 (the panel-mode global), DAT_007bca4c and
DAT_007bcbd8, then reads client_player() (the real FUN_00463dd0 over
DAT_007a6a70). With no player it tail-calls the cursor-slot setter FUN_00468070
with ECX = 0; with one it passes [player+0x60] (the inventory) through the real
cursor-item getter FUN_0063c1e0 (tag 0x1020304, answer [obj+0x20]) and returns
at once when that answers non-zero, else makes the same ECX = 0 call. This
harness leaves both helpers game.exe's own: it plants the player global, a
player block and an inventory whose tag and +0x20 answer the case decides,
pre-fills the four globals with junk, hooks only FUN_00468070 to log its
argument, and checks the ordered log, the four zeroed globals, ESI restored to
its incoming sentinel and the stack back where it started.

Mutants, each on the model side only: the globals expected left at their junk;
the setter expected skipped when there is no player; the setter expected made
even when the cursor getter answers non-zero; the setter's ECX expected 1; ESI
expected clobbered. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x48A6A0
UI_SET_G = 0x468070                 # cursor-slot setter, plain RET (hooked, logged)
PLAYER_G = 0x7A6A70                 # the client player global client_player() reads
PANEL_GLOBALS = (0x7BCE9C, 0x7BCBF0, 0x7BCA4C, 0x7BCBD8)

INV_TAG = 0x1020304                 # the cursor item's tag; anything else answers 0
PLAYER_SIZE = 0x80
INV_SIZE = 0x40
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered cursor-setter calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(UI_SET_G, self.cursor_set, 0)

    def cursor_set(self, machine):
        self.log.append(("cursor_set", machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32))
        return 0


def plant(machine, case):
    """Junk in the four globals; a player global and block per the case; an inventory per it."""
    for address in PANEL_GLOBALS:
        machine.w32(address, (case["junk"] ^ (address * 0x6B2DC753)) & M32)
    before = {address: machine.r32(address) for address in PANEL_GLOBALS}
    player = machine.alloc(PLAYER_SIZE)
    machine.mu.mem_write(player + 0x10, b"\xa3\xa3\xa3\xa3" * ((PLAYER_SIZE - 0x10) // 4))
    inv = machine.alloc(INV_SIZE)
    tag = INV_TAG if case["inv_tag_ok"] else (case["junk"] ^ 5) & M32
    machine.w32(inv, tag)
    machine.w32(inv + 0x20, case["inv_answer"])
    machine.w32(player + 0x60, inv if case["has_inv"] else 0)
    machine.w32(PLAYER_G, player if not case["no_player"] else 0)
    return before


def expected_log(case, claim):
    if case["no_player"]:
        return [] if claim == "no_player_skips_ui" else [("cursor_set", ecx_of(case, claim))]
    if case["has_inv"] and case["inv_tag_ok"] and case["inv_answer"]:
        return [] if claim != "answer_ignored" else [("cursor_set", ecx_of(case, claim))]
    return [("cursor_set", ecx_of(case, claim))]


def ecx_of(case, claim):
    return 1 if claim == "setter_ecx_one" else 0


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    before = plant(machine, case)
    machine.call(FUNC, limit=50_000, regs={"ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if claim == "esi_clobbered" else case["esi"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {s32(got_esi):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    for address in PANEL_GLOBALS:
        got = machine.r32(address)
        want = before[address] if claim == "globals_left_set" else 0
        if got != (want & M32):
            problems.append(f"global {address:#x} is {got:#x}, want {want:#x}")
    want_log = expected_log(case, claim)
    if rig.log != want_log:
        rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in (rig.log[0] if rig.log else ()))
        wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in (want_log[0] if want_log else ()))
        problems.append(f"setter: {rendered}, want {wanted}")
    return problems


def fixed_cases():
    def case(no_player=False, has_inv=True, inv_tag_ok=True, inv_answer=0, junk=0xA5A50000, esi=0xABCD1234):
        return {"no_player": no_player, "has_inv": has_inv, "inv_tag_ok": inv_tag_ok,
                "inv_answer": inv_answer & M32, "junk": junk, "esi": esi & M32}

    return [
        case(no_player=True),                                    # no player: only the setter call
        case(),                                                  # a player, a cursor-less inventory: the setter call
        case(inv_answer=0x4D000000),                             # a carried item: early return, no setter call
        case(inv_tag_ok=False),                                  # an untagged inventory answers 0: the setter call
        case(has_inv=False),                                     # +0x60 null: the getter answers 0, the setter call
        case(no_player=True, junk=0, esi=0),                     # every incoming word zeroed
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append({
            "no_player": rng.random() < 0.25,
            "has_inv": rng.random() < 0.8,
            "inv_tag_ok": rng.random() < 0.7,
            "inv_answer": rng.choice((0, 0, rng.randrange(1, 0x40000000))),
            "junk": rng.randrange(M32 + 1),
            "esi": (rng.randrange(M32 + 1) | 1),
        })
    return cases


CLAIMS = ("globals_left_set", "no_player_skips_ui", "answer_ignored", "setter_ecx_one", "esi_clobbered")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} item_panel_close")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()