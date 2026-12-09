# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00581620 (object event 6: a chat node expires at its time, else the event comes back) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python object_event6_chat_expire.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00581620

`FUN_00581620` (region 0x581620..0x58167e, 95 bytes) is a fastcall with no stack argument of its own (plain `ret`):
the game travels in ECX and an object in EDX. It performs:

    node = [object + 0xa4]                        ; a null object or a null node ends the call silently
    time = FUN_006611d0(node)                     ; the node's word +4, the expiry time (chat.md:101)
    if time > [game + 0xa8]:                      ; unsigned compare; +0xa8 is the game frame
        FUN_005417d0(6, time, 0, 0)               ; event id 6 again at that time (ret 0x10, four words)
    else:
        FUN_006611a0([game + 0x1c], node)         ; the chat pool frees the node (chat.md:38, ret 8)
        [object + 0xa4] = 0
        FUN_0064c040(object)                      ; room-side reset (ret 4; it may set bit 0x2000 at +0xc4)
        [object + 0xc4] |= 0x100

This is the object twin of `player_event6_chat_expire` (`FUN_00580b70`, player-frontier.md:150, table 0x6e1810),
which does the same steps for a player. The reach: XrefsTo finds one reference only — a data pointer at 0x6e19c8
(.rdata, dword dumped 2026-12-09) — entry index 6 of the object event table at 0x6e19b0 that `d2d_events_run_class3`
runs through the guarded dispatch `FUN_00586ad0` (game-frontier.md:68). The requeue branch pushes event id 6, matching
the table index; nothing else in the binary calls this function directly.

The four callees are hooked with per-case values, so this oracle checks which branch a time and frame pick, what each
call receives, that the released path zeroes +0xa4 and ORs bit 0x100 into +0xc4 (compared as post-run snapshots of
both words), and that the requeue path leaves both words alone.

```sh
cd tools/emu
.venv/bin/python object_event6_chat_expire.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x581620

TIME_GETTER = 0x6611D0           # the node's expiry time: one word pushed (its +4), ret 4
NODE_FREE = 0x6611A0             # chat pool frees a node: (pool, node), ret 8
ROOM_RESET = 0x64C040            # the object's room-side reset: one word pushed, ret 4
EVENT_PUSH = 0x5417D0            # queue an event: four words (id, time, 0, 0) plus game/unit in the registers

OBJ_SIZE = 0xD0                  # the object block: the fields read and written sit at +0xa4 and +0xc4
GAME_SIZE = 0xB0                 # the game block: only +0x1c (the pool) and +0xa8 (the frame) are read

POOL = 0x7100_9876               # what the scripted game block holds at +0x1c: the pool FUN_006611a0 gets


def filler(seed, length):
    """A block of distinct non-zero dwords built from a seed, so a write to the wrong offset shows somewhere."""
    out = bytearray()
    value = (seed & 0x7FFF) | 0x8000_0001
    for _ in range(length // 4):
        out += (value & 0xFFFF_FFFF).to_bytes(4, "little")
        value = (value * 31 + 17) & 0x7FFF_FFFE
    return bytes(out.ljust(length, b"\xF7"))


class Rig:
    """One emulator per case; each callee answers from the case's scripted values and records its call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.obj = self.machine.alloc(OBJ_SIZE)
        self.game = self.machine.alloc(GAME_SIZE)
        self.events = []
        self.time = 0
        self.case = None
        self.machine.hook(TIME_GETTER, self.on_time, 1)
        self.machine.hook(NODE_FREE, self.on_free, 2)
        self.machine.hook(ROOM_RESET, self.on_reset, 1)
        self.machine.hook(EVENT_PUSH, self.on_event, 4)

    def on_time(self, e):
        self.events.append(("time_get", e.arg(0) & 0xFFFF_FFFF))
        return self.time & 0xFFFF_FFFF

    def on_free(self, e):
        self.events.append(("node_free", e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFFFF_FFFF))
        return 0

    def on_reset(self, e):
        self.events.append(("room_reset", e.arg(0) & 0xFFFF_FFFF))
        return 0

    def on_event(self, e):
        ecx = e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFF_FFFF
        edx = e.mu.reg_read(U.UC_X86_REG_EDX) & 0xFFFF_FFFF
        self.events.append(("event_push", ecx, edx, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def run(self, case):
        (frame, node, time, obj_null, seed) = case
        machine = self.machine
        self.case = case
        target = 0 if obj_null else self.obj
        machine.mu.mem_write(self.obj, filler(seed + 3, OBJ_SIZE))    # a distinct fill first...
        machine.w32(self.obj + 0xA4, node & 0xFFFF_FFFF)              # ...then the two fields that matter
        machine.w32(self.obj + 0xC4, 0x1234_5600)
        machine.mu.mem_write(self.game, filler(seed + 9, GAME_SIZE))
        machine.w32(self.game + 0x1C, POOL)                           # the pool the free call takes
        machine.w32(self.game + 0xA8, frame & 0xFFFF_FFFF)            # and the frame the compare reads
        self.events = []
        self.time = time
        eax = machine.call(FUNC, ecx=self.game, edx=target, limit=300)
        return {"events": tuple(self.events), "eax": eax & 0xFFFF_FFFF,
                "obj_fields": (machine.r32(self.obj + 0xA4), machine.r32(self.obj + 0xC4)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP)}

    def expected(self, mutation=None):
        """The event log and the two object words after the run, from what the disassembly says."""
        (frame, node, time, obj_null, _seed) = self.case
        frame &= 0xFFFF_FFFF
        node &= 0xFFFF_FFFF
        events = []
        a4 = node
        c4 = 0x1234_5600
        if node and not obj_null:                                     # a null object or a null node stop before any read
            log = [("time_get", node)]                                # each live path reads the node's time first
            expired = time <= frame
            if mutation == "time_compare_inverted":                   # a model that releases past the frame
                expired = time > frame
            elif mutation == "boundary_off_by_one":                   # a model that releases below the frame only
                expired = time < frame
            if expired:
                log += [("node_free", POOL, node), ("room_reset", self.obj)]
                a4 = 0
                c4 |= 0x200 if mutation == "flag_bit_wrong" else 0x100
                if mutation == "node_free_args_swapped":              # a model that swaps pool and node
                    log[1] = ("node_free", node, POOL)
                if mutation == "room_reset_dropped":                  # a model that skips the room reset
                    log.pop()
            else:
                requeued_time = frame if mutation == "requeue_time_from_frame" else time
                log += [("event_push", self.game, self.obj, 6, requeued_time & 0xFFFF_FFFF, 0, 0)]
            events = log
        elif mutation == "null_object_requeues":                       # a model that requeues on the null-object path
            events = [("event_push", self.game, 0, 6, time & 0xFFFF_FFFF, 0, 0)]
        return (tuple(events), (a4, c4))


MUTATIONS = ("time_compare_inverted", "boundary_off_by_one", "node_free_args_swapped", "room_reset_dropped",
             "flag_bit_wrong", "null_object_requeues", "requeue_time_from_frame")


def cases(count, seed):
    """The boundary from both sides, a null object, a null node word, a wrap-around boundary, then random deltas."""
    rng = random.Random(seed)
    fixed = [
        (0x0000_0064, 0x7000_00A5, 0x0000_0063, False, 1),   # a frame before the node's time: release
        (0x0000_0064, 0x7000_00A5, 0x0000_0064, False, 2),   # the boundary itself: release
        (0x0000_0064, 0x7000_00A5, 0x0000_0065, False, 3),   # a frame past it: requeue at the node's time
        (0x0000_0064, 0x7000_00A5, 0x0000_0064, True, 4),    # a null object: silence
        (0x0000_0064, 0, 0x0000_0064, False, 5),             # a null node word: silence, no reads
        (0xFFFF_FF00, 0x7000_00A6, 0xFFFF_FF00, False, 6),   # the boundary near wrap-around: release
    ]
    extra = []
    for _ in range(max(0, count - len(fixed))):
        frame = rng.getrandbits(32) & 0xFFFF_FFFF
        node = rng.getrandbits(31) | 1
        time = (frame + rng.choice([-2, -1, 0, 0, 1, 2])) & 0xFFFF_FFFF
        extra.append((frame, node, time, rng.random() < 0.15, rng.getrandbits(6)))
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000       # a fastcall with plain ret and no stack words
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        want_events, want_fields = rig.expected(mutation)
        problems = []
        if got["events"] != want_events:
            for index in range(max(len(got["events"]), len(want_events))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = want_events[index] if index < len(want_events) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["obj_fields"] != want_fields:
            problems.append(f"obj fields: got={tuple(hex(v) for v in got['obj_fields'])} "
                            f"want={tuple(hex(v) for v in want_fields)}")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if problems:
            return (f"case {number} frame={case[0]:#x} node={case[1]:#x} time={case[2]:#x} null={case[3]}: "
                    + "; ".join(problems[:2]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} object_event6_chat_expire")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()