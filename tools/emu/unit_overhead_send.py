# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00571620 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_overhead_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00571620

`unit_overhead_send` builds a 0x26 packet carrying one unit's overhead text
and hands it to the client sender (0x571620..0x57172f, ECX the unit, EDX
the client; callers d2d_unit_flags_send, FUN_00571f90, FUN_00598220 and
FUN_00580860; unnamed-frontier.md):

    frame: cookie at [EBP-4] = EBP ^ [0x749de0]; SUB ESP,0x124
    unit null: 0x53b3d0 (client, DL 0x76, args 6 then -1), return
    overhead = [unit+0xa4]; null: 0x53b3d0 (client, DL 0x76, args
      [unit] then [unit+0xc]), return
    0x5387c0 (client): the result is unused
    x = 0x537860 (client, 0)
    x != 0 and [unit] == 0: 0x55b300 (ECX x, EDX unit, code 4) non-zero:
      return; 0x55b300 (ECX unit, EDX x, code 2) non-zero: return
    packet at [EBP-0x120]: +0 0x26, +1 5, +2 the byte at overhead+8
      (0x661220, runs for real), +3 the low byte of [unit], +4 the dword
      [unit+0xc], +0xa 0; bytes +8, +9 and +0xb..+0x19 stay uninitialised
    text at [EBP-0x106] (packet+0x1a): 0x100 bytes zeroed by 0x681ef0
      (hooked), then 0x6611e0 copies the NUL-terminated string at
      overhead+0x10 into it (runs for real)
    0x53c750 (client, packet): sends it; it measures the text length and
      asserts it stays below 0x100, which the fixtures keep

The hooks answer the case: the state getter (2 stack words) returns the
case's x; the unit check (1 stack word) answers per code from the case's
checks map and records the ECX/EDX pair; the two senders record their
arguments (the error sender records the DL byte); the memset hook zeroes
its destination. The cookie check is stubbed to 0, so EAX is 0 on both
exits. The observable is the ordered event list plus EAX; the send event
records the packet bytes +0..+7 and +0xa and the text, skipping the
uninitialised frame bytes.

The fixed cases take a plain send, a non-zero overhead flag byte, a null
unit, a null overhead, gated checks passing, each check failing, the gate
closed by a non-zero unit word, the gate closed by x = 0, both checks
answering non-zero, an empty text, a unit word above one byte and a large
unit id. `--mutation-check` plants one defect per run; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x571620                  # unit_overhead_send
HELLO = 0x5387C0                 # (client): result unused
STATE_GET = 0x537860             # (client, 0): the gate value x
UNIT_CHECK = 0x55B300            # (ECX, EDX, code): a unit pair check
ERR_SEND = 0x53B3D0              # (client, DL, 2 args): an error note
PKT_SEND = 0x53C750              # (client, packet): the packet sender
MEMSET = 0x681EF0                # (dest, val, n)
COOKIE = 0x681A48                # __security_check_cookie stubbed to 0
CALL_LIMIT = 100000


def model(case, mutation=None):
    """What the function should do, from the case only."""
    client = case["client"]
    events = []
    w0 = case["unit_w0"]
    if not case["has_unit"]:
        if mutation != "null_unit_silent":
            a0, a1 = 6, 0xFFFFFFFF
            if mutation == "fail_unit_args_swapped":
                a0, a1 = a1, a0
            dl = 0x77 if mutation == "fail_unit_dl_wrong" else 0x76
            events.append(("fail", client, dl, a0, a1))
        return {"events": events, "eax": 0}
    if not case["has_ovh"]:
        if mutation == "ovh_null_sends":
            head = bytes([0x26, 5, 0, w0 & 0xFF]) + (case["unit_id"] & 0xFFFFFFFF).to_bytes(4, "little")
            events.append(("send", client, head, 0, b""))
            return {"events": events, "eax": 0}
        a0, a1 = w0, case["unit_id"]
        if mutation == "fail_ovh_args_swapped":
            a0, a1 = a1, a0
        events.append(("fail", client, 0x76, a0, a1))
        return {"events": events, "eax": 0}
    if mutation != "skip_hello":
        events.append(("hello", client))
    s0, s1 = client, 0
    if mutation == "state_args_swapped":
        s0, s1 = s1, s0
    events.append(("state", s0, s1))
    x = case["x"]
    if mutation == "gate_ne_or":
        gate = x != 0 or w0 == 0
    elif mutation == "gate_w0_ne":
        gate = w0 != 0
    else:
        gate = x != 0 and w0 == 0
    if gate:
        codes = [2, 4] if mutation == "check_order_swapped" else [4, 2]
        for code in codes:
            cx, dx = (x, case["unit"]) if code == 4 else (case["unit"], x)
            if mutation == "check_args_swapped":
                cx, dx = dx, cx
            events.append(("check", code, cx, dx))
            if case["checks"].get(code, 0) and mutation != "early_ignore":
                return {"events": events, "eax": 0}
    flag = 0 if mutation == "pkt_flag_dropped" else case["ovh_flag"] & 0xFF
    lowbyte = (case["unit_id"] & 0xFF) if mutation == "pkt_lowbyte_from_id" else w0 & 0xFF
    idfield = w0 if mutation == "pkt_idfield_from_w0" else case["unit_id"]
    b0 = 0x25 if mutation == "pkt_id_wrong" else 0x26
    b1 = 4 if mutation == "pkt_len_wrong" else 5
    head = bytes([b0, b1, flag, lowbyte]) + (idfield & 0xFFFFFFFF).to_bytes(4, "little")
    text = b"" if mutation == "text_dropped" else case["ovh_text"]
    events.append(("send", client, head, 0, text))
    return {"events": events, "eax": 0}


MUTATIONS = ("fail_unit_args_swapped", "fail_unit_dl_wrong", "null_unit_silent",
             "fail_ovh_args_swapped", "ovh_null_sends", "skip_hello",
             "state_args_swapped", "gate_ne_or", "gate_w0_ne",
             "check_order_swapped", "check_args_swapped", "early_ignore",
             "pkt_id_wrong", "pkt_len_wrong", "pkt_flag_dropped",
             "pkt_lowbyte_from_id", "pkt_idfield_from_w0", "text_dropped")

OBSERVABLES = ("events", "eax")


class Rig:
    """One emulator; each case seeds the unit block, the overhead block and
    the client, and the hooks answer the state getter and the unit check."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.eax = 0
        self.answers = {}
        m = self.machine
        m.hook(HELLO, self.on_hello, 0)
        m.hook(STATE_GET, self.on_state, 2)
        m.hook(UNIT_CHECK, self.on_check, 1)
        m.hook(ERR_SEND, self.on_err_send, 2)
        m.hook(PKT_SEND, self.on_pkt_send, 0)
        m.hook(MEMSET, self.on_memset, 0)
        m.hook(COOKIE, self.on_cookie, 0)

    def on_hello(self, e):
        self.events.append(("hello", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_state(self, e):
        self.events.append(("state", e.arg(0), e.arg(1)))
        return self.answers["x"]

    def on_check(self, e):
        code = e.arg(0)
        self.events.append(("check", code, e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return self.answers["checks"].get(code, 0)

    def on_err_send(self, e):
        self.events.append(("fail", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX) & 0xFF,
                            e.arg(0), e.arg(1)))
        return 0

    def on_pkt_send(self, e):
        pkt = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("send", e.mu.reg_read(UC_X86_REG_ECX),
                            e.read(pkt, 8), e.r32(pkt + 0xA) & 0xFF,
                            e.cstr(pkt + 0x1A).encode("latin-1")))
        return 0

    def on_memset(self, e):
        e.mu.mem_write(e.arg(0), bytes([e.arg(1) & 0xFF]) * e.arg(2))
        return 0

    def on_cookie(self, e):
        return 0

    def setup(self, spec):
        """A spec: whether the unit and its overhead block exist, the unit
        word and id, the overhead flag byte and text, the gate value x and
        the checks map. The blocks: the unit, the overhead and the client."""
        m = self.machine
        self.events = []
        unit = 0
        if spec["has_unit"]:
            unit = m.alloc(0x100)
            m.w32(unit + 0x00, spec["unit_w0"])
            m.w32(unit + 0x0C, spec["unit_id"])
        overhead = 0
        if spec["has_ovh"]:
            overhead = m.alloc(0x80)
            m.mu.mem_write(overhead + 0x08, bytes([spec["ovh_flag"] & 0xFF]))
            m.mu.mem_write(overhead + 0x10, spec["ovh_text"] + b"\0")
            if unit:
                m.w32(unit + 0xA4, overhead)
        client = m.alloc(0x10)
        self.answers = {"x": spec["x"], "checks": spec["checks"]}
        return dict(spec, unit=unit, overhead=overhead, client=client)

    def run(self, case):
        m = self.machine
        self.eax = m.call(FUNC, ecx=case["unit"], edx=case["client"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        return {"events": list(self.events), "eax": self.eax & 0xFFFFFFFF}


def case(has_unit=True, has_ovh=True, unit_w0=1, unit_id=0x100, ovh_flag=0,
         ovh_text=b"hello", x=0, checks=None):
    return {"has_unit": has_unit, "has_ovh": has_ovh, "unit_w0": unit_w0,
            "unit_id": unit_id, "ovh_flag": ovh_flag, "ovh_text": ovh_text,
            "x": x, "checks": checks or {}}


def fixed_cases():
    """The plain send; a non-zero overhead flag byte; a null unit; a null
    overhead; gated checks passing; each check failing; the gate closed by a
    non-zero unit word; the gate closed by x = 0; both checks answering
    non-zero; an empty text; a unit word above one byte; a large unit id."""
    return [
        case(),                                            # f1 plain send
        case(ovh_flag=0xFF, ovh_text=b"named"),            # f2 flag byte
        case(has_unit=False),                              # f3 null unit
        case(has_ovh=False, unit_w0=0x1234,                # f4 null overhead
             unit_id=0xDEADBEEF),
        case(unit_w0=0, x=3, checks={}),                   # f5 checks pass
        case(unit_w0=0, x=3, checks={4: 1}),               # f6 code 4 fails
        case(unit_w0=0, x=3, checks={2: 1}),               # f7 code 2 fails
        case(unit_w0=5, x=3, checks={4: 1, 2: 1}),         # f8 gate closed
        case(unit_w0=9, x=0),                              # f9 x = 0
        case(unit_w0=0, x=3, checks={4: 1, 2: 1}),         # f10 both answer
        case(ovh_text=b""),                                # f11 empty text
        case(unit_w0=0x1234),                              # f12 word > 1 byte
        case(unit_id=0xF00DBEEF, unit_w0=7),               # f13 large id
    ]


def random_case(rng):
    """The unit present or null; the overhead present or null; the unit word
    zero or any value; the flag byte any value; the text from a short pool;
    x zero or any value; the checks map empty or answering either code."""
    has_unit = rng.randrange(5) != 0
    has_ovh = rng.randrange(5) != 0
    w0 = rng.choice([0, 0, rng.getrandbits(32)])
    text = rng.choice([b"", b"hi", b"Overhead text", b"d2 decomp",
                       bytes(rng.choice(b"abcdefghXYZ 0123") for _ in range(rng.randrange(1, 24)))])
    checks = {}
    if rng.randrange(2) == 0:
        for code in (4, 2):
            if rng.randrange(2) == 0:
                checks[code] = rng.getrandbits(32)
    return case(has_unit=has_unit, has_ovh=has_ovh, unit_w0=w0,
                unit_id=rng.getrandbits(32), ovh_flag=rng.randrange(256),
                ovh_text=text, x=rng.choice([0, 0, 1, 3, rng.getrandbits(32)]),
                checks=checks)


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} unit_overhead_send")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()