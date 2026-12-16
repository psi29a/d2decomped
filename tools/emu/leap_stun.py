# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00570420 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python leap_stun.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00570420

`leap_stun` is the Leap Attack landing call (0x570420..0x570523, ECX the
owner, stack the target and a length, `ret 8`; the single caller is
FUN_005da540, the Leap Attack srvstfunc of monster-ai.md, and it calls
here only when the target has state 0x36):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x24 ; PUSH EBX ; PUSH ESI
    ESI = [EBP+8] the target; EBX = ECX the owner; [EBP-4] = owner
    CALL 0x639df0 (target, 0x36)        ; the state test
    non-zero: return
    target null: return
    [target] != 1: return               ; not a monster
    CALL 0x5a0180 (ECX target, EDX 8)   ; monster_flag_test, the unique mask
    non-zero: return
    PUSH target ; PUSH EAX (0) ; CALL 0x63e9f0 ; the MonStats boss test
    non-zero: return
    EAX = [EBP+0xc] the length; PUSH EDI (saved); PUSH EAX; PUSH ESI
    CALL 0x6256b0 (target, length)      ; the stat list of that state
    EDI = [owner+0xa8] the frame clock
    list non-zero: 0x6260b0 (list, clock + length) sets the end frame;
      0x5417d0 (ECX owner, EDX target, stack 0xc, clock + length, 0, 0);
      then the tail
    list zero: 0x6251f0 (ECX [owner+0x1c], 2, clock + 0x64, [target],
      [target+0xc]) makes a list; zero: the tail
      else: 0x5417d0 (owner, target, 0xc, clock + 0x64, 0, 0);
      0x6252d0 (list, 0x15) the state word; 0x625ce0 (list, 0x56e900)
      the end routine; 0x626e10 (target, list, 1) hangs it on the target;
      0x639db0 (target, 0x15, 1) puts the state on; the tail
    tail: 0x5a7e60 (target, 1, &record); 0x5a7c20 (owner, &record, 1);
      [target+0xc4] &= ~1; POP EDI ; POP ESI ; POP EBX ; ret 8

Two things to note as read: the list lookup takes the length as its state
id (the caller's length is 0x64) while the list made takes state word 0x15
and expiry clock + 0x64 (the literal); and the caller only calls when the
target has state 0x36, which is the function's first return, so the body
does not run through that call site.

The thirteen callees are hooked: the state test (2 stack words) answers the
case's 0x36 answer; the flag test (fastcall, no stack words) answers the
case's unique answer; the boss test (2 words) answers the case's boss
answer; the list lookup (2 words) answers the case's found list; the list
maker (5 words) answers the case's made list; the end-frame setter, the
event queue, the state-word setter, the end-routine setter, the attach and
the state setter record; the mode record builder (3 words) writes a marker
into the record and the mode runner (3 words) reads it back, which shows
the runner got the record the builder wrote.

The fixtures seed the owner's party word and clock and the target's type
word, id and +0xc4 flags; the lists are tokens the hooks answer with. The
observables are the ordered call log, the return value and the target's
+0xc4 word.

The fixed cases take the 0x36 answer, a null target, non-monster types (3
and 0), the unique and boss answers, the list found (extend), the list
made, the list missing, lengths 0x64, 0x32 and 0, and a null target with
the 0x36 answer. `--mutation-check` plants one defect per run; a mutant
must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x570420                  # leap_stun
HAS_STATE = 0x639DF0             # (unit, state): the state test
FLAG_TEST = 0x5A0180             # (ECX unit, EDX mask): monster_flag_test
BOSS_TEST = 0x63E9F0             # (0, unit): the MonStats boss test
LIST_FIND = 0x6256B0             # (unit, state): the state's stat list
LIST_END = 0x6260B0              # (list, frame): sets the end frame
QUEUE = 0x5417D0                 # (ECX owner, EDX unit, stack: kind, frame, 0, 0)
LIST_NEW = 0x6251F0              # (party, kind, expiry, type, id): makes a list
LIST_STATE = 0x6252D0            # (list, state): the state word
LIST_CB = 0x625CE0               # (list, routine): the end routine
ATTACH = 0x626E10                # (unit, list, 1): hangs the list on the unit
SET_STATE = 0x639DB0             # (unit, state, on): unit_set_state_checked
MODE_REC = 0x5A7E60              # (unit, mode, &record): builds the record
MODE_RUN = 0x5A7C20              # (owner, &record, flag): runs the mode change
GUARD_STATE = 0x36               # the state the function returns on
STUN_STATE = 0x15                # the state word the list made gets
UNIQUE_MASK = 8                  # monster_flag_test's unique mask
END_CB = 0x56E900                # the end routine of the list made
CREATE_LEN = 0x64                # the literal length of the list made
MARKER = 0x570420                # written into the record, read back
LIST_A = 0x400400                # the found-list token
LIST_B = 0x400500                # the made-list token
CALL_LIMIT = 100000


def model(case, mutation=None):
    """What the function should do, from the case only."""
    calls = []

    def add(label, *args):
        calls.append((label,) + args)

    owner, target = case["owner"], case["target"]
    add("has_state", target, GUARD_STATE)
    has = case["has36"]
    stop = has != 0
    if mutation == "state36_guard_inverted":
        stop = has == 0
    if stop:
        return {"calls": calls, "eax": has,
                "c4": 0 if target == 0 else case["c4"]}
    if target == 0 and mutation != "null_guard_dropped":
        return {"calls": calls, "eax": has, "c4": 0}
    t = case["type_word"]
    stop = t != 1
    if mutation == "type_guard_dropped":
        stop = False
    elif mutation == "type_guard_inverted":
        stop = t == 1
    elif mutation == "type_guard_cmp_zero":
        stop = t != 0
    if stop:
        return {"calls": calls, "eax": t,
                "c4": 0 if target == 0 else case["c4"]}
    mask = 5 if mutation == "flag_mask_five" else UNIQUE_MASK
    add("flag_test", target, mask)
    flag = case["flag"]
    if flag != 0 and mutation != "flag_guard_dropped":
        return {"calls": calls, "eax": flag,
                "c4": 0 if target == 0 else case["c4"]}
    first = 1 if mutation == "boss_arg_one" else 0
    add("boss_test", first, target)
    boss = case["boss"]
    if boss != 0 and mutation != "boss_guard_dropped":
        return {"calls": calls, "eax": boss,
                "c4": 0 if target == 0 else case["c4"]}
    clock, length = case["clock"], case["len"]
    list_id = STUN_STATE if mutation == "list_id_is_0x15" else length
    add("list_find", target, list_id)
    found = case["list_a"]
    if found != 0:
        end = clock + length
        if mutation == "extend_end_literal":
            end = clock + CREATE_LEN
        elif mutation == "extend_end_no_clock":
            end = length
        end &= 0xFFFFFFFF
        add("list_end", found, end)
        if mutation != "extend_queue_dropped":
            add("queue", owner, target, 0xC, end, 0, 0)
        if mutation == "extend_sets_state":
            add("set_state", target, STUN_STATE, 1)
    else:
        if mutation == "create_expiry_uses_len":
            expiry = clock + length
        else:
            expiry = clock + CREATE_LEN
        expiry &= 0xFFFFFFFF
        add("list_new", case["party"], 2, expiry, t, case["target_id"])
        made = case["list_b"]
        if made != 0:
            if mutation != "create_event_dropped":
                add("queue", owner, target, 0xC, expiry, 0, 0)
            word = GUARD_STATE if mutation == "create_state_word_wrong" else STUN_STATE
            add("list_state", made, word)
            if mutation != "create_cb_dropped":
                add("list_cb", made, END_CB)
            if mutation != "create_attach_dropped":
                add("attach", target, made, 1)
            if mutation != "set_state_dropped":
                on = 0 if mutation == "set_state_off" else 1
                add("set_state", target, STUN_STATE, on)
        elif mutation == "create_null_still_queues":
            add("queue", owner, target, 0xC, expiry, 0, 0)
    run_flag = 0 if mutation == "mode_run_flag_zero" else 1
    if mutation == "mode_order_swapped":
        add("mode_run", owner, MARKER, run_flag)
        if mutation != "mode_rec_dropped":
            add("mode_rec", target, 1)
    else:
        if mutation != "mode_rec_dropped":
            add("mode_rec", target, 1)
        add("mode_run", owner, MARKER, run_flag)
    c4 = case["c4"]
    if mutation == "c4_untouched":
        pass
    elif mutation == "c4_bit_one":
        c4 &= 0xFFFFFFFD
    else:
        c4 &= 0xFFFFFFFE
    c4 &= 0xFFFFFFFF
    if target == 0:
        c4 = 0
    eax = 0 if mutation == "tail_eax_zero" else case["mode_run_ret"]
    return {"calls": calls, "eax": eax, "c4": c4}


MUTATIONS = ("state36_guard_inverted", "null_guard_dropped",
             "type_guard_dropped", "type_guard_inverted",
             "type_guard_cmp_zero", "flag_guard_dropped", "flag_mask_five",
             "boss_guard_dropped", "boss_arg_one", "list_id_is_0x15",
             "extend_end_literal", "extend_end_no_clock",
             "extend_queue_dropped", "extend_sets_state",
             "create_expiry_uses_len", "create_state_word_wrong",
             "create_cb_dropped", "create_attach_dropped", "set_state_off",
             "create_event_dropped", "create_null_still_queues",
             "mode_rec_dropped", "mode_run_flag_zero", "mode_order_swapped",
             "c4_bit_one", "c4_untouched", "tail_eax_zero")

OBSERVABLES = ("calls", "eax", "c4")


class Rig:
    """One emulator; each case seeds the owner and target blocks and the
    hook answers, and the hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        m = self.machine
        m.hook(HAS_STATE, self.on_has_state, 2)
        m.hook(FLAG_TEST, self.on_flag_test, 0)
        m.hook(BOSS_TEST, self.on_boss_test, 2)
        m.hook(LIST_FIND, self.on_list_find, 2)
        m.hook(LIST_END, self.on_list_end, 2)
        m.hook(QUEUE, self.on_queue, 4)
        m.hook(LIST_NEW, self.on_list_new, 5)
        m.hook(LIST_STATE, self.on_list_state, 2)
        m.hook(LIST_CB, self.on_list_cb, 2)
        m.hook(ATTACH, self.on_attach, 3)
        m.hook(SET_STATE, self.on_set_state, 3)
        m.hook(MODE_REC, self.on_mode_rec, 3)
        m.hook(MODE_RUN, self.on_mode_run, 3)

    def on_has_state(self, e):
        self.calls.append(("has_state", e.arg(0), e.arg(1)))
        return self.answers["has36"]

    def on_flag_test(self, e):
        self.calls.append(("flag_test", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return self.answers["flag"]

    def on_boss_test(self, e):
        self.calls.append(("boss_test", e.arg(0), e.arg(1)))
        return self.answers["boss"]

    def on_list_find(self, e):
        self.calls.append(("list_find", e.arg(0), e.arg(1)))
        return self.answers["list_a"]

    def on_list_end(self, e):
        self.calls.append(("list_end", e.arg(0), e.arg(1)))
        return 0

    def on_queue(self, e):
        self.calls.append(("queue", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_list_new(self, e):
        self.calls.append(("list_new", e.arg(0), e.arg(1), e.arg(2),
                           e.arg(3), e.arg(4)))
        return self.answers["list_b"]

    def on_list_state(self, e):
        self.calls.append(("list_state", e.arg(0), e.arg(1)))
        return 0

    def on_list_cb(self, e):
        self.calls.append(("list_cb", e.arg(0), e.arg(1)))
        return 0

    def on_attach(self, e):
        self.calls.append(("attach", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_set_state(self, e):
        self.calls.append(("set_state", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_mode_rec(self, e):
        self.calls.append(("mode_rec", e.arg(0), e.arg(1)))
        e.w32(e.arg(2), MARKER)
        return 0

    def on_mode_run(self, e):
        self.calls.append(("mode_run", e.arg(0), e.r32(e.arg(1)), e.arg(2)))
        return self.answers["mode_run_ret"]

    def setup(self, spec):
        """A spec: the guard answers, the found and made lists, the length,
        the clock, the party word, the type word, the id and the +0xc4
        flags. The owner block seeds the party word and the clock; the
        target block seeds the type word, the id and the flags."""
        m = self.machine
        self.calls = []
        self.answers = dict(spec)
        owner = m.alloc(0x100)
        m.w32(owner + 0x1C, spec["party"])
        m.w32(owner + 0xA8, spec["clock"])
        target = 0
        if not spec["target_null"]:
            target = m.alloc(0x100)
            m.w32(target, spec["type_word"])
            m.w32(target + 0xC, spec["target_id"])
            m.w32(target + 0xC4, spec["c4"])
        return dict(spec, owner=owner, target=target)

    def run(self, case):
        """The call; the function has no exit path."""
        m = self.machine
        m.call(FUNC, case["target"], case["len"], ecx=case["owner"],
               limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        eax = self.machine.mu.reg_read(UC_X86_REG_EAX)
        c4 = self.machine.r32(case["target"] + 0xC4) if case["target"] else 0
        return {"calls": list(self.calls), "eax": eax, "c4": c4}


def case(target_null=False, type_word=1, target_id=0x1234, has36=0, flag=0,
         boss=0, list_a=0, list_b=0, len=0x64, clock=0x1000, party=0x77,
         c4=0x1000001, mode_run_ret=1):
    return {"target_null": target_null, "type_word": type_word,
            "target_id": target_id, "has36": has36, "flag": flag,
            "boss": boss, "list_a": list_a, "list_b": list_b, "len": len,
            "clock": clock, "party": party, "c4": c4,
            "mode_run_ret": mode_run_ret}


def fixed_cases():
    """The 0x36 answer; a null target; types 3 and 0; the unique and boss
    answers; the list found, made and missing; lengths 0x64, 0x32 and 0;
    a null target with the 0x36 answer."""
    return [
        case(has36=1),                                   # the state answer
        case(target_null=True),                          # null target
        case(type_word=3),                               # not a monster
        case(flag=1),                                    # the unique flag
        case(boss=1),                                    # a boss
        case(list_a=LIST_A, clock=0x1000, len=0x64),     # the list found
        case(list_b=LIST_B, clock=0x2000, c4=3),         # the list made
        case(list_b=0, clock=0x300),                     # the list missing
        case(list_b=LIST_B, len=0x32, clock=0x400),      # made, short length
        case(list_a=LIST_A, len=0x32, clock=0x500),      # found, short length
        case(type_word=0),                               # type 0
        case(target_null=True, has36=1),                 # null, state answer
    ]


def random_case(rng):
    """The guard answers over 0 and set; the found and made lists tokens
    or 0; lengths, clock, party, type, id, flags and the runner's answer
    random; the target null now and then."""
    def token():
        return rng.choice([0, 0, LIST_A, LIST_B, rng.getrandbits(24)])

    return case(target_null=rng.choice([False] * 4 + [True]),
                type_word=rng.choice([0, 1, 1, 2, 3, rng.getrandbits(8)]),
                target_id=rng.choice([0, 0x1234, rng.getrandbits(16)]),
                has36=rng.choice([0, 0, 1, rng.getrandbits(8)]),
                flag=rng.choice([0, 0, 1, rng.getrandbits(8)]),
                boss=rng.choice([0, 0, 1, rng.getrandbits(8)]),
                list_a=token(), list_b=token(),
                len=rng.choice([0x64, 0x64, 0, 1, rng.getrandbits(12)]),
                clock=rng.choice([0, rng.getrandbits(20), rng.getrandbits(32)]),
                party=rng.choice([0, 0x77, rng.getrandbits(16)]),
                c4=rng.choice([0, 1, 2, 3, rng.getrandbits(32)]),
                mode_run_ret=rng.choice([0, 1, 1, 7, rng.getrandbits(8)]))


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
            rig.run(case)
            got = rig.observe(case)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} leap_stun")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()