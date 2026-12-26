#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's monster-target gate, FUN_004814a0.

    cd tools/emu
    .venv/bin/python monster_target_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004814a0

collision.md:620 reads this as the type 1 (monster) arm of the three target-type gates
`FUN_00481600` calls. The disassembly here adds what that paragraph leaves open: the
order and the registers of every call, the jump table's contents, and the four ways
out.

Entry: EAX the resolved target (kept in EDI), ESI the acting player from the caller,
and the queue's action, target type and id on the stack (`[ebp+8]`, `[ebp+0xc]`,
`[ebp+0x10]`). `RET 0xc`.

```asm
004814a7  mov ecx, edi / call 0x464820              ; the target's own question, plain RET
004814ae  test eax, eax / je 0x48152a               ; a zero answer takes the bit gate
004814b2  mov eax, [ebp + 8] / add eax, -5 / cmp eax, 0xd / ja abandon
004814bd  movzx eax, byte ptr [eax + 0x48158c] / jmp dword ptr [eax*4 + 0x481584]
          ; the table's bytes are seven zeros then seven ones: actions 5..0xb left_skill,
          ; 0xc..0x12 right_skill
004814cb  push esi / call 0x620190                  ; d2d_left_skill, RET 4
004814d3  push esi / call 0x6201d0                  ; d2d_right_skill, RET 4
004814d9  test eax, eax / je abandon                ; a null skill record
004814dd  push 0x44f / push 0x6d8e84 / push eax / call 0x643ce0     ; its node id, RET 0xc
004814ed  test eax, eax / jl abandon                ; read signed
004814f1  mov ecx, [0x744304] / cmp eax, [ecx + 0xba0] / jge abandon
004814ff  imul eax, eax, 0x23c / add eax, [ecx + 0xb98]             ; the row
0048150b  test eax, eax / je abandon
0048150f  mov cl, byte ptr [0x6ce268]               ; ECX's low byte only
00481515  test byte ptr [eax + 7], cl / jne gate    ; a clear bit is abandoned
abandon   xor ecx, ecx / call 0x467a70 / EAX = 0
bit gate  test edi, edi / je abandon                ; a null target
          mov edx, [edi + 0xc4] / shr edx, 1 / and edx, 1 / jne gate
gate      mov eax, [ebp + 8] / push ebx / mov ebx, esi / call 0x480c80   ; plain RET
          test eax, eax / je retry                  ; not in position: EAX = 1
          mov eax, [ebp + 0xc] / mov ecx, [ebp + 8] / mov ebx, [ebp + 0x10]
          push eax / push ecx / mov eax, esi / call 0x4812e0 (RET 8) / EAX = 0
```

Two registers are worth pinning because nothing writes them in between. ECX arrives as
the target and reaches `FUN_00480c80` unchanged on the bit-gate path; on the Skills.txt
path it holds `PTR_DAT_00744304` with only its low byte replaced by `DAT_006ce268`. EDX
is the incoming value on one path and `(target + 0xc4) >> 1 & 1` on the other. The
engage is called with EAX the acting player, EBX the queued id and the action then the
target type on the stack; this gate reads the player from ESI where its sibling
`FUN_004815a0` reads it from `[ebp+8]`, because `FUN_00481600` pushes the queue's unit
for type 2 and its action for type 1 (0x4816d5, 0x4816e9).

Every callee is hooked as a recorder, so the oracle checks the calls they receive with
the registers each one is given, EAX, the `RET 0xc` stack, and ESI, EDI, EBX and EBP
kept — the body restores EBX from its own stack at both exits after the gate.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4814A0

TARGET_QUESTION = 0x464820              # fastcall on the target, plain RET
LEFT_SKILL = 0x620190                   # d2d_left_skill(player), RET 4
RIGHT_SKILL = 0x6201D0                  # d2d_right_skill(player), RET 4
NODE_ID = 0x643CE0                      # (record, file, line) -> a signed short, RET 0xc
ABANDON = 0x467A70                      # fastcall on ECX 0, plain RET
RANGE_TEST = 0x480C80                   # EAX the action, EBX the player, plain RET
ENGAGE = 0x4812E0                       # EAX the player, two stack words, RET 8

SKILLS_TABLE = 0x744304                 # PTR_DAT: +0xb98 the rows, +0xba0 their count
ROWS_POINTER = 0xB98
ROW_COUNT = 0xBA0
ROW_SIZE = 0x23C
ROW_BYTE_OFF = 7                        # the row byte this gate masks
MASK_GLOBAL = 0x6CE268                  # the byte it is masked by
ASSERT_FILE = 0x6D8E84                  # ".\\UNIT\\UnitMode.cpp"
ASSERT_LINE = 0x44F

FLAGS_OFF = 0xC4                        # the target word holding the selectable bit
DECOY_OFF = 0xC0                        # a word below it the gate never reads
UNIT_SIZE = 0x200                       # room enough for +0xc4
SELECTABLE = 1                          # bit 1 of that word
TABLE_SIZE = 0xC00                      # enough for +0xb98 and +0xba0
NEGATIVE_ROWS = 4                       # rows laid out below the array, a negative id reads one
ROW_STEP = 7                            # each row's own byte, so an off-by-one row shows
FLOOR = 0x5A                            # the byte of the memory a null row pointer reads
FLOOR_SIZE = 0x4000

PLAYER_IN, TARGET_IN = 0x900, 0x800
ACTION_IN, KIND_IN, ID_IN = 6, 1, 0x21
SKILL_IN = 0x700
EBX_IN, EDI_IN, EBP_IN = 0x61626364, 0x71727374, 0x41424344

ACTION_LOW, ACTION_HIGH = 5, 0x12       # the switch's own bounds
LEFT_LAST = 0xb                         # the table's byte index: seven zeros, then sevens
STACK_ARGS = 3
CALL_LIMIT = 4000

ANSWER_QUESTION = 0x6000_0000           # one answer per callee, so the log says who ran
ANSWER_SKILL = 0x6100_0000               # a skill getter answers its record, or zero for none
ANSWER_ABANDON = 0x6300_0000
ANSWER_RANGE = 0x6400_0000
ANSWER_ENGAGE = 0x6500_0000

CLAIMS = (
    "target_question_skipped",           # the test at 0x4814ae dropped
    "bit_gate_skipped",                  # the selectable bit not read on that path
    "selectable_bit_read_at_zero",       # bit 0 instead of bit 1
    "action_range_starts_one_late",      # 6..0x12 instead of 5..0x12
    "action_range_ends_early",           # 5..0x11 instead of 5..0x12
    "skill_arms_swapped",                # the table's zeros and ones exchanged
    "null_skill_record_goes_on",         # the test at 0x4814d9 dropped
    "node_id_check_is_unsigned",         # jl taken as unsigned
    "row_count_bound_is_inclusive",      # the last slot let through
    "row_stride_is_a_word_off",          # 0x238 instead of 0x23c
    "row_pointer_not_checked",           # the test at 0x48150b dropped
    "row_byte_read_one_below",           # [row + 6] instead of [row + 7]
    "mask_test_inverted",                # jne taken as je
    "mask_is_always_the_whole_byte",     # DAT_006ce268 ignored
    "ecx_mask_byte_not_written",         # the Skills path keeps the table pointer's low byte
    "ebx_is_not_the_player_at_the_range_gate",  # the mov ebx, esi dropped
    "not_in_position_goes_on",           # the test at 0x481556 dropped
    "engage_words_swapped",              # action and target type exchanged
)


class CaseFailure(Exception):
    pass


def w8(machine, address, value):
    machine.mu.mem_write(address, struct.pack("<B", value & 0xFF))


def skill_reply(case):
    """What a skill getter answers: the case's record, or a null one."""
    return (ANSWER_SKILL | case["skill_answer"]) if case["skill_answer"] else 0


def signed32(value):
    """A word as the game reads it: `jl` and `imul` see a signed number."""
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def row_byte(case, index):
    """The +7 byte one laid-out Skills.txt row carries: distinct per row."""
    if not -NEGATIVE_ROWS <= index <= case["row_count"]:
        return 0
    return (case["row_byte"] + index * ROW_STEP) & 0xFF


def byte_at(case, address):
    """The byte of the fake table one address holds.

    `build` writes a byte per row and zeroes the rest of its block, so every address the
    gate can reach is predictable here: an in-range row's own byte at +7, the byte below
    it for that one claim, and zero anywhere else in the block. A null row pointer reads
    the floor instead.
    """
    if not case["rows"]:
        return FLOOR
    offset = (address - case["rows"]) & 0xFFFFFFFF
    if offset >= 0x8000_0000:
        offset -= 0x1_0000_0000
    index, rest = divmod(offset, ROW_SIZE)
    byte = row_byte(case, index)
    return byte ^ 0xFF if rest == ROW_BYTE_OFF - 1 else (byte if rest == ROW_BYTE_OFF else 0)


def model(case, claim=None):
    """The recorded calls and the answer this case must give."""
    log = []

    def note(name, args, answer):
        """One call with its arguments as words; the answer is what the callee left in EAX."""
        value = answer & 0xFFFFFFFF
        log.append((name,) + tuple(word & 0xFFFFFFFF for word in args) + (value,))
        return value

    target = case["target"] & 0xFFFFFFFF
    player = case["player"] & 0xFFFFFFFF
    action = case["action"] & 0xFFFFFFFF
    identifier = case["id"] & 0xFFFFFFFF
    kind = case["kind"] & 0xFFFFFFFF
    flags = case["flags"] & 0xFFFFFFFF

    def abandon():
        """The exit that drops the target: ECX zeroed, then FUN_00467a70, answer 0."""
        note("abandon", (0, player, target), ANSWER_ABANDON)
        return log, 0

    # The target's own question. A zero answer goes to the selectable-bit gate; a nonzero
    # one switches on the action instead.
    note("question", (target,), ANSWER_QUESTION if case["question"] else 0)
    skill_path = bool(case["question"]) or claim == "target_question_skipped"

    if skill_path:
        low, high = ACTION_LOW + (claim == "action_range_starts_one_late"), ACTION_HIGH - (claim == "action_range_ends_early")
        if not low <= case["action"] <= high:
            return abandon()

        left_arm = ACTION_LOW <= case["action"] <= LEFT_LAST
        name = "left_skill" if left_arm != (claim == "skill_arms_swapped") else "right_skill"
        record = note(name, (player,), skill_reply(case))
        if not record and claim != "null_skill_record_goes_on":
            return abandon()

        note("node_id", (record, ASSERT_FILE, ASSERT_LINE), case["node_id"])
        node_id = signed32(case["node_id"])
        if node_id < 0 and claim != "node_id_check_is_unsigned":
            return abandon()
        inside = node_id <= case["row_count"] if claim == "row_count_bound_is_inclusive" \
            else node_id < case["row_count"]
        if not inside:
            return abandon()

        stride = ROW_SIZE - 4 if claim == "row_stride_is_a_word_off" else ROW_SIZE
        row = (case["rows"] + node_id * stride) & 0xFFFFFFFF
        if not row and claim != "row_pointer_not_checked":
            return abandon()

        read_at = row + ROW_BYTE_OFF - (claim == "row_byte_read_one_below")
        held = byte_at(case, read_at) & (0xFF if claim == "mask_is_always_the_whole_byte" else case["mask"])
        holds = not held if claim == "mask_test_inverted" else bool(held)
        if not holds:
            return abandon()

        # Nothing writes ECX between the table pointer and this call but `mov cl, DAT`.
        ecx = case["table"] if claim == "ecx_mask_byte_not_written" \
            else (case["table"] & 0xFFFFFF00) | (case["mask"] & 0xFF)
    else:
        if not target:
            return abandon()
        bit = flags & 1 if claim == "selectable_bit_read_at_zero" else (flags >> SELECTABLE) & 1
        if not bit and claim != "bit_gate_skipped":
            return abandon()
        ecx = target

    edx_in = case["edx_in"] if skill_path else (flags >> SELECTABLE) & 1
    ebx = case["ebx_in"] if claim == "ebx_is_not_the_player_at_the_range_gate" else player
    note("range", (action, ecx, edx_in, ebx, player, target), ANSWER_RANGE if case["in_position"] else 0)

    if not case["in_position"] and claim != "not_in_position_goes_on":
        return log, 1

    words = (kind, action) if claim == "engage_words_swapped" else (action, kind)
    note("engage", (player, identifier) + words, ANSWER_ENGAGE)
    return log, 0


class World:
    """One case's fake Skills.txt table and mask global, with every callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.mark = emu.HEAP + 0x10_0000          # room below the array for a negative id
        self.calls = []
        self.case = None
        machine.mu.mem_map(0, FLOOR_SIZE)         # what a null row pointer reads
        machine.mu.mem_write(0, bytes([FLOOR]) * FLOOR_SIZE)
        machine.hook(TARGET_QUESTION, self.on_question, 0)
        machine.hook(LEFT_SKILL, self.on_skill("left_skill"), 1)
        machine.hook(RIGHT_SKILL, self.on_skill("right_skill"), 1)
        machine.hook(NODE_ID, self.on_node_id, 3)
        machine.hook(ABANDON, self.on_abandon, 0)
        machine.hook(RANGE_TEST, self.on_range, 0)
        machine.hook(ENGAGE, self.on_engage, 2)

    def build(self, case):
        """Lay the table out at an address the model can predict."""
        self.case = case
        machine = self.machine
        machine.brk = self.mark
        target = machine.alloc(UNIT_SIZE) if case["target"] else 0
        if target:
            machine.w32(target + FLAGS_OFF, case["flags"])
            machine.w32(target + DECOY_OFF, (case["flags"] ^ 0xFFFF) & 0xFFFFFFFF)
        case["target"] = target
        table = machine.alloc(TABLE_SIZE)
        block = machine.alloc((NEGATIVE_ROWS + case["row_count"] + 1) * ROW_SIZE)
        rows = block + NEGATIVE_ROWS * ROW_SIZE
        for index in range(-NEGATIVE_ROWS, case["row_count"] + 1):
            byte = row_byte(case, index)
            w8(machine, rows + index * ROW_SIZE + ROW_BYTE_OFF, byte)
            w8(machine, rows + index * ROW_SIZE + ROW_BYTE_OFF - 1, byte ^ 0xFF)
        machine.w32(SKILLS_TABLE, table)
        machine.w32(table + ROWS_POINTER, rows if case["rows"] else 0)
        machine.w32(table + ROW_COUNT, case["row_count"])
        w8(machine, MASK_GLOBAL, case["mask"])
        # The gate reads the table pointer back out of the global, so the model needs it.
        case["table"], case["rows"] = table, rows if case["rows"] else 0

    def note(self, name, args, answer):
        """Record one call with its arguments and answer as words; the answer is EAX."""
        value = answer & 0xFFFFFFFF
        self.calls.append((name,) + tuple(word & 0xFFFFFFFF for word in args) + (value,))
        return value

    def on_question(self, callee):
        """The target's own question takes it in ECX."""
        return self.note("question", (callee.mu.reg_read(UC_X86_REG_ECX),),
                         ANSWER_QUESTION if self.case["question"] else 0)

    def on_skill(self, name):
        """A skill getter takes the player in its one stack word."""
        def handler(callee):
            return self.note(name, (callee.arg(0),), skill_reply(self.case))
        return handler

    def on_node_id(self, callee):
        """The node id is asked for with the record, the file string and the line."""
        return self.note("node_id", (callee.arg(0), callee.arg(1), callee.arg(2)), self.case["node_id"])

    def on_abandon(self, callee):
        """Abandon runs with ECX zeroed and both units still in their registers."""
        return self.note("abandon", (callee.mu.reg_read(UC_X86_REG_ECX),
                                     callee.mu.reg_read(UC_X86_REG_ESI),
                                     callee.mu.reg_read(UC_X86_REG_EDI)), ANSWER_ABANDON)

    def on_range(self, callee):
        """The range test is given the action in EAX and four registers."""
        return self.note("range", tuple(callee.mu.reg_read(register) for register in
                                        (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                                         UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
                         ANSWER_RANGE if self.case["in_position"] else 0)

    def on_engage(self, callee):
        """The engage takes the player in EAX, the id in EBX and two stack words."""
        return self.note("engage", (callee.mu.reg_read(UC_X86_REG_EAX),
                                    callee.mu.reg_read(UC_X86_REG_EBX), callee.arg(0), callee.arg(1)),
                         ANSWER_ENGAGE)


def describe(case):
    """A line saying which case failed."""
    return (f"question {case['question']}, action {case['action']}, flags {case['flags']:#x}, "
            f"id {case['node_id']}, rows {case['row_count']}, in position {case['in_position']}")


def make(**overrides):
    """One case over the shared shape."""
    case = {"question": 1, "player": PLAYER_IN, "target": TARGET_IN, "action": ACTION_IN,
            "kind": KIND_IN, "id": ID_IN, "flags": 0x2, "edx_in": 0x5150, "ebx_in": EBX_IN,
            "row_byte": 0x80, "mask": 0xFF, "row_count": 4, "rows": 1, "node_id": 2,
            "skill_answer": SKILL_IN, "in_position": 1}
    case.update(overrides)
    case["target"] = 1 if case["target"] else 0       # build turns it into a real block
    if not case["rows"] and case["node_id"] < 0:
        case["node_id"] = 0                  # a negative index off the end of the floor faults
    return case


def fixed_cases():
    """Both answers of the question, each arm of the switch and every gate on the way."""
    return [
        ("monster engages", make()),
        ("left skill arm", make(action=ACTION_LOW)),
        ("right skill arm", make(action=ACTION_HIGH)),
        ("question answers zero", make(question=0)),
        ("no target at all", make(question=0, target=0)),
        ("the selectable bit is clear", make(question=0, flags=0x4)),
        ("only bit 0 of the flags word", make(question=0, flags=0x1)),
        ("below the switch", make(action=ACTION_LOW - 1)),
        ("past the switch", make(action=ACTION_HIGH + 1)),
        ("no skill record", make(skill_answer=0)),
        ("a negative node id", make(node_id=-1)),
        ("the id past the row count", make(node_id=4, row_count=4)),
        ("the last slot of the table", make(node_id=3, row_count=4)),
        ("no rows at all", make(node_id=0, rows=0)),
        ("a clear mask bit", make(node_id=0, row_byte=0x7F, mask=0x80)),
        ("an empty row byte", make(node_id=0, row_byte=0, mask=0xFF)),
        ("the mask's own bit set", make(node_id=0, row_byte=0x80, mask=0x80)),
        ("not in position", make(in_position=0)),
    ]


def random_cases(rng, count):
    """Random questions, actions and gates, with rows that differ from each other."""
    cases = []
    for number in range(count):
        row_count = rng.randrange(0, 6)
        case = make(question=rng.choice([1, 1, 0]),
                           player=rng.choice([PLAYER_IN, rng.randrange(0x4000)]),
                           target=rng.choice([TARGET_IN, rng.randrange(0x4000), 0]),
                           action=rng.randrange(0, 24),
                           kind=rng.choice([KIND_IN, 0, 5]),
                           id=rng.randrange(0x100),
                           flags=rng.choice([0x2, 0x4, 0x1, rng.randrange(0x1_0000)]),
                           edx_in=rng.randrange(0x1_0000),
                           row_byte=rng.choice([0x80, 0x7F, 0, rng.randrange(0x100)]),
                           row_count=row_count,
                           rows=rng.choice([1, 1, 0]),
                           node_id=rng.choice([rng.randrange(-2, row_count + 2), -1, 0, 3]),
                           skill_answer=rng.choice([SKILL_IN, 0, rng.randrange(0x4000)]),
                           in_position=rng.choice([1, 1, 0]))
        cases.append((f"random {number}", case))
    return cases


def entry_stack():
    """The ESP the callee starts with: its magic return address and three stack words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.calls.clear()
    world.build(case)
    entry = entry_stack()
    calls, want_answer = model(case, claim)
    answer = machine.call(ADDR, case["action"], case["kind"], case["id"], limit=CALL_LIMIT,
                          ecx=0, edx=case["edx_in"], regs={"eax": case["target"], "esi": case["player"],
                                                           "edi": EDI_IN, "ebx": case["ebx_in"],
                                                           "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        for index, (got, want) in enumerate(zip(world.calls, calls)):
            if got != want:
                diffs.append(f"call {index} {got} wants {want}")
                break
        else:
            diffs.append(f"{len(world.calls)} calls recorded, the model wants {len(calls)}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != entry + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {entry + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_ESI, case["player"]), (UC_X86_REG_EDI, EDI_IN),
                                 (UC_X86_REG_EBX, case["ebx_in"]), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"a register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the monster-target gate of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    fixed = fixed_cases()
    cases = fixed + random_cases(random.Random(args.seed), max(0, args.count - len(fixed)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004814a0 monster_target_gate")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = f"case {number} {name}: {err}"
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004814a0.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()