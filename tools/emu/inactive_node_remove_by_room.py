# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_005418c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python inactive_node_remove_by_room.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005418c0

`FUN_005418c0` (`FindAndRemoveInactiveUnitsByRoom` per collision.md
batch 20; 0x5418c0..0x541968, 0xa8 bytes, RET 0x8 — two stack
out-pointers; the room arrives in **EAX**, the game in **EBX**, kept by
the caller `FUN_00542b40` at 0x542b6a, its one call site):

    MOV ECX,[EBP+0xc] ; SUB ESP,0x20 ; ESI = EAX (the room)
    EAX = [EBP+8] ; [out1] = 0 ; [out2] = 0
    PUSH room ; CALL 0x61a1b0            ; room_level_id (ret 4)
    PUSH level ; CALL 0x6427f0           ; level_act_index (ret 4)
    LEA EDX,[EBP-0x20] ; PUSH EDX ; PUSH room ; CALL 0x619730   ; the room's tile x/y
    MOVZX EDI,AL                         ; the act byte
    EDX = [EBX + EDI*4 + 0xd8]           ; pGame->pInactiveUnitList[act]
    XOR ECX,ECX ; TEST EDX,EDX ; JZ done ; no list: both out-pointers stay 0
  walk (0x41905):  ESI = local x ; EAX = [node] (x)
    CMP x,node.x ; JG done               ; x > node.x: stop
    JNZ next                             ; x < node.x: next node
    EAX = local y ; CMP y,[node+4] ; JZ match
  next (0x41915):  prev = node ; node = [node+0x14] ; JNZ walk ; else done
  match (0x41926): prev ? [prev+0x14] = [node+0x14] : [EBX+EDI*4+0xd8] = [node+0x14]
    [out1] = [node+0x10]                 ; the item chain (the caller feeds it to
    [out2] = [node+8]                    ;   RestoreInactiveItemList)
    EDX = the matched node (still in EDX from the walk)
    ECX = [EBX+0x1c]                  ; the pool FUN_00541d20 allocates from
    PUSH 0 ; PUSH 0xb6 ; PUSH 0x6e0bc8 ; CALL 0x40b480   ; the free wrapper with
                                       ;   ".\UNIT\SUnitInactive.cpp", line 0xb6, 0
    ; the wrapper saves EDX and hands its address to the freer at 0x409ab0,
    ; the same convention FUN_00543080 uses to free each record and node
  done: POPs ; MOV ESP,EBP ; POP EBP ; RET 0x8

The answer is the free wrapper's return value when a node matched, else
the rect function's return value (no list) or the last compared value
(the node's x, or the local y when the last node's x matched and its y
did not) — whatever EAX holds when the tails run.

Oracle: hook the four callees (room_level_id and level_act_index answer
the case's values, the rect function writes the case's x/y into its
buffer, the free wrapper records its ECX pool, its EDX target and the
three stack words), dirty-fill the game block so an out-of-range act index reads a
distinctive fill, build the five act lists from the case, run
FUN_005418c0, then compare the answer, the call trace, both out
pointers, the act's list head and each node's next pointer against a
model built from the inputs alone. Twelve planted model faults must each
be caught.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x5418C0
LEVEL = 0x61A1B0                 # room_level_id: room -> level id (ret 4)
ACT = 0x6427F0                   # level_act_index: level id -> act byte (ret 4)
RECT = 0x619730                  # the room's tile x/y into a two-dword buffer (ret 8)
FREE = 0x40B480                  # the free wrapper: ECX pool, EDX target, file, line, flags (ret 0xc)
FILE_PTR = 0x6E0BC8              # ".\UNIT\SUnitInactive.cpp"
LINE = 0xB6
GAME_LIST = 0xD8                 # pInactiveUnitList[5] starts here
GAME_FIELD_1C = 0x1C             # the pool handed to the free wrapper in ECX
GAME_SIZE = 0x500                # covers each slot a MOVZX index can pick
NODE_SIZE = 0x18
FILL = 0xEE
FILL_DWORD = 0xEEEEEEEE
SENT_OUT = 0x77AA77AA
FREE_TARGET = 0x51515151
RECT_ANSWER = 0x1111             # what the rect stand-in answers
FREE_ANSWER = 0x33               # what the free wrapper stand-in answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000


def s32(v):
    v &= MASK
    return v - 0x100000000 if v & 0x80000000 else v


def model(case, world, mutation=None):
    """What the disassembly says the case produces. case = (level_r, act_r,
    x, y, spec) with spec the five act chains of (x, y, c1, c2) tuples;
    world carries the rig's pointers and node records."""
    level_r, act_r, x, y, spec = case
    room = world["room"]
    calls = []
    if mutation != "level_call_skipped":
        calls.append(("level", room))
    if mutation != "act_call_skipped":
        calls.append(("act", level_r))
    if mutation != "rect_call_skipped":
        calls.append(("rect", room))
    sx, sy = s32(x), s32(y)
    if mutation == "rect_x_y_swapped":
        sx, sy = sy, sx
    idx = act_r & 0xFF
    if mutation == "act_index_unmasked":
        idx = act_r
    head = 0
    if 0 <= idx < 5 and spec[idx]:
        head = world["heads"][idx]
    eax = RECT_ANSWER
    out = (0, 0)
    if mutation == "out_not_cleared" and not (0 <= idx < 5 and spec[idx]):
        out = (SENT_OUT, SENT_OUT)
    slot = head
    matched = None
    prev = None
    if head:
        by_addr = {n["addr"]: n for n in world["nodes"]}
        node = head
        while node in by_addr:
            n = by_addr[node]
            nx, ny = s32(n["nx"]), s32(n["ny"])
            if sx > nx:
                if mutation == "greater_goes_next":
                    prev, node = n, n["next"]
                    continue
                eax = nx
                break
            if sx < nx or mutation == "equal_x_goes_next":
                eax = nx
                prev, node = n, n["next"]
                continue
            if sy == ny or mutation == "y_check_skipped":
                matched = n
                break
            eax = sy
            prev, node = n, n["next"]
        if matched:
            c1, c2 = matched["c1"], matched["c2"]
            if mutation == "out_chains_swapped":
                c1, c2 = c2, c1
            out = (c1, c2)
            if mutation != "free_not_called":
                calls.append(("free", FREE_TARGET, matched["addr"],
                              FILE_PTR, LINE, 0))
                eax = FREE_ANSWER
            if prev is None and mutation != "unlink_head_kept":
                slot = matched["next"]
    links = [n["next"] for n in world["nodes"]]
    if matched and prev is not None:
        for i, n in enumerate(world["nodes"]):
            if n["addr"] == prev["addr"]:
                links[i] = matched["next"]
    return {"eax": eax & MASK, "calls": calls, "out": out, "slot": slot & MASK,
            "links": tuple(links)}


MUTATIONS = (
    "out_not_cleared",
    "act_index_unmasked",
    "rect_x_y_swapped",
    "level_call_skipped",
    "act_call_skipped",
    "rect_call_skipped",
    "greater_goes_next",
    "equal_x_goes_next",
    "y_check_skipped",
    "unlink_head_kept",
    "out_chains_swapped",
    "free_not_called",
)


def fixed_cases():
    """The twelve hand-picked cases: the missing list, the walk that runs
    to the end, matches at the head, in the middle and at the tail, the
    stop on a greater node x, the equal-x-different-y pass-over, the two
    act indices that pick another list, the single-node unlink to null and
    the act answer whose high byte must not reach the index."""
    return [
        (0x1234, 1, 5, 9, (None, None, None, None, None)),
        (7, 0, 5, 9, (((20, 1, 0xC11, 0xC12),), None, None, None, None)),
        (7, 0, 5, 9, (((5, 9, 0xAA1, 0xBB1), (6, 9, 0xAA2, 0xBB2)),
                       None, None, None, None)),
        (7, 0, 6, 9, (((6, 8, 0xA1, 0xB1), (6, 9, 0xAA2, 0xBB2),
                       (7, 9, 0xA3, 0xB3)), None, None, None, None)),
        (7, 0, 12, 9, (((10, 1, 0xC21, 0xC22), (20, 2, 0xC23, 0xC24)),
                       None, None, None, None)),
        (7, 0, 5, 9, (((5, 9, 0xA5, 0xB5), (5, 9, 0xA6, 0xB6)),
                      None, None, None, None)),
        (7, 0, 5, 9, (((5, 8, 0xC61, 0xC62), (9, 1, 0xC63, 0xC64)),
                      None, None, None, None)),
        (7, 2, 5, 9, (None, None, ((5, 9, 0xC3, 0xC4),), None, None)),
        (7, 4, 5, 9, (None, None, None, None, ((5, 9, 0xC5, 0xC6),))),
        (7, 0, 5, 9, (((5, 9, 0xC7, 0xC8),), None, None, None, None)),
        (7, 0, 5, 9, (((5, 1, 0xA1, 0xB1), (5, 2, 0xA2, 0xB2),
                       (5, 9, 0xCA, 0xCB)), None, None, None, None)),
        (0x12345678, 0x104, 5, 9,
         (None, None, None, None, ((5, 9, 0xCD, 0xCE),))),
    ]


def random_case(rng):
    tokens = iter(range(0x1000, 0x100000, 7))

    def node():
        return (rng.randint(-20, 20), rng.randint(-20, 20),
                next(tokens), next(tokens))

    spec = []
    for _ in range(5):
        if rng.random() < 0.5:
            spec.append(tuple(node() for _ in range(rng.randint(1, 3))))
        else:
            spec.append(None)
    level_r = rng.choice([rng.randint(0, 9), rng.randint(0, MASK)])
    act_r = rng.choice([rng.randint(0, 4), 0x104, 0x1FF, rng.randint(0, MASK)])
    x = rng.choice([rng.randint(-25, 25), rng.randint(-0x4000, 0x4000)])
    y = rng.choice([rng.randint(-25, 25), rng.randint(-0x4000, 0x4000)])
    return (level_r, act_r, x, y, tuple(spec))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.world, mutation)
        for key in ("eax", "calls", "out", "slot", "links"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


class Rig:
    """Dirty-fill the game block, build the five act lists from the case,
    hook the four callees and call FUN_005418c0 with the room in EAX, the
    game in EBX and the two out-pointers on the stack."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(LEVEL, self.on_level, 1)
        self.machine.hook(ACT, self.on_act, 1)
        self.machine.hook(RECT, self.on_rect, 2)
        self.machine.hook(FREE, self.on_free, 3)
        self.calls = []
        self.world = {}
        self.case = None

    def on_level(self, e):
        self.calls.append(("level", e.arg(0)))
        return self.case[0]

    def on_act(self, e):
        self.calls.append(("act", e.arg(0)))
        return self.case[1]

    def on_rect(self, e):
        self.calls.append(("rect", e.arg(0)))
        e.w32(e.arg(1), self.case[2] & MASK)
        e.w32(e.arg(1) + 4, self.case[3] & MASK)
        return RECT_ANSWER

    def on_free(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return FREE_ANSWER

    def run(self, case):
        m = self.machine
        self.calls = []
        self.case = case
        level_r, act_r, x, y, spec = case
        g = m.alloc(GAME_SIZE, zero=False)
        m.mu.mem_write(g, bytes([FILL]) * GAME_SIZE)
        m.w32(g + GAME_FIELD_1C, FREE_TARGET)
        nodes = []
        heads = [0] * 5
        for i, chain in enumerate(spec):
            recs = []
            addrs = []
            for (nx, ny, c1, c2) in (chain or ()):
                a = m.alloc(NODE_SIZE, zero=False)
                m.w32(a, nx & MASK)
                m.w32(a + 4, ny & MASK)
                m.w32(a + 8, c2 & MASK)
                m.w32(a + 0x10, c1 & MASK)
                rec = {"addr": a, "nx": nx, "ny": ny, "c1": c1,
                       "c2": c2, "next": 0}
                nodes.append(rec)
                recs.append(rec)
                addrs.append(a)
            for j in range(len(addrs) - 1):
                m.w32(addrs[j] + 0x14, addrs[j + 1])
                recs[j]["next"] = addrs[j + 1]
            if addrs:
                heads[i] = addrs[0]
        for i in range(256):
            m.w32(g + GAME_LIST + i * 4, heads[i] if i < 5 else 0)
        room = m.alloc(0x20, zero=False)
        o1 = m.alloc(8, zero=False)
        o2 = m.alloc(8, zero=False)
        m.w32(o1, SENT_OUT)
        m.w32(o2, SENT_OUT)
        self.world = {"game": g, "room": room, "heads": heads, "nodes": nodes}
        answer = m.call(FUNC, o1, o2, regs={"eax": room, "ebx": g},
                        limit=LIMIT)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        return {"eax": answer, "calls": list(self.calls),
                "out": (m.r32(o1), m.r32(o2)),
                "slot": m.r32(g + GAME_LIST + (act_r & 0xFF) * 4),
                "links": tuple(m.r32(n["addr"] + 0x14) for n in nodes)}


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} "
          f"inactive_node_remove_by_room")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()