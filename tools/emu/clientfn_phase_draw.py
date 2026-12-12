# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 4 of the object dispatch table: FUN_004bd860, the drawn phase change.

Run: cd tools/emu && .venv/bin/python clientfn_phase_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bd860

`FUN_004bd860` (145 bytes, 0x4bd860..0x4bd8f0) is the ClientFn 4 entry of the
19-slot table at `0x7277f0`.

    004bd864  CALL dword ptr [0x006cc260]      ; timeGetTime
    004bd86c  CMP dword ptr [ESI + 0xd4],EDI
    004bd872  JAE 0x004bd8ae                   ; the stamp is still ahead
    004bd874  PUSH 0x2ee0 / LEA ECX,[ESI + 0x20] / MOV EDX,0x1b58
    004bd881  CALL 0x004bc500                  ; a draw: [0x1b58, 0x2ee0)
    004bd886  ADD EAX,EDI
    004bd888  MOV dword ptr [ESI + 0xd4],EAX   ; the stamp
    004bd88e  MOV EAX,[ESI + 0x14] / MOV ECX,[EAX]
    004bd893  MOVZX EDX,byte ptr [ECX + 0x12e]
    004bd89a  PUSH 0x3 / PUSH ESI
    004bd89d  MOV dword ptr [ESI + 0x44],EDX   ; the record's frame
    004bd8a0  CALL 0x00624690                  ; (object, 3)
    004bd8a9  CALL 0x00470610                  ; (object, 0)
    004bd8ae  CMP dword ptr [ESI + 0x10],0x3   ; state 3
    004bd8b2  JNE 0x004bd8e5
    004bd8b4  MOV EAX,[ESI + 0x14] / MOV EAX,[EAX]
    004bd8b9  MOV ECX,[EAX + 0xe4]
    004bd8bf  SUB ECX,0x100
    004bd8c5  CMP dword ptr [ESI + 0x44],ECX   ; signed
    004bd8c8  JL 0x004bd8e5
    004bd8ca  MOVZX EDX,byte ptr [EAX + 0x129]
    004bd8d1  PUSH 0x0 / PUSH ESI
    004bd8d4  MOV dword ptr [ESI + 0x44],EDX
    004bd8d7  CALL 0x00624690                  ; (object, 0)
    004bd8e0  CALL 0x00470610                  ; (object, 0)
    004bd8e5  MOV ECX,ESI
    004bd8e7  CALL 0x004cb460                  ; (object)
    004bd8ed  XOR AL,AL                        ; answer 0

Past its stamp the body draws a delay in [0x1b58, 0x2ee0), stamps it plus
the time, stores the record's `+0x12e` frame in `+0x44` and calls the pair
with (object, 3) and (object, 0). In state 3, once `+0x44` has reached
`record->+0xe4 - 0x100` (a signed compare), it stores the record's `+0x129`
frame and calls the pair with (object, 0) twice. It always ends on
`0x4cb460(object)` and answers 0 in `AL`. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD860
NAME = "clientfn_phase_draw"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("wrong_min", "wrong_max", "wrong_frame_byte", "pair_word_two", "missing_load",
             "tail_state_two", "tail_signed_unsigned", "skip_reset", "answer_one", "no_stamp")


class Model(rig.Model):
    """A seeded draw past the stamp, then the state 3 tail test against the record."""

    defect = None

    def body(self, case):
        if self.deadline < self.time:
            low = 0x2710 if self.defect == "wrong_min" else 0x1B58
            high = 0x3A98 if self.defect == "wrong_max" else 0x2EE0
            drawn = self.answer("DELAY", 0x1800)
            self.call("DELAY", "seed", low, high, value=drawn)
            if self.defect != "no_stamp":
                self.deadline = (drawn + self.time) & rig.MASK
            frame = self.record.get(0x12E if self.defect != "wrong_frame_byte" else 0x129, 0) & 0xFF
            self.compare = frame
            word = 2 if self.defect == "pair_word_two" else 3
            self.call("STATE_FLAG", "obj", word, value=self.answer("STATE_FLAG", 0))
            if self.defect != "missing_load":
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        state = 2 if self.defect == "tail_state_two" else 3
        if self.state == state:
            limit = (self.record.get(0xE4, 0) - 0x100) & rig.MASK
            if self.defect == "tail_signed_unsigned":
                reached = self.compare >= limit
            else:
                reached = signed(self.compare) >= signed(limit)
            if reached:
                frame = self.record.get(0x129, 0) & 0xFF
                self.compare = frame
                self.call("STATE_FLAG", "obj", 0, value=self.answer("STATE_FLAG", 0))
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.defect != "skip_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1 if self.defect == "answer_one" else 0


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


def cases(count):
    """Stamps behind and ahead, every state, and compares around the 0xe4 limit."""
    out = []
    time = 0x40000
    for state in (0, 1, 2, 3, 4):
        for deadline in (time - 1, time, time + 1):
            for record_limit, compare in ((0x400, 0x2FF), (0x400, 0x300), (0x400, 0x301), (0x100, 0),
                                          (0xFFFFFF00, 0x100), (0x80000000, 0x7FFFFFFF), (0x80, 0xFFFF0000)):
                out.append(rig.Case(label=f"state {state} stamp {deadline:#x} limit {record_limit:#x} compare {compare:#x}",
                                    state=state, deadline=deadline, time=time, compare=compare,
                                    record={0x129: 0x21, 0x12E: 0x42, 0xE4: record_limit},
                                    answers={"DELAY": 0x2000, "STATE_FLAG": 1, "STATE_LOAD": 1,
                                             "STATE_RESET": 0}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 5, time=0x50000 + index * 17,
                            deadline=0x50000 + index * 17 - (index % 3) * 0x200,
                            compare=(index * 0x33) & 0xFFFF,
                            record={0x129: index & 0xFF, 0x12E: (index * 3) & 0xFF,
                                    0xE4: 0x100 + (index % 5) * 0x100},
                            answers={"DELAY": index % 0x1000, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
