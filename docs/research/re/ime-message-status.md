# SOURCE: the IME status by mode and the handled message — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from the
local disassembly. `FUN_0047aca0` writes three dwords of the IME state the
[chat.md](chat.md) describes, picks a status from the mode it reads, marks the message
record it is handed and passes that record to the thunk `FUN_00420290` of
`break_cmd_add` (names.tsv `00426e80`), which has no names.tsv row of its own and is
cited by address. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is
as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047aca0` | `ime_message_status` | The frame is `PUSH EBP` / `MOV EBP,ESP`, so `EBP` is the entry ESP - 4 and the one stack word, the message record, sits at the entry ESP + 4. `MOV EAX,[DAT_007bb5dc]` reads the IME mode, `XOR ECX,ECX` and `MOV EDX,0x1` set the two values the stores use, and then, before any branch, `MOV byte ptr [DAT_007bb5e0],DL` writes the low byte of that dword only (the other three bytes stay), `MOV word ptr [DAT_007bc850],CX` and `MOV word ptr [DAT_007bb5f8],CX` write the low word of each of those dwords only. `CMP EAX,0x9` / `JNZ` picks the arm: the mode 9 arm stores `MOV dword ptr [DAT_007bb5f0],0x4` and returns to `0x47ace1`, the other arm tests `CMP EAX,0x8` / `JNZ` and stores `0x5` when the mode is 8, leaving `DAT_007bb5f0` as it was for any other value, and returns to `0x47ad03`. Both arms then read the record at `[EBP+0x8]`, push it at the entry ESP - 8, store `EDX` (the 1) at record `+0x18` and `ECX` (the 0) at record `+0x1c`, call the thunk with the record in `EAX` and as its one stack word — the thunk jumps to `break_cmd_add`, which reads its argument at `[EBP+0x8]` and ends on `ret 4`, so that argument is cleaned by the callee — and finish on `POP EBP` / `RET 0x4`, which cleans this function's own argument and leaves the entry ESP + 8. The answer of the thunk is not used, so `EAX` comes back as it left it, while `ECX` comes back 0 and `EDX` comes back 1. The function has two arms and no other test. `XrefsTo 0x47aca0` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee. Run: `cd tools/emu && .venv/bin/python ime_message_status.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0047aca0` (0x47aca0..0x47ad06, 103 bytes, read 2026-12-08 with `Disasm`) is

    0047aca0  PUSH EBP                             ; 55
    0047aca1  MOV EBP,ESP                          ; 8b ec
    0047aca3  MOV EAX,[0x007bb5dc]                 ; a1 dc b5 7b 00
    0047aca8  XOR ECX,ECX                          ; 33 c9
    0047acaa  CMP EAX,0x9                          ; 83 f8 09
    0047acad  MOV EDX,0x1                          ; ba 01 00 00 00
    0047acb2  MOV byte ptr [0x007bb5e0],DL         ; 88 15 e0 b5 7b 00
    0047acb8  MOV word ptr [0x007bc850],CX         ; 66 89 0d 50 c8 7b 00
    0047acbf  MOV word ptr [0x007bb5f8],CX         ; 66 89 0d f8 b5 7b 00
    0047acc6  JNZ 0x0047ace5                       ; 75 1d
    0047acc8  MOV EAX,dword ptr [EBP + 0x8]        ; 8b 45 08
    0047accb  PUSH EAX                             ; 50
    0047accc  MOV dword ptr [0x007bb5f0],0x4       ; c7 05 f0 b5 7b 00 04 00 00 00
    0047acd6  MOV dword ptr [EAX + 0x18],EDX       ; 89 50 18
    0047acd9  MOV dword ptr [EAX + 0x1c],ECX       ; 89 48 1c
    0047acdc  CALL 0x00420290                      ; e8 af 55 fa ff
    0047ace1  POP EBP                              ; 5d
    0047ace2  RET 0x4                              ; c2 04 00
    0047ace5  CMP EAX,0x8                          ; 83 f8 08
    0047ace8  JNZ 0x0047acf4                       ; 75 0a
    0047acea  MOV dword ptr [0x007bb5f0],0x5       ; c7 05 f0 b5 7b 00 05 00 00 00
    0047acf4  MOV EAX,dword ptr [EBP + 0x8]        ; 8b 45 08
    0047acf7  PUSH EAX                             ; 50
    0047acf8  MOV dword ptr [EAX + 0x18],EDX       ; 89 50 18
    0047acfb  MOV dword ptr [EAX + 0x1c],ECX       ; 89 48 1c
    0047acfe  CALL 0x00420290                      ; e8 8d 55 fa ff
    0047ad03  POP EBP                              ; 5d
    0047ad04  RET 0x4                              ; c2 04 00

`DumpBytes 0x47aca0 0x47ad07` (2026-12-08) gives the 103 bytes

    55 8b ec a1 dc b5 7b 00 33 c9 83 f8 09 ba 01 00 00 00 88 15 e0 b5 7b 00
    66 89 0d 50 c8 7b 00 66 89 0d f8 b5 7b 00 75 1d 8b 45 08 50 c7 05 f0 b5 7b 00
    04 00 00 00 89 50 18 89 48 1c e8 af 55 fa ff 5d c2 04 00 83 f8 08 75 0a
    c7 05 f0 b5 7b 00 05 00 00 00 8b 45 08 50 89 50 18 89 48 1c e8 8d 55 fa ff
    5d c2 04 00

The frame from the entry `ESP` down is: the `CALL` return word (`0x47ace1` in the mode
9 arm, `0x47ad03` in the other) at the entry ESP - 0xc, the pushed record at the entry
ESP - 8 and the saved `EBP` at the entry ESP - 4; above it the return word `emu.call`
pushed at the entry word and the record at the entry ESP + 4. The record argument is on
the stack and cleaned here (`ret 4`), while the record word this function pushes for
the thunk is cleaned by the callee (`ret 4`).

The mode read at `DAT_007bb5dc`, the byte written at `DAT_007bb5e0`, the status
written at `DAT_007bb5f0` and the word written at `DAT_007bb5f8` are 0x1c bytes apart
from the first to the last; the fifth, the word at `DAT_007bc850`, is 0x1274 bytes
above the mode. Only
the byte and the two words are narrow stores, so the high bytes and words of those
dwords keep what was there; the status is a whole dword, written as 4 for the mode 9,
as 5 for the mode 8 and not at all for any other value. The record stores are dwords at
`+0x18` and `+0x1c`, the pair `gated_record_setup` (names.tsv `0044c470`) makes before
the same thunk; [chat.md](chat.md) calls `+0x18` handled and `+0x1c` result in its
commented disassembly of `FUN_0047ae00`.

The thunk `FUN_00420290` is `PUSH EBP` / `MOV EBP,ESP` / `POP EBP` / `JMP 0x426e80`
(the 9 bytes `game-functions.tsv` on 2026-12-08 lists for it, 0x420290..0x420298), so
it passes nothing of its own and `break_cmd_add` takes the record at `[EBP+0x8]` and
cleans it with `ret 4`.
`XrefsTo 0x47aca0` lists no reference.

`tools/emu/ime_message_status.py` runs it:

    cd tools/emu && .venv/bin/python ime_message_status.py --exe /path/to/game.exe --mutation-check

It hooks `0x420290` with the 1 stack word its callee's `ret 4` pops and answers it with
one word of the case, recording the record the thunk receives, the two record dwords as
they stand when the call runs, `EAX`, `ECX` and `EDX`, the `ESP` against the entry
`ESP`, the return address and the registers it finds, as the hook reads them from the
emulated stack. It compares that event, the 0x40-byte region at `0x7bb5c0` (the mode at
+0x1c, which the function reads and leaves, the byte at +0x20, the status at +0x30 and
the word at +0x38, with the dwords beside them as decoys), the 0x20-byte region at
`0x7bc840`, the 0x40-byte record block with the two dwords at +0x18 and +0x1c and the
rest of the block as a sentinel, the 0x40 bytes of stack at the entry ESP - 0x20, the
0x20 bytes under that frame, `EAX` and the registers, the `ESP` the `RET 0x4` leaves
and `EIP == emu.RET_MAGIC`. The expectations come from the case tuple before the run.
Its fixed cases run the mode over `0x00..0x0f`, which reaches the mode 9 arm, the mode 8
arm and the arm with no store, and then on `0x7fffffff`, `0x80000000` and `0xffffffff`;
the random cases draw the mode at random, 8 or 9 four times out of five, with random
registers. `--mutation-check` plants one defect at a time in the model — the call and
its argument and its return site, the byte and the two words and their widths, the
status and the tests that pick it, each record dword and its offset, each word of the
frame, the answer, the registers, the `ESP` and the two sentinels — and the run prints
one `caught` line per mutant; the count is the number of `caught` lines the command
prints, not a hand count.