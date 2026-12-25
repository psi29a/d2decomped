#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0056f115: the plain attack's hit record when its unit wields no bow or crossbow.

    cd tools/emu && .venv/bin/python attack_melee_record.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0056f115..0x0056f1ea, measured 2026-12-23). The block has no prologue: `XrefsTo`
lists one site into it, the conditional jump at 0x0056f0af of FUN_0056f070, so EBP is that caller's
frame pointer, its second stack argument is read from [EBP + 0xc] and the 0x70 bytes that caller
reserved below EBP hold this block's record buffer. ESI and EDI come from the same caller: the
unit in EDX (the one whose flags took `|= 0x40`) and the one in ECX.

- `FUN_00553540` runs with no argument word pushed: it reads this block's pushed EDI and ESI as its
  own [EBP + 0x8] and [EBP + 0xc], and pops both with its `RET 8`. A zero answer returns at once,
  leaving that answer in EAX.
- Otherwise the buffer is cleared (`FUN_00681ef0`, plain RET, the site dropping its three words), a
  stat word is read through `FUN_00625480` with ECX the unit in ESI and four words pushed where that
  callee pops three, and that answer with the getter's go into `FUN_0057ec10`, which pops one word
  more than its site pushes. Bit 1 of the buffer's first dword is set and `FUN_0057ec10`'s answer
  lands in the word at its +4. Then `FUN_005d3ac0(ESI, &buffer)`, `FUN_0057b7d0` with ECX/EDX the
  two units and the stack (hit, &buffer, 0, 0x80), `FUN_005d3ba0(ESI, &buffer)` and `FUN_0057dbf0`
  the same way but with the stack (hit, &buffer, 0x80).
- `FUN_0063a7b0(unit, 0x26)` picks the way out: a nonzero answer calls `FUN_0056c2d0` with this
  block's second stack argument and leaves its answer in EAX; a zero one looks a record up with
  `FUN_0057d690(unit, hit)` — that answer only decides whether `FUN_005d5220(hit)` runs — then
  resolves with `FUN_0057d4f0(hit, 0)`, the zero record included, and returns 1.

Every callee is hooked with this case's answers; the clear hook zeroes for real so the buffer can
be predicted. The claim: which gates stop it, the order of every call and its arguments, what the
two writes leave in the buffer, EAX at each exit and the caller's frame pointer coming back.

# gaps-runs: 0056f115
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EDX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0056F115

TARGET_GETTER = 0x00553540                 # RET 8: reads the caller's pushed EDI and ESI
MEMSET = 0x00681EF0                        # plain RET; its caller drops the three words
STAT_READ = 0x00625480                     # RET 0xc, one word fewer than the site pushes
BUILD_HIT = 0x0057EC10                     # RET 0xc, one word more than the site pushes
CHARGES_BEFORE = 0x005D3AC0                # plain RET; ECX the unit, EDX the buffer
ROLL_HIT = 0x0057B7D0                      # RET 0x10
CHARGES_AFTER = 0x005D3BA0                 # plain RET; ECX the unit, EDX the buffer
APPLY_HIT = 0x0057DBF0                     # RET 0xc
STATE_TEST = 0x0063A7B0                    # RET 8
TARGET_FLAG = 0x0056C2D0                   # RET 4
RECORD_READ = 0x0057D690                   # plain RET; ECX the attacker, EDX the target
FINISH_RELEASE = 0x005D5220                # RET 4
RESOLVE_HIT = 0x0057D4F0                   # RET 8

BUFFER_SIZE = 0x70
STAT_ID = 0x145
STATE_ID = 0x26
BUFFER_BIT = 0x2
ROLL_LIMIT = 0x80
CALL_LIMIT = 50000

CLAIMS = (
    "target_null_gate_ignored",
    "buffer_not_cleared",
    "buffer_clear_size_wrong",
    "stat_id_is_the_state_test",
    "build_arguments_swapped",
    "buffer_bit_not_set",
    "buffer_word_not_written",
    "charges_before_skipped",
    "roll_hit_limit_zero",
    "apply_hit_arguments_swapped",
    "state_test_id_zeroed",
    "target_flag_branch_inverted",
    "record_read_arguments_swapped",
    "finish_release_needs_no_record",
    "resolve_hit_second_argument_one",
)


class CaseFailure(Exception):
    pass


def model(case, claim=None):
    """The call log, the record buffer's words and EAX at the exit."""
    log = []

    def ask(name, args, answer):
        """Record one call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        log.append(entry)
        return entry[-1]

    clear_size = BUFFER_SIZE if claim != "buffer_clear_size_wrong" else 0x40
    hit = ask("target", (case["attacker"], case["target"]), case["target_answer"])   # EBX from here on
    if not hit and claim != "target_null_gate_ignored":
        return log, [0] * (BUFFER_SIZE // 4), hit

    if claim != "buffer_not_cleared":
        ask("clear", (case["buffer"], 0, clear_size), case["memset_answer"])
    stat_id = STATE_ID if claim == "stat_id_is_the_state_test" else STAT_ID
    stat = ask("stat", (case["target"], stat_id, 0, 0), case["stat_answer"])
    build_args = (hit, stat) if claim != "build_arguments_swapped" else (stat, hit)
    build = ask("build", build_args, case["build_answer"])

    if claim != "charges_before_skipped":
        ask("charges_before", (case["target"], case["buffer"]), case["charges_before_answer"])
    roll_limit = ROLL_LIMIT if claim != "roll_hit_limit_zero" else 0
    ask("roll", (hit, case["buffer"], 0, roll_limit), case["roll_answer"])
    ask("charges_after", (case["target"], case["buffer"]), case["charges_after_answer"])
    apply_args = (hit, case["buffer"], ROLL_LIMIT)
    if claim == "apply_hit_arguments_swapped":
        apply_args = (hit, ROLL_LIMIT, case["buffer"])
    ask("apply", apply_args, case["apply_answer"])

    words = [0] * (BUFFER_SIZE // 4)
    if claim != "buffer_bit_not_set":
        words[0] |= BUFFER_BIT
    if claim != "buffer_word_not_written":
        words[1] = build & 0xFFFF

    state_id = 0 if claim == "state_test_id_zeroed" else STATE_ID
    asked = ask("state_test", (case["target"], state_id), case["state_answer"])
    takes_the_flag = bool(asked) != (claim == "target_flag_branch_inverted")
    if takes_the_flag:
        flag_args = (case["attacker"], case["target"], case["argument_b"])
        return log, words, ask("target_flag", flag_args, case["flag_answer"])

    record_args = (case["target"], hit)                   # ECX the unit in ESI, EDX the pointer in EBX
    if claim == "record_read_arguments_swapped":
        record_args = (hit, case["target"])
    record = ask("record", record_args, case["record_answer"])
    if record or claim == "finish_release_needs_no_record":
        ask("finish_release", (record,), case["finish_answer"])
    resolve_word = 0 if claim != "resolve_hit_second_argument_one" else 1
    ask("resolve", (hit, resolve_word), case["resolve_answer"])   # EBX again, not the record's answer
    return log, words, 1


def install(machine, state):
    """Answer every callee from the running case and record what each got."""

    def note(name, args, answer):
        """Append one recorded call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        state["log"].append(entry)
        return entry[-1]

    def on_target(callee):
        """FUN_00553540 reads this block's pushed EDI and ESI and pops them with its RET 8."""
        return note("target", (callee.arg(0), callee.arg(1)), state["target_answer"])

    machine.hook(TARGET_GETTER, on_target, 2)

    def on_clear(callee):
        """The buffer is cleared for real, so its words afterwards are the model's to predict."""
        size = callee.arg(2)
        machine.mu.mem_write(callee.arg(0), b"\0" * size)
        return note("clear", (callee.arg(0), callee.arg(1), size), state["memset_answer"])

    machine.hook(MEMSET, on_clear, 0)
    machine.hook(STAT_READ, lambda callee: note("stat", tuple(callee.arg(i) for i in range(4)),
                                                 state["stat_answer"]), 3)
    machine.hook(BUILD_HIT, lambda callee: note("build", tuple(callee.arg(i) for i in range(2)),
                                                 state["build_answer"]), 3)

    def two_registers(name):
        """Record a call whose arguments are ECX and EDX, with the stack left alone."""
        def handler(callee):
            """Log this callee's two registers."""
            return note(name, (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX)),
                        state[name + "_answer"])

        return handler

    machine.hook(CHARGES_BEFORE, two_registers("charges_before"), 0)
    machine.hook(CHARGES_AFTER, two_registers("charges_after"), 0)
    machine.hook(RECORD_READ, two_registers("record"), 0)

    def stack_call(name, width, field=None):
        """Record a call by its pushed words; `field` names the case word holding its answer."""
        key = (field or name) + "_answer"

        def handler(callee):
            """Log this callee's pushed words."""
            return note(name, tuple(callee.arg(i) for i in range(width)), state[key])

        return handler

    machine.hook(ROLL_HIT, stack_call("roll", 4), 4)
    machine.hook(APPLY_HIT, stack_call("apply", 3), 3)
    machine.hook(STATE_TEST, stack_call("state_test", 2, "state"), 2)
    machine.hook(FINISH_RELEASE, stack_call("finish_release", 1, "finish"), 1)
    machine.hook(RESOLVE_HIT, stack_call("resolve", 2), 2)

    def on_target_flag(callee):
        """The two registers plus the caller's second stack word, which is its one argument."""
        return note("target_flag", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                                    callee.arg(0)), state["flag_answer"])

    machine.hook(TARGET_FLAG, on_target_flag, 1)


def fixed_cases():
    """Hand-picked cases: the null target, each way out and a record that is not there."""
    answers = {"target_answer": 0x3C0, "memset_answer": 0, "stat_answer": 0x11, "build_answer": 0x2A,
               "charges_before_answer": 3, "roll_answer": 4, "charges_after_answer": 5, "apply_answer": 6,
               "state_answer": 0, "flag_answer": 7, "record_answer": 0x4C0, "finish_answer": 8,
               "resolve_answer": 9}
    base = {"attacker": 0x1A0, "target": 0x1B0, "buffer": 0x500, "argument_b": 0x1C0, **answers}
    return [
        dict(base, target_answer=0),                                        # no target: the block stops at once
        dict(base, record_answer=0x4C0),                                    # a record to release and resolve
        dict(base, record_answer=0),                                        # no record: it is resolved anyway
        dict(base, state_answer=1, flag_answer=0x21),                       # the target-flag way out
        dict(base, state_answer=1, record_answer=0),                        # a case that branch cannot reach
        dict(base, attacker=0x5A5A, target=0xA5A5, argument_b=0),           # distinct words in every slot
    ]


def random_cases(count, seed):
    """Random units, answers and both ways out."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(dict(attacker=rng.choice([0x1A0, 0x1B0, rng.randrange(0x400)]),
                          target=rng.choice([0x1B0, 0x1C0, rng.randrange(0x400)]),
                          argument_b=rng.choice([0, 0x1C0, rng.randrange(0x400)]),
                          target_answer=rng.choice([0, 0, rng.randrange(0x400)]), memset_answer=rng.randrange(0x10),
                          stat_answer=rng.randrange(0x20), build_answer=rng.randrange(0x10000),
                          charges_before_answer=rng.randrange(0x10), roll_answer=rng.randrange(0x10),
                          charges_after_answer=rng.randrange(0x10), apply_answer=rng.randrange(0x10),
                          state_answer=rng.choice((0, 0, 1)), flag_answer=rng.randrange(0x10),
                          record_answer=rng.choice([0, 0, rng.randrange(0x400)]), finish_answer=rng.randrange(0x10),
                          resolve_answer=rng.randrange(0x10)))
    return cases


def verify(machine, state, case, claim=None):
    """Run one case and diff its call log, the buffer, EAX and the caller's frame pointer."""
    frame = state["frame"]
    case = {**case, "buffer": frame - BUFFER_SIZE}       # the caller's reserved bytes, below its frame
    machine.w32(frame + 0x0C, case["argument_b"])
    machine.mu.mem_write(frame - BUFFER_SIZE, b"\0" * BUFFER_SIZE)   # each case starts from a cleared buffer
    state["log"].clear()
    state.update(case)

    eax = machine.call(FUNC, limit=CALL_LIMIT, regs={"ebp": frame, "esi": case["target"], "edi": case["attacker"]})
    want_log, want_words, want_eax = model(case, claim)
    diffs = []
    if state["log"] != want_log:
        for index, (got, want) in enumerate(zip(state["log"], want_log)):
            if got != want:
                diffs.append(f"call {index}: {got} want {want}")
                break
        else:
            diffs.append(f"log has {len(state['log'])} calls, the model wants {len(want_log)}")

    buffer = machine.read(frame - BUFFER_SIZE, BUFFER_SIZE)
    want_buffer = b"".join(word.to_bytes(4, "little") for word in want_words)
    if buffer != want_buffer:
        diffs.append(f"buffer={buffer.hex()} want {want_buffer.hex()}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")
    frame_word = machine.mu.reg_read(UC_X86_REG_EBP)
    if frame_word != state["saved_ebp"]:
        diffs.append(f"ebp={frame_word:#x} want {state['saved_ebp']:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for index, case in enumerate(cases):
        try:
            verify(machine, state, case, claim)
        except CaseFailure as failure:
            raise CaseFailure(f"{failure} [case {index}: {case}]") from None


def main():
    """Install the hooks, run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_0056f115 (attack_melee_record)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    block = machine.alloc(0xC0)
    frame = block + 0x80                                 # the buffer lives at frame - BUFFER_SIZE
    state = {"log": [], "frame": frame, "saved_ebp": 0x5AFE00D1}
    machine.w32(frame, state["saved_ebp"])
    machine.w32(frame + 0x04, emu.RET_MAGIC)
    machine.w32(frame + 0x08, 0xDEADBEEF)                # the caller's first stack word, unread here
    install(machine, state)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_0056f115 (attack_melee_record): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())