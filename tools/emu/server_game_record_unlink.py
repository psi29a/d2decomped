# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052e490 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python server_game_record_unlink.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052e490

`server_game_record_unlink` (the gap map's 121 bytes at 0x52e490, last
instruction the RET 0x4 at 0x52e506; one stack argument, no calls inside):

    PUSH EBP ; MOV EBP,ESP ; PUSH EDI
    EDI := [EBP+8] (the record)
    CMP dword [EDI+8],0 ; JZ done          ; the pair's E word gates everything
    LEA EAX,[EDI+4] ; PUSH ESI             ; link one at record+0x4, a pair {W, E}
      W := [EAX] ; TEST W ; JZ next        ; a zero W skips this pair untouched
      E := [EAX+4] ; TEST E ; JGE rel
        T := ~E                            ; the negative encoding: an address
        JMP put
      rel: ECX := EAX - [W+4] ; E := E + ECX ; T := E   ; relative to W's +4
      put: [T] := W ; [[EAX]+4] := [EAX+4] ; [EAX] := 0 ; [EAX+4] := 0
    next: link two at record+0xc, the same block (LEA EAX,[EDI+0xc] first)
    done: POP ESI (past the gate only) ; POP EDI ; POP EBP ; RET 0x4

So a record unlinks cleanly when its +0x8 word is nonzero: each of its two
encoded pairs {W, E} at +0x4 and +0xc is undone - W receives itself back at
the decoded target (~E for a negative E, otherwise E + (link - [W+4]), the
Storm idiom sfile-list-linker.md and names.tsv's log_msg_list_unlink record),
[W+4] takes the pair's E word, and the pair is zeroed. A zero E on +0x8 skips
the whole function, a zero W leaves that pair as it was. The three callers are
the unlink-and-delete trio FUN_0052e590/e5b0/e5d0 (XrefsTo on 2026-12-24);
net-join.md:602 lists it as "the same code as celcmp.md's FUN_006021e0 (unlink
a record's two links)". The function writes no register the harness cleared
except EAX, whose last write is LEA EAX,[EDI+0xc]: it answers 0 on the gated
path and record+0xc otherwise.

The oracle needs no hooks - the function calls nothing and reads no global -
so each case rebuilds one arena block (a canary fill, a record at +0x80, two
neighbour nodes whose +4 words hold known encodings), calls the function on
the record and diffs the whole arena plus EAX against the model, which walks
the same few instructions over the same bytes, reloading after each target
write exactly as the code does. The targets are built to land inside the
arena: a relative pair's E is derived from the node word it will read, an
absolute pair's E is the complement of its target address (heap addresses are
below 0x80000000). Every mutant is caught by a fixed case, so `--count 1`
proves the same as the full run. The mutants: flag_check_ignored,
flag_low_byte_only, second_link_skipped, link_bases_wrong, pair_not_zeroed,
counterpart_not_updated, write_e_instead_of_w, rel_without_counterpart,
neg_off_by_one, neg_ignored.

Re-check: Ghidra headless `Disasm 0x52e490 0x52e511` and `XrefsTo 0x52e490`.

`d2d` runs one game on one thread (replaced.tsv:1485 lists this address as
replaced); the Storm twins of the same unlink have oracles
(tools/emu/log_msg_list_unlink.py, sfile_list_unlink_a.py).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52E490                  # server_game_record_unlink
ARENA_SIZE = 0x300
ARENA_FILL = 0xA5
REC_OFF = 0x80                   # the record's offset in the arena
LINK_A = REC_OFF + 0x4           # its first pair {W, E}
LINK_B = REC_OFF + 0xC           # its second pair
GATE_OFF = REC_OFF + 0x8         # the +0x8 word: link one's E doubles as it
NODE_P = (0x140, 0x180)          # the two neighbour nodes' offsets
NODE_V = {0x140: 0x40100044, 0x180: 0x40200088}   # their +4 words at setup
CALL_LIMIT = 1000

MUTATIONS = ("flag_check_ignored", "flag_low_byte_only", "second_link_skipped",
             "link_bases_wrong", "pair_not_zeroed", "counterpart_not_updated",
             "write_e_instead_of_w", "rel_without_counterpart",
             "neg_off_by_one", "neg_ignored")

OBSERVABLES = ("arena", "answer")


def pattern(size, seed):
    """A canary fill whose every byte differs from its neighbours'."""
    return bytes([(seed + 7 * index) & 0xFF for index in range(size)])


def r32(buf, addr):
    return int.from_bytes(buf[addr:addr + 4], "little")


def w32(buf, addr, value):
    buf[addr:addr + 4] = (value & MASK).to_bytes(4, "little")


def put(buf, addr, value):
    """A model-side store; a mutant's impossible target simply stores nothing."""
    if 0 <= addr and addr + 4 <= len(buf):
        w32(buf, addr, value)


def build(base, spec):
    """The arena bytes for one case: canaries, node words, then the record.
    A link is {w, e} as raw words or {p, mode, t}: with a neighbour offset and
    a target offset, "rel" derives E from the node word E's branch reads and
    "abs"/"neg" sets E to the complement of the target address."""
    buf = bytearray(pattern(ARENA_SIZE, ARENA_FILL))
    links = [spec.get("link1"), spec.get("link2")]
    for link in links:
        if link and "p" in link:
            w32(buf, link["p"] + 4, NODE_V[link["p"]])
    for index, link in enumerate(links):
        a_off = LINK_A if index == 0 else LINK_B
        if link is None or "w" in link:
            continue
        node = base + link["p"]
        w32(buf, a_off, node)
        mode = link.get("mode", "abs")
        if mode == "rel":
            e = (base + link["t"] - (base + a_off) + NODE_V[link["p"]]) & MASK
        else:                                       # "abs" or "neg": the same
            e = (~(base + link["t"])) & MASK        # encoding from both pairs
        w32(buf, a_off + 4, e)
    for index, link in enumerate(links):
        a_off = LINK_A if index == 0 else LINK_B
        if link is None:
            w32(buf, a_off, 0)                    # an absent pair: W zero skips it
        elif "w" in link:
            w32(buf, a_off, link["w"])
            w32(buf, a_off + 4, link["e"])
    return buf


def sim_link(buf, base, a_off, mutation, strict=False):
    """One pair's unlink over the live bytes, in the code's own order. With
    strict, a target outside the arena raises: the run would fault there and
    the case is not usable (check resamples such a case)."""
    word = r32(buf, a_off)
    encoded = r32(buf, a_off + 4)
    if word == 0:                                   # a zero W leaves it alone
        return
    relative = mutation == "neg_ignored" or (encoded & MASK) < 0x80000000
    if relative:
        node = (word - base) + 4
        if mutation == "rel_without_counterpart":
            target = (encoded + a_off) & MASK
        else:
            target = (encoded + a_off - r32(buf, node)) & MASK
    else:
        # ~E is the absolute target address; the buffer indexes by offset
        target = (((~encoded) & MASK) - base) & MASK
        if mutation == "neg_off_by_one":
            target = (target + 1) & MASK
    if strict and not (0 <= target and target + 4 <= len(buf)):
        raise ValueError(f"target offset {target} outside the arena")
    put(buf, target, encoded if mutation == "write_e_instead_of_w" else word)
    # the code reloads both words after writing the target, so an overlapping
    # target changes what [W+4] receives
    w_now = r32(buf, a_off)
    e_now = r32(buf, a_off + 4)
    if mutation != "counterpart_not_updated":
        put(buf, (w_now - base) + 4, e_now)
    if mutation != "pair_not_zeroed":
        w32(buf, a_off, 0)
        w32(buf, a_off + 4, 0)


def model(base, spec, mutation=None):
    """The observables from the case and the disassembly alone."""
    buf = bytearray(build(base, spec))
    flag = r32(buf, GATE_OFF)
    gated = ((flag & 0xFF) != 0 if mutation == "flag_low_byte_only"
             else flag != 0)
    if gated or mutation == "flag_check_ignored":
        if mutation == "link_bases_wrong":
            bases = (REC_OFF + 0x8, REC_OFF + 0x10)
        elif mutation == "second_link_skipped":
            bases = (LINK_A,)
        else:
            bases = (LINK_A, LINK_B)
        for a_off in bases:
            sim_link(buf, base, a_off, mutation, strict=mutation is None)
    answer = (base + REC_OFF + 0xC) if gated else 0
    return {"arena": bytes(buf), "answer": answer}


class Rig:
    """One emulator; each case rebuilds the arena block and calls the function
    on the record inside it. The function calls nothing, so nothing is hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = self.machine.alloc(ARENA_SIZE)

    def setup(self, spec):
        self.machine.mu.mem_write(self.base, bytes(build(self.base, spec)))

    def run(self):
        machine = self.machine
        answer = machine.call(FUNC, self.base + REC_OFF, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # one stack argument, RET 0x4: the frame unwinds back to m.call's base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, answer):
        return {"arena": bytes(self.machine.read(self.base, ARENA_SIZE)),
                "answer": answer & MASK}


def fixed_cases(base):
    """The covering configurations; see the module docstring. The last one
    needs base: its E word must end in 0x00 for the flag_low_byte_only
    mutant to disagree with the run."""
    low_byte_zero = ((0xFF - (base & 0xFF)) + 0x100) & MASK
    cases = [
        {"link1": {"w": 0xDEADBEEF, "e": 0},                 # gated off: the
         "link2": {"p": 0x180, "mode": "abs", "t": 0x210}},  # whole arena stays
        {"link1": {"p": 0x140, "mode": "rel", "t": 0x250},   # both pairs: one
         "link2": {"p": 0x180, "mode": "abs", "t": 0x210}},  # relative, one absolute
        {"link1": {"p": 0x180, "mode": "neg", "t": 0x140},   # the complement
         "link2": None},                                      # branch; pair two absent
        {"link1": {"p": 0x140, "mode": "rel", "t": 0x250},   # both pairs on one
         "link2": {"p": 0x140, "mode": "rel", "t": 0x2c0}},  # node: order matters
        {"link1": {"p": 0x180, "mode": "neg", "t": low_byte_zero},
         "link2": {"p": 0x140, "mode": "rel", "t": 0x250}},  # E ends in 0x00
        {"link1": {"w": 0, "e": -1},                         # gate passes on a
         "link2": {"p": 0x140, "mode": "abs", "t": 0x184}},  # zero W: pair one
    ]                                                    # skipped, pair two's target
    return cases                                          # lands on the node word


def random_case(rng):
    """A random pair of links, or raw words for a gated-off record."""
    case = {}
    if rng.random() < 0.1:
        case["link1"] = {"w": rng.randrange(0, 4), "e": 0}
        return case
    if rng.random() < 0.85:
        p = rng.choice(NODE_P)
        mode = rng.choice(("rel", "neg", "abs"))
        case["link1"] = {"p": p, "mode": mode,
                         "t": rng.randrange(4, 0x2FC, 4)}
    elif rng.random() < 0.5:
        case["link1"] = {"w": 0, "e": -3}                  # a zero W, gate open
    if rng.random() < 0.75:
        p = rng.choice(NODE_P)
        mode = rng.choice(("rel", "abs"))
        case["link2"] = {"p": p, "mode": mode,
                         "t": rng.randrange(4, 0x2FC, 4)}
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        case = random_case(rng)
        for _ in range(64):                        # a target outside the arena
            try:                                   # would fault: resample
                model(rig.base, case)
                break
            except ValueError:
                case = random_case(rng)
        cases.append(case)
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            answer = rig.run()
            got = rig.observe(answer)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(rig.base, case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} server_game_record_unlink")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()