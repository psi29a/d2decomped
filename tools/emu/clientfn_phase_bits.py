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
    004bd914  PUSH EDI / LEA EDI,[ESI + 0x20]  ; the seed pair
    004bd918  PUSH 0x80e8 / MOV EDX,0x59d8 / MOV ECX,EDI
    004bd924  CALL 0x004bc500                  ; a draw: [0x59d8, 0x80e8)
    004bd929  ADD EAX,EBX
    004bd92b  MOV dword ptr [ESI + 0xd4],EAX   ; the stamp
    004bd931  MOV EAX,[ESI + 0x14] / MOV ECX,[EAX]
    004bd936  MOVZX EDX,byte ptr [ECX + 0x12e]
    004bd93d  MOV dword ptr [ESI + 0x44],EDX   ; the record's frame byte
    004bd940  MOV EAX,[EDI] / MOV ECX,0x6ac690c5 / MUL ECX
    004bd949  MOV ECX,[EDI + 4] / XOR EBX,EBX
    004bd94e  ADD EAX,ECX / ADC EDX,EBX        ; + the old high word, carry folded in
    004bd952  TEST AL,0x1                      ; the new low word's bit 0
    004bd954  MOV dword ptr [EDI + 4],EDX / MOV dword ptr [EDI],EAX / POP EDI
    004bd95a  JE 0x004bd960
    004bd95c  PUSH 0x3 / JMP 0x004bd962
    004bd960  PUSH 0x4
    004bd962  PUSH ESI
    004bd963  CALL 0x00624690                  ; (object, 3) or (object, 4)
    004bd968  XOR EDX,EDX / MOV ECX,ESI
    004bd96c  CALL 0x00470610                  ; (object, 0)
    004bd971  MOV EAX,[ESI + 0x10]
    004bd974  CMP EAX,0x3 / JE 0x004bd97e
    004bd979  CMP EAX,0x4 / JNE 0x004bd9af
    004bd97e  MOV EDX,[ESI + 0x14] / MOV ECX,[EDX]
    004bd983  MOV EAX,[ECX + EAX*4 + 0xd8]     ; the state's own word
    004bd98a  SUB EAX,0x100
    004bd98f  CMP dword ptr [ESI + 0x44],EAX
    004bd992  JL 0x004bd9af                    ; signed: +0x44 below the word
    004bd994  MOVZX ECX,byte ptr [ECX + 0x129]
    004bd99b  PUSH 0x0 / PUSH ESI
    004bd99e  MOV dword ptr [ESI + 0x44],ECX
    004bd9a1  CALL 0x00624690                  ; (object, 0)
    004bd9a6  XOR EDX,EDX / MOV ECX,ESI
    004bd9aa  CALL 0x00470610                  ; (object, 0)
    004bd9af  MOV ECX,ESI
    004bd9b1  CALL 0x004cb460                  ; (object)
    004bd9b7  XOR AL,AL                        ; the answer, 0

The first test is unsigned (`JAE`): with the stamp at or ahead of the clock
the body skips the draw, the seed and the pair, and only runs the tail and
the reset. Past the stamp it draws [0x59d8, 0x80e8) through `0x4bc500`,
stores the draw plus the time at `+0xd4` (mod 2^32), copies the record's
`+0x12e` byte into `+0x44`, advances the seed once and calls the pair with
word 3 when the new low word's bit 0 is set and 4 otherwise.

The tail takes states 3 and 4 only (anything else answers after the reset).
It reads the state's own dword at `record + 0xd8 + state*4`, subtracts 0x100
and compares `+0x44` with it signed (`JL`): below answers, at or above copies
the record's `+0x129` byte into `+0x44` and calls the pair with 0.

Cases cover both stamp sides, states 0 to 5, every tail word around the
signed boundary (0, 0xffffffff, 0x7fffffff, 0x80000000), both seed parities,
a seed advance that carries into the high word, a stamp that wraps at 2^32,
frame bytes at 0 and 0xff, and frame dwords whose low byte is not the dword.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD900
NAME = "clientfn_phase_bits"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("draw_always", "no_draw", "wrong_min", "wrong_max", "no_wrap", "frame_word",
             "no_compare_store", "no_second_draw", "word_from_old_seed", "seed_carry_dropped",
             "pair_word", "word_swapped", "tail_three_only", "tail_four_only", "tail_state_five",
             "tail_equality", "signed_unsigned", "skip_reset", "answer_one")


def signed(value):
    """A dword as the x86 `JL` sees it."""
    return value - 0x100000000 if value & 0x80000000 else value


class Model(rig.Model):
    """The draw, the one seed advance and its low bit, then the signed state 3/4 tail."""

    defect = None

    def body(self, case):
        draws = self.deadline < self.time or self.defect == "draw_always"
        if draws and self.defect != "no_draw":
            low = 0x4E20 if self.defect == "wrong_min" else 0x59D8
            high = 0x9C40 if self.defect == "wrong_max" else 0x80E8
            drawn = self.answer("DELAY", 0x6000)
            self.call("DELAY", "seed", low, high, value=drawn)
            stamp = drawn + self.time
            self.deadline = stamp if self.defect == "no_wrap" else stamp & rig.MASK
            if self.defect != "no_compare_store":
                frame = self.record.get(0x12E, 0)
                self.compare = frame if self.defect == "frame_word" else frame & 0xFF
            old_low, old_high = self.seed_lo, self.seed_hi
            if self.defect == "no_second_draw":
                low_word = old_low
            elif self.defect == "seed_carry_dropped":
                product = old_low * rig.SEED_K
                low_word = (product + old_high) & rig.MASK
                self.seed_lo, self.seed_hi = low_word, (product >> 32) & rig.MASK
            else:
                low_word = self.seed()
            bit = (old_low if self.defect == "word_from_old_seed" else low_word) & 1
            word = 3 if bit else 4
            if self.defect == "word_swapped":
                word = 7 - word
            self.call("STATE_FLAG", "obj", word, value=self.answer("STATE_FLAG", 0))
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.state in self.tail_states():
            limit = (self.record.get(0xD8 + self.state * 4, 0) - 0x100) & rig.MASK
            if self.defect == "tail_equality":
                reached = self.compare == limit
            elif self.defect == "signed_unsigned":
                reached = self.compare >= limit
            else:
                reached = signed(self.compare) >= signed(limit)
            if reached:
                pair = self.record.get(0x129, 0)
                self.compare = pair if self.defect == "pair_word" else pair & 0xFF
                self.call("STATE_FLAG", "obj", 0, value=self.answer("STATE_FLAG", 0))
                self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        if self.defect != "skip_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1 if self.defect == "answer_one" else 0

    def tail_states(self):
        """The states the tail accepts; one mutant narrows or widens the set."""
        if self.defect == "tail_three_only":
            return (3,)
        if self.defect == "tail_four_only":
            return (4,)
        if self.defect == "tail_state_five":
            return (3, 4, 5)
        return (3, 4)


def cases(count):
    """Every state against stamps behind, level and ahead, and every signed tail boundary."""
    out = []
    time = 0x40000
    tails = ((0x2FF, 0x400), (0x300, 0x400), (0x301, 0x400), (0x100, 0x200),
             (0xFFFFFFFF, 0x100), (0x7FFFFFFF, 0x80000000), (0x80000000, 0x7FFFFFFF),
             (0xFFFFFF80, 0x80))
    for state in (0, 1, 2, 3, 4, 5):
        for deadline in (time - 1, time, time + 1):
            for compare, limit in tails:
                out.append(rig.Case(label=f"state {state} stamp {deadline:#x} compare {compare:#x} "
                                          f"word {limit:#x}",
                                    state=state, deadline=deadline, time=time, compare=compare,
                                    record={0x129: 0x21, 0x12E: 0x42, 0xD8 + state * 4: limit},
                                    answers={"DELAY": 0x7000, "STATE_FLAG": 1, "STATE_LOAD": 1}))
    seeds = ((0x12345678, 0x9ABCDEF0), (0x12345679, 0x9ABCDEF0), (0x12345678, 0x9ABCDEF1),
             (0x12345679, 0x9ABCDEF1), (0xFFFFFFFF, 0xFFFFFFFF), (0x0, 0x0))
    for state in (0, 3, 4):
        for seed in seeds:
            out.append(rig.Case(label=f"state {state} seed {seed[0]:#x}/{seed[1]:#x}",
                                state=state, seed=seed, deadline=time - 1, time=time, compare=0,
                                record={0x129: 0x21, 0x12E: 0x42, 0xD8 + state * 4: 0x100},
                                answers={"DELAY": 0x7000, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    out.extend([
        rig.Case(label="the stamp wraps at 2^32", state=0, deadline=0x10, time=0xFFFFFF00,
                 compare=0, record={0x12E: 0x42}, answers={"DELAY": 0x200}),
        rig.Case(label="time 0 stamp 0", state=3, deadline=0, time=0, compare=0,
                 record={0x129: 0x21, 0x12E: 0x42, 0xE4: 0x100}, answers={"DELAY": 0x7000}),
        rig.Case(label="time 0 stamp max", state=4, deadline=0xFFFFFFFF, time=0, compare=0,
                 record={0x129: 0x21, 0x12E: 0x42, 0xE8: 0x100}, answers={"DELAY": 0x7000}),
        rig.Case(label="time max stamp 0", state=3, deadline=0, time=0xFFFFFFFF, compare=0xFFFFFFFF,
                 record={0x129: 0x21, 0x12E: 0x42, 0xE4: 0x100}, answers={"DELAY": 0x7000}),
        rig.Case(label="frame 0 and pair 0", state=4, deadline=time, time=time, compare=0,
                 record={0x129: 0x0, 0x12E: 0x0, 0xE8: 0x100}, answers={}),
        rig.Case(label="frame 0xff and pair 0xff", state=3, deadline=time - 1, time=time,
                 compare=0xFFFFFFFF, record={0x129: 0xFF, 0x12E: 0xFF, 0xE4: 0x100},
                 answers={"DELAY": 0x1}),
        rig.Case(label="draw then the tail meets the frame", state=3, deadline=time - 1, time=time,
                 compare=0, record={0x129: 0x1AA, 0x12E: 0x21, 0xE4: 0x121},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="draw then the tail misses the frame", state=4, deadline=time - 1, time=time,
                 compare=0, record={0x129: 0x1AA, 0x12E: 0x21, 0xE8: 0x122},
                 answers={"DELAY": 0x7000}),
        rig.Case(label="pair dword above a byte", state=4, deadline=time + 1, time=time, compare=0,
                 record={0x129: 0x1AA, 0x12E: 0x42, 0xE8: 0x100}, answers={}),
        rig.Case(label="frame dwords above a byte", state=3, deadline=time - 1, time=time,
                 compare=0x1FF, record={0x129: 0x1AA, 0x12E: 0x1FF, 0xE4: 0x200},
                 answers={"DELAY": 0x7000}),
    ])
    while len(out) < count:
        index = len(out)
        state = index % 6
        out.append(rig.Case(label=f"random {index}", state=state,
                            seed=((index * 0x9E3779B1) & rig.MASK, (index * 0x51ED270B) & rig.MASK),
                            time=0x50000 + index * 17, deadline=0x50000 + index * 17 - (index % 3) * 0x200,
                            compare=(index * 0x33) & 0xFFFF,
                            record={0x129: index & 0xFF, 0x12E: (index * 3) & 0xFF,
                                    0xD8 + state * 4: 0x100 + (index % 5) * 0x100},
                            answers={"DELAY": index % 0x1000, "STATE_FLAG": 0, "STATE_LOAD": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
