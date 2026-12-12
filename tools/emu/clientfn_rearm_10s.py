# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 7 of the object dispatch table: FUN_004bda60, the ten-second re-arm.

Run: cd tools/emu && .venv/bin/python clientfn_rearm_10s.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bda60

`FUN_004bda60` (137 bytes, 0x4bda60..0x4bdae8) is the ClientFn 7 entry of the
19-slot table at `0x7277f0`.

    004bda64  CALL dword ptr [0x006cc260]      ; timeGetTime
    004bda6c  MOV EAX,[ESI + 0x10]             ; the state word
    004bda6f  TEST EAX,EAX
    004bda71  JNE 0x004bdaac
    004bda73  CMP dword ptr [ESI + 0xd4],EDI
    004bda79  JAE 0x004bdae4                   ; the stamp is still ahead
    004bda7b  MOV EAX,[ESI + 0x14]
    004bda7e  ADD EDI,0x2710                   ; now + 10000 ms
    004bda84  MOV dword ptr [ESI + 0xd4],EDI
    004bda8a  MOVZX EDX,byte ptr [ECX + 0x12a]
    004bda93  PUSH 0x1 / PUSH ESI
    004bda96  MOV dword ptr [ESI + 0x44],EDX   ; the record's frame word
    004bda99  CALL 0x00624690                  ; (object, 1)
    004bdaa2  CALL 0x00470610                  ; (object, 0)
    004bdaa8  MOV AL,0x1 / POP ESI / RET
    004bdaac  CMP EAX,0x1 / JB 0x004bdae4
    004bdab1  CMP dword ptr [ESI + 0xd4],EDI
    004bdab7  JAE 0x004bdae4
    004bdab9  PUSH 0x1d4c / LEA ECX,[ESI + 0x20] / MOV EDX,0x1194
    004bdac6  CALL 0x004bc500                  ; a draw from the seed: [0x1194, 0x1d4c)
    004bdacd  ADD EAX,EDI
    004bdad0  MOV dword ptr [ESI + 0xd4],EAX
    004bdad6  CALL 0x00624690                  ; (object, 0)
    004bdadf  CALL 0x00470610                  ; (object, 0)
    004bdae4  MOV AL,0x1 / POP ESI / RET

State 0 past its stamp re-arms ten seconds out and stores the record's
`+0x12a` frame in `+0x44`, then calls the pair with (object, 1) and
(object, 0). Any later state past its stamp re-arms by a seeded draw in
[0x1194, 0x1d4c) and calls the pair with (object, 0) twice. Every path
answers 1 in `AL`; a stamp still ahead answers without a call or a write.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BDA60
NAME = "clientfn_rearm_10s"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("wrong_stamp", "wrong_min", "wrong_max", "no_compare_store", "flag_word_swapped",
             "missing_load", "no_draw")


class Model(rig.Model):
    """Stamp 10 s out in state 0, draw in later states, then the (flag, load) pair."""

    defect = None

    def body(self, case):
        if self.defect != "ignore_stamp" and self.deadline >= self.time:
            return 1
        if self.state == 0:
            stamp = 0xBB8 if self.defect == "wrong_stamp" else 0x2710
            self.deadline = (self.time + stamp) & rig.MASK
            if self.defect != "no_compare_store":
                self.compare = self.record.get(0x12A, 0) & 0xFF
            flag = 0 if self.defect == "flag_word_swapped" else 1
            self.call("STATE_FLAG", "obj", flag, value=self.answer("STATE_FLAG", 0))
        else:
            low = 0x9C4 if self.defect == "wrong_min" else 0x1194
            high = 0x2710 if self.defect == "wrong_max" else 0x1D4C
            drawn = self.answer("DELAY", 100) if self.defect != "no_draw" else 100
            if self.defect != "no_draw":
                self.call("DELAY", "seed", low, high, value=drawn)
            self.deadline = (drawn + self.time) & rig.MASK
            flag = 1 if self.defect == "flag_word_swapped" else 0
            self.call("STATE_FLAG", "obj", flag, value=self.answer("STATE_FLAG", 0))
        if self.defect != "missing_load":
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        return 1


def cases(count):
    """Every state against a stamp behind, level with and ahead of the clock."""
    out = []
    time = 0x20000
    for state in (0, 1, 2, 3, 4):
        for deadline in (0, time - 1, time, time + 1, 0xFFFFFFFF):
            out.append(rig.Case(label=f"state {state} stamp {deadline:#x}", state=state, deadline=deadline,
                                time=time, record={0x12A: 0x5A}, handle=0x5000,
                                answers={"DELAY": 0x1500, "STATE_FLAG": 1, "STATE_LOAD": 1}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 5, time=0x30000 + index * 13,
                            deadline=0x30000 + index * 13 - (index % 3) * 500,
                            record={0x12A: index & 0xFF}, answers={"DELAY": index % 0x250, "STATE_FLAG": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
