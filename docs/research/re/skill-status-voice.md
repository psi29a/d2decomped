# UNIT: the refused-skill voice (`FUN_00461070`) — game.exe 1.14d

`FUN_00461070` (`0x461070..0x4610af`, 67 bytes, EAX the status, one stack
argument, plain `RET 4`) is called from `FUN_004610c0` when a skill is
refused:

```
00461070  PUSH EBP
00461071  MOV EBP, ESP
00461073  CMP dword ptr [0x00711ef0], EAX    ; the status count vs the status
00461079  JG 0x0046109a                      ; count > status: go on
0046107b  PUSH 0x2cb                         ; otherwise: fatal, line 0x2cb
00461080  CALL 0x00408090
00461085  PUSH EAX
00461086  PUSH 0x6cc837
0046108b  CALL 0x00408a60
00461090  ADD ESP, 0xc
00461093  PUSH -0x1
00461095  CALL 0x00681e09
0046109a  MOVZX EDX, word ptr [EAX*4 + 0x711ddc] ; the word, dword stride
004610a2  TEST DX, DX
004610a5  JZ 0x004610af
004610a7  MOV ECX, dword ptr [EBP + 0x8]     ; the stack argument
004610aa  CALL 0x004cb9c0
004610af  POP EBP
004610b0  RET 0x4
```

The bound is a signed `count > status`: a count at or below the status
takes the fatal path, line `0x2cb`. A negative status passes the bound,
and reads the word four bytes before the table (`0x711ddc - 4`) — there is
no separate negative check. skills.md reads the table as status 1 =
`0x15` (needmana), 2..4 = `0x13` (impossible), the rest 0.

## Oracle

`tools/emu/skill_status_voice.py` runs the function as game.exe wrote it
and hooks only the fatal path (`FUN_00408a60`, recording its line) and
the voice callee `FUN_004cb9c0`. The table and count come from the case,
with the high half of every entry set to `0xabcd` so the word width is
checked. Fixed cases cover the count bound from both sides, a zero and
a negative count, a negative status, a zero word and a word with its top
bit set. `--mutation-check` plants five defects in the model
(`bound_inclusive`, `bound_unsigned`, `dword_not_word`,
`voice_ctx_wrong`, `voice_gate_dropped`). Verified 2026-12-25: 200
cases at the default count, and `--mutation-check` at the default count
and at `--count 1` on seeds 777 and 4242, each mutant caught. No MPQs
are read.

`skill_status.py client` runs `FUN_00461070` inside `FUN_004610c0`
against the booted tables; this oracle runs it on its own.
