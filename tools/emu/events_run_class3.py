# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00541160 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python events_run_class3.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00541160

`events_run_class3` walks one event list (0x541160..0x541240, one stack word
`timed`, `RET 4`; EAX the list head, EBX the event block, ECX the game;
names.tsv 00541160, docs/research/re/game-frontier.md):

    block[+0xa18] = 0                  ; the block's walk slot
    if timed == 0: goto the untimed walk
    list == 0: return
    timed walk:
        slot = node->next ; block[+0xa18] = slot
        node->frame != game[+0xa8]: cur = slot, next node
        run(node) ; FUN_00540cd0 (the drop, with no gate here)
        cur = slot
    untimed walk: the same walk with no frame check, and after the run the
    drop only when the node's flags carry bit 3 (8)

    run(node): flags |= 1
        node->cb != 0: cb(game, node->unit, node->id, node->a1, node->a2)
        else: FUN_00586ad0(game, node->unit, node->id)  ; guarded default dispatch
        flags &= ~1

The function itself holds no assert path; the `IsBadCodePtr` triad (line
0x240) sits inside the default dispatch, which is hooked. The three hooks
record their arguments and hand back the case's answers:

    FUN_00586ad0 (the guarded default, table 0x6e19b0):
        ("default", game, unit, id)
    FUN_00540cd0 (the drop): the two cheap effects — a running event defers
        its drop with bit 3, and a node that is the block's walk slot
        advances the slot to node->next. The unlink surgery inside belongs
        to FUN_00540cd0's own reading; the class3 walk does not read it.
    the node callback: aimed at 0x541240, the instruction right after the
        function (mapped, reached only from this flow):
        ("cb", game, unit, id, a1, a2)

EAX at the return: the list on the null-list path, the last loaded
node->next on a timed skip; in the timed branch the drop's answer (the drop
runs last), in the untimed branch the node's flags word reloaded before the
bit-3 test (0x541221), then the drop's answer when the drop ran. The block
comes pre-filled with a pattern that holds
no zero byte and its +0xa18 preset to 0x1a1a1a1a, so the entry zeroing and
the walk's stores show in the state read-back. `--mutation-check` plants one
defect per run; a mutant must be caught by a fixed case. Fixed fixtures
cover the null list, the frame match and mismatch (the mismatch's frame
equals the game's +0xac field), the timed and untimed drop rules, the
callback and default paths, and two- and three-node chains.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x541160                  # events_run_class3
DEFAULT_DISPATCH = 0x586AD0      # FUN_00586ad0: the guarded default (table 0x6e19b0)
DROP = 0x540CD0                  # FUN_00540cd0: the drop
CB_STUB = 0x541240               # the instruction after the function: the fake callback
GAME_FRAME = 0x11111111          # the game's +0xa8 frame in the fixtures
GAME_OTHER = 0x77777777          # the game's +0xac field in the fixtures
PRESET = 0x1A1A1A1A              # the block's +0xa18 preset at setup
NODE_SIZE = 0x30
BLOCK_SIZE = 0xA20
GAME_SIZE = 0xC0
ID_OFF = 0x0
FLAGS_OFF = 0x2
FRAME_OFF = 0x4
UNIT_OFF = 0x8
A1_OFF = 0x14
A2_OFF = 0x18
NEXT_OFF = 0x1C
PREV_OFF = 0x20
CB_OFF = 0x2C
GAME_FRAME_PTR = 0xA8            # game +0xa8: the game's frame
GAME_OTHER_PTR = 0xAC
GAME_BLOCK_PTR = 0xB8            # game +0xb8: the event block
BLOCK_CUR = 0xA18                # block +0xa18: the walk's slot
CALL_LIMIT = 100000
SEED = 0x5A                      # the pattern seed of the fresh blocks
CB_ANSWER = 0x12340001
DEFAULT_ANSWER = 0x23450002
DROP_ANSWER = 0x34560003


def pattern(size, seed=SEED):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; the case fills the block, the game and the nodes, the
    hooks record the calls and perform the drop's cheap effects."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.cb_answer = 0
        self.default_answer = 0
        self.drop_answer = 0
        m = self.machine
        m.hook(DEFAULT_DISPATCH, self.on_default, 1)
        m.hook(DROP, self.on_drop, 0)
        m.hook(CB_STUB, self.on_cb, 3)

    def on_default(self, e):
        self.calls.append(("default", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.default_answer

    def on_cb(self, e):
        self.calls.append(("cb", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return self.cb_answer

    def on_drop(self, e):
        node = e.mu.reg_read(UC_X86_REG_ESI)
        game = e.mu.reg_read(UC_X86_REG_EDI)
        self.calls.append(("drop", node, game))
        flags = e.r16(node + FLAGS_OFF)
        if flags & 1:                          # running: defer the drop
            e.mu.mem_write(node + FLAGS_OFF, (flags | 8).to_bytes(2, "little"))
        else:
            block = e.r32(game + GAME_BLOCK_PTR)
            if node == e.r32(block + BLOCK_CUR):
                e.w32(block + BLOCK_CUR, e.r32(node + NEXT_OFF))
        return self.drop_answer

    def setup(self, spec):
        """A spec: the timed word, the node list (each: frame, cb, unit, a1,
        a2, id, drop_req) and the three hook answers. The block's +0xa18 is
        preset to junk and the game's +0xac to a value a frame-check mutant
        could confuse with the frame field."""
        m = self.machine
        self.calls = []
        self.cb_answer = spec["cb_answer"]
        self.default_answer = spec["default_answer"]
        self.drop_answer = spec["drop_answer"]
        block = m.alloc(BLOCK_SIZE, zero=False)
        m.mu.mem_write(block, pattern(BLOCK_SIZE, SEED))
        m.w32(block + BLOCK_CUR, PRESET)
        game = m.alloc(GAME_SIZE, zero=False)
        m.mu.mem_write(game, pattern(GAME_SIZE, SEED + 0x4B))
        m.w32(game + GAME_FRAME_PTR, GAME_FRAME)
        m.w32(game + GAME_OTHER_PTR, GAME_OTHER)
        m.w32(game + GAME_BLOCK_PTR, block)
        nodes = []
        for i, ns in enumerate(spec["nodes"]):
            addr = m.alloc(NODE_SIZE, zero=False)
            m.mu.mem_write(addr, pattern(NODE_SIZE, SEED + 0x96 + i))
            m.mu.mem_write(addr, bytes([ns["id"]]))
            m.mu.mem_write(addr + FLAGS_OFF,
                           (8 if ns["drop_req"] else 0).to_bytes(2, "little"))
            m.w32(addr + FRAME_OFF, ns["frame"])
            m.w32(addr + UNIT_OFF, ns["unit"])
            m.w32(addr + A1_OFF, ns["a1"])
            m.w32(addr + A2_OFF, ns["a2"])
            m.w32(addr + PREV_OFF, 0)
            m.w32(addr + CB_OFF, ns["cb"])
            # the class word at +0x10 keeps its pattern junk: the drop hook
            # does not emulate the unlink, so nothing reads it here
            nodes.append(dict(ns, addr=addr))
        for i, nd in enumerate(nodes):
            nd["next"] = nodes[i + 1]["addr"] if i + 1 < len(nodes) else 0
            m.w32(nd["addr"] + NEXT_OFF, nd["next"])
        return {"timed": spec["timed"], "game": game, "block": block,
                "game_frame": GAME_FRAME, "game_other": GAME_OTHER,
                "list": nodes[0]["addr"] if nodes else 0, "nodes": nodes,
                "cb_answer": spec["cb_answer"],
                "default_answer": spec["default_answer"],
                "drop_answer": spec["drop_answer"]}

    def run(self, case):
        """The call; EAX on the return path (the function has no fatal path
        of its own)."""
        eax = self.machine.call(FUNC, case["timed"],
                                regs={"eax": case["list"], "ebx": case["block"],
                                      "ecx": case["game"]}, limit=CALL_LIMIT)
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"did not return (EIP {eip:#x})")
        return eax

    def observe(self, case, eax):
        m = self.machine
        snaps = []
        for nd in case["nodes"]:
            a = nd["addr"]
            snaps.append((m.read(a + ID_OFF, 1)[0], m.r16(a + FLAGS_OFF),
                          m.r32(a + FRAME_OFF), m.r32(a + UNIT_OFF),
                          m.r32(a + A1_OFF), m.r32(a + A2_OFF),
                          m.r32(a + NEXT_OFF), m.r32(a + PREV_OFF),
                          m.r32(a + CB_OFF)))
        state = (m.r32(case["block"] + BLOCK_CUR),
                 m.r32(case["game"] + GAME_FRAME_PTR),
                 m.r32(case["game"] + GAME_BLOCK_PTR), tuple(snaps))
        return {"calls": list(self.calls), "eax": eax, "state": state}


def node(frame=0x22222222, cb=0, unit=0x51500001, a1=0, a2=0, id=0, drop_req=0):
    return {"frame": frame, "cb": cb, "unit": unit, "a1": a1, "a2": a2,
            "id": id, "drop_req": drop_req}


def case(timed, nodes, cb_answer=CB_ANSWER, default_answer=DEFAULT_ANSWER,
         drop_answer=DROP_ANSWER):
    return {"timed": timed, "nodes": nodes, "cb_answer": cb_answer,
            "default_answer": default_answer, "drop_answer": drop_answer}


def fixed_cases():
    """The null list; the frame match with a callback; the mismatch whose
    frame equals the game's +0xac; the untimed run without a drop; an untimed
    chain with the default path and a gated drop; a timed chain where the
    match runs and the mismatch skips; the timed drop with bit 3 clear; the
    default path with a drop; three defaults with the middle one dropping."""
    return [
        case(1, []),
        case(1, [node(GAME_FRAME, cb=CB_STUB, unit=0x51500011,
                      a1=0x0AAAA111, a2=0x0BBBB222, id=3)]),
        case(1, [node(GAME_OTHER, cb=CB_STUB, unit=0x51500012, id=4)]),
        case(0, [node(0x22222222, cb=CB_STUB, unit=0x51500013, id=5)]),
        case(0, [node(cb=CB_STUB, unit=0x51500014, id=6),
                 node(0x33333333, unit=0x51500015, id=7, drop_req=1)]),
        case(1, [node(GAME_FRAME, cb=CB_STUB, unit=0x51500016, id=8),
                 node(0x22222222, cb=CB_STUB, unit=0x51500017, id=9)]),
        case(1, [node(GAME_FRAME, cb=CB_STUB, unit=0x51500018, id=10)]),
        case(1, [node(GAME_FRAME, unit=0x51500019, id=11)]),
        case(0, [node(unit=0x5150001A, id=12),
                 node(0x33333333, unit=0x5150001B, id=13, drop_req=1),
                 node(0x44444444, unit=0x5150001C, id=14)]),
    ]


def random_case(rng):
    """0..4 nodes with random frames (half the time the game's frame), half
    the time a callback, a random bit 3, and random answers."""
    nodes = []
    for _ in range(rng.randrange(0, 5)):
        frame = GAME_FRAME if rng.random() < 0.5 else rng.getrandbits(32)
        nodes.append(node(frame,
                          cb=CB_STUB if rng.random() < 0.5 else 0,
                          unit=rng.getrandbits(32),
                          a1=rng.getrandbits(32), a2=rng.getrandbits(32),
                          id=rng.randrange(16), drop_req=rng.randrange(2)))
    return case(rng.randrange(2), nodes,
                cb_answer=rng.getrandbits(32) | 1,
                default_answer=rng.getrandbits(32) | 1,
                drop_answer=rng.getrandbits(32) | 1)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    timed = case["timed"]
    if mutation == "timed_flag_inverted":
        timed = 0 if timed else 1
    frame_field = (case["game_other"] if mutation == "frame_field_wrong"
                   else case["game_frame"])
    by_addr = {nd["addr"]: nd for nd in case["nodes"]}
    calls = []
    eax = case["list"]
    block_cur = PRESET if mutation == "block_cur_init_skipped" else 0
    cur = case["list"]
    if mutation == "first_node_skipped" and cur:
        cur = by_addr[cur]["next"]
    while cur:
        nd = by_addr[cur]
        nxt = nd["next"]
        block_cur = cur if mutation == "cur_store_value_wrong" else nxt
        if timed:
            eax = nxt                        # the head loads node->next
            if mutation != "frame_check_dropped" and nd["frame"] != frame_field:
                cur = nxt
                continue
        flags = (8 if nd["drop_req"] else 0) | 1
        use_cb = nd["cb"] != 0
        if mutation == "cb_null_inverted":
            use_cb = not use_cb
        if use_cb:
            a1, a2 = nd["a1"], nd["a2"]
            if mutation == "cb_args_swapped":
                a1, a2 = a2, a1
            calls.append(("cb", case["game"], nd["unit"], nd["id"], a1, a2))
            if mutation != "eax_track_dropped":
                eax = case["cb_answer"]
        else:
            ident = nd["id"]
            if mutation == "default_id_off_by_one":
                ident += 1
            calls.append(("default", case["game"], nd["unit"], ident))
            if mutation != "eax_track_dropped":
                eax = case["default_answer"]
        flags &= ~1
        if not timed:
            eax = flags                      # the reload at 0x541221
        if timed:
            drop_it = True if mutation != "timed_drop_gated" else bool(flags & 8)
        elif mutation == "untimed_drop_never":
            drop_it = False
        elif mutation == "untimed_drop_gate_dropped":
            drop_it = True
        else:
            drop_it = bool(flags & 8)
        if drop_it:
            drop_node = nxt if mutation == "drop_node_wrong" else cur
            calls.append(("drop", drop_node, case["game"]))
            if mutation != "eax_track_dropped":
                eax = case["drop_answer"]
        cur = nxt
    snaps = tuple((nd["id"], 8 if nd["drop_req"] else 0, nd["frame"],
                   nd["unit"], nd["a1"], nd["a2"], nd["next"], 0, nd["cb"])
                  for nd in case["nodes"])
    state = (block_cur, case["game_frame"], case["block"], snaps)
    return {"calls": calls, "eax": eax, "state": state}


MUTATIONS = ("timed_flag_inverted", "frame_check_dropped", "frame_field_wrong",
             "cur_store_value_wrong", "block_cur_init_skipped",
             "untimed_drop_gate_dropped", "untimed_drop_never",
             "timed_drop_gated", "cb_null_inverted", "default_id_off_by_one",
             "cb_args_swapped", "drop_node_wrong", "first_node_skipped",
             "eax_track_dropped")

OBSERVABLES = ("calls", "eax", "state")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax = rig.run(case)
            got = rig.observe(case, eax)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} events_run_class3")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
