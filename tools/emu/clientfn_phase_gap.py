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
    004bd9d4  PUSH 0x7530 / MOV EDX,0x4e20
    004bd9d9  LEA ECX,[ESI + 0x20]             ; the seed pair
    004bd9e1  CALL 0x004bc500                  ; a draw: [0x4e20, 0x7530)
    004bd9e6  ADD EAX,EDI
    004bd9e8  MOV dword ptr [ESI + 0xd4],EAX   ; the stamp
    004bd9ee  MOV EAX,[ESI + 0x14] / MOV ECX,[EAX]
    004bd9f3  MOVZX EDX,byte ptr [ECX + 0x12e]
    004bd9fa  PUSH 0x3 / PUSH ESI
    004bd9fd  MOV dword ptr [ESI + 0x44],EDX   ; the record's frame byte
    004bda00  CALL 0x00624690                  ; (object, 3)
    004bda05  XOR EDX,EDX / MOV ECX,ESI
    004bda09  CALL 0x00470610                  ; (object, 0)
    004bda0e  MOV EAX,[ESI + 0x10]
    004bda11  CMP EAX,0x3
    004bda14  JB 0x004bda48                    ; unsigned: below state 3
    004bda16  MOV ECX,[ESI + 0x14] / MOV ECX,[ECX]
    004bda1b  MOV EDX,[ECX + EAX*4 + 0xd8]     ; the state's own word
    004bda22  SUB EDX,0x100
    004bda28  CMP dword ptr [ESI + 0x44],EDX
    004bda2b  JNE 0x004bda48                   ; not exactly the word
    004bda2d  MOVZX EAX,byte ptr [ECX + 0x129]
    004bda34  PUSH 0x0 / PUSH ESI
    004bda37  MOV dword ptr [ESI + 0x44],EAX   ; the record's pair byte
    004bda3a  CALL 0x00624690                  ; (object, 0)
    004bda3f  XOR EDX,EDX / MOV ECX,ESI
    004bda43  CALL 0x00470610                  ; (object, 0)
    004bda48  MOV ECX,ESI
    004bda4a  CALL 0x004cb460                  ; (object)
    004bda50  XOR AL,AL                        ; the answer, 0

Past the stamp (`JAE` is unsigned) the body draws [0x4e20, 0x7530) through
`0x4bc500`, stamps the draw plus the time at `+0xd4` (mod 2^32), copies the
record's `+0x12e` byte into `+0x44` and calls the pair with word 3. The draw
advances the seed pair; the body performs no further advance after it.

The tail skips any state below 3 unsigned, then reads the state's own dword at
`record + 0xd8 + state*4`, subtracts 0x100 and requires `+0x44` to equal it
exactly (`JNE`, no ordering): on a match it copies the record's `+0x129` byte
into `+0x44` and calls the pair with 0.

Cases cover both stamp sides, states 0 to 5 (so 3, 4 and 5 all reach the tail
and 0 to 2 do not), equality and both neighbours, words at 0, 0x100, 0x80 and
0xffffffff, a stamp that wraps at 2^32, frame bytes at 0 and 0xff, and frame
dwords whose low byte is not the dword. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD9C0
NAME = "clientfn_phase_gap"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("draw_always", "no_draw", "wrong_min", "wrong_max", "no_wrap", "frame_word",
             "no_compare_store", "word_four", "pair_word", "tail_below_three", "tail_top_four",
             "tail_threshold", "skip_reset", "answer_one")


class Model(rig.Model):
    """The draw and its word 3, then the exact state 3+ tail."""

    defect = None

    def body(self, case):
        draws = self.deadline < self.time or self.defect == "draw_always"
        if draws and self.defect != "no_draw":
            low = 0x59D8 if self.defect == "wrong_min" else 0x4E20
            high = 0x80E8 if self.defect == "wrong_max" else 0x7530
            drawn = self.answer("DELAY", 0x6000)
            self.call("DELAY", "seed", low, high, value=drawn)
            stamp = drawn + self.time
            self.deadline = stamp if self.defect == "no_wrap" else stamp & rig.MASK
            if self.defect != "no_compare_store":
                frame = self.record.get(0x12E, 0)
                self.compare = frame if self.defect == "frame_word" else frame & 0xFF
            word = 4 if self.defect == "word_four" else 3
            self.call("STATE_FLAG", "obj", word, value=self.answer("STATE_FLAG", 0))
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        floor = 2 if self.defect == "tail_below_three" else 3
        top = 4 if self.defect == "tail_top_four" else rig.MASK
        if floor <= (self.state & rig.MASK) <= top:
            limit = (self.record.get(0xD8 + self.state * 4, 0) - 0x100) & rig.MASK
            if self.defect == "tail_threshold":
                reached = self.compare >= limit
            else:
                reached = self.compare == limit
            if reached:
                pair = self.record.get(0x129, 0)
                self.compare = pair if self.defect == "pair_word" else pair & 0xFF
                self.call("STATE_FLAG", "obj", 0, value=self.answer("STATE_FLAG", 0))
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.defect != "skip_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1 if self.defect == "answer_one" else 0


def cases(count):
    """Every state against stamps behind, level and ahead, and equality with both neighbours."""
    out = []
    time = 0x40000
    for state in (0, 1, 2, 3, 4, 5):
        for deadline in (time - 1, time, time + 1):
            for step in (-1, 0, 1):
                limit = 0x400 + step * 0x100
                out.append(rig.Case(label=f"state {state} stamp {deadline:#x} word {limit:#x}",
                                    state=state, deadline=deadline, time=time, compare=limit - 0x100,
                                    record={0x129: 0x21, 0x12E: 0x42, 0xD8 + state * 4: limit},
                                    answers={"DELAY": 0x7000, "STATE_FLAG": 1, "STATE_LOAD": 1}))
    out.extend([
        rig.Case(label="state 3 word 0x100 and compare 0", state=3, deadline=time, time=time,
                 compare=0, record={0x129: 0x21, 0xE4: 0x100}, answers={}),
        rig.Case(label="state 4 word 0x80 meets 0xffffff80", state=4, deadline=time + 1, time=time,
                 compare=0xFFFFFF80, record={0x129: 0x21, 0xE8: 0x80}, answers={}),
        rig.Case(label="state 5 word 0 meets 0xffffff00", state=5, deadline=time, time=time,
                 compare=0xFFFFFF00, record={0x129: 0x21, 0xEC: 0x0},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="state 3 word max misses 0xffffff00", state=3, deadline=time, time=time,
                 compare=0xFFFFFF00, record={0x129: 0x21, 0xE4: 0xFFFFFFFF},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="state 3 word max meets 0xfffffeff", state=3, deadline=time, time=time,
                 compare=0xFFFFFEFF, record={0x129: 0x21, 0xE4: 0xFFFFFFFF},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="the stamp wraps at 2^32", state=0, deadline=0x10, time=0xFFFFFF00,
                 compare=0, record={0x12E: 0x42}, answers={"DELAY": 0x200}),
        rig.Case(label="time 0 stamp 0", state=3, deadline=0, time=0, compare=0,
                 record={0x129: 0x21, 0xE4: 0x100}, answers={}),
        rig.Case(label="time max stamp 0", state=4, deadline=0, time=0xFFFFFFFF, compare=0,
                 record={0x129: 0x21, 0xE8: 0x100}, answers={"DELAY": 0x7000}),
        rig.Case(label="frame 0 and pair 0", state=4, deadline=time, time=time, compare=0,
                 record={0x129: 0x0, 0x12E: 0x0, 0xE8: 0x100}, answers={}),
        rig.Case(label="frame 0xff", state=0, deadline=time - 1, time=time, compare=0xFF,
                 record={0x12E: 0xFF}, answers={"DELAY": 0x1}),
        rig.Case(label="draw then the tail meets the frame", state=5, deadline=time - 1, time=time,
                 compare=0, record={0x129: 0x1AA, 0x12E: 0x21, 0xEC: 0x121},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="draw then the tail misses the frame", state=3, deadline=time - 1, time=time,
                 compare=0, record={0x129: 0x1AA, 0x12E: 0x21, 0xE4: 0x122},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="pair dword above a byte", state=4, deadline=time + 1, time=time, compare=0,
                 record={0x129: 0x1AA, 0xE8: 0x100}, answers={}),
        rig.Case(label="frame dword above a byte", state=3, deadline=time - 1, time=time, compare=0x55,
                 record={0x129: 0x21, 0x12E: 0x1FF, 0xE4: 0x100}, answers={"DELAY": 0x7000}),
    ])
    while len(out) < count:
        index = len(out)
        state = index % 6
        out.append(rig.Case(label=f"random {index}", state=state,
                            time=0x50000 + index * 19, deadline=0x50000 + index * 19 - (index % 3) * 0x180,
                            compare=(index * 0x40) & 0xFFFFF,
                            record={0x129: index & 0xFF, 0x12E: (index * 5) & 0xFF,
                                    0xD8 + state * 4: 0x100 + (index % 4) * 0x100},
                            answers={"DELAY": index % 0x900, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
