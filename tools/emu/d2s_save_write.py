# SPDX-License-Identifier: GPL-3.0-or-later
"""The .d2s save writer of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python d2s_save_write.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00569ad0

FUN_00569ad0 sequences one character's save record into a buffer its callers
hand it (the .d2s writer of player-frontier.md, the 8 KB joiner serialize of
net-join.md). The first stack word is the buffer, the second an out-word for
the written size, the third is added to the buffer address for the sections'
end; ECX a context whose +0x70 word gates two pet-list pairs and EDX the
character record, whose first word has to read 0. `RET 0x14`.

The frame opens with a stack allocation (0x6831b0) and a cookie store; a null
record or one whose first word is nonzero ends the run with EAX 2 and the
out-word at 0. Then six section writers run over a cursor cell, then
`items_write_at` over a second cell whose travel feeds an argument clamp
formula for a second `items_write_at`, with the corpse writer between them on
the second cell's side; the +0x70 gate admits the "jf"/"kf" pair before that
second items run's result and a further corpse pass follow. The tail stores
the size into the out-word and the buffer's +8, calls the save checksum
(0x411130) for the buffer's +0xc and returns 0; a writer that answers nonzero
stops the run with that code and leaves the out-word at 0.

The oracle hooks the thirteen callees with scripted per-case values and
advances, presets a record block, a context block with its gate word, the
buffer (whose +8/+0xc words start as markers) and the out-word, and checks the
call trace with arguments, the out-word, the buffer's two words, the untouched
gate, the returned EAX, the preserved EBX/ESI/EDI and the ESP the `RET 0x14`
leaves. `--mutation-check` plants model defects and requires each to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EAX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x569AD0
STACK_ALLOC = 0x6831B0          # the frame's page allocator; its answer is unused
STACK_ALLOC_SIZE = 0x801C       # the frame size the entry asks it to reserve
COOKIE_CHECK = 0x681A48         # compares the scrambled cookie, leaves EAX as it was
SAVE_CHECKSUM = 0x411130        # save_checksum(base, size): stdcall, ret 8

# the writers: label, address, stack words. The six sections and the tail's
# corpse pass run on the first cursor cell; items#1, corpse#1 and the first pet
# pair run on the second. Four labels serve two sites each.
WRITERS = (("d2s_header", 0x568F20, 2), ("quests_write", 0x569320, 2),
           ("waypoints_write", 0x5693E0, 2), ("intros_write", 0x569490, 2),
           ("stats_write", 0x569540, 2), ("skills_write", 0x5696F0, 2),
           ("items_write_at", 0x5697B0, 5), ("corpse_write", 0x5697F0, 4),
           ("merc_write", 0x5699A0, 4), ("golem_write", 0x569A00, 4))

# the scripted sites in program order: a key and which cell its arg0 points at
SITES = (("d2s_header", 1), ("quests_write", 1), ("waypoints_write", 1),
         ("intros_write", 1), ("stats_write", 1), ("skills_write", 1),
         ("items1", 2), ("corpse1", 2), ("merc1", 2), ("golem1", 2),
         ("items2", 1), ("corpse2", 1), ("merc2", 1), ("golem2", 1))
# each key's (label, occurrence) within that label's scripted lists
SITE_REF = {"d2s_header": ("d2s_header", 0), "quests_write": ("quests_write", 0),
            "waypoints_write": ("waypoints_write", 0), "intros_write": ("intros_write", 0),
            "stats_write": ("stats_write", 0), "skills_write": ("skills_write", 0),
            "items1": ("items_write_at", 0), "corpse1": ("corpse_write", 0),
            "merc1": ("merc_write", 0), "golem1": ("golem_write", 0),
            "items2": ("items_write_at", 1), "corpse2": ("corpse_write", 1),
            "merc2": ("merc_write", 1), "golem2": ("golem_write", 1)}
SECTIONS = SITES[:6]
PAIR1 = ("merc1", "golem1")
PAIR2 = ("merc2", "golem2")

MASK = 0xFFFFFFFF
N_FIXED = 12
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0
OUT_MARK = 0xFEEDFACE           # the out-word's preset; the run overwrites it
MEM_MARK = 0x13579BDF           # the buffer +8/+0xc presets; the tail overwrites them

MUTATIONS = ("gate_pair_never", "tail_pair_never", "rec_gate_off",
            "fail_stores_size", "checksum_swap", "items_args_swapped",
            "formula_arm_forced", "size_excludes_items2")


def frame_cells():
    """The cursor cells' addresses: machine.call leaves RET_MAGIC at base-0x18
    and PUSH EBP puts the frame there, so each [EBP-0x80xx] slot is fixed."""
    ebp = emu.STACK + emu.STACK_SIZE - 0x1000 - 0x1C
    return {"cell1": ebp - 0x8008, "cell2": ebp - 0x800C,
            "l4": ebp - 0x8004, "scratch": ebp - 4}


CELLS = frame_cells()


def pick(seq, index):
    return seq[index] if index < len(seq) else 0


def s32(v):
    v &= MASK
    return v - (1 << 32) if v >= 0x8000_0000 else v


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.script = {}
        self.seen = {}
        for label, addr, words in WRITERS:
            self.machine.hook(addr, lambda e, l=label, w=words: self._writer(e, l, w), words)
        self.machine.hook(SAVE_CHECKSUM, self._checksum, 2)
        self.machine.hook(STACK_ALLOC, self._alloc, -(STACK_ALLOC_SIZE // 4))
        self.machine.hook(COOKIE_CHECK, self._cookie, 0)

    def _occ(self, label):
        index = self.seen.get(label, 0)
        self.seen[label] = index + 1
        return index

    def _writer(self, e, label, words):
        regs = (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))
        self.trace.append((label, regs + tuple(e.arg(i) for i in range(words))))
        index = self._occ(label)
        move = pick(self.script.get("adv", {}).get(label, ()), index)
        machine = self.machine
        machine.w32(e.arg(0), (machine.r32(e.arg(0)) + move) & MASK)
        return pick(self.script.get("ret", {}).get(label, ()), index)

    def _checksum(self, e):
        self.trace.append(("save_checksum", (e.arg(0), e.arg(1))))
        return pick(self.script.get("ck", ()), self._occ("save_checksum"))

    def _alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_EAX)
        if size != STACK_ALLOC_SIZE:
            raise SystemExit(f"stack allocator asked for {size:#x}")
        self.trace.append(("stack_alloc", (size,)))
        return 0

    def _cookie(self, e):
        self.trace.append(("cookie_check", ()))
        return e.mu.reg_read(UC_X86_REG_EAX)


def build_case(machine, gate=9, rec_word=0, limit=0x240, ck=0x1234ABCD, rec_null=False):
    """One case: the record and context blocks, the buffer with its markers and
    the out-word; fill_scripts adds the scripted moves and return codes."""
    base = machine.alloc(0x400)
    machine.w32(base + 8, MEM_MARK)
    machine.w32(base + 0xC, MEM_MARK)
    rec = 0 if rec_null else machine.alloc(0x80)
    if rec and rec_word:
        machine.w32(rec, rec_word & MASK)
    ctx = machine.alloc(0x100)
    machine.w32(ctx + 0x70, gate & MASK)
    out = machine.alloc(4)
    machine.w32(out, OUT_MARK)
    a4 = machine.alloc(0x40)
    machine.w32(a4, 0xA4A40001)
    a5 = machine.alloc(0x40)
    machine.w32(a5, 0xA5A50002)
    return dict(machine=machine, base=base, limit=limit, end=(base + limit) & MASK,
                rec=rec, ctx=ctx, out=out, a4=a4, a5=a5, ck=ck, adv={}, ret={})


def fill_scripts(case, moves, codes):
    """Set the per-site scripted moves and return codes into the case's lists."""
    for key, value in (moves or {}).items():
        label, index = SITE_REF[key]
        while len(case["adv"].setdefault(label, [])) <= index:
            case["adv"][label].append(0)
        case["adv"][label][index] = value & MASK
    for key, value in (codes or {}).items():
        label, index = SITE_REF[key]
        while len(case["ret"].setdefault(label, [])) <= index:
            case["ret"][label].append(0)
        case["ret"][label][index] = value


def fixed_cases(machine):
    """The twelve fixed cases; the comment on each names what it pins."""
    steady = {"d2s_header": 0x50, "quests_write": 0x60, "waypoints_write": 0x30,
              "intros_write": 0x20, "stats_write": 0x28, "skills_write": 0x18}
    small = dict(steady, items1=0x40, corpse1=0x10, merc1=8, golem1=8,
                 items2=0x30, corpse2=0x10, merc2=8, golem2=8)
    cases = []

    def case(**kw):
        c = build_case(machine, **kw)
        return c

    # F0 the plain run: gate clear, the clamp formula's low arm
    c = case(gate=0, ck=0x1234ABCD)
    fill_scripts(c, small, {})
    cases.append(c)
    # F1 both pet pairs run and the run ends with the checksum
    c = case(gate=9, ck=0xDEADBEEF)
    fill_scripts(c, small, {})
    cases.append(c)
    # F2 the clamp formula's high arm: the items' travel passes the space left
    c = case(gate=9, ck=0x11223344, limit=0x240)
    fill_scripts(c, dict(small, items1=0x300), {})
    cases.append(c)
    # F3 the second section fails: EAX 2, nothing further runs
    c = case(gate=9, ck=0x55667788)
    fill_scripts(c, steady, {"quests_write": 2})
    cases.append(c)
    # F4 a record whose first word is nonzero
    c = case(gate=9, ck=0x667788AA, rec_word=7)
    fill_scripts(c, small, {})
    cases.append(c)
    # F5 a null record
    c = case(gate=0, ck=0x7788AABB, rec_null=True)
    fill_scripts(c, small, {})
    cases.append(c)
    # F6 the first items run fails with 3
    c = case(gate=9, ck=0x88BBCCDD)
    fill_scripts(c, steady, {"items1": 3})
    cases.append(c)
    # F7 the first corpse pass fails with 5, gate clear
    c = case(gate=0, ck=0x99DDEEFF)
    fill_scripts(c, steady, {"corpse1": 5})
    cases.append(c)
    # F8 the first pet pair's opening entry fails with 6
    c = case(gate=9, ck=0xAABBEE00)
    fill_scripts(c, steady, {"merc1": 6})
    cases.append(c)
    # F9 the tail pair's golem entry fails with 7
    c = case(gate=9, ck=0xCCDDFF11)
    fill_scripts(c, small, {"golem2": 7})
    cases.append(c)
    # F10 zero moves: the size is 0 and the checksum still runs over it
    c = case(gate=9, ck=0xDDFF2233)
    fill_scripts(c, {}, {})
    cases.append(c)
    # F11 the second items run fails with 4 after the formula ran
    c = case(gate=0, ck=0xEE113344)
    fill_scripts(c, small, {"items2": 4})
    cases.append(c)
    return cases


def model(case, mutation=None):
    """(call trace, EAX, the expected out-word, the buffer's +8/+0xc pair)."""
    m = mutation or ""
    machine = case["machine"]
    ctx, rec = case["ctx"], case["rec"]
    base, end = case["base"], case["end"]
    a4, a5 = case["a4"], case["a5"]
    gate = machine.r32(ctx + 0x70) & MASK
    adv = {label: list(values) for label, values in case["adv"].items()}
    ret = {label: list(values) for label, values in case["ret"].items()}
    trace = [("stack_alloc", (0x801C,))]
    cell1, cell2 = base, CELLS["l4"]

    def at(key):
        label, index = SITE_REF[key]
        return pick(adv.get(label, ()), index), pick(ret.get(label, ()), index)

    def stopped(code):
        out = (cell1 - base) & MASK if m == "fail_stores_size" else 0
        trace.append(("cookie_check", ()))
        return trace, code, out, (MEM_MARK, MEM_MARK)

    if m != "rec_gate_off" and (not rec or machine.r32(rec)):
        trace.append(("cookie_check", ()))
        return trace, 2, 0, (MEM_MARK, MEM_MARK)

    for key, _cell in SECTIONS:
        label = SITE_REF[key][0]
        move, code = at(key)
        trace.append((label, (ctx, rec, CELLS["cell1"], end)))
        cell1 = (cell1 + move) & MASK
        if code:
            return stopped(code)

    move, code = at("items1")
    trace.append(("items_write_at", (ctx, rec, CELLS["cell2"], CELLS["scratch"], a4, a5, 1)))
    cell2 = (cell2 + move) & MASK
    if code:
        return stopped(code)
    stored = move                                  # the word at EBP-0x801C
    remaining = s32(end - cell1)                   # the word at EBP-0x8014

    move, code = at("corpse1")
    trace.append(("corpse_write", (ctx, rec, CELLS["cell2"], CELLS["scratch"], a5, 1)))
    cell2 = (cell2 + move) & MASK
    if code:
        return stopped(code)

    if gate and m != "gate_pair_never":
        for key in PAIR1:
            label = SITE_REF[key][0]
            move, code = at(key)
            trace.append((label, (ctx, rec, CELLS["cell2"], CELLS["scratch"], a5, 1)))
            cell2 = (cell2 + move) & MASK
            if code:
                return stopped(code)

    n_now = (cell2 - CELLS["l4"]) & MASK
    high_arm = s32(n_now) > remaining or m == "formula_arm_forced"
    formula = ((stored - n_now + remaining + cell1) & MASK) if high_arm else end

    a4_use, a5_use = (a5, a4) if m == "items_args_swapped" else (a4, a5)
    move2, code = at("items2")
    trace.append(("items_write_at", (ctx, rec, CELLS["cell1"], formula, a4_use, a5_use, 0)))
    cell1 = (cell1 + move2) & MASK
    if code:
        return stopped(code)

    move, code = at("corpse2")
    trace.append(("corpse_write", (ctx, rec, CELLS["cell1"], end, a5, 0)))
    cell1 = (cell1 + move) & MASK
    if code:
        return stopped(code)

    if gate and m != "tail_pair_never":
        for key in PAIR2:
            label = SITE_REF[key][0]
            move, code = at(key)
            trace.append((label, (ctx, rec, CELLS["cell1"], end, a5, 0)))
            cell1 = (cell1 + move) & MASK
            if code:
                return stopped(code)

    size = (cell1 - base) & MASK
    if m == "size_excludes_items2":
        size = (size - move2) & MASK               # the defect forgets the second items run
    trace.append(("save_checksum", (base, size)))
    mem8, mem12 = size, case["ck"]
    if m == "checksum_swap":
        mem8, mem12 = mem12, mem8
    trace.append(("cookie_check", ()))
    return trace, 0, size, (mem8, mem12)


def random_case(rng, machine):
    gate = rng.choice((0, 0, 1, 9))
    rec_null = rng.random() < 0.08
    moves = {key: rng.randrange(0, 0x60) for key, _cell in SITES}
    moves["items1"] = rng.randrange(0, 0xC0)
    limit = rng.choice((0x200, 0x240, 0x300, rng.randrange(0x80, 0x500)))
    case = build_case(machine, gate=gate, limit=limit, ck=rng.randrange(MASK + 1),
                      rec_null=rec_null,
                      rec_word=0 if rec_null else rng.choice((0, 0, 0, 7, rng.randrange(1, 6))))
    codes = {}
    if rng.random() < 0.3:
        reachable = [key for key in moves if not (key in PAIR1 + PAIR2 and not gate)]
        codes[rng.choice(reachable)] = rng.randrange(1, 8)
    fill_scripts(case, moves, codes)
    return case


def describe(case):
    machine = case["machine"]
    gate = machine.r32(case["ctx"] + 0x70) & MASK
    rec_word = "null" if not case["rec"] else f"{machine.r32(case['rec']):#x}"
    return (f"base={case['base']:#x} limit={case['limit']:#x} gate={gate:#x} "
            f"rec={rec_word} ck={case['ck']:#x}")


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    machine = rig.machine
    cases = fixed_cases(machine)
    for _ in range(count):
        cases.append(random_case(rng, machine))
    sp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        want_trace, want_ret, want_out, (want8, want12) = model(case, mutation)
        rig.script = {"adv": case["adv"], "ret": case["ret"], "ck": [case["ck"]]}
        rig.seen = {}
        rig.trace = []
        desc = f"case {number} {describe(case)}"
        gate_before = machine.r32(case["ctx"] + 0x70) & MASK
        got_ret = rig.machine.call(FUNC, case["base"], case["out"], case["limit"],
                                   case["a4"], case["a5"], ecx=case["ctx"], edx=case["rec"],
                                   limit=400_000, regs={"ebx": EBX_KEEP, "esi": ESI_KEEP,
                                                        "edi": EDI_KEEP})
        if rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{desc}: the call did not return"
        got_trace = [tuple(entry) for entry in rig.trace]
        if got_trace != want_trace:
            return f"{desc}: calls {got_trace!r}, model says {want_trace!r}"[:400]
        got_out = machine.r32(case["out"]) & MASK
        if got_out != want_out:
            return f"{desc}: the out-word is {got_out:#x}, want {want_out:#x}"
        got8, got12 = machine.r32(case["base"] + 8), machine.r32(case["base"] + 0xC)
        if (got8, got12) != (want8 & MASK, want12 & MASK):
            return f"{desc}: the buffer words are ({got8:#x}, {got12:#x}), want ({want8 & MASK:#x}, {want12 & MASK:#x})"
        if machine.r32(case["ctx"] + 0x70) & MASK != gate_before:
            return f"{desc}: the gate word moved"
        if got_ret != want_ret:
            return f"{desc}: EAX {got_ret:#x}, model says {want_ret:#x}"
        for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                (UC_X86_REG_ESI, "esi", ESI_KEEP),
                                (UC_X86_REG_EDI, "edi", EDI_KEEP)):
            got = rig.machine.mu.reg_read(reg) & MASK
            if got != keep:
                return f"{desc}: the call left {name} at {got:#x}, want {keep:#x}"
        sp = rig.machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != sp0:
            return f"{desc}: ESP {sp:#x}, the RET 0x14 wants {sp0:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {N_FIXED + args.count} cases of the .d2s save writer")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()