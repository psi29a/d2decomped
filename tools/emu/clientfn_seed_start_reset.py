# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 3 of the object dispatch table: FUN_004bd7c0, the seed and state start.

Run: cd tools/emu && .venv/bin/python clientfn_seed_start_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bd7c0

`FUN_004bd7c0` (150 bytes, 0x4bd7c0..0x4bd855) is the ClientFn 3 entry of the
19-slot table at `0x7277f0`.

    004bd7c0  PUSH EBX / ESI / EDI
    004bd732  MOV ESI,ECX ; MOV EBX,0x1
    004bd734  CMP dword ptr [ESI + 0xc8],0x0
    004bd741  JNE 0x004bd76b                   ; the one-shot flag is set
    004bd743  MOV EAX,[ESI + 0x20] / MOV ECX,0x6ac690c5 / MUL ECX
    004bd74d  MOV ECX,[ESI + 0x24] / ADD EAX,ECX / ADC EDX,0
    004bd754  MOV [ESI + 0x20],EAX / MOV [ESI + 0x24],EDX
    004bd75c  AND EAX,0x3f
    004bd75f  MOV [ESI + 0xd4],EAX            ; the first stamp: seed & 0x3f
    004bd765  MOV [ESI + 0xc8],EBX            ; the one-shot flag
    004bd76b  TEST byte ptr [ESI + 0xd4],0x3f
    004bd772  JNE 0x004bd782
    004bd774  CMP dword ptr [ESI + 0x10],EBX
    004bd777  JE 0x004bd782
    004bd779  PUSH ESI
    004bd77a  MOV [ESI + 0x10],EBX            ; state 1
    004bd77d  CALL 0x00624390                 ; (object)
    004bd782  ADD dword ptr [ESI + 0xd4],EBX  ; the stamp advances by one
    004bd788  CMP dword ptr [ESI + 0x10],0x2
    004bd78c  JNE 0x004bd7b9
    004bd78e  MOV EAX,[ESI + 0x20] / MOV ECX,[ESI + 0x24] / MUL 0x6ac690c5
    004bd79b  XOR EDI,EDI / ADD EAX,ECX / ADC EDX,EDI
    004bd7a1  MOV [ESI + 0x20],EAX / MOV [ESI + 0x24],EDX
    004bd7a7  AND EAX,0x3f
    004bd7aa  ADD [ESI + 0xd4],EAX           ; the second draw folded into the stamp
    004bd7b0  PUSH ESI
    004bd7b1  MOV [ESI + 0x10],EDI            ; state 0
    004bd7b4  CALL 0x00624390                 ; (object)
    004bd849  MOV ECX,ESI
    004bd84b  CALL 0x004cb460                 ; (object)
    004bd850  POP EDI / POP ESI / MOV AL,BL / POP EBX / RET

The one-shot flag `+0xc8` runs one seed advance and stamps `seed & 0x3f`
into `+0xd4`. A stamp whose low six bits are clear, with a state other than
1, sets state 1 and calls `0x624390(object)`. The stamp then advances by
one; in state 2 a second seed advance adds `seed & 0x3f` to it, the state
returns to 0 and the mode call runs again. The answer is 1 in `AL`; unlike its sibling `FUN_004bd730` it ends with
`0x4cb460(object)` on every path, and the
seed pair, the stamp, the state and the call log are the observables.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BD7C0
NAME = "clientfn_seed_start_reset"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("missing_reset", "oneshot_ignored", "mask_0x7f", "no_increment", "state_three", "no_second_draw",
             "second_draw_not_folded", "state_not_cleared", "first_draw_not_stored", "no_carry")


class Model(rig.Model):
    """One seed advance behind the one-shot flag, the stamp and the two mode calls."""

    defect = None

    def seed(self):
        if self.defect == "no_carry":
            product = self.seed_lo * rig.SEED_K
            self.seed_lo = (product + self.seed_hi) & rig.MASK
            self.seed_hi = (product >> 32) & rig.MASK
            return self.seed_lo
        return super().seed()

    def body(self, case):
        if self.defect == "oneshot_ignored" or self.oneshot == 0:
            low = self.seed()
            mask = 0x7F if self.defect == "mask_0x7f" else 0x3F
            if self.defect != "first_draw_not_stored":
                self.deadline = low & mask
            self.oneshot = 1
        mask = 0x7F if self.defect == "mask_0x7f" else 0x3F
        if (self.deadline & mask) == 0 and self.state != (3 if self.defect == "state_three" else 1):
            if self.defect != "state_not_cleared":
                self.state = 1
            self.call("MODE_SET", "obj", value=self.answer("MODE_SET", 1))
        if self.defect != "no_increment":
            self.deadline = (self.deadline + 1) & rig.MASK
        if self.state == 2:
            if self.defect != "no_second_draw":
                low = self.seed()
                if self.defect != "second_draw_not_folded":
                    self.deadline = (self.deadline + (low & 0x3F)) & rig.MASK
            if self.defect != "state_not_cleared":
                self.state = 0
            self.call("MODE_SET", "obj", value=self.answer("MODE_SET", 1))
        if self.defect != "missing_reset":
            self.call("STATE_RESET", "obj", value=self.answer("STATE_RESET", 0))
        return 1


def cases(count):
    """One-shot on and off, stamps around the 0x3f mask, every state, carry and no carry."""
    out = []
    for oneshot in (0, 1):
        for state in (0, 1, 2, 3):
            for deadline in (0, 1, 0x3F, 0x40, 0x7F, 0x100):
                out.append(rig.Case(label=f"oneshot {oneshot} state {state} stamp {deadline:#x}",
                                    oneshot=oneshot, state=state, deadline=deadline,
                                    seed=(0x12345678, 0x9ABCDEF0),
                                    answers={"MODE_SET": 1}))
    out.append(rig.Case(label="seed carry", oneshot=0, state=2, deadline=0x3F,
                        seed=(0xFFFFFFFF, 0xFFFFFFFF), answers={"MODE_SET": 0}))
    out.append(rig.Case(label="seed no carry", oneshot=0, state=0, deadline=0x3F,
                        seed=(1, 2), answers={"MODE_SET": 0}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", oneshot=index & 1, state=index % 4,
                            deadline=(index * 0x11) & 0x1FF,
                            seed=((index * 0x9E3779B1) & 0xFFFFFFFF, (index * 0x85EBCA77) & 0xFFFFFFFF),
                            answers={"MODE_SET": index & 1}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
