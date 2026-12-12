# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble a label row into the caller's buffer, verified on local game.exe 1.14d.

Run: uv run python label_row_build.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004e4670

`FUN_004e4670` (0x4e4670..0x4e48aa, RET 0xc) has no call site in the image: `XrefsTo`
found none and TODO says zero callers. It resolves four string ids up front, asks a
formatter for unit records, then per record stamps, looks up, formats and appends
text into two frame buffers. A fixed tail runs on every iteration (the first string's
text appended to the accumulator, then the whole frame appended into the EDX argument
buffer), and a class-gate miss inside the 0x6b section ends the function right there
through the duplicate tail at 0x4e4888 — the remaining units are dropped. Its
observable surface is that argument wiring, so every dependency except the pure
arithmetic row lookup runs through recording stand-ins (the pattern
indexed_message_copy.py uses for the same reason): the stand-ins copy nothing, so
the planted output buffer must survive untouched and every recorded pointer is
labelled against T375's frame base, which a fixed sp keeps identical on both sides.

Calling shape used here: ECX an object (only handed to the formatter), EDX the
output buffer, stack words [0, 0, selector]; only the selector reaches the body
(its disassembly reads nothing else from the frame above EBP). `FUN_004e6ce0` is
pure arithmetic over the record tables behind [0x744304], so it runs natively on a
fake struct planted at that pointer and the model mirrors its formula from the
disassembly. The string stand-in resolves without any MPQ reads (tbl-strings.md).

Checks game.exe only: no d2d counterpart can be claimed yet — the function is
unnamed in names.tsv, so this doc names it `label_row_build` for what it does.
Mutants are planted in the model; for case 0 only the mutant's shape drives the
case into that mutant's branch (early return, dw==0 copy arm, the 0x6b selector
gate, class-bound and null-row gates), while the remaining cases stay random
(label-row-build.md).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E4670

TEXT_FOR_ID = 0x524A30            # a text by id (tbl-strings.md); no MPQ reads here
TEXT_FMT = 0x6261D0               # the formatter behind the unit records
CLASS_LOOKUP = 0x645080           # skill_charclass in names.tsv: stdcall (id, out)
VSNIP = 0x413A40                   # the vsnprintf_cut wrapper around FUN_00413a00
UTF8_TO_UNITS = 0x526320          # utf8_to_units in names.tsv
WIDE_COPY = 0x5267E0              # wide_copy: ECX dst, EDX src, up to and incl. NUL
WIDE_APPEND = 0x526700            # the append sibling: finds dst's end, appends text

M32 = 0xFFFFFFFF
OUT_SIZE = 0x100                  # the caller-supplied buffer at EDX
GUARD_PAD = 6                     # unit pairs planted past the formatter's count
ROWS_TABLE = 8                    # fake rows behind [0x744304]+0xb98 (FUN_004e6ce0)
CLASS_ROWS = 12                   # class rows planted for the +0xbc8 count gate
SEL_GATE = 0x6B                   # the selector value that opens the class section
LOW_BASE, LOW_SIZE = 0x1000, 0x3000   # where the fake tables live (see Rig.__init__)

# Frame slots relative to EBP from the disassembly: two zeroed 0x100-byte frames,
# the vsnprintf output at -0x44, the stamped ten-word fmt buffer at -0x20 and the
# unit records at the frame bottom (-0x644, from EBP+0xfffff9bc).
SLOT_A = -0x244                   # first STOSD target; wide_copy(B, A)'s source
SLOT_B = -0x144                   # second STOSD target; the append accumulator
SLOT_FMT = -0x20                  # ten SI words stamped per unit before vsnprintf
SLOT_OUT = -0x44                  # the vsnprintf output buffer
SLOT_UNITS = -0x644               # the formatter's record area, at the frame bottom

CID_BASE = 0x2100                 # fake ids read back from class rows (+0x5a)
ENTRY_BASE = 0x3100               # fake ids at FUN_004e6ce0's entry rows (+8)
NOT_FOUND = 0x1506                # what FUN_004e6ce0 answers on a bad row


def u32(x):
    return x & M32


class Tables:
    """The fake record tables behind [0x744304]; the model reads the same object."""

    def __init__(self):
        self.row_cls = list(range(ROWS_TABLE))   # s16 at row +0x194; injective here
        self.class_limit = 9                     # FUN_004e6ce0's limit at +0xb94
        self.cls_count = CLASS_ROWS              # the class gate's count at +0xbc8
        self.zero_row = False                    # plant a zero +0xbc4 base to trip JZ

    def row_entry(self, word):
        """Mirror of FUN_004e6ce0(ECX=word, EDX=0) as it runs natively on the plant.

        The entry pointer never lands on zero (the planted base is non-zero), so the
        u16 read at [entry base + cls*288 + 8] always answers ENTRY_BASE + cls.
        """
        if word >= ROWS_TABLE:
            return NOT_FOUND                      # row index or class outside the plant
        cls = self.row_cls[word]                  # s16 at row +0x194, sign-extended
        if cls < 0 or cls >= self.class_limit:
            return NOT_FOUND
        return ENTRY_BASE + cls


def text_pointers():
    """One distinct fake pointer per possible resolved id; unknown ids share a sentinel."""
    base = 0x5A00_0000
    known = [(0xF9B, 0), (0xFA2, 1), (0xFA3, 2), (0xF9E, 3)]
    known += [(ENTRY_BASE + c, 4 + c) for c in range(ROWS_TABLE)]
    known += [(CID_BASE + c, 20 + c) for c in range(ROWS_TABLE)]
    return {msg_id: base + n * 0x40 for msg_id, n in known}


TEXTS = text_pointers()


def resolve(msg_id):
    """What the string stand-in answers, on both sides."""
    return TEXTS.get(msg_id, 0x5FFF_FFFF)


SHAPE_FOR_MUTATION = {
    "lookup_ids_swapped": "full",
    "loop_bound_off_by_one": "one",
    "append_pair_swapped": "full",
    "gate_107_always": "plain",
    "class_limit_dropped": "class_edge",
    "row_null_check_dropped": "row_zero",
    "units_offset_by_two": "one",
    "final_append_swapped": "one",
}


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.table = Tables()
        self.count = 1          # what the formatter stand-in answers
        self.sel = 0x6A         # the stack selector; 0x6B opens the class section
        self.char_class = 3     # what skill_charclass writes to *out
        self.char_ret = 1       # and its answer for T375's truthiness test
        self.units = []         # (word u16, dword u32) pairs


def make_case(rng, shape=None):
    if shape is None:
        shape = rng.choice(["early", "plain", "one", "full", "class_edge", "row_zero"])
    case = Case()
    case.count = {"early": -2, "plain": rng.randrange(1, 4), "one": 1,
                  "full": rng.randrange(2, 4), "class_edge": 1, "row_zero": 1}[shape]
    if shape in ("full", "class_edge", "row_zero"):
        case.sel = SEL_GATE
    case.char_class = 8 if shape == "class_edge" else rng.randrange(0, ROWS_TABLE)
    if shape == "row_zero":
        case.table.zero_row = True                # a +0xbc4 of zero trips the JZ at 0x4e483f
        case.char_class = 0                       # and v must stay there or game.exe faults
    n = max(case.count, GUARD_PAD)
    case.units = [(rng.randrange(0, ROWS_TABLE), rng.choice([rng.randrange(1, 0x8000), 0]))
                  for _ in range(n)]
    return case


class Model:
    """FUN_004e4670's own logic; each branch below cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        t = case.table

        def sref(msg_id):
            return f"{resolve(msg_id):#x}"           # the fake text pointer as the rig labels it

        tr = []
        ids = [0xF9E, 0xFA2, 0xFA3, 0xF9B]
        if m == "lookup_ids_swapped":               # slots -0x8 and -0x34 trade values
            ids[1], ids[2] = ids[2], ids[1]
        for msg_id in ids:                           # 0x4e469a..0x4e46c9
            tr.append(("id", f"{msg_id:#x}"))
        n = case.count
        tr.append(("fmt", "obj", f"{case.sel:#x}", "units", 0x80))   # 0x4e46ce..0x4e46e2
        if n <= 0:                                   # CMP EAX,ESI / JLE at 0x4e46f0
            return tr                               # the epilogue appends nothing here
        limit = n + 1 if m == "loop_bound_off_by_one" else n
        for i in range(limit):                       # loop head 0x4e4700, tail 0x4e4873
            word, dword = case.units[i]
            if m == "units_offset_by_two":           # the pair is consumed misaligned
                word = (word + ROWS_TABLE // 2) % ROWS_TABLE
            v_entry = t.row_entry(word)              # FUN_004e6ce0 runs natively, same plant
            tr.append(("id", f"{v_entry:#x}"))       # 0x4e4729
            # ECX at the vsnprintf_cut call is dead: FUN_00413a40 overwrites it from its
            # own frame (0x413a43) before reading anything. Recorded for wiring fidelity.
            tr.append(("vsnp", f"{v_entry:#x}", "out", 0xA, f"{0x6D6454:#x}", dword))
            tr.append(("u2u", "fmt", "out", 9))      # 0x4e476d..0x4e4775
            if dword > 0:                            # CMP EDI,ESI / JLE at 0x4e477a
                tr.append(("wcopy", "A", sref(0xFA2)))   # the -0x34 slot's text
                tr.append(("app", "A", "fmt"))               # 0x4e478f..0x4e4795
            else:
                tr.append(("wcopy", "A", "fmt"))             # 0x4e479c..0x4e479f
            tr.append(("wcopy", "B", "A"))                     # 0x4e47a4..0x4e47b0
            pair = [sref(0xF9B), sref(0xFA3)]                 # -0x2c then -0x38
            if m == "append_pair_swapped":
                pair[0], pair[1] = pair[1], pair[0]
            for ptr in pair + [sref(0xF9B), sref(v_entry)]:
                tr.append(("app", "B", ptr))        # 0x4e47c0..0x4e47e9, f9b twice
            fails = False                            # any class-gate miss leaves via 0x4e4888
            if case.sel == SEL_GATE or m == "gate_107_always":   # CMP [EBP+0x10],0x6b
                tr.append(("app", "B", sref(0xF9B)))          # 0x4e47f4..0x4e47fc
                tr.append(("cls", word & 0xFFFF))                 # skill id = the unit word
                v = case.char_class
                first = t.cls_count if m == "class_limit_dropped" else 7   # JGE at 0x4e4823
                if not (case.char_ret and 0 <= v < first) or v >= t.cls_count:
                    fails = True                        # TEST / JL / CMP / JGE out to 0x4e4888
                elif t.zero_row and m != "row_null_check_dropped":
                    fails = True                        # the row JZ at 0x4e483f
                else:
                    cid = CID_BASE + v                 # the u16 read at [row+0x5a]
                    tr.append(("id", f"{cid:#x}"))     # 0x4e4841..0x4e4845
                    tr.append(("app", "B", sref(cid)))  # 0x4e484c..0x4e4852
            if m == "final_append_swapped":          # dst and src trade places on both tails
                fails_tail = ("app", "B", "outbuf")
            else:
                fails_tail = ("app", "outbuf", "B")    # 0x4e4865..0x4e486e, or via 0x4e4896
            tr.append(("app", "B", sref(0xF9E)))      # the tail runs on every iteration:
            tr.append(fails_tail)                     # 0x4e4857.. and its copy at 0x4e4888
            if fails:                                 # 0x4e4888's copy ends in RET; the
                break                                  # remaining units are dropped
        return tr


class Rig:
    """Runs one case on game.exe with the string, formatter and text copiers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.out = self.machine.alloc(OUT_SIZE)
        self.obj = self.machine.alloc(0x40)
        # The fake tables live below 0x10000: T375 leaves the pointer they are at in
        # ECX/EAX residuals that reach the hooked lookups (movsx/lea chains, CMP EAX,
        # [ECX+0xbc8]), and a high address would leak its upper half into the recorded
        # ids. The row table can stay anywhere; only the three below are observable.
        self.mu.mem_map(LOW_BASE, LOW_SIZE, 7)
        self.struct_addr = LOW_BASE                   # [0x1000, 0x2000)
        self.entry_addr = LOW_BASE + 0x1000           # class rows of FUN_004e6ce0
        self.cls_rows_addr = LOW_BASE + 0x2000        # the gate table behind +0xbc4
        self.rows_addr = self.machine.alloc(ROWS_TABLE * 0x23C)
        for hook, handler in ((TEXT_FOR_ID, self.on_text), (TEXT_FMT, self.on_fmt),
                              (VSNIP, self.on_vsnip), (UTF8_TO_UNITS, self.on_u2u),
                              (WIDE_COPY, self.on_wide_copy), (WIDE_APPEND, self.on_append),
                              (CLASS_LOOKUP, self.on_class)):
            self.machine.hook(hook, handler, 0)
        self.case = None
        self.ebp = None
        self.trace = []

    # --- stand-ins: each records what FUN_004e4670 hands over and answers per case
    def on_text(self, e):
        msg_id = self.mu.reg_read(UC_X86_REG_ECX)
        self.ebp = self.capture(e)
        self.trace.append(("id", f"{msg_id:#x}"))
        return resolve(msg_id)

    def on_fmt(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        a1 = self.machine.r32(sp + 4)                # obj; sel is pushed next
        sel = self.machine.r32(sp + 8)
        units = self.machine.r32(sp + 12)
        cap = self.machine.r32(sp + 16)
        self.ebp = self.capture(e)
        pairs = [struct.pack("<II", word, dword) for word, dword in self.case.units]
        self.mu.mem_write(units, b"".join(pairs))       # u16 at +0, dword at +4 per slot
        self.trace.append(("fmt", self.label(a1), f"{sel:#x}", self.label(units), cap))
        return self.case.count

    def on_vsnip(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        dst = self.machine.r32(sp + 4)               # the output at -0x44
        size = self.machine.r32(sp + 8)
        magic = self.machine.r32(sp + 12)
        arg = self.machine.r32(sp + 16)              # the unit's dword, formatted as-is
        self.ebp = self.capture(e)
        self.trace.append(("vsnp", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(dst), size, f"{magic:#x}", arg))

    def on_u2u(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        self.ebp = self.capture(e)
        self.trace.append(("u2u", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX)), self.machine.r32(sp + 4)))

    def on_wide_copy(self, e):
        self.ebp = self.capture(e)
        self.trace.append(("wcopy", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))

    def on_append(self, e):
        self.ebp = self.capture(e)
        self.trace.append(("app", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))

    def on_class(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        skill_id = self.machine.r32(sp + 4)
        out = self.machine.r32(sp + 8)
        self.ebp = self.capture(e)
        self.trace.append(("cls", skill_id & 0xFFFF))    # *out gets the class widened
        self.machine.w32(out, self.case.char_class)      # into T375's slot at -0xc
        return self.case.char_ret

    def capture(self, e):
        return self.mu.reg_read(UC_X86_REG_EBP)

    # --- plumbing
    def label(self, addr):
        """Frame slots become names; the planted buffers stay recognisable."""
        if self.ebp is not None:
            for name, off in (("A", SLOT_A), ("B", SLOT_B), ("fmt", SLOT_FMT),
                              ("out", SLOT_OUT), ("units", SLOT_UNITS)):
                if addr == self.ebp + off:
                    return name
        if addr == self.obj:
            return "obj"
        if self.out <= addr < self.out + OUT_SIZE:
            return "outbuf"
        return f"{addr:#x}"

    def plant(self):
        """Writes the fake record tables so T375 and FUN_004e6ce0 read them natively."""
        t = self.case.table
        s = self.struct_addr

        def w16(a, v):
            self.mu.mem_write(a, struct.pack("<H", v))

        self.machine.w32(0x744304, s)                   # the .data pointer itself
        self.machine.w32(s + 0xB8C, self.entry_addr)    # entry rows for FUN_004e6ce0
        self.machine.w32(s + 0xB94, t.class_limit)      # its class limit
        self.machine.w32(s + 0xB98, self.rows_addr)     # row table base
        self.machine.w32(s + 0xBA0, ROWS_TABLE)         # row count
        # A planted zero row base makes T375's JZ at 0x4e483f fire; otherwise the
        # class rows answer CID_BASE + v from their +0x5a word.
        self.machine.w32(s + 0xBC4, 0 if t.zero_row else self.cls_rows_addr)
        self.machine.w32(s + 0xBC8, t.cls_count)
        for i in range(ROWS_TABLE):                     # s16 class at row +0x194
            w16(self.rows_addr + i * 0x23C + 0x194, t.row_cls[i] & 0xFFFF)
        for c in range(t.class_limit):                  # u16 id at [entry + cls*288 + 8]
            w16(self.entry_addr + c * 9 * 32 + 8, ENTRY_BASE + c)
        for v in range(CLASS_ROWS):                     # class-row answer ids at +0x5a
            w16(self.cls_rows_addr + v * 0xC4 + 0x5A, CID_BASE + v)

    def run(self, case):
        self.case = case
        self.trace = []
        self.ebp = None
        self.plant()
        self.mu.mem_write(self.out, bytes([0xCD]) * OUT_SIZE)   # the stand-ins copy nothing
        eax = self.machine.call(FUNC, 0, 0, case.sel, ecx=self.obj, edx=self.out, limit=4_000_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"count {case.count}: did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        if mu.mem_read(self.out, OUT_SIZE) != bytes([0xCD]) * OUT_SIZE:
            raise CaseFailure("the stand-ins copy nothing; the output buffer changed")
        return list(self.trace), eax


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got, _ = rig.run(case)
    want = Model(mutation).expected(case)
    if got != want:
        raise CaseFailure(f"count {case.count} sel {case.sel:#x}: trace mismatch\n  got  {got}\n  want {want}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261211)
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

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    shapes = ["early", "plain", "one", "full", "class_edge", "row_zero"]

    made = 0
    while made < args.count:                          # every arm appears at least once
        if made < len(shapes):
            case = make_case(rng, shape=shapes[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} label_row_build")

    if args.mutation_check:
        mutants = [
            ("swaps two of the four up-front string slots", "lookup_ids_swapped"),
            ("walks one unit past the formatter's count", "loop_bound_off_by_one"),
            ("appends the fa3 and f9b texts in the wrong order", "append_pair_swapped"),
            ("runs the 0x6b selector gate unconditionally", "gate_107_always"),
            ("drops the upper bound on the skill class", "class_limit_dropped"),
            ("skips the zero-row test before a class id read", "row_null_check_dropped"),
            ("consumes each unit record misaligned by two bytes", "units_offset_by_two"),
            ("swaps the final append's destination and source", "final_append_swapped"),
        ]
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR_MUTATION[mutation])   # structural forcing
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()