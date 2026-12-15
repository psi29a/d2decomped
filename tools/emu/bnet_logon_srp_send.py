# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005221f0 (bnet_logon_srp_send) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_logon_srp_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005221f0

1. FUN_005221f0 (0x5221f0..0x52230a) takes ECX a user name, EDX a password and
   one stack word holding another password, and answers 0. `logon_word_send_pick`
   (FUN_0051c350, its word 1 branch) calls it after FUN_00520c00 clears the two reply arrays at index
   0x56; srp-sha.md names the two SRP helpers it calls.
2. It zeroes the SRP client record at 0x882680 (0xbc bytes, through
   `FUN_0041d300`) and the counter at 0x882538, copies the three strings into
   0x100-byte buffers with `FUN_004135d0` and uppercases those three buffers
   with `FUN_004141e0` (a-z to A-Z, the other bytes as they are).
3. `FUN_00528660` (ECX the SRP context 0x88273c; user, password, salt out,
   verifier out) runs on the uppercased user and the *stack* password, and
   writes a salt at 0x882640 and a verifier at 0x882660. `FUN_005286d0`
   (record, user, password) then runs on the uppercased user and the *EDX*
   password and leaves A at record + 0x60.
4. The last copy puts the user name, in its own case, into the packet buffer
   0x20 bytes past the A that `FUN_0041d2a0` copied out of the record.
   `FUN_0051c5c0` sends id 0x55 with that A, the copy and its NUL, a size of
   `strlen + 0x21`.

## The oracle

The record and the two SRP outputs are globals, so the record hook writes a
known A at record + 0x60 and the body's own copy of it becomes part of the
payload the oracle checks. The memset, the three string copies and the three
send-side calls are hooked; the copy is reimplemented as game.exe wrote it
(`min(strlen, size - 1)` bytes then a NUL, 0 with a null source and a log word
0x57), which the oracle checks against the real helper before it hooks it. The
stack keeps a 0xa5 fill so a buffer the copy leaves alone stays predictable;
`FUN_004141e0`, the memcpy and the stack-cookie check run as game.exe wrote
them, the first of those checked against the real helper too.

Each case checks the ordered events, the three buffers handed to the SRP
helpers, the value of 0x882538 at that point and the payload with its size,
against a Python model, plus the 0 the function answers. The fixed cases cover
a plain account, an empty name, names and passwords past the 0xff cut, a name
of exactly 0xff, mixed case, high bytes, and a null user, password or all
three. Seventeen planted bugs are checked: the record clear dropped and its
size wrong, the counter left alone, the user and the record password left in
their own case, the two passwords handed to the wrong helper, the copy's 0x100
cap dropped, a null source writing an empty string, the payload's user
uppercased and taken from the record's a slot, the id and the size wrong, and
each of the three calls dropped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5221F0
NAME = "bnet_logon_srp_send"

RECORD = 0x882680             # the SRP client record this body clears and fills
RECORD_SIZE = 0xBC
RECORD_A = 0x60               # A inside the record; the packet's first 32 bytes
SALT_OUT = 0x882640
VERIFIER_OUT = 0x882660
COUNTER = 0x882538            # the counter the body zeroes before the record
PACKET_ID = 0x55
COPY_CAP = 0x100              # the size each copy of a string is given
LOG_NULL = 0x57               # the word FUN_004135d0 logs for a null source
A_SIZE = 0x20
BUF_USER = -0x104             # the buffers, as offsets from the frame pointer
BUF_REC_PASS = -0x304
BUF_CREATE_PASS = -0x204
BUF_PACKET_USER = -0x404
MEMSET0 = 0x41D300            # memset(ptr, 0, size)
COPY = 0x4135D0               # the bounded string copy (dst, src, size)
UPPER = 0x4141E0              # names.tsv str_upper_strupr: a-z to A-Z
SRP_CREATE = 0x528660         # (user, password, salt out, verifier out), ret 0x10
SRP_RECORD = 0x5286D0         # (record, user, password), ret 0xc
BN_SEND = 0x51C5C0            # (CL the id, EDX the payload, stack the size)
STACK_FILL = 0xA5
STACK_WINDOW = 0x3000
A_MAGIC = bytes(range(0x10, 0x30))
SALT_MAGIC = bytes(range(0x40, 0x60))
VERIFIER_MAGIC = bytes(range(0x80, 0xA0))
LIMIT = 0x200
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def _upper(data):
    """FUN_004141e0: a-z to A-Z, the other bytes as they are."""
    return bytes((c - 0x20) if 0x61 <= c <= 0x7A else c for c in data)


def _cstr(machine, ptr, limit=LIMIT):
    if ptr == 0:
        return b""
    return bytes(machine.read(ptr, limit)).split(b"\0")[0]


def _copied(text, cap):
    """The bytes FUN_004135d0 writes for a source of text into a buffer of cap."""
    if cap == 0xFFFFFFFF:
        return text
    return text[:max(0, cap - 1)]


class Rig:
    """One emulator for many runs; the hooks record what the body asks for."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []

    def install(self):
        m = self.machine
        rig = self

        def frame(e):
            return _s32(_u32(e.arg(0)) - _u32(e.mu.reg_read(UC_X86_REG_EBP)))

        def memset0(e):
            rig.trace.append(("memset0", _u32(e.arg(0)), _u32(e.arg(1))))
            m.mu.mem_write(_u32(e.arg(0)), b"\0" * _u32(e.arg(1)))
            return 0

        def copy(e):
            dst, src, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            rig.trace.append(("copy", frame(e), src, size))
            if src == 0 or size == 0:
                if src == 0 and size:
                    rig.trace.append(("log", LOG_NULL))
                return 0
            take = _copied(_cstr(m, src), size)
            m.mu.mem_write(dst, take + b"\0")
            return len(take)

        def create(e):
            rig.trace.append(("create", bytes(m.read(_u32(e.arg(0)), COPY_CAP)),
                              bytes(m.read(_u32(e.arg(1)), COPY_CAP)),
                              _u32(e.arg(2)), _u32(e.arg(3))))
            m.mu.mem_write(_u32(e.arg(2)), SALT_MAGIC)
            m.mu.mem_write(_u32(e.arg(3)), VERIFIER_MAGIC)
            return 1

        def record(e):
            rig.trace.append(("record", _u32(e.arg(0)),
                              bytes(m.read(_u32(e.arg(1)), COPY_CAP)),
                              bytes(m.read(_u32(e.arg(2)), COPY_CAP)),
                              _u32(m.r32(COUNTER))))
            m.mu.mem_write(_u32(e.arg(0)) + RECORD_A, A_MAGIC)
            return 1

        def send(e):
            size = _u32(e.arg(0))
            rig.trace.append(("send", e.mu.reg_read(UC_X86_REG_ECX) & 0xFF, size,
                              bytes(m.read(_u32(e.mu.reg_read(UC_X86_REG_EDX)), size))))
            return 1

        m.hook(MEMSET0, memset0, 2)
        m.hook(COPY, copy, 3)
        m.hook(SRP_CREATE, create, 4)
        m.hook(SRP_RECORD, record, 3)
        m.hook(BN_SEND, send, 1)

    def run(self, cfg):
        m = self.machine
        m.mu.mem_write(emu.STACK + emu.STACK_SIZE - STACK_WINDOW,
                       bytes([STACK_FILL]) * STACK_WINDOW)
        m.w32(COUNTER, cfg["counter"])
        del self.trace[:]
        ret = m.call(FUNC, cfg["create_pass"], ecx=cfg["user"], edx=cfg["rec_pass"],
                     limit=CALL_LIMIT)
        return ret, list(self.trace)


def self_check(machine):
    """The copy and the upper rule the model uses, against game.exe's own."""
    src = machine.alloc(LIMIT + 8)
    dst = machine.alloc(COPY_CAP + 8)
    for text, size in ((b"hello", COPY_CAP), (b"", COPY_CAP), (b"n" * 0x140, COPY_CAP),
                       (b"abc", 3), (b"abc", 1), (b"abc", 2), (b"abc", 0)):
        machine.mu.mem_write(src, text + b"\0")
        machine.mu.mem_write(dst, b"\0" * (COPY_CAP + 8))
        got = machine.call(COPY, dst, src, size, limit=CALL_LIMIT)
        want = _copied(text, size)
        left = bytes(machine.read(dst, COPY_CAP))
        if got != len(want) or left[:len(want) + 1] != want + b"\0":
            raise SystemExit(f"the copy model is wrong for {text!r} size {size}")
    machine.mu.mem_write(src, bytes(range(1, 0x80)) + b"\0")
    machine.call(UPPER, src, limit=CALL_LIMIT)
    if bytes(machine.read(src, 0x7F)) != _upper(bytes(range(1, 0x80))):
        raise SystemExit("the upper model is wrong")


def build(machine, seed, **overrides):
    """Three strings in the heap; the counter left for the run to clear."""
    rng = random.Random(seed)
    alphabet = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-."

    def word():
        return bytes(rng.choice(alphabet)
                     for _ in range(rng.choice((0, 1, 3, 8, 0xFE, 0xFF, 0x100, 0x140))))

    cfg = dict(user=word(), rec_pass=word(), create_pass=word(),
               counter=rng.choice((0, 1, 2, 0xFFFFFFFF)))
    cfg.update(overrides)
    for key in ("user", "rec_pass", "create_pass"):
        value = cfg[key]
        cfg[key] = 0 if value is None else _u32(machine.alloc(LIMIT + 8))
        if value is not None:
            machine.mu.mem_write(cfg[key], bytes(value) + b"\0")
    machine.w32(RECORD, 0)
    machine.w32(COUNTER, 0)
    return cfg


def model(cfg, machine, claim=None):
    """The events the run should produce; a claim plants one wrong rule the real
    code has to break."""
    events = []
    cap = 0xFFFFFFFF if claim == "copy_cap_dropped" else COPY_CAP
    if claim != "memset_dropped":
        events.append(("memset0", RECORD, 0xB0 if claim == "memset_size_wrong"
                       else RECORD_SIZE))

    def buffer_of(text):
        take = _copied(text, cap)
        return take + b"\0" + bytes([STACK_FILL]) * max(0, COPY_CAP - len(take) - 1)

    buf = {}
    for offset, key in ((BUF_USER, "user"), (BUF_REC_PASS, "rec_pass"),
                        (BUF_CREATE_PASS, "create_pass")):
        ptr = cfg[key]
        events.append(("copy", offset, ptr, cap))
        if ptr == 0:
            if claim != "null_copy_writes":
                events.append(("log", LOG_NULL))
            buf[offset] = bytes([STACK_FILL]) * COPY_CAP
        else:
            buf[offset] = buffer_of(_cstr(machine, ptr))

    user_buf, rec_buf = buf[BUF_USER], buf[BUF_REC_PASS]
    create_buf = buf[BUF_CREATE_PASS]

    if claim != "create_dropped":
        first, second = (rec_buf, user_buf) if claim == "create_password_swapped" \
            else (user_buf, create_buf)
        events.append(("create",
                       first if claim == "user_upper_dropped" else _upper(first),
                       second if claim == "record_pass_upper_dropped" else _upper(second),
                       SALT_OUT, VERIFIER_OUT))

    if claim != "record_dropped":
        second = create_buf if claim == "record_password_from_create" else rec_buf
        events.append(("record", RECORD,
                       user_buf if claim == "user_upper_dropped" else _upper(user_buf),
                       second if claim == "record_pass_upper_dropped" else _upper(second),
                       cfg["counter"] if claim == "state_not_cleared" else 0))

    events.append(("copy", BUF_PACKET_USER, cfg["user"], cap))
    if cfg["user"] == 0 and claim != "null_copy_writes":
        events.append(("log", LOG_NULL))

    if claim != "send_dropped":
        text = _cstr(machine, cfg["user"])
        packet_user = _upper(buf[BUF_USER]) if claim == "packet_user_uppercased" \
            else (bytes([STACK_FILL]) * COPY_CAP if cfg["user"] == 0
                  else buffer_of(text))
        head = bytes(RECORD_SIZE) if claim == "packet_from_a_slot" else A_MAGIC
        length = len(text) if claim == "size_without_cap" else len(_copied(text, cap))
        size = length + A_SIZE + (0 if claim == "size_missing_nul" else 1)
        events.append(("send", 0x56 if claim == "packet_id_wrong" else PACKET_ID,
                       size, head + packet_user[:size - len(head)]))
    return events


def verify(rig, cfg, machine, claim=None):
    want = model(cfg, machine, claim)
    ret, got = rig.run(cfg)
    if got != want:
        raise CaseFailure(f"events {got!r} want {want!r}")
    if ret != 0:
        raise CaseFailure(f"eax=0x{ret:x} want 0")


FIXED = (
    ("plain", dict(user=b"zared", rec_pass=b"secret", create_pass=b"secret")),
    ("mixed_case", dict(user=b"BaL FoO", rec_pass=b"AbC123", create_pass=b"AbC123")),
    ("empty_name", dict(user=b"", rec_pass=b"x", create_pass=b"y")),
    ("all_empty", dict(user=b"", rec_pass=b"", create_pass=b"")),
    ("name_cut", dict(user=b"n" * 0xFF, rec_pass=b"p", create_pass=b"q")),
    ("name_over", dict(user=b"n" * 0x140, rec_pass=b"p", create_pass=b"q")),
    ("pass_over", dict(user=b"u", rec_pass=b"p" * 0x140, create_pass=b"q" * 0x140)),
    ("cap_edge", dict(user=b"n" * 0xFE, rec_pass=b"p" * 0xFE, create_pass=b"q" * 0xFE)),
    ("high_bytes", dict(user=b"caf\xe9\x80\xff", rec_pass=b"\xe9", create_pass=b"\xff")),
    ("null_user", dict(user=None, rec_pass=b"p", create_pass=b"q")),
    ("null_rec_pass", dict(user=b"u", rec_pass=None, create_pass=b"q")),
    ("null_create_pass", dict(user=b"u", rec_pass=b"p", create_pass=None)),
    ("all_null", dict(user=None, rec_pass=None, create_pass=None)),
    ("counter_set", dict(user=b"u", rec_pass=b"p", create_pass=b"q", counter=7)),
    ("same_passwords", dict(user=b"u", rec_pass=b"same", create_pass=b"same")),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    self_check(machine)
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("memset_dropped", "memset_size_wrong", "state_not_cleared",
                  "user_upper_dropped", "record_pass_upper_dropped",
                  "create_password_swapped", "record_password_from_create",
                  "copy_cap_dropped", "null_copy_writes", "packet_user_uppercased",
                  "packet_from_a_slot", "packet_id_wrong", "size_missing_nul",
                  "size_without_cap", "create_dropped", "record_dropped",
                  "send_dropped")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()