# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040fbb0 (node_splice) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_splice.py --exe /path/to/game.exe --mutation-check
    (the byte-identical twin at 0x45bbe0 runs with --addr 0x45bbe0)

# gaps-runs: 0040fbb0 0045bbe0

FUN_0040fbb0 is a `ret 0xc` helper over three stack args — w = [ebp+8],
m = [ebp+0xc], u = [ebp+10] — with N = ECX, and it reuses the link encoding of
FUN_0040f820: a dword field holds either an absolute pointer or, read as
signed non-negative, an offset relative to the anchor's second field. With
V = w when nonzero else N+4, U = u when nonzero else N+4:

* Phase A detaches V: if [V] is zero nothing happens; else with a = [V],
  b = [V+4], it stores a at ~b for negative b or at V + b - [a+4] otherwise,
  copies the two fields re-read from V into [a+4], and clears V.
* Phase B runs on m: when m == 1 it sets [V] = U (the pointer) and
  [V+4] = [U+4], stores V at ~[U+4] (absolute) or at [U+4] plus one of two
  offsets — [N] when it is non-negative, else U - [[U]+4] — and writes w over
  [U+4]; any other m takes C = [U], sets [V] = C (the pointer) and
  [V+4] = [C+4], writes w to [C+4] and V to [U].

The return value is V on every path. The only caller is FUN_0040ff40 at
0x40ffb0. The oracle lays all nodes and slots out in one allocation, passes the
real buffer addresses as the arguments, and solves field values so each store
lands on a chosen slot; `--mutation-check` plants one defect at a time.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40FBB0

GUARD = 16               # guards around the layout, so stray writes are visible
OFF_N = GUARD            # node region, 16 bytes: N and the V == U == N+4 alias both fit
OFF_W = OFF_N + 16 + GUARD      # w struct (the detached node when w is nonzero)
OFF_T = OFF_W + 8 + GUARD       # link target a, whose +4 field feeds the offset solve
OFF_U = OFF_T + 8 + GUARD       # u anchor (its fields are copied during phase B)
OFF_D = OFF_U + 8 + GUARD       # detach slot: the phase-A store lands here when solved
OFF_S = OFF_D + 16 + GUARD      # slot for the absolute or offset store of phase B
SIZE = OFF_S + 16 + 2 * GUARD

PAD = b"\xab"


def put(world, off, value):
    struct.pack_into("<I", world, off, value & 0xFFFFFFFF)


def build_case(base, kind_a, use_w, use_u, m, sub, rng):
    """One allocation plus the three argument values; every computed store is
    aimed at a known slot by solving fields from the real buffer addresses."""
    world = bytearray(PAD * SIZE)
    p_v = base + (OFF_W if use_w else OFF_N + 4)          # V
    p_t = base + OFF_T                                    # a target struct
    p_u = base + (OFF_U if use_u else OFF_N + 4)          # U
    p_d = base + OFF_D
    p_s = base + OFF_S

    if kind_a == "null":
        put(world, p_v - base, 0)                         # a == 0: phase A does nothing
    else:
        put(world, p_v - base, p_t & 0xFFFFFFFF)          # a = the target struct
        delta = rng.randint(1, 64)
        if kind_a == "neg":                               # b negative: ~b hits the slot
            put(world, p_v + 4 - base, (~p_d) & 0xFFFFFFFF)
        else:                                             # b positive: solve [a+4] for it
            put(world, p_v + 4 - base, delta)
            put(world, p_t + 4 - base, (p_v + delta - p_d) & 0xFFFFFFFF)

    if m != 1:
        put(world, p_u - base, p_d & 0xFFFFFFFF)          # C = [U] points at the detach slot
        return bytes(world), w_arg(base, use_w), m, u_arg(base, use_u)

    split = rng.randint(0, min(p_s & 0x7FFFFFFF, 0x40000000))
    if sub == "abs":                                      # [U+4] negative: store at ~[U+4]
        put(world, p_u + 4 - base, (~p_s) & 0xFFFFFFFF)
    elif sub == "p1":                                     # [N] non-negative: offset is [N]
        put(world, OFF_N, split)
        put(world, p_u + 4 - base, (p_s - split) & 0xFFFFFFFF)
    else:                                                 # [N] negative: offset is U - [[U]+4]
        put(world, OFF_N, rng.randint(0x80000000, 0xFFFFFFFE))
        put(world, p_u - base, p_d & 0xFFFFFFFF)          # C = [U] = detach slot region
        put(world, p_d + 4 - base, (p_u - split) & 0xFFFFFFFF)
        put(world, p_u + 4 - base, (p_s - split) & 0xFFFFFFFF)

    return bytes(world), w_arg(base, use_w), m, u_arg(base, use_u)


def w_arg(base, use_w):
    return (base + OFF_W) if use_w else 0


def u_arg(base, use_u):
    return (base + OFF_U) if use_u else 0


def draw(rng):
    """A random choice tuple. When both arguments are null, V and U alias N+4:
    the phase-A clear would zero the fields the splice phase reads, so those
    combinations are only drawn with a null phase A."""
    while True:
        kind_a = rng.choice(["null", "neg", "pos"])
        use_w = bool(rng.randrange(2))
        use_u = bool(rng.randrange(2))
        m = 1 if rng.randrange(2) else rng.randint(0, 8)
        sub = rng.choice(["abs", "p1", "p2"])
        # With both arguments null, V and U alias N+4: only a null phase A on
        # m == 1 keeps every field the function later reads or zeroes distinct.
        if not use_w and not use_u and (m != 1 or kind_a != "null"):
            continue
        return kind_a, use_w, use_u, m, sub


def model(out, base, n_ptr, w, m, u, mutation):
    """The expected (memory image, EAX) for FUN_0040fbb0; pointers are absolute."""

    def read(addr):
        return struct.unpack("<I", out[addr - base:addr - base + 4])[0]

    def store(addr, value):
        idx = addr - base
        if 0 <= idx and idx + 4 <= len(out):
            out[idx:idx + 4] = struct.pack("<I", value & 0xFFFFFFFF)

    v = n_ptr + 4 if (w == 0 or mutation == "v_ignores_w") else w      # LEA fallback when null
    a = read(v)
    if a != 0:                                         # phase A, MOV EDI,[EAX]; TEST; JZ
        b_raw = read(v + 4)
        if b_raw >= 0x80000000:                        # TEST EDX,EDX; JGE on the sign bit
            if mutation == "negative_delta_uses_offset":               # bug: offset idiom too
                t = (v + signed(b_raw) - read(a + 4)) & 0xFFFFFFFF
            else:
                t = (~b_raw) & 0xFFFFFFFF              # T = ~b, an absolute address
        else:
            t = (v + b_raw - read(a + 4)) & 0xFFFFFFFF  # T = V + b - [a+4]
        store(t, a)                                    # MOV [ESI],EDI at 0x40fbda
        if mutation == "clear_before_relink":          # bug: the clear precedes the re-read
            out[v - base:v - base + 8] = b"\x00" * 8   # MOV [EAX],0 / [EAX+4],0 early
            relink = 0                                 # the re-read of [V+4] sees zero
        else:
            relink = read(v + 4)                       # fields re-read after the store
            out[v - base:v - base + 8] = b"\x00" * 8   # MOV at 0x40fbe4..ea
        store(a + 4, relink)                           # MOV [EDX+4],ESI at 0x40fbe1

    u_ptr = n_ptr + 4 if (u == 0 or mutation == "u_ignores_u_arg") else u     # U selection
    special = (m == 1) if mutation != "special_case_off_by_one" else m == 0

    if special:                                        # m == 1 path at 0x40fc19..
        store(v, u_ptr)                                # MOV [EAX],EDX
        store(v + 4, read(u_ptr + 4))                  # [V+4] = [U+4] via ESI
        n_field = read(n_ptr)                          # MOV ESI,[ECX] at 0x40fc21
        u4_raw = read(u_ptr + 4)                       # MOV ECX,[EDX+4] at 0x40fc23
        if u4_raw >= 0x80000000:                       # TEST; JGE — a negative field is absolute
            store((~u4_raw) & 0xFFFFFFFF, v)           # NOT ECX; MOV [ECX],EAX at 0x40fc2b/2d
        else:
            if n_field >= 0x80000000 and mutation != "offset_keeps_node_when_negative":
                off = (u_ptr - read(read(u_ptr) + 4)) & 0xFFFFFFFF   # U - [[U]+4] at 0x40fc3c..40
            else:                                      # ESI stays as [N] on the JGE path
                off = n_field
            store((u4_raw + off) & 0xFFFFFFFF, v)      # ADD ECX,ESI; MOV [ECX],EAX at 0x40fc43/46
        store(u_ptr + 4, w & 0xFFFFFFFF)               # MOV [EDX+4],EBX at 0x40fc30/0x40fc49
    else:                                              # generic path at 0x40fc03..
        c = read(u_ptr)                                # C = [U]
        if mutation != "phase_b_copy_skipped":         # bug: V keeps the old fields
            store(v, c)                                # MOV [EAX],ECX at 0x40fc05
            store(v + 4, read(c + 4))                  # MOV [EAX+4],ESI at 0x40fc0a
        store(c + 4, w & 0xFFFFFFFF)                   # MOV [ECX+4],EBX at 0x40fc0e
        store(u_ptr, v)                                # MOV [EDX],EAX at 0x40fc12

    return bytes(out), v & 0xFFFFFFFF


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--addr", type=lambda s: int(s, 16), default=ADDR,
                        help="the twin at the same body can be verified by address")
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
    rng = random.Random(args.seed)
    fixed = [("neg", True, True, 1, "abs"),          # phase A absolute store + U negative
             ("pos", True, True, 1, "p1"),           # offset solve with [N] as the offset
             ("neg", True, False, 1, "p2"),          # u null: U aliases N+4, V is separate
             ("null", False, True, 1, "abs"),        # phase A skipped entirely
             ("null", False, False, 1, "p1"),        # all three pointers alias N..N+8
             ("pos", True, True, 3, None),           # generic path with m = 3
             ("pos", True, False, 2, None),          # generic path, u null: C reads [N+4]
             ("neg", False, True, 5, None)]          # phase A at V = N+4, generic on U

    artifacts = []
    for choice in fixed + [draw(rng) for _ in range(args.count - len(fixed))]:
        buf = machine.alloc(SIZE)                    # addresses are drawn once per case
        world, w, m, u = build_case(buf, *choice, rng)
        machine.mu.mem_write(buf, world)
        artifacts.append((choice, buf, world, w, m, u))

    def check_one(artifact, mutation):
        choice, buf, world, w, m, u = artifact
        got = machine.call(args.addr, w, m, u, regs={"ECX": buf + OFF_N}, limit=10_000)
        try:
            want_img, want_ret = model(bytearray(world), buf, buf + OFF_N, w, m, u, mutation)
        except struct.error:
            # A planted defect can steer a read to an out-of-range pointer; the real
            # machine behaves normally there, so the disagreement is what matters.
            return ["defective model faulted on an out-of-range pointer"]
        after = bytes(machine.read(buf, SIZE))
        problems = []
        if after != want_img:
            index = next(i for i, (g, wt) in enumerate(zip(after, want_img)) if g != wt)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={after[index]:#x})")
        if got != want_ret:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, artifact in enumerate(artifacts):
        # A clean run may execute the same buffer multiple times per check; re-write first.
        _, buf, world, w, m, u = artifact
        machine.mu.mem_write(buf, world)
        problems = check_one(artifact, None)
        if problems:
            raise SystemExit(f"case {number} {artifact[0]}: " + "; ".join(problems))
    print(f"ok: {len(artifacts)} cases at {args.addr:#x} (node_splice)")

    if args.mutation_check:
        for mutation in ("v_ignores_w", "u_ignores_u_arg", "negative_delta_uses_offset",
                         "special_case_off_by_one", "offset_keeps_node_when_negative",
                         "phase_b_copy_skipped", "clear_before_relink"):
            caught = None
            for number, artifact in enumerate(artifacts):
                _, buf, world, _, _, _ = artifact
                machine.mu.mem_write(buf, world)
                problems = check_one(artifact, mutation)
                if problems:
                    caught = (number, artifact[0], problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, choice, problem = caught
            print(f"caught {mutation}: case {number} {choice} {problem}")


if __name__ == "__main__":
    main()