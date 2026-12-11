# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 9 of the object dispatch table: FUN_004bdba0, the elapsed-time and distance gate.

Run: cd tools/emu && .venv/bin/python clientfn_elapsed_gate.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bdba0

`FUN_004bdba0` (69 bytes, 0x4bdba0..0x4bdbe4) is the ClientFn 9 entry of the
19-slot table at `0x7277f0`.

    004bdba0  PUSH ESI / EDI
    004bdba2  MOV ESI,ECX
    004bdba4  CALL dword ptr [0x006cc260]      ; timeGetTime
    004bdbaa  MOV EDI,EAX
    004bdbac  MOV EAX,[ESI + 0xd4]             ; the stamp
    004bdbb2  TEST EAX,EAX
    004bdbb4  JE 0x004bdbe5                    ; no stamp: stamp and answer 1
    004bdbb6  MOV ECX,EDI
    004bdbb8  SUB ECX,EAX                      ; the gap
    004bdbba  CMP ECX,0x3e8
    004bdbc0  JBE 0x004bdbeb                   ; a second or less: answer 1
    004bdbc2  CALL 0x00463dd0                  ; the client player
    004bdbc7  PUSH EAX
    004bdbc8  PUSH ESI
    004bdbc9  CALL 0x006416d0                  ; (object, player): the distance
    004bdbce  CMP EAX,0x19
    004bdbd1  JLE 0x004bdbe5                   ; 25 or less: stamp and answer 1
    004bdbd3  MOV ECX,[ESI + 0xc]
    004bdbd6  MOV EDX,0x2
    004bdbdb  CALL 0x00465f00                  ; (handle, 2)
    004bdbe0  POP EDI
    004bdbe1  XOR AL,AL                        ; answer 0
    004bdbe3  POP ESI
    004bdbe4  RET
    004bdbe5  MOV dword ptr [ESI + 0xd4],EDI   ; stamp, then answer 1
    004bdbeb  POP EDI
    004bdbec  MOV AL,0x1                       ; answer 1
    004bdbee  POP ESI
    004bdbef  RET

A zero stamp is stamped with the current time and answers 1. A non-zero
stamp with a gap of 0x3e8 ms or less keeps its stamp and answers 1. Past
that, the distance between the object and the client player (`0x463dd0`
returns `[0x7a6a70]`, `0x6416d0(a, b)` measures the two) above 0x19 calls
`0x465f00(object->+0xc, 2)` and answers 0; at 0x19 or less it stamps the
time and answers 1. The call log, the stamp and the answer in
`AL` are the observables. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BDBA0
NAME = "clientfn_elapsed_gate"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("gap_limit_small", "gap_limit_large", "threshold_18", "threshold_26",
             "no_stamp", "no_client_call", "call_word_one", "handle_is_object")


class Model(rig.Model):
    """Stamp on a zero stamp, keep the stamp on a short gap, else gate the client call."""

    defect = None

    def body(self, case):
        now = self.time
        stamp = self.deadline
        limit = {"gap_limit_small": 0x64, "gap_limit_large": 0x2000}.get(self.defect, 0x3E8)
        if stamp == 0:
            if self.defect != "no_stamp":
                self.deadline = now
            return 1
        if ((now - stamp) & rig.MASK) <= limit:
            return 1
        player = self.call("PLAYER", value="player" if case.player else 0)
        distance = self.call("DISTANCE", "obj", player, value=self.answer("DISTANCE", 0))
        threshold = {"threshold_18": 0x18, "threshold_26": 0x1A}.get(self.defect, 0x19)
        if distance <= threshold:
            if self.defect != "no_stamp":
                self.deadline = now
            return 1
        if self.defect != "no_client_call":
            handle = "obj" if self.defect == "handle_is_object" else "handle"
            word = 1 if self.defect == "call_word_one" else 2
            self.call("CLIENT_FN", handle, word, value=self.answer("CLIENT_FN", 1))
        return 0


def cases(count):
    """Stamps and gaps around the 0x3e8 limit, and readings around 0x19."""
    out = []
    time = 0x10000
    for stamp in (0, time - 0x3E9, time - 0x3E8, time - 1, time, time + 1):
        for distance in (0, 0x18, 0x19, 0x1A, 0x100):
            out.append(rig.Case(label=f"stamp {stamp:#x} distance {distance:#x}", deadline=stamp, time=time,
                                handle=0x5000, answers={"DISTANCE": distance, "CLIENT_FN": 0x1234}))
    while len(out) < count:
        index = len(out)
        moment = 0x20000 + index * 37
        out.append(rig.Case(label=f"random {index}", deadline=moment - (index % 7) * 0x100,
                            time=moment, state=index % 5, handle=0x4000 + index,
                            answers={"DISTANCE": (index * 13) % 0x40, "CLIENT_FN": index}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
