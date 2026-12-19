# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_damage_apply against game.exe (FUN_005c7c20).

    cd tools/emu && .venv/bin/python skill_damage_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005c7c20

FUN_005c7c20 builds one 0x70-byte hit record and applies it to a target (the
family around it in names.tsv: damage_len_by_etype FUN_0056c840, skill_calc_at
FUN_00646ca0). Inputs: EAX a skill id, ECX the skill row block, ESI a unit that
travels as the last EDX of several calls, and four stack words (a first pointer,
the target, a length, a fourth word) with `RET 0x10`.

- The CRT zero-fill FUN_00681ef0 clears the record; a length below 10 (signed)
  becomes 10 on the stack before anything reads it.
- FUN_0056e680 rolls the physical part with six stack words and two register
  arguments, and leaves a flags word at record +4 whose bit 0 is the hit.
- On a hit: record +0 OR= row[+0x130], row[+0x134] copies to record +0x60 when
  non-zero, skill_calc_at runs on row[+0x138] and its answer lands at record
  +0xc, then FUN_0056e0c0 runs.
- Then damage_len_by_etype on the (clamped) length, the target take-blast
  FUN_0057dbf0(target, &record, 0x80) with the first pointer in ECX and the unit
  in EDX, and FUN_0057d4f0(target, 0) with that first pointer in ECX and the
  unit in EDX. Nothing writes anywhere else; EAX leaves with the last call's
  answer.

The only caller measured (XrefsTo, 2026-12-18) is FUN_005c8ad0 at 0x5c8ba1,
which first resolves a skill row through [[0x744304]+0xb98] + id * 0x23c and
passes the target from FUN_00553540. Callee cleanup counts re-measured on the
same date: ROLL ret 0x18, skill_calc_at ret 0x10, FUN_0056e0c0 and
damage_len_by_etype ret 8, take-blast ret 0xc, FUN_0057d4f0 ret 8, the zero-fill
ret plain with its three words cleaned by ADD ESP. The name below is the one the
tracing agent chose.

## Oracle

Every callee is replaced: the zero-fill clears what it is asked to and records
its three words; the roll stand-in writes a scripted flags word over record +4,
which is how the hit branch runs at all; skill_calc_at answers a scripted value
the model then expects at record +0xc; the rest record their arguments with the
register inputs each call site leaves behind. The model predicts that event list,
all 28 record words after the call, and EAX before anything runs. Six fixed
cases cover a plain non-hit tail, a full hit with all row fields set, a hit with
a zero +0x134 field, lengths of 3 and -7 clamped up to 10, and a flags word whose
bit 1 alone is set; random cases re-roll the same inputs. Nine planted defects -
`clamp_never_applied`, `hit_test_bit_wrong`, `or_skipped_on_hit`,
`sixty_from_wrong_field`, `calc_result_dropped`, `len_arg_order_swapped`,
`blast_flag_zeroed`, `notify_goes_first` and `unit_register_lost` - each diverge
on a fixed case (the self-check proves it) and are caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C7C20            # skill_damage_apply: four stack words, RET 0x10
MEMSET = 0x681EF0          # the CRT zero-fill; the caller cleans its three words
ROLL = 0x56E680            # physical roll: six stack words, ECX/EDX registers, ret 0x18
CALC_AT = 0x646CA0         # skill_calc_at, four stack words, ret 0x10
ROLL_ADD = 0x56E0C0        # the second roll part: two stack words, ECX register, ret 8
LEN = 0x56C840             # damage_len_by_etype: length and skill id, ECX/EDX registers
BLAST = 0x57DBF0           # the target take-blast: target, &record, 0x80; ret 0xc
NOTIFY = 0x57D4F0          # the post-blast notify: two stack words, ret 8
ROW_SIZE = 0x140           # the row block reaches +0x138
ROW_A_OFF = 0x130          # ORed into record +0 on a hit
ROW_B_OFF = 0x134          # copied to record +0x60 when non-zero
ROW_C_OFF = 0x138          # the calc offset argument
REC_SIZE = 0x70            # the hit record's size
N_MIN = 10                 # the length floor, signed
BLAST_FLAG = 0x80
NOTIF_ANS = 0x4E4F5051     # what the notify stand-in leaves in EAX
LIMIT_INSTR = 20_000

# Where the record lands: machine.call puts four stack words and the harness
# marker below its base, the callee's frame sits under that.
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE_SP - 20                     # the ESP at FUNC entry
REC = ENTRY_SP - 4 - REC_SIZE               # EBP-0x70 of the callee's frame


class CaseFailure(Exception):
    pass


CLAIMS = ("clamp_never_applied", "hit_test_bit_wrong", "or_skipped_on_hit",
          "sixty_from_wrong_field", "calc_result_dropped", "len_arg_order_swapped",
          "blast_flag_zeroed", "notify_goes_first", "unit_register_lost")

ROW_MARKS = (0x5D4C0001, 0x5D4C0002, 0x5D4C0003)   # the three row-field markers
CALC_MARK = 0x5A1CACE0                              # skill_calc_at's scripted answer

# (first pointer a, target b, length n, fourth d, row field values, flags word at +4).
FIXED = [
    ("plain_tail_no_hit",
     dict(a=0xA1A10001, b=0xB2B20002, n=32, d=0xD4D40004, skill=0x5C7C0001,
          unit=0xE5E50008, row_a=ROW_MARKS[0], row_b=ROW_MARKS[1],
          row_c=ROW_MARKS[2], calc=CALC_MARK, flags=0x55AE),
     "a non-hit skips the calc pair yet still applies length and blast"),
    ("hit_full_row_fields",
     dict(a=0xA1A10002, b=0xB2B20003, n=64, d=0xD4D40005, skill=0x5C7C0002,
          unit=0xE5E50009, row_a=ROW_MARKS[1], row_b=ROW_MARKS[2],
          row_c=ROW_MARKS[0], calc=CALC_MARK + 8, flags=0x55AA),
     "a hit ORs the +0x130 field, copies +0x134 and stores the calc answer"),
    ("hit_zero_plus_134",
     dict(a=0xA1A10003, b=0xB2B20004, n=48, d=0xD4D40006, skill=0x5C7C0003,
          unit=0xE5E5000A, row_a=ROW_MARKS[2], row_b=0,
          row_c=ROW_MARKS[1], calc=CALC_MARK + 16, flags=1),
     "a zero +0x134 field leaves record +0x60 alone"),
    ("length_clamped_up",
     dict(a=0xA1A10004, b=0xB2B20005, n=3, d=0xD4D40007, skill=0x5C7C0004,
          unit=0xE5E5000B, row_a=ROW_MARKS[0], row_b=ROW_MARKS[1],
          row_c=ROW_MARKS[2], calc=CALC_MARK + 24, flags=3),
     "a length of 3 becomes 10 for damage_len_by_etype"),
    ("negative_length_clamped",
     dict(a=0xA1A10005, b=0xB2B20006, n=-7, d=0xD4D40008, skill=0x5C7C0005,
          unit=0xE5E5000C, row_a=ROW_MARKS[1], row_b=0,
          row_c=ROW_MARKS[0], calc=CALC_MARK + 32, flags=9),
     "a negative length clamps up like the signed floor does"),
    ("flags_second_bit_only",
     dict(a=0xA1A10006, b=0xB2B20007, n=20, d=0xD4D40009, skill=0x5C7C0006,
          unit=0xE5E5000D, row_a=ROW_MARKS[2], row_b=ROW_MARKS[0],
          row_c=ROW_MARKS[1], calc=CALC_MARK + 40, flags=2),
     "bit 1 alone is not a hit: the plain tail runs"),
]


DUMMY_ROW = 0x30000040          # the self-check's stand-in row address


def plan(spec, claim=None, row=DUMMY_ROW):
    """The faithful transcription of 0x5c7c20..0x5c7d1b over one spec.

    Returns (events, rec_words, answer): events lists each hook call in order,
    rec_words the words the record must hold afterwards (the rest stay zero) and
    the answer is what EAX ends up holding."""
    events = [("memset", REC, 0, REC_SIZE)]
    events.append(("roll", spec["b"], row, spec["skill"], spec["d"], REC, 0,
                   spec["a"], spec["unit"]))
    hit = (spec["flags"] & 2) if claim == "hit_test_bit_wrong" else (spec["flags"] & 1)
    rec_words = {4: spec["flags"]}
    if hit:
        events.append(("calc_at", spec["unit"], spec["row_c"], spec["skill"], spec["d"]))
        events.append(("roll_add", spec["skill"], spec["d"], spec["unit"]))
        rec_words[0] = 0 if claim == "or_skipped_on_hit" else spec["row_a"]
        sixty = spec["row_a"] if claim == "sixty_from_wrong_field" else spec["row_b"]
        if sixty:
            rec_words[0x60] = sixty
        rec_words[0xc] = 0 if claim == "calc_result_dropped" else spec["calc"]
    n = N_MIN if spec["n"] < N_MIN and claim != "clamp_never_applied" else spec["n"]
    swap = claim == "len_arg_order_swapped"
    lost = claim == "unit_register_lost"
    events.append(("len", spec["skill"] if swap else n, n if swap else spec["skill"],
                   0 if lost else spec["unit"], REC))
    blast = ("blast", spec["b"], REC,
             0 if claim == "blast_flag_zeroed" else BLAST_FLAG,
             spec["a"], 0 if lost else spec["unit"])
    notify = ("notify", spec["b"], 0, spec["a"], 0 if lost else spec["unit"])
    events.append(notify if claim == "notify_goes_first" else blast)
    events.append(blast if claim == "notify_goes_first" else notify)
    return events, rec_words, NOTIF_ANS


def _self_check():
    """Each claim must diverge from the baseline plan on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        base = plan(spec)
        for claim in CLAIMS:
            if plan(spec, claim=claim) != base:
                caught.add(claim)
    return caught


def random_case(rng):
    n = rng.choice((-30, -1, 9, 10, 11, 40, 500))
    return dict(a=rng.randrange(1 << 28), b=rng.randrange(1 << 28) | 1,
                n=n, d=rng.randrange(1 << 28), skill=rng.randrange(1 << 20),
                unit=rng.randrange(1 << 28) | 3,
                row_a=rng.choice((0,) + ROW_MARKS), row_b=rng.choice((0,) + ROW_MARKS),
                row_c=ROW_MARKS[2], calc=rng.randrange(1 << 28),
                flags=rng.choice((0, 1, 2, 3, 9, 0x55AA, 0x55AE)))


def layout(machine, spec):
    """The real row block for one spec, filled at the three offsets the function
    reads; returns its address."""
    row = machine.alloc(ROW_SIZE, zero=False)
    machine.mu.mem_write(row, bytes([0xEE]) * ROW_SIZE)
    machine.w32(row + ROW_A_OFF, spec["row_a"])
    machine.w32(row + ROW_B_OFF, spec["row_b"])
    machine.w32(row + ROW_C_OFF, spec["row_c"])
    return row


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.calc_answer = CALC_MARK
        machine.hook(MEMSET, self.on_memset, 0)
        machine.hook(ROLL, self.on_roll, 6)
        machine.hook(CALC_AT, self.on_calc_at, 4)
        machine.hook(ROLL_ADD, self.on_roll_add, 2)
        machine.hook(LEN, self.on_len, 2)
        machine.hook(BLAST, self.on_blast, 3)
        machine.hook(NOTIFY, self.on_notify, 2)

    def on_memset(self, e):
        # the pushes leave (dst, value, size) with the destination closest in
        dst, value, size = e.arg(0), e.arg(1), e.arg(2)
        self.events.append(("memset", dst, value, size))
        e.mu.mem_write(dst, bytes([value & 0xFF]) * size)
        return 0

    def on_roll(self, e):
        e.w32(e.arg(4) + 4, self.flags_word)     # the hit flag the real roll leaves
        self.events.append(("roll", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                            e.arg(4), e.arg(5), e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return 0x1A2B3B4C

    def on_calc_at(self, e):
        self.events.append(("calc_at", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.calc_answer

    def on_roll_add(self, e):
        self.events.append(("roll_add", e.arg(0), e.arg(1), e.mu.reg_read(UC_X86_REG_ECX)))
        return 0x2B3C4D5E

    def on_len(self, e):
        self.events.append(("len", e.arg(0), e.arg(1), e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return 7

    def on_blast(self, e):
        self.events.append(("blast", e.arg(0), e.arg(1), e.arg(2),
                            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0), e.arg(1), e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return NOTIF_ANS


def check(machine, recorder, spec, claim=None):
    row = layout(machine, spec)
    want_events, rec_words, answer = plan(spec, claim=claim, row=row)

    recorder.events.clear()
    recorder.flags_word = spec["flags"]
    recorder.calc_answer = spec["calc"]
    machine.call(FUNC, spec["a"], spec["b"], spec["n"], spec["d"],
                 ecx=row, regs={"eax": spec["skill"], "esi": spec["unit"]},
                 limit=LIMIT_INSTR)

    diffs = []
    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    for offset in range(0, REC_SIZE, 4):
        want = rec_words.get(offset, 0)
        after = machine.r32(REC + offset)
        if after != want:
            diffs.append(f"record word +{offset:#x}: got {after:#010x}, want {want:#010x}")

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if got_eax != answer:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {answer:#010x}")
    base_sp = BASE_SP
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != base_sp:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {base_sp:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, claim=claim)
    except (CaseFailure, SystemExit) as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x5C7C20)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = (f"random a={spec['a']:#x} n={spec['n']} flags={spec['flags']:#x} "
                         f"row=({spec['row_a']:#x},{spec['row_b']:#x})")
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} skill_damage_apply")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()