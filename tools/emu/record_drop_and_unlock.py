# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x52e5d0 record drop of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python record_drop_and_unlock.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0052E5D0

`FUN_0052e5d0` (0x52e5d0..0x52e5fc, `RET 0x8`: ECX the table record's owner and two stack words —
the record and a flag), measured at the disassembly:

    PUSH EDI(record) / CALL FUN_0052e490       ; the unlink of the record's two links (RET 4, net-join.md:602)
    EAX = [ECX owner] / EDX = [EAX]            ; vtable slot 0
    PUSH EDI(record) / MOV ECX,owner / CALL EDX ; the delete; it pops its word (no ADD ESP after)
    CMP flag,0 / JZ                            ; a clear flag skips the leave
    PUSH owner+0x50 / CALL [LeaveCriticalSection]
                                              ; and while the flag is set that import's answer
                                              ; replaces the virtual one

net-join.md line 606 reads it as celcmp.md's `FUN_00602a10` twin ("as FUN_00602620, then leave +0x50
when the flag is set"); its caller is `FUN_0052e770` at 0x52e84a with the flag −1. d2d cites no line.

## The oracle

The unlink and the virtual slot-0 delete are hooked (the vtable points at a planted heap word, so this
oracle controls both the delete's arguments and its answer) and the `LeaveCriticalSection` import slot is
overridden to log the object it is handed. What is observed is the ordered event log and the answer: the
delete's planted status while the flag is clear, the leave import's otherwise. Named cases cover a clear
flag and the caller's −1; random builds vary flag and all three statuses. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x52E5D0
UNLINK = 0x52E490                        # unlink the record's two links; RET 4
LEAVE_IMP = 0x6CC214                     # the IAT cell of LeaveCriticalSection (pefile)
LOCK_OFF = 0x50                          # PUSH owner+0x50 when the flag is set
CALL_LIMIT = 20000
NAME = "record_drop_and_unlock"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the answer as the disassembly says."""
    owner, record = spec["owner"], spec["record"]

    unlink_word = wrap(record + 4) if claim == "unlink_word_plus_four" else wrap(record)
    this = wrap(record) if claim == "virtual_this_is_record" else wrap(owner)
    delete = ("delete", this, wrap(record))
    unlink = ("unlink", unlink_word)

    events = [unlink, delete] if claim != "unlink_after_delete" else [delete, unlink]

    lock_at = owner + 0x4C if claim == "lock_offset_wrong" else owner + LOCK_OFF
    leaves = (spec["flag"] != 0) != (claim == "flag_branch_inverted") or claim == "leave_unconditional"
    if leaves:
        events.append(("leave", wrap(lock_at)))

    if claim == "answer_is_unlink_status":
        answer = spec["unlink_status"]
    elif spec["flag"] == 0:
        answer = spec["status"]
    else:
        answer = spec["leave_status"]
    return events, wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"status": 0, "unlink_status": 0, "leave_status": 0}
        self.fake = machine.alloc(16)     # the planted vtable slot-0 target

        def on_unlink(e):
            """the unlink: its word logged; its answer is dropped by the wrapper."""
            self.events.append(("unlink", wrap(e.arg(0))))
            return box["unlink_status"]

        def on_delete(e):
            """the virtual delete: ECX and its word logged; the planted status answered."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            self.events.append(("delete", wrap(ecx), wrap(e.arg(0))))
            return box["status"]

        def on_leave(e):
            """the import: its stack word (the object to release) logged; the planted status."""
            self.events.append(("leave", wrap(e.arg(0))))
            return box["leave_status"]

        machine.hook(UNLINK, on_unlink, 1)        # its RET 4 pops the record word
        machine.hook(self.fake, on_delete, 1)     # the delete pops the record word too
        machine.slots[machine.r32(LEAVE_IMP)] = ("leave", lambda e: (on_leave(e), 1))
        self.box = box

    def place(self, spec):
        """Plant the owner block whose vtable slot 0 reaches the fake delete."""
        machine = self.machine
        owner = machine.alloc(0x80)
        vtable = machine.alloc(16)
        machine.w32(owner, vtable)
        machine.w32(vtable, self.fake)
        spec["owner"] = owner

    def run(self, spec):
        """Call the wrapper and read back what it observed."""
        for field in ("status", "unlink_status", "leave_status"):
            self.box[field] = spec[field] & 0xFFFFFFFF
        self.events = []
        answer = self.machine.call(FUNC, spec["record"], spec["flag"], ecx=spec["owner"],
                                   limit=CALL_LIMIT)
        return self.events, wrap(answer)


def prepare(spec):
    """The shared fields; place() resolves the owner."""
    for field in ("record", "flag", "status", "unlink_status", "leave_status"):
        spec.setdefault(field, 0)
    spec.setdefault("owner", 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)

    def pick():
        return rng.choice((0, 1, -1, rng.getrandbits(32)))

    spec = prepare({"record": rng.getrandbits(32), "flag": rng.choice((0, 1, -1)),
                    "status": pick(), "unlink_status": pick(), "leave_status": pick()})
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("a clear flag drops the record through slot zero and answers its result",
     {"record": 0x1234, "flag": 0, "status": 7, "unlink_status": -2, "leave_status": 9}),
    ("the caller's −1 leaves the lock last and answers the import",
     {"record": 0x1234, "flag": -1, "status": 3, "unlink_status": -5, "leave_status": 8}),
)


CLAIMS = ("unlink_after_delete", "virtual_this_is_record", "unlink_word_plus_four",
          "lock_offset_wrong", "leave_unconditional", "flag_branch_inverted",
          "answer_is_unlink_status")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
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
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()