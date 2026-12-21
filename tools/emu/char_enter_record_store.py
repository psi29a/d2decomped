# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00432480 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_enter_record_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00432480

The call takes ECX as a string and EDX as a flag and reads no stack words. An
empty argument skips straight to the shared tail; with a stored record present
the argument meets a C-string compare against the bytes at record+0x22d, and on
an exact match FUN_00449b30 (the realm test) runs — a nonzero answer ends the
call there with EAX 0 before anything else happens. The tail calls FUN_0042f6e0
when the flag is zero, then FUN_00449ad0, then zeroes DAT_00779994. An empty
argument clears the first byte of record+0x22d and of record+0xd5; a non-empty
one queries the interface object at DAT_0077abf0 through its +0x44 method with
(ECX string, EDX 0x6d423c the "password" constant): a null answer or an answer
whose first word is 8 ends the call with EAX 2 after FUN_0042f3f0 when the flag
is zero. Any other answer copies the argument into both record windows through
FUN_004135d0 (dst, src, 0x100), hands the answer plus 4 to FUN_0044a130 and, with
the flag set, returns 3; with the flag clear it pumps the screen code 0x432450
through FUN_004fa590, takes the byte FUN_00432400 answers plus one teardown call
and returns that byte. The copy helper's write extent was measured by direct
call: the bytes up to and including the first NUL, or size-1 bytes plus a NUL
when none fits (2026-12-19). Twelve planted model defects are each caught by
that run at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x432480
REC_PTR = 0x7795D4               # the "character being created" record pointer
STATE_WORD = 0x779994            # zeroed by the shared tail, read by FUN_00432400
OBJ_PTR = 0x77ABF0               # the battle.net client interface object
PASS_KEY = 0x6D423C              # the "password" constant handed to the +0x44 method
PUMP_CODE = 0x432450             # the screen code pushed before FUN_004fa590
F22D, FD5 = 0x22D, 0xD5          # the two record string windows, 0x100 bytes each
REC_SIZE = 0x400                 # covers +0x32d with room past it
B30 = 0x449B30                   # the realm test: no stack word, plain RET
AD0 = 0x449AD0                   # the realm connection close
F6E0 = 0x42F6E0                  # d2d_connecting_rules_connecting_screen
F3F0 = 0x42F3F0                  # the teardown call
COPY = 0x4135D0                  # bounded string copy, RET 0xc: three stack words
THR = 0x44A130                   # snapshot helper plus its thread, RET 0x4
PUMP = 0x4FA590                  # the next-screen pump, RET 0x4
RESF = 0x432400                  # the game-type answer, plain RET
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CALL_LIMIT = 200_000
PATTERN = b"\xAB"                # the record filler; only the windows and one
                                 # byte per clear are written
STATE_INITIAL = 0xBEEF_1234      # planted in DAT_00779994 before each run

MUTATIONS = (
    "b30_nonzero_continues",      # a nonzero realm answer walks on instead of ending
    "empty_buf_counts_equal",     # an empty record window counts as a match
    "mismatch_calls_b30",         # a differing string still asks the realm test
    "f6e0_called_when_flag_set",  # the connecting screen runs with the flag set too
    "ad0_gated_on_flag",          # the connection close waits for a clear flag
    "state_word_not_cleared",     # DAT_00779994 keeps its planted value
    "clear_writes_two_bytes",     # each clear also zeroes the next record byte
    "query_code_gate_inverted",   # an answer word other than 8 ends, 8 copies
    "copy_order_swapped",         # the +0xd5 window is filled before +0x22d
    "copy_n_off_by_one",          # the copy budget reads 0xff instead of 0x100
    "thr_offset_dropped",         # FUN_0044a130 receives the answer, not +4
    "flag_branch_swapped",        # the flag selects the other tail in the copy path
)


def u32(v):
    return v & 0xFFFF_FFFF


def model_copy(data: bytes, n: int) -> bytes:
    """The measured write extent of FUN_004135d0(dst, data, n): the bytes up to
    and including the first NUL, or n-1 source bytes plus a NUL when none fits."""
    head = data[:n]
    if b"\0" in head:
        return head[:head.index(b"\0") + 1]
    return head[:n - 1] + b"\0"


def query_ends_call(case, mutation):
    """True when the +0x44 answer sends the call to the EAX-2 tail.

    qmode: "no_obj" (the interface object is absent), "null" (a null answer) or
    "typed" (an answer whose first word is case["qcode"]).
    """
    if case["qmode"] in ("no_obj", "null"):
        return True                      # a null object skips the query itself;
                                         # a null answer ends like the type-8 one
    gate = case["qcode"] != 8 if mutation == "query_code_gate_inverted" else case["qcode"] == 8
    return gate


def fixed_cases():
    cases = []

    def add(param, off, flag, buf22d, bufd5, b30, qmode, qcode, res, note):
        cases.append(dict(index=len(cases), param=param, off=off, flag=flag,
                          buf22d=buf22d, bufd5=bufd5, b30=b30, qmode=qmode,
                          qcode=qcode, res=res, note=note))

    def p(s):
        return (s if isinstance(s, bytes) else s.encode()) + b"\0"
    # the empty argument clears one byte of each window; the flag gates both screens
    add(p(b""), 0, 0, p(b"keepme"), p(b"second"), 0, "no_obj", None, 0,
        "empty string with a clear flag: connect screen, close, teardown")
    add(p(b""), 0, 1, p(b"keepme"), p(b"second"), 0, "no_obj", None, 0,
        "empty string with the flag set: only the close runs")
    # an exact match asks the realm test; nonzero ends the call before any write
    add(p("hero"), 0, 0, p("hero"), p(b"keep"), 7, "no_obj", None, 0,
        "match with the realm online: the early exit leaves the state word")
    add(p("hero"), 0, 1, p("hero"), p(b"keep"), 0, "no_obj", None, 0,
        "match with the realm offline and the flag set: null query answers 2")
    add(p("hero"), 0, 0, p("hero"), p(b"keep"), 0, "no_obj", None, 0,
        "match with the realm offline: the tail runs to the answer of 2")
    # a differing string skips the realm test even when its answer is nonzero
    add(p("herp"), 0, 1, p("hero"), p(b"keep"), 7, "null", None, 0,
        "near miss: no realm test, null query answers 2 with no teardown")
    # an empty record window skips the compare even with a live realm test value
    add(p("x"), 0, 1, p(b""), p(b"keep"), 7, "null", None, 0,
        "empty window: the guard drops the realm test")
    # a match ignores whatever trails the window's NUL
    add(p("ab"), 0, 0, b"ab\0ZQ", p(b"keep"), 7, "no_obj", None, 0,
        "match with trailing bytes past the NUL still ends early")
    # an answer whose first word is 8 ends the call like a null one does
    add(p("zed"), 0, 0, p(b"old"), p(b"keep"), 3, "typed", 8, 0,
        "query answer of type 8: teardown then 2")
    # any other answer copies both windows and hands the answer plus 4 to the thread
    add(p("zed"), 0, 1, p(b"old"), p(b"keep"), 3, "typed", 0x5A, 0,
        "copy path with the flag set returns 3")
    # with a clear flag the copy tail pumps, asks the game type and tears down
    add(p("zed"), 0, 0, p(b"old"), p(b"keep"), 3, "typed", 7, 1,
        "copy path with a clear flag returns the game-type byte")
    # a 255-byte argument fills one window exactly: the NUL lands at index 255
    add(p(b"y" * 255), 0, 1, p(b"short"), p(b"keep"), 3, "typed", 3, 0,
        "the boundary length fills the whole window")
    # an unaligned source still copies byte for byte
    add(p("zork"), 2, 1, p(b"other"), p(b"keep"), 3, "typed", 7, 0,
        "a misaligned argument through the copy helper")
    # a source longer than the window truncates to size-1 bytes plus a NUL
    add(p(b"w" * 300), 0, 1, p(b"q"), p(b"keep"), 3, "typed", 7, 0,
        "the over-long source hits the truncation branch")
    return cases


def random_case(rng, index):
    length = rng.choice((rng.randrange(0, 49), rng.randrange(250, 263)))
    body = bytes(rng.randrange(1, 256) for _ in range(length))
    case = dict(index=index, param=body + b"\0", off=rng.randrange(0, 4),
                flag=rng.choice((0, 1, 0x2A, 0x80, 0xFFFF_FFFF)),
                buf22d=b"", bufd5=b"keep\0", b30=rng.choice((0, 0, 7, 1)),
                qmode="no_obj", qcode=None, res=rng.randrange(0, 4), note="random")
    # the record window: empty, a prefix match, an exact match or a near miss
    kind = rng.choice(("empty", "match", "prefix", "near"))
    if kind == "match" and length > 0:
        case["buf22d"] = body[:rng.randrange(1, length + 1)] + b"\0"
    elif kind == "prefix" and length > 1:
        tail = bytes([rng.randrange(1, 256)])
        case["buf22d"] = body[:rng.randrange(1, length)] + tail + b"\0"
    elif kind == "near":
        head = body[:max(length - 1, 0)]
        case["buf22d"] = head + bytes([rng.randrange(1, 256)]) + b"\0"
    else:
        case["buf22d"] = b""
    # the interface object: absent, a null answer or an answer of any type word
    kind = rng.choice(("no_obj", "null", "typed"))
    if kind in ("null", "typed"):
        case["qmode"] = kind
        if kind == "typed":
            case["qcode"] = rng.choice((8, 0, rng.randrange(1, 0x7FFF)))
    return case


class Rig:
    """The hooks and the per-case scripts."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.script = {}
        self.query_fn = u32(machine.alloc(16))       # the +0x44 method target
        machine.hook(self.query_fn, self._query, 0)
        for addr, nstack, tag in ((B30, 0, "B30"), (AD0, 0, "AD0"), (F6E0, 0, "F6E0"),
                                  (F3F0, 0, "F3F0"), (COPY, 3, "COPY"), (THR, 1, "THR"),
                                  (PUMP, 1, "PUMP"), (RESF, 0, "RESF")):
            machine.hook(addr, lambda e, t=tag: self._hooked(t, e), nstack)

    def _query(self, e):
        self.log.append(("QUERY", u32(e.mu.reg_read(UC_X86_REG_ECX)),
                         u32(e.mu.reg_read(UC_X86_REG_EDX))))
        return self.script["qres"]

    def _hooked(self, tag, e):
        if tag == "B30":
            self.log.append(("B30",))
            return self.script["b30"]
        if tag == "RESF":
            self.log.append(("RESF",))
            return self.script["res"]
        if tag in ("AD0", "F6E0", "F3F0"):
            self.log.append((tag,))
            return 0
        if tag == "THR":
            self.log.append(("THR", u32(e.arg(0))))
            return 0
        if tag == "PUMP":
            self.log.append(("PUMP", u32(e.arg(0))))
            return 0
        dst, src, n = e.arg(0), e.arg(1), e.arg(2)
        self.log.append(("COPY", u32(dst), u32(src), u32(n)))
        wrote = model_copy(bytes(e.mu.mem_read(src, max(n, 1))), n)
        e.mu.mem_write(dst, wrote)
        return dst

    def plant(self, case):
        m = self.m
        rec = u32(m.alloc(REC_SIZE))
        m.mu.mem_write(rec, PATTERN * REC_SIZE)
        m.mu.mem_write(rec + F22D, case["buf22d"])
        m.mu.mem_write(rec + FD5, case["bufd5"])
        param = u32(m.alloc(len(case["param"]) + 8)) + case["off"]
        m.mu.mem_write(param, case["param"])
        m.w32(REC_PTR, rec)
        m.w32(STATE_WORD, STATE_INITIAL)
        obj = qres_obj = None
        if case["qmode"] != "no_obj":
            obj = u32(m.alloc(0x60))
            m.w32(obj + 0x44, self.query_fn)
            if case["qmode"] == "typed":
                qres_obj = u32(m.alloc(16))
                m.w32(qres_obj, case["qcode"])
        m.w32(OBJ_PTR, obj or 0)
        self.script = {"b30": case["b30"], "res": case["res"], "qres": qres_obj or 0}
        return rec, param, qres_obj


def simulate(case, rec, param_addr, qres_obj, mutation):
    """A transcription of the instructions against a copy of the planted record."""
    log = []
    rec_img = bytearray(PATTERN * REC_SIZE)
    rec_img[F22D:F22D + len(case["buf22d"])] = case["buf22d"]
    rec_img[FD5:FD5 + len(case["bufd5"])] = case["bufd5"]
    state_after = STATE_INITIAL     # the early exit and no other path leave it planted

    def end(eax):
        return {"eax": u32(eax), "log": log, "rec": bytes(rec_img), "state": state_after}

    param = case["param"]
    flag = case["flag"] != 0
    if param[0]:
        window = case["buf22d"].split(b"\0")[0]
        matched = bool(window) and window == param.split(b"\0")[0]
        asked = matched
        if not window and mutation == "empty_buf_counts_equal":
            asked = True
        if not matched and mutation == "mismatch_calls_b30":
            asked = True
        if asked:
            log.append(("B30",))
            if case["b30"] and mutation != "b30_nonzero_continues":
                return end(0)

    # the shared tail clears DAT_00779994 unless its defect skips that write
    state_after = STATE_INITIAL if mutation == "state_word_not_cleared" else 0

    if not flag or mutation == "f6e0_called_when_flag_set":
        log.append(("F6E0",))
    if not flag or mutation != "ad0_gated_on_flag":
        log.append(("AD0",))

    if param[0]:
        # the query and its two possible answers
        if case["qmode"] != "no_obj":
            log.append(("QUERY", u32(param_addr), PASS_KEY))
        if query_ends_call(case, mutation):
            if not flag:
                log.append(("F3F0",))
            return end(2)
        order = (FD5, F22D) if mutation == "copy_order_swapped" else (F22D, FD5)
        for off in order:
            wrote = model_copy(param, 0x100)
            rec_img[off:off + len(wrote)] = wrote
            log.append(("COPY", u32(rec + off), u32(param_addr),
                        0x100 - int(mutation == "copy_n_off_by_one")))
        log.append(("THR", u32(qres_obj + (0 if mutation == "thr_offset_dropped" else 4))))
        swapped = flag and mutation == "flag_branch_swapped"
        if flag and not swapped:
            return end(3)
        log.append(("PUMP", PUMP_CODE))
        log.append(("RESF",))
        log.append(("F3F0",))
        return end(case["res"])

    # the empty-argument clear path
    rec_img[F22D] = 0
    rec_img[FD5] = 0
    if mutation == "clear_writes_two_bytes":
        rec_img[F22D + 1] = 0
        rec_img[FD5 + 1] = 0
    if not flag:
        log.append(("F3F0",))
    return end(0)


def check(number, machine, rig, case, mutation):
    """Plant, run the real code and demand agreement."""
    rec, param_addr, qres_obj = rig.plant(case)
    rig.log.clear()

    model = simulate(case, rec, param_addr, qres_obj, mutation)
    want_log, want_rec, want_state, want_eax = (model["log"], model["rec"],
                                                model["state"], model["eax"])

    machine.call(ADDR, ecx=u32(param_addr), edx=u32(case["flag"]), limit=CALL_LIMIT)

    for entry, line in zip(want_log, rig.log, strict=False):   # lengths compared below
        want_t = tuple(u32(v) if isinstance(v, int) else v for v in entry)
        got_t = tuple(u32(v) if isinstance(v, int) else v for v in line)
        if want_t != got_t:
            raise SystemExit(f"case {number}: log is {got_t!r}, want {want_t!r}")
    if len(rig.log) != len(want_log):
        raise SystemExit(f"case {number}: {len(rig.log)} logged calls, want {len(want_log)}")
    got_rec = machine.read(rec, REC_SIZE)
    if bytes(got_rec) != want_rec:
        diff = next(i for i in range(REC_SIZE) if got_rec[i] != want_rec[i])
        raise SystemExit(f"case {number}: the record image differs at +{diff:#x}: "
                         f"got {got_rec[diff]:#02x}, want {want_rec[diff]:#02x}")
    if machine.r32(STATE_WORD) != u32(want_state):
        raise SystemExit(f"case {number}: DAT_00779994 is {machine.r32(STATE_WORD):#x}, "
                         f"want {u32(want_state):#x}")
    got_eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if got_eax != want_eax:
        raise SystemExit(f"case {number}: final EAX is {got_eax:#x}, want {want_eax:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != BASE:
        raise SystemExit(f"case {number}: final ESP is {esp:#x}, want {BASE:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (char_enter_record_store)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()