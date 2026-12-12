# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 16 of the object dispatch table: FUN_004bde00, the compare word gate.

Run: cd tools/emu && .venv/bin/python clientfn_compare_advance.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bde00

`FUN_004bde00` (60 bytes, 0x4bde00..0x4bde3b) is the ClientFn 16 entry of the
19-slot table at `0x7277f0`.

    004bde00  PUSH ESI
    004bde01  MOV ESI,ECX
    004bde03  CMP dword ptr [ESI + 0x10],0x1   ; the state word
    004bde07  JNE 0x004bde38
    004bde09  MOV EAX,[ESI + 0x14]             ; -> the record
    004bde0c  MOV ECX,[EAX]
    004bde0e  XOR EDX,EDX
    004bde10  MOV DH,byte ptr [ECX + 0x12a]    ; the record's Stop2 frame, high byte
    004bde16  CMP dword ptr [ESI + 0x44],EDX   ; the stored compare word
    004bde19  JNE 0x004bde38
    004bde1b  XOR EDX,EDX
    004bde1d  MOV ECX,ESI
    004bde1f  MOV dword ptr [ESI + 0x10],0x2   ; state 2
    004bde26  MOV dword ptr [ESI + 0x44],0x0   ; the compare word cleared
    004bde2d  CALL 0x00470610                  ; (object, 0)
    004bde32  PUSH ESI
    004bde33  CALL 0x00624390                  ; (object)
    004bde38  MOV AL,0x1
    004bde3a  POP ESI
    004bde3b  RET

In state 1 only, when `+0x44` equals the record's `+0x12a` byte shifted into
the high byte of the word, it moves the object to state 2, clears `+0x44`,
calls `0x470610(object, 0)` and then `0x624390(object)`, and answers 1 in
`AL`; every other state and a mismatched word answer 1 without a call or a
write. The call log and the object's own bytes are the observables.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BDE00
NAME = "clientfn_compare_advance"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("gate_zero_state", "no_shift", "keep_compare", "skip_state", "wrong_call_word",
             "missing_mode", "mode_first", "always_take")


class Model(rig.Model):
    """State 1 plus the shifted compare word: state 2, the pair call, then the mode call."""

    defect = None

    def body(self, case):
        want = 0 if self.defect == "gate_zero_state" else 1
        if self.defect != "always_take" and self.state != want:
            return 1
        shift = 0 if self.defect == "no_shift" else 8
        word = (self.record.get(0x12A, 0) & 0xFF) << shift
        if self.defect != "always_take" and self.compare != word:
            return 1
        if self.defect != "skip_state":
            self.state = 2
        if self.defect != "keep_compare":
            self.compare = 0
        word_two = 2 if self.defect == "wrong_call_word" else 0
        if self.defect == "mode_first":
            self.call("MODE_SET", "obj", value=self.answer("MODE_SET", 1))
            self.call("STATE_LOAD", "obj", word_two, value=self.answer("STATE_LOAD", 0))
        else:
            self.call("STATE_LOAD", "obj", word_two, value=self.answer("STATE_LOAD", 0))
            if self.defect != "missing_mode":
                self.call("MODE_SET", "obj", value=self.answer("MODE_SET", 1))
        return 1


def cases(count):
    """Every state against a matching, a higher and a lower compare word."""
    out = []
    for state in (0, 1, 2, 3, 4):
        for frame in (0x00, 0x11, 0xFF):
            for compare in ((frame << 8), (frame << 8) + 1, 0, 0xFFFF):
                out.append(rig.Case(label=f"state {state} frame {frame:#x} compare {compare:#x}",
                                    state=state, compare=compare, record={0x12A: frame},
                                    answers={"STATE_LOAD": 1, "MODE_SET": 1}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 5, compare=(index * 0x101) & 0xFFFF,
                            record={0x12A: index & 0xFF, 0x129: (index * 7) & 0xFF},
                            seed=(index, index * 3), time=1000 + index,
                            answers={"STATE_LOAD": 0, "MODE_SET": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
