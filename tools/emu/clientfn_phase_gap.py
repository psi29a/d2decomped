# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 6 of the object dispatch table: FUN_004bd9c0, the equality phase gap.

Run: cd tools/emu && .venv/bin/python clientfn_phase_gap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bd9c0

`FUN_004bd9c0` (148 bytes, 0x4bd9c0..0x4bda53) is the ClientFn 6 entry of the
19-slot table at `0x7277f0`.

    004bd9c4  CALL dword ptr [0x006cc260]      ; timeGetTime
    004bd9cc  CMP dword ptr [ESI + 0xd4],EDI
    004bd9d2  JAE 0x004bda0e                   ; the stamp is still ahead
    004bd9d4  PUSH 0x7530 / LEA ECX,[ESI + 0x20] / MOV EDX,0x4e20
    004bd9e1  CALL 0x004bc500                  ; a draw: [0x4e20, 0x7530)
    004bd9e6  ADD EAX,EDI
    004bd9e8  MOV dword ptr [ESI + 0xd4],EAX
    004bd9ee  MOV EAX,[ESI + 0x14] / MOV ECX,[EAX]
    004bd9f3  MOVZX EDX,byte ptr [ECX + 0x12e]
    004bd9fa  PUSH 0x3 / PUSH ESI
    004bd9fd  MOV dword ptr [ESI + 0x44],EDX
    004bd9fc  CALL 0x00624690                  ; (object, 3)
    004bda09  CALL 0x00470610                  ; (object, 0)
    004bda0e  MOV EAX,[ESI + 0x10]
    004bda11  CMP EAX,0x3 / JB 0x004bda48      ; states 3 and up
    004bda16  MOV ECX,[ESI + 0x14] / MOV ECX,[ECX]
    004bda1b  MOV EDX,[ECX + EAX*4 + 0xd8]
    004bda22  SUB EDX,0x100
    004bda28  CMP dword ptr [ESI + 0x44],EDX
    004bda2b  JNE 0x004bda48                   ; equality, not a threshold
    004bda2d  MOVZX EAX,byte ptr [ECX + 0x129]
    004bda37  MOV dword ptr [ESI + 0x44],EAX
    004bda3a  CALL 0x00624690                  ; (object, 0)
    004bda43  CALL 0x00470610                  ; (object, 0)
    004bda48  MOV ECX,ESI
    004bda4a  CALL 0x004cb460                  ; (object)
    004bda50  XOR AL,AL

Past its stamp the body draws [0x4e20, 0x7530) into the stamp, copies the
record's `+0x12e` into `+0x44` and calls the pair with (object, 3) and
(object, 0); unlike `FUN_004bd900` it draws no second word from the seed.
In state 3 or above, `+0x44` equal to `record->+0xd8 + state*4 - 0x100`
copies the record's `+0x129` and calls the pair with 0. It ends on
`0x4cb460(object)` and answers 0 in `AL`. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD9C0
NAME = "clientfn_phase_gap"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("wrong_min", "wrong_max", "word_four", "tail_below_three", "tail_threshold",
             "no_compare_store", "skip_reset", "answer_one")


class Model(rig.Model):
    """A draw, the record frame, the pair with 3, then the equality tail from state 3."""

    defect = None

    def body(self, case):
        if self.deadline < self.time:
            low = 0x59D8 if self.defect == "wrong_min" else 0x4E20
            high = 0x80E8 if self.defect == "wrong_max" else 0x7530
            drawn = self.answer("DELAY", 0x6000)
            self.call("DELAY", "seed", low, high, value=drawn)
            self.deadline = (drawn + self.time) & rig.MASK
            if self.defect != "no_compare_store":
                self.compare = self.record.get(0x12E, 0) & 0xFF
            word = 4 if self.defect == "word_four" else 3
            self.call("STATE_FLAG", "obj", word, value=self.answer("STATE_FLAG", 0))
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        floor = 2 if self.defect == "tail_below_three" else 3
        if self.state >= floor:
            limit = (self.record.get(0xD8 + self.state * 4, 0) - 0x100) & rig.MASK
            hit = (self.compare >= limit) if self.defect == "tail_threshold" else (self.compare == limit)
            if hit:
                self.compare = self.record.get(0x129, 0) & 0xFF
                self.call("STATE_FLAG", "obj", 0, value=self.answer("STATE_FLAG", 0))
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.defect != "skip_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1 if self.defect == "answer_one" else 0


def cases(count):
    """Stamps behind and ahead, states 0 to 5, and compares equal to and around the limit."""
    out = []
    time = 0x80000
    for state in (0, 1, 2, 3, 4, 5):
        for deadline in (time - 1, time, time + 1):
            for delta in (-1, 0, 1):
                limit = 0x400
                out.append(rig.Case(label=f"state {state} stamp {deadline:#x} compare {limit - 0x100 + delta:#x}",
                                    state=state, deadline=deadline, time=time,
                                    compare=limit - 0x100 + delta,
                                    record={0x129: 0x21, 0x12E: 0x42, 0xD8 + state * 4: limit},
                                    answers={"DELAY": 0x6000, "STATE_FLAG": 1, "STATE_LOAD": 1,
                                             "STATE_RESET": 0}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 6, time=0x90000 + index * 23,
                            deadline=0x90000 + index * 23 - (index % 3) * 0x400,
                            compare=(index * 0x41) & 0xFFFF,
                            record={0x129: index & 0xFF, 0x12E: (index * 5) & 0xFF,
                                    0xD8: 0x100 + (index % 4) * 0x100},
                            answers={"DELAY": index % 0x900, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
