# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 13 of the object dispatch table: FUN_004bdc10, the object's release.

Run: cd tools/emu && .venv/bin/python clientfn_release_object.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bdc10

`FUN_004bdc10` (139 bytes, 0x4bdc10..0x4bdc9a) is the ClientFn 13 entry of
the 19-slot table at `0x7277f0`.

    004bdc13  TEST ESI,ESI / JE 0x004bdc1d
    004bdc17  CMP dword ptr [ESI + 0x10],0x0
    004bdc1b  JNE 0x004bdc97                   ; busy: answer 1
    004bdc1e  CALL 0x00463dd0                  ; the game record
    004bdc23  MOV EDI,EAX
    004bdc27  JE 0x004bdc92                    ; a null record: answer 1
    004bdc29  PUSH 0x0 / PUSH 0x27
    004bdc2d  CALL 0x004b32d0                  ; kind lookup (0x27, 0)
    004bdc32  PUSH EAX / CALL 0x0065c310       ; its handle
    004bdc38  TEST EAX,EAX / JE 0x004bdc92     ; a null handle: answer 1
    004bdc3c  PUSH 0x4 / PUSH 0x27
    004bdc40  CALL 0x004b32d0                  ; kind lookup (0x27, 4)
    004bdc46  CALL 0x0065c310                  ; its handle
    004bdc4b  TEST EAX,EAX / JNE 0x004bdc92    ; a busy second handle: answer 1
    004bdc4f  CALL 0x00463dd0 / PUSH EAX / PUSH ESI
    004bdc56  CALL 0x006416d0                  ; (object, now)
    004bdc5b  CMP EAX,0x19
    004bdc5e  JGE 0x004bdc92                   ; too soon: answer 1
    004bdc60  MOV EAX,[EDI + 0x2c]             ; the record's pointer
    004bdc65  TEST EAX,EAX / JE 0x004bdc6d
    004bdc68  CALL 0x00648730                  ; it is freed
    004bdc6d  MOV EAX,[ESI + 0xc]              ; the handle
    004bdc70  PUSH 0x0 / PUSH EAX / PUSH 0x2
    004bdc75  MOV EDX,EDI / MOV ECX,0x13
    004bdc7c  CALL 0x00481030                  ; (0x13, record, 2, handle, 0)
    004bdc81  PUSH 0x2 / PUSH ESI
    004bdc84  CALL 0x00624690                  ; (object, 2)
    004bdc8d  CALL 0x00470610                  ; (object, 0)
    004bdc92  MOV AL,0x1

A busy state (`+0x10` not 0), a null game record, a null `(0x27, 0)` handle,
a non-null `(0x27, 4)` handle, or a `0x6416d0(object, now)` reading of 0x19
or more answers 1 and stops. Otherwise it frees the record's `+0x2c`
pointer, calls `0x481030(0x13, record, 2, object->+0xc, 0)`, the pair with
(object, 2) then (object, 0), and answers 1. The call log is the observable.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BDC10
NAME = "clientfn_release_object"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("busy_ignored", "kind_sub_five", "second_handle_null", "threshold_18", "threshold_26",
             "no_free", "dispatch_word_one", "dispatch_handle_swap", "pair_word_three", "missing_load")


class Model(rig.Model):
    """Five gates, then the free, the dispatch call and the mode pair."""

    defect = None

    def body(self, case):
        if self.state != 0 and self.defect != "busy_ignored":
            return 1
        now = self.call("NOW", value="now")
        if now == 0:
            return 1
        first = self.call("KIND_LOOKUP", 0x27, 0, value=self.lookup("KIND_LOOKUP", (0x27, 0), 0x1000))
        if self.call("HANDLE_LOOKUP", first, value=self.lookup("HANDLE_LOOKUP", first, 1)) == 0:
            return 1
        sub = 5 if self.defect == "kind_sub_five" else 4
        second = self.call("KIND_LOOKUP", 0x27, sub, value=self.lookup("KIND_LOOKUP", (0x27, sub), 0x2000))
        busy = self.call("HANDLE_LOOKUP", second, value=self.lookup("HANDLE_LOOKUP", second, 0))
        if busy != 0 and self.defect != "second_handle_null":
            return 1
        moment = self.call("NOW", value="now")
        reading = self.call("ELAPSED", "obj", moment, value=self.answer("ELAPSED", 0))
        threshold = {"threshold_18": 0x18, "threshold_26": 0x1A}.get(self.defect, 0x19)
        if reading >= threshold:
            return 1
        if self.now_free and self.defect != "no_free":
            self.call("FREE", "free", value=self.answer("FREE", 0))
        word = 1 if self.defect == "dispatch_word_one" else 2
        handle = "obj" if self.defect == "dispatch_handle_swap" else "handle"
        self.call("DISPATCH", 0x13, "now", word, handle, 0, value=self.answer("DISPATCH", 0))
        flag = 3 if self.defect == "pair_word_three" else 2
        self.call("STATE_FLAG", "obj", flag, value=self.answer("STATE_FLAG", 0))
        if self.defect != "missing_load":
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        return 1


def cases(count):
    """Every gate: the state, the two handle lookups, the reading, and the freed pointer."""
    out = []
    for state in (0, 1, 2):
        for first in (0, 1):
            for second in (0, 1):
                for reading in (0x18, 0x19, 0x1A):
                    for now_free in (0, 0x7000):
                        out.append(rig.Case(label=f"state {state} h1 {first} h2 {second} reading {reading:#x}",
                                            state=state, now_free=now_free, handle=0x5000,
                                            answers={"NOW": "now",
                                                     "KIND_LOOKUP": {(0x27, 0): 0x1000, (0x27, 4): 0x2000},
                                                     "HANDLE_LOOKUP": {0x1000: first, 0x2000: second},
                                                     "ELAPSED": reading,
                                                     "FREE": 1, "DISPATCH": 2, "STATE_FLAG": 1,
                                                     "STATE_LOAD": 1}))
    while len(out) < count:
        index = len(out)
        out.append(rig.Case(label=f"random {index}", state=index % 4, now_free=(index % 2) * 0x8000,
                            handle=0x4000 + index,
                            answers={"NOW": "now",
                                     "KIND_LOOKUP": {(0x27, 0): 0x1000, (0x27, 4): 0x2000},
                                     "HANDLE_LOOKUP": {0x1000: index & 1, 0x2000: (index >> 1) & 1},
                                     "ELAPSED": (index * 7) % 0x40, "FREE": index,
                                     "DISPATCH": index, "STATE_FLAG": 0}))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
