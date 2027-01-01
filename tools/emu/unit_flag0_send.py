# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_flag0_send against game.exe (FUN_00581a20).

    cd tools/emu && .venv/bin/python unit_flag0_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00581a20

FUN_00581a20 (167 bytes, `0x581a20..0x581acb`, fastcall ECX a unit record and
EDX an object record, plain `RET`) is the bit-0 branch of `unit_flags_send`
(`FUN_00581ad0`, frontier-ring.md), which calls it only when `[unit+0xc4]`
bit 0 is set; its only caller. The unit record reads: +4 a row index, +0xc a
dword resent below, a dword at +0x10 (its low word is resent) and +0x14 a pointer whose +0xc must be
non-zero for the last send; `+0xc4` bit 1 is resent as a flag.

Flow, from the disassembly:

- scmd_send_12 (`FUN_0053b470`, five words, `RET 0x14`; EDX 0xe, ECX the
  object) queues byte, byte, dword, byte, byte, dword — 0xe, 2, `[unit+0xc]`,
  3, bit 1 of `[unit+0xc4]`, the word at `+0x10` (frontier-ring.md's layout).
- objects_row (`FUN_00640e90`, stdcall index, `RET 4`) answers the row for
  the `+4` index; its byte `+0x167` selects the branch. A zero byte ends the
  function with EAX the row pointer's high three bytes and that zero byte.
- Bit 4 of the row byte: scmd_0x60_unit (`FUN_0053d900`, ECX the object, EDX
  the unit; net-packets.md) runs and its answer is EAX on return.
- Otherwise only when the `+0x10` dword equals 1 and bit 0 of the row byte is
  set: object_data_8 (`FUN_00621B70`, one word, `RET 4`) answers a pointer
  whose low byte becomes the slot byte (0 when it answers null — but the
  pushed word keeps the unit's high three bytes over that slot), and
  scmd_skill_at_xy (`FUN_0053D4D0`, seven words, `RET 0x1C`; EDX the same
  high bytes with a low byte 2, ECX the object) runs when
  `[[unit+0x14]+0xc]` is non-zero; its answer is EAX on return. A zero
  there skips only that send, and EAX is that zero.
- The null-unit guard at the entry falls through to the fixed address 0x10
  (`MOVZX EDX,[ESI+0x10]` with ESI 0), which game.exe's image does not map:
  that path cannot run and has no case here.

## Oracle

Every callee is replaced and records its words plus the register inputs each
call site leaves behind (ECX/EDX on the scmd calls, including the unit's high
three bytes that ride along under the slot byte). The model predicts the
event list and EAX per path — the row-shape value on the early exits — before
anything runs. Fixed cases cover the bit-4 send, the full skill send with a
non-null object_data_8 answer, its null answer (slot byte 0), a `+0x10` dword
that is not 1 in its low or its high half (the check holds the send), a row byte with neither branch bit
and a zero `[[unit+0x14]+0xc]`; random ones re-roll those choices. Fifteen
planted defects — `flag_bit_zero`, `row_index_wrong`, `mode_four_goes_to_skill`,
`word_ten_not_required`, `null_objdata_reads_one`, `upper_bytes_lost`,
`count_minus_one_dropped`, `records_swapped`, `dl_byte_three`,
`esi_field_wrong`, `exit_eax_from_row`, `send12_constant_wrong`,
`send12_opcode_wrong`, `word_ten_read_as_word` and `zero_link_keeps_eax` — each
diverge on a fixed case, so each is caught at the default count and at
`--count 1`. The harness also checks EBX/ESI/EDI return as sentinels and ESP
ends balanced.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, \
    UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x581A20            # unit_flag0_send: fastcall ECX the unit, EDX the object, plain RET
SEND_12 = 0x53B470         # scmd_send_12: five words, RET 0x14 (frontier-ring.md)
ROW = 0x640E90             # objects_row: stdcall index, RET 4
U0X60 = 0x53D900           # scmd_0x60_unit: ECX object, EDX unit, no words
OBJDATA8 = 0x621B70        # object_data_8: one word, RET 4
SKILL = 0x53D4D0           # scmd_skill_at_xy: seven words, RET 0x1C (scmd_senders.py)
ROW_FLAG_OFFSET = 0x167    # the objects_row byte that picks the branch
D_EBX = 0xB3E8C0DE         # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
LIMIT_INSTR = 2000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00581a20 on game.exe with every callee hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}

    def install(self):
        m = self.machine

        def send_12(e):
            self.events.append(("send_12", e.mu.reg_read(UC_X86_REG_ECX),
                                e.mu.reg_read(UC_X86_REG_EDX),
                                e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
            return 0

        def row(e):
            self.events.append(("row", e.arg(0)))
            return self.script["row"]

        def u0x60(e):
            self.events.append(("u0x60", e.mu.reg_read(UC_X86_REG_ECX),
                                e.mu.reg_read(UC_X86_REG_EDX)))
            return self.script["r1"]

        def objdata8(e):
            self.events.append(("objdata8", e.arg(0)))
            return self.script["obj_ptr"]

        def skill(e):
            self.events.append(("skill", e.mu.reg_read(UC_X86_REG_ECX),
                                e.mu.reg_read(UC_X86_REG_EDX),
                                e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                                e.arg(4), e.arg(5), e.arg(6)))
            return self.script["r3"]

        m.hook(SEND_12, send_12, 5)         # ret 0x14: five words were pushed
        m.hook(ROW, row, 1)
        m.hook(U0X60, u0x60, 0)
        m.hook(OBJDATA8, objdata8, 1)
        m.hook(SKILL, skill, 7)             # ret 0x1c: seven words were pushed

    def plan(self, case):
        """Plant the unit and object records plus this case's scripted answers."""
        m = self.machine
        unit = m.alloc(0x200)
        extra = m.alloc(0x20)               # the +0x14 target: its +0xc must be non-zero
        obj_ptr = m.alloc(0x20) if case["objdata_ok"] else 0
        row_buf = m.alloc(0x1C0)
        for offset, value in {4: case["row_index"], 0xc: case["c_field"],
                              0x14: extra, 0xc4: case["flags"]}.items():
            m.w32(unit + offset, value)
        m.w32(unit + 0x10, case["w10"])
        m.w32(extra + 0xc, case["link_val"])
        m.mu.mem_write(row_buf + ROW_FLAG_OFFSET, bytes([case["row_flag"]]))
        if obj_ptr:
            m.w32(obj_ptr, case["obj_byte"])
        self.script = {"row": row_buf, "r1": case["r1"], "r3": case["r3"],
                       "obj_ptr": obj_ptr}
        case["_planted"] = {"unit": unit, "row": row_buf, "obj_ptr": obj_ptr}


# The model's knobs; the default is what the disassembly says, each mutant
# turns one of them.
def trace(case, *, flag_bit=1, row_from_index=True, mode_four=True,
          w10_required=True, null_slot_zero=True, upper_bytes=True,
          decrement=True, swap_records=False, dl_byte=2, skill_word_from="c_field",
          branch_answers_callee=True, first_queued=2, opcode=0xE,
          w10_mask=0xFFFFFFFF, zero_link_eax=True):
    """The event list and EAX the function leaves on this case's planted inputs."""
    unit = case["_planted"]["unit"]
    obj = case["obj"]
    row_shape = _u32((case["_planted"]["row"] & 0xFFFFFF00) | case["row_flag"])
    resent = case["w10"] & 0xFFFF
    # MOV DL over the resent word: EDX keeps its second byte
    events = [("send_12", unit if swap_records else obj, (resent & 0xFF00) | opcode, first_queued,
               case["c_field"], 3, (_u32(case["flags"]) >> flag_bit) & 1, resent),
              ("row", case["row_index"] if row_from_index else case["c_field"])]
    fb = case["row_flag"]
    if fb == 0:
        return {"events": events, "eax": _u32(case["_planted"]["row"] & 0xFFFFFF00)}
    if mode_four and (fb & 4):
        events.append(("u0x60", unit if swap_records else obj,
                       case["_planted"]["unit"] if not swap_records else obj))
        return {"events": events,
                "eax": row_shape if not branch_answers_callee else case["r1"]}
    if (case["w10"] & w10_mask == 1 or not w10_required) and (fb & 1):
        slot_byte = (case["obj_byte"] & 0xFF) if case["objdata_ok"] else (0 if null_slot_zero else 1)
        events.append(("objdata8", unit))
        if case["link_val"]:
            high = (unit & 0xFFFFFF00) if upper_bytes else 0
            slot_word = _u32(high | slot_byte)
            first_word = {"c_field": case["c_field"], "row_index": case["row_index"]}[skill_word_from]
            events.append(("skill", unit if swap_records else obj,
                           _u32((unit & 0xFFFFFF00) | dl_byte),
                           first_word, 0, 0,
                           case["link_val"] if not decrement else _u32(case["link_val"] - 1),
                           0, slot_word, 0))
            return {"events": events,
                    "eax": row_shape if not branch_answers_callee else case["r3"]}
        return {"events": events, "eax": 0 if zero_link_eax else row_shape}
    return {"events": events, "eax": row_shape}


MUTATIONS = {
    "flag_bit_zero": dict(flag_bit=0),               # send_12 resends bit 0 of the flags instead of bit 1
    "row_index_wrong": dict(row_from_index=False),  # objects_row gets the +0xc word instead of the +4 index
    "mode_four_goes_to_skill": dict(mode_four=False),   # the row byte's bit 4 falls into the skill checks below
    "word_ten_not_required": dict(w10_required=False),  # the +0x10 must-equal-1 check is dropped
    "null_objdata_reads_one": dict(null_slot_zero=False),   # a null object_data_8 answer yields slot byte 1
    "upper_bytes_lost": dict(upper_bytes=False),     # the pushed slot word loses the unit's high three bytes
    "count_minus_one_dropped": dict(decrement=False),    # scmd_skill_at_xy receives the link word un-decremented
    "records_swapped": dict(swap_records=True),      # the object and unit exchange places in the scmd calls
    "dl_byte_three": dict(dl_byte=3),                # scmd_skill_at_xy's EDX low byte is 3 instead of 2
    "esi_field_wrong": dict(skill_word_from="row_index"),   # its first word comes from the wrong offset
    "exit_eax_from_row": dict(branch_answers_callee=False),    # branches answer the row shape, not their callee's
    "send12_constant_wrong": dict(first_queued=4),   # send_12's second queued byte is 4 instead of 2
    "send12_opcode_wrong": dict(opcode=0xF),         # send_12's packet id in DL is 0x0f instead of 0x0e
    "word_ten_read_as_word": dict(w10_mask=0xFFFF),  # the must-equal-1 check ignores the high half
    "zero_link_keeps_eax": dict(zero_link_eax=False),   # a zero link answers the row shape
}


def fixed_cases():
    base = dict(row_index=0x11223344, c_field=0x55AA5501, flags=0x6,
                link_val=0x77, r1=0xCAFEF00D, r3=0xD00DFACE)
    return [
        dict(name="row_bit4_sends_0x60", row_flag=4, w10=3, objdata_ok=True,
             obj_byte=0x2A, obj=0x5EED0001, **base),
        dict(name="skill_full", row_flag=1, w10=1, objdata_ok=True,
             obj_byte=0x2B, obj=0x5EED0002, **dict(base, flags=0x2)),
        dict(name="skill_null_objdata", row_flag=3, w10=1, objdata_ok=False,
             obj_byte=0x2C, obj=0x5EED0003, **base),
        dict(name="word_ten_not_one", row_flag=1, w10=2, objdata_ok=True,
             obj_byte=0x2D, obj=0x5EED0004, **base),
        dict(name="word_ten_high_half", row_flag=1, w10=0x10001, objdata_ok=True,
             obj_byte=0x30, obj=0x5EED0007, **base),
        dict(name="row_byte_no_branch", row_flag=8, w10=1, objdata_ok=True,
             obj_byte=0x2E, obj=0x5EED0005, **base),
        dict(name="link_val_zero", row_flag=3, w10=1, objdata_ok=True,
             obj_byte=0x2F, obj=0x5EED0006, **dict(base, link_val=0)),
    ]


def random_case(rng):
    return {
        "name": "random",
        "row_index": rng.getrandbits(32),
        "c_field": rng.getrandbits(32),
        "flags": rng.randrange(0, 1 << 8) | ((rng.random() > 0.5) << 1),
        "link_val": 0 if rng.random() < 0.2 else rng.getrandbits(32) | 1,
        "r1": rng.getrandbits(32),
        "r3": rng.getrandbits(32),
        "row_flag": rng.choice((0, 1, 2, 3, 4, 5, 6, 8, 9, 0x84)),
        "w10": rng.choice((0, 1, 1, 2, 3, 0x10001, rng.getrandbits(32))),
        "obj": rng.getrandbits(32) | 1,
        "objdata_ok": rng.random() > 0.3,
        "obj_byte": rng.getrandbits(32),
    }


FIXED = fixed_cases()


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    frame = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case)
        want = trace(case) if mutation is None else trace(case, **MUTATIONS[mutation])
        result = run(rig, case)
        events = result["events"]
        label = f"case {number} ({case['name']})"
        if len(events) != len(want["events"]):
            return (f"{label}: {len(events)} events, expected {len(want['events'])}: "
                    f"{events!r} vs {want['events']!r}")
        for index, (got, expected) in enumerate(zip(events, want["events"], strict=True)):
            if got != expected:
                return f"{label}: event {index}: got {got!r}, expected {expected!r}"
        for name, sentinel in (("ebx", D_EBX), ("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != sentinel:
                return (f"{label}: {name.upper()} came back {result[name]:#x}, "
                        f"expected {sentinel:#x}")
        if result["eax"] != _u32(want["eax"]):
            return f"{label}: EAX {result['eax']:#x}, expected {_u32(want['eax']):#x}"
        if result["esp"] != frame:
            return f"{label}: ESP {result['esp']:#x}, expected {frame:#x}"
    return None


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, ecx=case["_planted"]["unit"], edx=case["obj"], limit=LIMIT_INSTR,
           regs={"ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
        "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": _u32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": _u32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()