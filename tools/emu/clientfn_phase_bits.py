# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 5 of the object dispatch table: FUN_004bd900, the low-bit phase pick.

Run: cd tools/emu && .venv/bin/python clientfn_phase_bits.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bd900

`FUN_004bd900` (187 bytes, 0x4bd900..0x4bd9ba) is the ClientFn 5 entry of the
19-slot table at `0x7277f0`.

    004bd904  CALL dword ptr [0x006cc260]      ; timeGetTime
    004bd90c  CMP dword ptr [ESI + 0xd4],EBX
    004bd912  JAE 0x004bd971                   ; the stamp is still ahead
    004bd915  LEA EDI,[ESI + 0x20]             ; the seed pair
    004bd918  PUSH 0x80e8 / MOV EDX,0x59d8 / MOV ECX,EDI
    004bd924  CALL 0x004bc500                  ; a draw: [0x59d8, 0x80e8)
    004bd929  ADD EAX,EBX
    004bd92b  MOV dword ptr [ESI + 0xd4],EAX
    004bd931  MOV EAX,[ESI + 0x14] / MOV ECX,[EAX]
    004bd936  MOVZX EDX,byte ptr [ECX + 0x12e]
    004bd93d  MOV dword ptr [ESI + 0x44],EDX
    004bd940  MOV EAX,[EDI] / MOV ECX,0x6ac690c5 / MUL ECX
    004bd949  MOV ECX,[EDI + 4] / ADD EAX,ECX / ADC EDX,0
    004bd952  TEST AL,0x1                     ; the draw's low bit
    004bd957  MOV dword ptr [EDI],EAX / MOV dword ptr [EDI + 4],EDX
    004bd95a  JE 0x004bd960 / PUSH 0x3 / JMP 0x004bd962 / PUSH 0x4
    004bd962  PUSH ESI
    004bd963  CALL 0x00624690                  ; (object, 3 or 4)
    004bd96c  CALL 0x00470610                  ; (object, 0)
    004bd971  MOV EAX,[ESI + 0x10]
    004bd974  CMP EAX,0x3 / JE 0x004bd97e / CMP EAX,0x4 / JNE 0x004bd9af
    004bd97e  MOV EDX,[ESI + 0x14] / MOV ECX,[EDX]
    004bd983  MOV EAX,[ECX + EAX*4 + 0xd8]
    004bd98a  SUB EAX,0x100
    004bd98f  CMP dword ptr [ESI + 0x44],EAX   ; signed
    004bd992  JL 0x004bd9af
    004bd994  MOVZX ECX,byte ptr [ECX + 0x129]
    004bd99e  MOV dword ptr [ESI + 0x44],ECX
    004bd9a1  CALL 0x00624690                  ; (object, 0)
    004bd9aa  CALL 0x00470610                  ; (object, 0)
    004bd9af  MOV ECX,ESI
    004bd9b1  CALL 0x004cb460                  ; (object)
    004bd9b7  XOR AL,AL

Past its stamp the body draws [0x59d8, 0x80e8) into the stamp, copies the
record's `+0x12e` into `+0x44`, advances the seed a second time and picks
the pair word 3 when that advance's low bit is set, 4 otherwise. In states 3
and 4, once `+0x44` has reached `record->+0xd8 + state*4 - 0x100` (a signed
compare), it copies the record's `+0x129` and calls the pair with 0. It ends
on `0x4cb460(object)` and answers 0 in `AL`. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD900
NAME = "clientfn_phase_bits"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("word_swapped", "no_second_draw", "wrong_min", "wrong_max", "tail_state_five",
             "tail_equality", "signed_unsigned", "skip_reset", "answer_one", "no_compare_store")


class Model(rig.Model):
    """A draw, the record frame, a second advance picking 3 or 4, then the signed tail."""

    defect = None

    def body(self, case):
        if self.deadline < self.time:
            low = 0x4E20 if self.defect == "wrong_min" else 0x59D8
            high = 0x9C40 if self.defect == "wrong_max" else 0x80E8
            drawn = self.answer("DELAY", 0x6000)
            self.call("DELAY", "seed", low, high, value=drawn)
            self.deadline = (drawn + self.time) & rig.MASK
            if self.defect != "no_compare_store":
                self.compare = self.record.get(0x12E, 0) & 0xFF
            if self.defect != "no_second_draw":
                seed_low = self.seed()
            else:
                seed_low = 0
            word = 3 if (seed_low & 1) else 4
            if self.defect == "word_swapped":
                word = 7 - word
            self.call("STATE_FLAG", "obj", word, value=self.answer("STATE_FLAG", 0))
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        states = (3, 4, 5) if self.defect == "tail_state_five" else (3, 4)
        if self.state in states:
            limit = (self.record.get(0xD8 + self.state * 4, 0) - 0x100) & rig.MASK
            compare = self.compare
            reached = (compare == limit) if self.defect == "tail_equality" else \
                (compare >= limit if self.defect == "signed_unsigned" else signed(compare) >= signed(limit))
            if reached:
                self.compare = self.record.get(0x129, 0) & 0xFF
                self.call("STATE_FLAG", "obj", 0, value=self.answer("STATE_FLAG", 0))
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.defect != "skip_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1 if self.defect == "answer_one" else 0


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


def cases(count):
    """Stamps behind and ahead, states 3 and 4, and compares around the 0xd8 limits."""
    out = []
    time = 0x60000
    for state in (0, 1, 2, 3, 4, 5):
        for deadline in (time - 1, time, time + 1):
            for compare, limit in ((0x2FF, 0x400), (0x300, 0x400), (0x301, 0x400),
                                   (0x100, 0xFFFFFF00), (0x7FFFFFFF, 0x80000000)):
                out.append(rig.Case(label=f"state {state} stamp {deadline:#x} compare {compare:#x}",
                                    state=state, deadline=deadline, time=time, compare=compare,
                                    record={0x129: 0x21, 0x12E: 0x42,
                                            0xD8 + state * 4: limit},
                                    answers={"DELAY": 0x7000, "STATE_FLAG": 1, "STATE_LOAD": 1,
                                             "STATE_RESET": 0}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 6, time=0x70000 + index * 19,
                            deadline=0x70000 + index * 19 - (index % 3) * 0x300,
                            compare=(index * 0x37) & 0xFFFF,
                            record={0x129: index & 0xFF, 0x12E: (index * 3) & 0xFF,
                                    0xD8: 0x100 + (index % 4) * 0x100, 0xDC: 0x200 + (index % 3) * 0x100},
                            answers={"DELAY": index % 0x800, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
