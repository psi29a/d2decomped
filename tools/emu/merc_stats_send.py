# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5726c0 merc stats send of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python merc_stats_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005726c0

`FUN_005726c0` (373 bytes, 0x5726c0..0x572832) takes the owner in `ECX`, one
stack word it never reads and gives back what the last packet call answered
(`RET 0x4`):

    005726c0  PUSH ESI
    005726c1  PUSH 0x0                        ; the flag
    005726c3  PUSH 0x7                        ; the hireling slot
    005726c5  CALL 0x00574ec0                 ; the owner's hireling
    005726ca  MOV ESI,EAX
    005726ce  JZ 0x00572831                   ; no hireling: nothing else runs
    005726d4  PUSH EDI
    005726d7  PUSH 0xc                        ; the stat
    005726d9  PUSH ESI
    005726da  CALL 0x00625480                 ; unit_stat_value
    005726df  PUSH EAX                        ; the value
    005726e0  MOV EDX,0xc
    005726e5  MOV ECX,ESI
    005726e7  CALL 0x005718c0                 ; the 0x9e unit stat set
    ... the same pair for 0x0, 0x2, 0x7, 0x6, 0x1f, 0xd, 0x1e ...
    0057278a  PUSH 0x0                        ; stat 0x17
    0057278f  CALL 0x006253b0
    00572794  PUSH 0x0                        ; stat 0x15
    00572799  MOV EDI,EAX
    0057279b  CALL 0x006253b0
    005727a0  ADD EDI,EAX                     ; the two added
    005727a2  PUSH EDI
    005727a3  MOV EDX,0x15                    ; sent under 0x15
    005727aa  CALL 0x005718c0
    ... the same pair for 0x18 + 0x16 under 0x16, then 0x27, 0x29, 0x2b, 0x2d ...
    00572830  POP EDI
    00572831  POP ESI
    00572832  RET 0x4

names.tsv gives `FUN_00625480` as `unit_stat_value(unit, stat id, layer 0)`;
net-packets.md:335 lists `FUN_005718c0` as the 0x9e unit stat set with the
unit GUID, a stat id (asserting 0xfe and below) and a value; combat.md and
hireling.md show `FUN_00574ec0(7, 0)` as the owner's hireling. So the function
takes the owner's hireling and pushes fourteen stat packets for it: the stats
0xc, 0x0, 0x2, 0x7, 0x6, 0x1f, 0xd and 0x1e on their own, 0x17 added to 0x15
under 0x15, 0x18 added to 0x16 under 0x16, and 0x27, 0x29, 0x2b and 0x2d on
their own. A null hireling runs nothing past the lookup.

## The oracle

The hireling lookup, the two stat getters and the packet call are hooked with
their own stack word counts, and the getters answer from two separate tables
so a swap of the two shows up. `ECX` and `EDX` arrive with case values and the
model claims both survive to the lookup. The observables are the ordered calls
with their words and the value the function hands back. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI)

import emu

FUNC = 0x5726C0
NAME = "merc_stats_send"
MERC_GET = 0x574EC0                              # the owner's hireling, two words
STAT_VALUE = 0x625480                            # unit_stat_value, three words
STAT_ALT = 0x6253B0                              # the other getter, three words
STAT_SEND = 0x5718C0                             # the 0x9e unit stat set, one word
SLOT = 7                                         # the hireling slot
FLAG = 0                                         # the second lookup word
LAYER = 0                                        # the getter's third word
MERCS = 2                                        # the two hireling stand-ins
OWNER = emu.HEAP + 0x10000                       # the incoming ECX
OTHER_UNIT = emu.HEAP + 0x20000                  # a stand-in the model can claim
TABLES = (("value", STAT_VALUE), ("alt", STAT_ALT))
# (the stat sent, the reads that add up to it)
STAT_LIST = ((0xC, ((0xC, "value"),)),
             (0x0, ((0x0, "alt"),)),
             (0x2, ((0x2, "alt"),)),
             (0x7, ((0x7, "alt"),)),
             (0x6, ((0x6, "value"),)),
             (0x1F, ((0x1F, "alt"),)),
             (0xD, ((0xD, "value"),)),
             (0x1E, ((0x1E, "value"),)),
             (0x15, ((0x17, "alt"), (0x15, "alt"))),
             (0x16, ((0x18, "alt"), (0x16, "alt"))),
             (0x27, ((0x27, "alt"),)),
             (0x29, ((0x29, "alt"),)),
             (0x2B, ((0x2B, "alt"),)),
             (0x2D, ((0x2D, "alt"),)))
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(e, name):
    constant = {"EAX": UC_X86_REG_EAX, "ECX": UC_X86_REG_ECX,
                "EDX": UC_X86_REG_EDX, "ESI": UC_X86_REG_ESI}[name]
    return _u32(e.mu.reg_read(constant))


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}
        self.send_replies = []
        self.send_index = 0

    def install(self):
        m = self.machine
        m.hook(MERC_GET, self.merc, 2)
        for which, address in TABLES:
            m.hook(address, self.make_reader(which), 3)
        m.hook(STAT_SEND, self.send, 1)

    def make_reader(self, which):
        def read(e):
            self.trace.append(("read", which, _u32(e.arg(0)), _u32(e.arg(1)),
                               _u32(e.arg(2))))
            return self.answers[which].get((_u32(e.arg(1)), _u32(e.arg(2))), 0)
        return read

    def merc(self, e):
        self.trace.append(("merc", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)), _u32(e.arg(1))))
        return self.answers["merc"]

    def send(self, e):
        self.trace.append(("send", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        if self.send_index < len(self.send_replies):
            answer = self.send_replies[self.send_index]
            self.send_index += 1
            return answer
        return self.answers["send"]

    def run(self, cfg):
        """The events and the value the run hands back."""
        machine = self.machine
        self.trace = []
        self.answers = {"merc": cfg["merc"], "send": cfg["send_answer"]}
        self.send_replies = list(cfg.get("send_replies", ()))
        self.send_index = 0
        for which, _address in TABLES:
            self.answers[which] = cfg[which]
        answer = machine.call(FUNC, cfg["flag_word"], ecx=cfg["owner"],
                              edx=cfg["incoming_edx"], limit=CALL_LIMIT)
        return {"events": tuple(self.trace), "answer": answer}


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(machine, seed, **overrides):
    """A case: the owner, the hireling, the two stat tables and the flag."""
    rng = random.Random(seed)
    cfg = {"seed": seed, "owner": OWNER, "flag_word": 0}
    cfg.update(overrides)
    cfg.setdefault("incoming_edx", rng.getrandbits(32))
    cfg.setdefault("merc", rng.choice([0] + [OWNER + 0x400 * i for i in range(1, MERCS + 1)]))
    cfg.setdefault("send_answer", rng.getrandbits(31) | 0x40000000)
    for which, _address in TABLES:
        table = {}
        for _sent, reads in STAT_LIST:
            for stat, _which in reads:
                table[(stat, LAYER)] = rng.getrandbits(31)
        cfg[which] = table
    return cfg


def model(cfg, claim=None):
    """The events and the answer the run should leave; a claim plants one
    wrong rule the real code has to break."""
    events = []
    slot = SLOT
    flag = FLAG
    if claim == "merc_index_wrong":
        slot -= 1
    if claim == "merc_flag_wrong":
        flag += 1
    owner = cfg["owner"]
    if claim == "owner_word_dropped":
        owner = OTHER_UNIT
    events.append(("merc", owner, cfg["incoming_edx"], slot, flag))
    merc = cfg["merc"]
    if merc == 0 and claim != "null_check_dropped":
        return events, 0

    for index, (sent, reads) in enumerate(STAT_LIST):
        if claim == "stat_dropped" and index == 5:
            continue
        if claim == "table_order" and index == 0:
            sent, reads = STAT_LIST[1]
        total = 0
        ordered = list(reads)
        if claim == "read_order_swapped":
            ordered.reverse()
        for stat, which in ordered:
            layer = 1 if claim == "layer_wrong" else LAYER
            events.append(("read", which, merc, stat, layer))
            value = cfg[which].get((stat, layer), 0)
            if claim == "getter_swap":
                value = cfg["alt" if which == "value" else "value"].get((stat, layer), 0)
            total = _u32(total + value)
        if claim == "sum_dropped" and len(reads) > 1:
            total = _u32(0 + cfg[reads[-1][1]].get((reads[-1][0], LAYER), 0))
        target = sent
        if claim == "stat_id_off":
            target = _u32(sent + 1)
        if claim == "sum_target_wrong" and sent in (0x15, 0x16):
            target = reads[0][0]
        unit = OTHER_UNIT if claim == "send_unit_wrong" else merc
        value = total
        if claim == "send_value_wrong":
            value = _u32(total + 1)
        if claim != "send_dropped" or index != 3:
            events.append(("send", unit, target, value))

    answer = cfg["send_replies"][-1] if cfg.get("send_replies") else cfg["send_answer"]
    answer = answer if merc else 0
    if claim == "answer_not_taken":
        answer = 0
    return events, answer


def verify(rig, cfg, machine, claim=None):
    events, answer = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got {list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    if got["answer"] != answer:
        raise CaseFailure(f"answer got=0x{got['answer']:08x} want=0x{answer:08x}")


FIXED = (
    ("no_hireling", dict(merc=0)),
    ("first_hireling", dict(merc=OWNER + 0x400)),
    ("second_hireling", dict(merc=OWNER + 0x800)),
    ("flag_word_set", dict(flag_word=1)),
    ("edx_carried", dict(incoming_edx=0xDEADBEEF)),
    ("small_stats", dict(merc=OWNER + 0x400)),
    ("wide_stats", dict(merc=OWNER + 0x800)),
    ("zero_answer", dict(merc=OWNER + 0x400, send_answer=0)),
    ("distinct_last_sends", dict(merc=OWNER + 0x400,
                                 send_replies=(0x11111111,) * 12 + (0x22222222, 0x33333333))),
    ("last_reply_zero", dict(merc=OWNER + 0x400,
                             send_replies=(0x11111111,) * 12 + (0x22222222, 0))),
)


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
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("null_check_dropped", "merc_index_wrong", "merc_flag_wrong",
                  "owner_word_dropped", "read_order_swapped", "sum_dropped",
                  "sum_target_wrong", "getter_swap", "layer_wrong", "stat_id_off",
                  "stat_dropped", "table_order", "send_unit_wrong",
                  "send_value_wrong", "send_dropped", "answer_not_taken")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()