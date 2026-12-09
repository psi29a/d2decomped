# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058f8f0 (quest NPC intro-block sender, stored by FUN_0058fa20) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_npc_intro_block_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058f8f0

FUN_0058f8f0 is the callback FUN_0058fa20 stores at record +0xa0 of the Act 5
quest-0x24 descriptor row (the table around 0x731880; quests-act5.md documents
the family of per-player callbacks stored this way). Fastcall: ECX the game-side
pointer (saved at entry, handed back to both callees), EDX a record whose first
word points at the difficulty holder. The disassembly, 0x58f8f0..0x58f980:

    edi = *(&edx + 8) ? (*(*(&edx+8) + 4)) : -1      ; the first block entry's id
    loc = *(&edx + 0xc) ? (*(*(&edx+0xc) + 4)) : -1  ; the second entry's id, compared later
    switch (edi):                                   ; LEA edi-0x93, CMP 7, JA end; table 0x58f984
        0x93 -> mode 2     0x94 -> mode 1     0x96 -> mode 0     0x9a -> mode 4
        0x95/0x97/0x98/0x99 and everything outside: return, no side effect
    heard = FUN_005723c0([edx+0xc], *edx, edi)      ; the intro-bit test: param_1 is the
                                                   ; second entry's pointer (or 0 when
                                                   ; absent), param_2 the holder, and the
                                                   ; id rides the stack (ret 4)
    if (!heard):
        if (loc == mode)  FUN_00543790(saved_ecx, [edx+0x14], 1, edi)   ; kind 1
        else              FUN_00543790(saved_ecx, [edx+0x14], 0, edi)   ; kind 0

The sender's ECX is the original argument saved at entry (0x58e8ff stores it in
the frame slot that 0x58f95e reloads). FUN_00543790 is the NPC quest-line
sender of packet 0x27 (net-packets.md:611, quests-act1.md:1189; ret 8), and
FUN_005723c0 tests whether an intro bit was heard (quests-act5.md:45). The
oracle hooks both and checks which branch runs with which arguments; the mode
mapping is read from the jump table at 0x58f984.

Each case lays a record with two id entries (+8 / +0xc, each pointing at a
struct whose +4 holds an id) and +0x14 as the send target, calls the real
function once with a junk game pointer in ECX, then compares the recorded test
call (registers plus its stack arg) and send tuple against the model. The five
mutants perturb exactly one rule each: the second-entry comparison, the heard
gate, the mode mapping, the unmapped-id exit and which entry feeds the switch.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58F8F0
TEST = 0x5723C0            # FUN_005723c0 intro-bit test, ret 4 (one stack arg)
SEND = 0x543790            # FUN_00543790 NPC line sender, ret 8 (two stack args)
MODES = {0x93: 2, 0x94: 1, 0x96: 0, 0x9A: 4}   # the jump table at 0x58f984


class CaseFailure(Exception):
    pass


def model(cfg, claim=None):
    """(test_edi or None, send_kind or None) for one configuration.

    A None test_edi means the real function makes no FUN_005723c0 call;
    a None send_kind means no send is expected (the heard gate ends it).
    """
    edi = cfg["id_second"] if claim == "id_from_second" else cfg["id_first"]
    if edi is None:
        return (None, None)                     # -1 feeds the default arm: nothing runs
    if edi in MODES:
        mode = ({0x93: 1, 0x94: 2}.get(edi, MODES[edi])
                if claim == "modes_swapped" else MODES[edi])
    elif claim == "unmapped_falls_through":
        mode = 0                                # the mutant claims unmapped ids run like 0
    else:
        return (None, None)                     # unmapped and no claim: exit with no calls
    if cfg["heard"] and claim != "heard_ignored":
        return (edi, None)                      # already heard: the test ran, nothing sent
    kind = 1 if (claim == "second_check_ignored" or cfg["id_second"] == mode) else 0
    return (edi, kind)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.tests = []
        self.sends = []
        self.heard_value = 0

    def wire(self, cfg):
        m = self.machine
        rec = m.alloc(32)
        holder = m.alloc(16)                         # *rec; +0x6d would be difficulty
        target = holder + 0xF0                       # the value stored at rec+0x14
        m.w32(rec, holder)
        m.w32(holder, 0x1234)                        # content; only its address travels
        ent_a = _entry(m, cfg["id_first"]) if cfg["id_first"] is not None else 0
        ent_c = _entry(m, cfg["id_second"]) if cfg["id_second"] is not None else 0
        m.w32(rec + 8, ent_a)
        m.w32(rec + 0xC, ent_c)
        m.w32(rec + 0x14, target)
        cfg["rec"], cfg["holder"], cfg["target"] = rec, holder, target
        cfg["ent_a"], cfg["ent_c"] = ent_a, ent_c

    def run(self, game_ptr, rec):
        self.tests.clear()
        self.sends.clear()
        self.machine.call(FUNC, ecx=game_ptr, edx=rec, limit=50_000)


def _entry(machine, value):
    ent = machine.alloc(8)
    machine.w32(ent + 4, value & 0xFFFFFFFF)
    return ent


def verify(machine, rig, cfg, claim=None):
    rig.wire(cfg)
    game_ptr = machine.alloc(16)
    rig.heard_value = 1 if cfg["heard"] else 0
    want_test_edi, want_send = model(cfg, claim)
    rig.run(game_ptr, cfg["rec"])
    # the test call carries (second-entry pointer or 0, holder, edi on the stack)
    if want_test_edi is not None:
        if len(rig.tests) != 1:
            raise CaseFailure(f"cfg {cfg['id_first']!r}: one test expected, got {rig.tests}")
        want_test = (cfg["ent_c"], cfg["holder"], want_test_edi & 0xFFFFFFFF)
        if rig.tests[0] != want_test:
            raise CaseFailure(f"test args: got {rig.tests[0]} "
                              f"want ({cfg['ent_c']:#x}, {cfg['holder']:#x}, {want_test_edi:#x})")
    elif rig.tests:
        raise CaseFailure(f"cfg {cfg['id_first']!r}: no test expected, got {rig.tests}")
    if want_send is None:
        if rig.sends:
            raise CaseFailure(f"no send expected, got {rig.sends}")
        return
    kind = want_send
    edi = want_test_edi if want_test_edi is not None else cfg["id_first"]
    want_tuple = (game_ptr, cfg["target"], edi & 0xFFFFFFFF, kind)
    if len(rig.sends) != 1 or rig.sends[0] != want_tuple:
        raise CaseFailure(f"sends: got {rig.sends} want {want_tuple}")


def make_cfgs():
    """Fixed configurations covering each arm of the switch, plus random tails."""
    rng = random.Random(0x58F8)
    cfgs = []
    for id_first in (None, 0x93, 0x94, 0x96, 0x9A, 0x95, 0x97, 0xA0):
        for heard in (False, True):
            cfgs.append(dict(id_first=id_first, id_second=None, heard=heard))
    # second entry equal to the mode, and one that is not
    for id_first, mode in MODES.items():
        cfgs.append(dict(id_first=id_first, id_second=mode, heard=False))
        other = (mode + 1) % 8
        cfgs.append(dict(id_first=id_first, id_second=other, heard=False))
    while len(cfgs) < 32:
        cfgs.append(dict(id_first=rng.choice(list(MODES) + [None, 0x95, 0x9B]),
                         id_second=rng.choice([None, -1, 0, 1, 2, 4] + list(MODES.values())),
                         heard=bool(rng.randrange(2))))
    return cfgs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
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
    tests_log, sends_log = [], []

    def on_test(e):
        tests_log.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                          e.arg(0)))
        return rig.heard_value

    def on_send(e):
        sends_log.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                          e.arg(0), e.arg(1)))
        return 0

    machine.hook(TEST, on_test, 1)
    machine.hook(SEND, on_send, 2)
    rig.tests = tests_log
    rig.sends = sends_log

    cfgs = make_cfgs()
    made = 0
    while made < args.count:
        cfg = dict(cfgs[made % len(cfgs)])
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg id={cfg['id_first']!r}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0058f8f0 quest_npc_intro_block_send")

    if args.mutation_check:
        claims = ("second_check_ignored", "heard_ignored", "modes_swapped",
                  "unmapped_falls_through", "id_from_second")
        for claim in claims:
            caught = False
            for cfg in cfgs:
                try:
                    verify(machine, rig, dict(cfg), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0058f8f0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()