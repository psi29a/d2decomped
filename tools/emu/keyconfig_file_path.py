# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00469650 (keyconfig_file_path) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python keyconfig_file_path.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00469650

FUN_00469650 (`0x469650..0x469778`, no stack arguments, plain RET) builds the
key-config file path unnamed-frontier.md:88 describes and probes it. It
clears three frame buffers, fills the first with the resolved save path
(FUN_00407050, ECX buffer and EDX size 0x104), then, when the subdirectory
string at `DAT_007A0500` is not empty, formats `<save><sub>\` into a second
buffer with "%s%s\\" (FUN_00413a40), makes those directories (FUN_00406a10)
and formats `<that><user>.key` with "%s%s.key" from `DAT_007A05C4`. Both the
subdirectory and the fallback path are then probed through FUN_00406960 (the
create-file wrapper: ECX the path, EDX from the caller's EDI, ESI on the
stack): when the first probe answers -1, or the subdirectory was empty, the
fallback `<save><user>.key` replaces the buffer and is probed the same way.
The answer in EAX is whatever the last hooked call left; no global changes.

## The oracle

The two global strings are planted per case at their fixed addresses, the
save-path getter is answered from the case and writes it truncated to its
buffer, the formatter runs as a plain %s substitution writing into the
destination (truncated like snprintf), and the mkdir and create wrappers log
the path they were handed. The probe answers come from a per-case queue;
after the first probe the run ends on success and continues into the fallback
on -1. ESI and EDI go in as sentinels and stay untouched.

Fixed cases cover the subdirectory hit, the empty-subdirectory fallback, a
failed first probe running both paths, a save path long enough to truncate
and an empty user string. Random cases re-roll the strings, lengths, probe
answers and register inputs.

`--mutation-check` flips one expectation per defect; some case catches each:
`resolve_size_wrong`, `sub_gate_ignored`, `mkdir_skipped`,
`fallback_after_success`, `path_order_swapped`, `suffix_missing`,
`truncation_at_full_size`, `create_args_wrong`, `edi_not_passed`,
`resolve_skipped`.

d2d keeps its keys in d2d.cfg (apps/d2d/input/keyconfig.hpp:201), so this has
no counterpart to compare.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x469650
RESOLVE = 0x407050             # (ECX buffer, EDX size): the save path getter
FORMAT = 0x413A40              # snprintf-style: dst, size, fmt, then pointers
MKDIR = 0x406A10               # (ECX path): the folders along it
CREATE = 0x406960              # the create-file wrapper: ECX path, EDX, five words

SUB_AT = 0x7A0500              # the subdirectory string, empty switches paths
USER_AT = 0x7A05C4             # the user-name string
FMT_SUB = "%s%s\\"
FMT_KEY = "%s%s.key"
SIZE = 0x104

CALL_LIMIT = 2000

# No stack arguments: emu.call leaves the return word at BASE - 4, the frame
# puts EBP one below that, and plain RET comes back four bytes above entry.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4
EBP_AT = ENTRY_SP - 4

BUF_SAVE = -0x30C              # the three frame buffers by their EBP offset
BUF_KEY = -0x104
BUF_SUB = -0x208

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB


class CaseFailure(Exception):
    pass


def store(text, size):
    """What snprintf leaves in a buffer of `size`: truncated plus the NUL."""
    return text[:size - 1]


def cstr(value):
    out = bytearray()
    while value and value[-1]:
        out.append(value.pop())
    return bytes(reversed(out)).decode("latin-1") if out else ""


def expected(case, mutation=None):
    """The whole call as (events, expected EAX); a claim bends one entry."""
    save = store(case["save"], SIZE)
    sub = case["sub"]
    user = case["user"]
    suffix = "" if mutation == "suffix_missing" else ".key"

    events = []
    if mutation != "resolve_skipped":
        size = 0x100 if mutation == "resolve_size_wrong" else SIZE
        events.append(("resolve", BUF_SAVE, size))

    gate_open = bool(sub) or mutation == "sub_gate_ignored"
    sub_view = sub if sub else ("x" if mutation == "sub_gate_ignored" else "")
    if gate_open and sub_view:
        b3_order = (save, sub_view)
        if mutation == "path_order_swapped":
            b3_order = (sub_view, save)
        key_store = store("".join(b3_order) + "\\", SIZE)
        events.append(("format", BUF_SUB, SIZE, FMT_SUB, *b3_order))
        if mutation != "mkdir_skipped":
            events.append(("mkdir", key_store))
        b2_order = (key_store, user)
        events.append(("format", BUF_KEY, SIZE, FMT_KEY, *b2_order))
        joined = "".join(b2_order) + suffix
        cut = SIZE if mutation == "truncation_at_full_size" else SIZE - 1
        events.append(create_event(joined[:cut], case, mutation))

    if not sub or case["probe1"] == -1 or mutation == "fallback_after_success":
        fb_order = (save, user)
        events.append(("format", BUF_KEY, SIZE, FMT_KEY, *fb_order))
        joined = "".join(fb_order) + suffix
        cut = SIZE if mutation == "truncation_at_full_size" else SIZE - 1
        events.append(create_event(joined[:cut], case, mutation))

    # The answer in EAX is whatever the last real create probe returned.
    queue = list(case["probes"])

    def take():
        return queue.pop(0) if queue else 0x5A5A

    answer = take()
    if sub and case["probe1"] == -1:
        answer = take()
    return events, answer & 0xFFFFFFFF


def create_event(path, case, mutation=None):
    # EDX carries the caller's EDI; the five words are 0, 0, ESI, 0x80, 0.
    edx = 0 if mutation == "edi_not_passed" else case["edi"]
    words = [0, 0, case["esi"], 0x80, 0]
    if mutation == "create_args_wrong":
        words = [0, 0, case["esi"], 0, 0x80]
    return (("create", path) + tuple(word & 0xFFFFFFFF for word in (edx, *words)))


def prepare(machine, rig, case):
    """Plant the two global strings and reset the probe queue."""
    machine.mu.mem_write(SUB_AT, case["sub"].encode("latin-1") + b"\0")
    machine.mu.mem_write(USER_AT, case["user"].encode("latin-1") + b"\0")
    rig.probes = list(case["probes"])


def describe(case):
    return (f"save={case['save'][:12]!r} sub={case['sub'][:8]!r} "
            f"user={case['user'][:8]!r} p={case['probe1']}")


class Rig:
    """Answers the path getter and the wrappers; records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.probes = []
        self.save = ""

        machine.hook(RESOLVE, self.on_resolve, 0)
        machine.hook(FORMAT, self.on_format, 0)
        machine.hook(MKDIR, self.on_mkdir, 0)
        machine.hook(CREATE, self.on_create, 5)

    def reset(self, case):
        self.events = []
        self.probes = list(case["probes"])
        self.save = case["save"]

    def reg(self, name):
        return self.m.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def on_resolve(self, m):
        buffer_at, size = self.reg("ECX"), self.reg("EDX")
        text = self.save.encode("latin-1")[:size - 1]
        m.mu.mem_write(buffer_at, text + b"\0")
        self.events.append(("resolve", buffer_at - self.reg("EBP"), size))
        return 0

    def on_format(self, m):
        dst, size = m.arg(0), m.arg(1)
        fmt = self.m.cstr(m.arg(2))
        parts = [self.m.cstr(m.arg(index)) for index in (3, 4)]
        text = ""
        used = 0
        pos = 0
        while pos < len(fmt):
            if fmt[pos] == "%":
                text += parts[used]
                used += 1
                pos += 2
                continue
            text += fmt[pos]
            pos += 1
        m.mu.mem_write(dst, text.encode("latin-1")[:size - 1] + b"\0")
        self.events.append(("format", dst - self.reg("EBP"), size, fmt, *parts))
        return len(text)

    def on_mkdir(self, m):
        self.events.append(("mkdir", self.m.cstr(self.reg("ECX"))))
        return 0

    def on_create(self, m):
        path = self.m.cstr(self.reg("ECX"))
        words = [m.arg(index) & 0xFFFFFFFF for index in range(5)]
        self.events.append(("create", path, self.reg("EDX"), *words))
        return self.probes.pop(0) if self.probes else 0x5A5A


def fixed_cases():
    """The paths build; the strings and probe answers vary per case."""
    cases = []

    def base(save="C:\\Save\\", sub="acct", user="hero", **over):
        case = {"save": save, "sub": sub, "user": user,
                "probe1": 0x5A5A, "probes": [0x5A5A], "edi": 0xEDEDEFE,
                "esi": ESI_KEEP}
        case.update(over)
        return case

    cases.append(base())                              # a subdirectory hit
    cases.append(base(sub=""))                        # the empty gate: straight to fallback
    cases.append(base(probe1=-1, probes=[-1, 0x7171]))  # the first probe fails; both paths run
    cases.append(base(save="L" * 400))               # a save path too long for its buffer
    cases.append(base(user=""))                       # an empty user name
    return cases


def random_case(rng):
    alphabet = [chr(code) for code in range(32, 127)]
    def text(max_len):
        return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, max_len)))
    probe1 = rng.choice((0x5A5A, 0x5A5A, -1))
    return {
        "save": text(220),
        "sub": text(20) if rng.randrange(4) else "",
        "user": text(20) if rng.randrange(8) else "",
        "probe1": probe1,
        "probes": [probe1] + ([rng.choice((0x7171, -1))] if probe1 == -1 else []),
        "edi": rng.getrandbits(32) | 1,
        "esi": rng.getrandbits(32) | 1,
    }


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")

    want_events, want_eax = expected(case, mutation)
    eax = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"esi": case["esi"], "edi": case["edi"],
                             "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    for reg, keep in ((UC_X86_REG_ESI, case["esi"]), (UC_X86_REG_EDI, case["edi"]),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep & 0xFFFFFFFF:
            raise CaseFailure(f"{label}: kept {keep & 0xFFFFFFFF:#x} shows {got:#x}")
    if eax & 0xFFFFFFFF != want_eax & 0xFFFFFFFF:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model says {want_eax & 0xFFFFFFFF:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {EXIT_ESP:#x}")


CLAIMS = (
    "resolve_size_wrong",
    "sub_gate_ignored",
    "mkdir_skipped",
    "fallback_after_success",
    "path_order_swapped",
    "suffix_missing",
    "truncation_at_full_size",
    "create_args_wrong",
    "edi_not_passed",
    "resolve_skipped",
)


def main():
    parser = argparse.ArgumentParser(description="the key-config file path")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} keyconfig_file_path")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()