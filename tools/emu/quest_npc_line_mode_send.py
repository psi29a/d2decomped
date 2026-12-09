# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005984c0 (an NPC line sender gated by a record-id mode table) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_npc_line_mode_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005984c0

FUN_005984c0 is stored by the constructor FUN_005985d0 at offset 0 of a 0x3c-byte
sub-object it creates at record +0xa0 (sibling field layout to the constructors
that store quest_npc_intro_block_send and quest_record_byte_clear). It takes an
owner-ish pointer in ECX and a descriptor pointer P in EDX, plain `ret`.

From P it reads: the id as [[P+8]+4] (or -1 when the link is null), the mode value
V as [[P+0xc]+4] (or -1 likewise), an intro-test source pointer at [P+0] and a
sender target at [P+0x14]. The id must land in 0xAF..0xD2; a byte table at
0x598580 (dumped with Ghidra's DumpBytes) then maps eight ids to modes -

    0xAF:7  0xB1:1  0xB2:3  0xC6:7  0xC7:2  0xC8:4  0xCA:7  0xD2:0

- and any other id in the range exits silently (the jump table at 0x598564 entry 6
leaves without any call). With an active id, ECX now holds [P+0xc] - the V-chain
pointer that 0x5984dd overwrote the incoming register with - and
FUN_005723c0(that pointer, [P+0], id) tests an intro bit; a nonzero answer ends
the function. Otherwise the sender FUN_00543790(owner, [P+0x14], kind, id) runs
with kind 1 when V equals the mode and 0 otherwise (the pushes are kind first,
then id); only here is the saved incoming ECX reloaded.

The oracle hooks both callees and checks each one's argument tuple plus which of
them the real run makes, across active and inactive ids, null chains and both
intro answers.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5984C0
INTRO_TEST = 0x5723C0
LINE_SENDER = 0x543790

# Byte table at 0x598580 over idx = id - 0xAF (DumpBytes run, 2026-12-09); an id
# with no listed byte exits without calling anything.
MODES = {0xAF: 7, 0xB1: 1, 0xB2: 3, 0xC6: 7, 0xC7: 2, 0xC8: 4, 0xCA: 7, 0xD2: 0}
CALL_LIMIT = 50_000    # emu_start counts instructions; this path runs long


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.intro_calls = []
        self.send_calls = []
        self.r_intro = 0


def install(machine, rig):
    def on_intro(e):
        rig.intro_calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                e.arg(0)))
        return rig.r_intro

    def on_send(e):
        rig.send_calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                               e.arg(0), e.arg(1)))
        return 0

    machine.hook(INTRO_TEST, on_intro, 1)
    machine.hook(LINE_SENDER, on_send, 2)


def model(cfg, claim=None):
    """(intro_expected, send_kind or None) for one configuration under a claim."""
    if claim == "no_range_check":
        mode = MODES.get(cfg["id"], 7)     # the mutant keeps each id, defaulting to 7
    else:
        mode = MODES.get(cfg["id"])
    if mode is None:
        return (False, None)
    if claim == "intro_result_ignored":
        pass                               # send happens regardless of the intro answer
    elif cfg["r_intro"] != 0:
        return (True, None)
    kind = 1 if cfg["v"] == mode else 0
    if claim == "kind_inverted":
        kind = 0 if kind == 1 else 1
    return (True, kind)


def wire(machine, cfg):
    p = machine.alloc(32)
    index_src = machine.alloc(8)
    target = machine.alloc(8)
    machine.w32(p + 0x0, index_src)
    machine.w32(p + 0x14, target)
    id_chain = v_chain = 0
    if cfg["id_link"]:
        id_chain = machine.alloc(8)
        machine.w32(p + 0x8, id_chain)
        machine.w32(id_chain + 4, cfg["id"] & 0xFFFFFFFF)
    else:
        machine.w32(p + 0x8, 0)
    if cfg["v_link"]:
        v_chain = machine.alloc(8)
        machine.w32(p + 0xc, v_chain)
        machine.w32(v_chain + 4, cfg["v"] & 0xFFFFFFFF)
    else:
        machine.w32(p + 0xc, 0)
    cfg.update(owner=machine.alloc(16), p=p, index_src=index_src, target=target,
               v_chain=v_chain)


def run_and_check(machine, rig, cfg, claim=None):
    want_intro, want_kind = model(cfg, claim)
    rig.intro_calls.clear()
    rig.send_calls.clear()
    machine.call(FUNC, ecx=cfg["owner"], edx=cfg["p"], limit=CALL_LIMIT)

    if want_intro:
        # 0x584dd overwrote ECX with [P+0xc] before the intro call; nothing restores it there.
        want_t = (cfg["v_chain"], cfg["index_src"], cfg["id"] & 0xFFFFFFFF)
        if rig.intro_calls != [want_t]:
            raise CaseFailure(f"cfg id=0x{cfg['id']:x}: intro calls {rig.intro_calls} "
                              f"want {[want_t]}")
    elif rig.intro_calls:
        raise CaseFailure(f"cfg id=0x{cfg['id']:#x}: no intro test expected, got {rig.intro_calls}")
    if want_kind is None:
        if rig.send_calls:
            raise CaseFailure(f"cfg id=0x{cfg['id']:#x}: no send expected, got {rig.send_calls}")
        return
    want_s = (cfg["owner"], cfg["target"], cfg["id"] & 0xFFFFFFFF, want_kind)
    if rig.send_calls != [want_s]:
        raise CaseFailure(f"cfg id=0x{cfg['id']:x}: send calls {rig.send_calls} "
                          f"want {[want_s]}")


def make_cfgs():
    """Active ids x V relations x intro answers, plus exits and null chains."""
    rng = random.Random(0x5984)
    cfgs = []
    for id_edx in sorted(MODES):
        mode = MODES[id_edx]
        for v_kind in ("match", "other", "null"):
            for r_intro in (0, 1):
                cfgs.append(dict(id=id_edx, v=mode if v_kind == "match" else mode + 1,
                                 id_link=True, v_link=v_kind != "null",
                                 r_intro=r_intro))
    # exits: unmapped ids inside the range and ids outside it
    for id_exit in (0xAE, 0xD3, 0xB0, 0xC0):
        cfgs.append(dict(id=id_exit, v=0, id_link=True, v_link=False, r_intro=0))
    # null chains: the -1 sentinel must exit too
    cfgs.append(dict(id=0, v=0, id_link=False, v_link=False, r_intro=0))
    while len(cfgs) < 36:
        mode = MODES[rng.choice(sorted(MODES))]
        cfgs.append(dict(id=rng.choice(sorted(MODES) + [rng.randrange(256)]),
                         v=rng.choice([mode, mode + 1, rng.randrange(-8, 40)]),
                         id_link=bool(rng.randrange(8) != 0), v_link=bool(rng.randrange(2)),
                         r_intro=rng.randrange(2)))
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
    install(machine, rig)

    cfgs = make_cfgs()
    made = 0
    while made < args.count:
        cfg = dict(cfgs[made % len(cfgs)])
        wire(machine, cfg)
        rig.r_intro = cfg["r_intro"]
        try:
            run_and_check(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005984c0 quest_npc_line_mode_send")

    if args.mutation_check:
        claims = ("no_range_check", "intro_result_ignored", "kind_inverted")
        for claim in claims:
            caught = False
            for base in cfgs:
                cfg = dict(base)
                wire(machine, cfg)
                rig.r_intro = cfg["r_intro"]
                try:
                    run_and_check(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005984c0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()