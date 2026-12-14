# FUN_005011f0 — `control6_key_trigger`

The type-6 control's key handler: the key it waits for, and the press and release
it runs when that key arrives. XrefsTo on 0x5011f0 gives one hit,
`005012f0 -> 005011f0 [DATA]` inside `FUN_00501290` (measured 2026-12-13), the
constructor that builds a type-6 control. It stores its sixth argument at +0x50 and
puts this function at +0x30 when that argument is non-zero, 0 when it is zero:
`MOV ECX,EAX` / `NEG ECX` / `SBB ECX,ECX` / `AND ECX,0x5011f0` at 0x5012ea..0x5012f0
is the selector. The constructor's callers are `FUN_0043fc20` and `FUN_00441b70`,
which names.tsv reads as the chat front end for `00500b20 control6_set_5c`, and
`FUN_004f93c0`. d2win-messages.md gives the message record's layout and reads
`DAT_007d55c4` as the depth of callbacks running.

## The disassembly (0x5011f0..0x501286)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5011f0..0x5011fc | `PUSH EBX` / `PUSH ESI` / `PUSH EDI` / `MOV EDI,[EBP+8]` / `MOV ESI,[EDI]` | the record in EDI, the control it names in ESI |
| 0x5011fe..0x50121d | `CMP dword ptr [ESI],0x6` / `JZ 0x501222` / `PUSH 0x259` / `CALL FUN_00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL FUN_00681e09` | the internal error with id 0x259 when the control's type word is not the 6 the constructor stores |
| 0x501222..0x50122b | `XOR EBX,EBX` / `CMP dword ptr [EDI+0x4],0x102` / `JZ 0x50127c` | the answer starts at 0, and the message 0x102 (WM_CHAR, row 7 of the message table) steps aside |
| 0x50122d..0x501233 | `MOV EAX,[ESI+0x50]` / `CMP EAX,[EDI+0x8]` / `JNZ 0x50127c` | the key the constructor stored at +0x50 against the record's wParam |
| 0x501235..0x50123a | `MOV EAX,[ESI+0x24]` / `TEST EAX,EAX` / `JZ 0x50127c` | with no handler at +0x24 there is nothing to run |
| 0x50123c..0x501250 | `MOV dword ptr [ESI+0x4c],0x1` / `CMP dword ptr [0x7d55c4],EBX` / `JG 0x501252` / `PUSH 0x263` / `JMP 0x501208` | +0x4c becomes 1, then the internal error with id 0x263 when the depth sits at 0 or below (signed `jg` against EBX, which holds 0) |
| 0x501252..0x50125b | `PUSH EDI` / `CALL EAX` / `CMP dword ptr [ESI+0x28],0x0` / `MOV EBX,EAX` | the +0x24 handler with the record; its answer moves to EBX and the callee pops the word |
| 0x50125d..0x501276 | `MOV ECX,[EDI]` / `MOV EDI,0x1` / `ADD dword ptr [0x7d55c4],EDI` / `MOV EAX,[ESI+0x28]` / `LEA EDX,[EBP-0x20]` / `PUSH EDX` / `MOV dword ptr [EBP-0x20],ECX` / `CALL EAX` / `SUB dword ptr [0x7d55c4],EDI` | the +0x28 handler with the address of a stack word holding the record's +0 read again here, the depth up by one across the call and down after it |
| 0x50127c..0x501284 | `POP EDI` / `POP ESI` / `MOV EAX,EBX` / `POP EBX` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4` | the first handler's answer, or 0 when none ran |

One stack word, `ret 4`, and the two handlers pop their own argument, so the body
cleans nothing between its calls.

## What the two handler slots hold

The constructor stores `FUN_00501090` at +0x24 and `FUN_00501150` at +0x28, and
its fifth argument at +0x34. Both of those read the word at the start of their
argument as the control, check its type against 6 (internal error ids 0x1fd and
0x232), and forward the argument to the callback at +0x34 when the depth is above
0 (ids 0x221 and 0x243 otherwise); they keep the press and release state in +0x40,
+0x44 and +0x48. Passing the record to +0x24 and a word holding the control to +0x28
fits both, since each of them reads only the first word. So a matching key runs the
control's press handler and then its release handler, with +0x4c set to 1 first.

```sh
cd tools/emu
.venv/bin/python control6_key_trigger.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005011f0` | `control6_key_trigger` | one stack word, the D2Win message record (d2win-messages.md): +0 the control, +4 the message, +8 wParam. The control's type word must be 6 (internal error id 0x259 otherwise). Answers 0 for the message 0x102, for a wParam differing from the key at +0x50 the constructor stored, and with no handler at +0x24. Otherwise +0x4c becomes 1, the depth `DAT_007d55c4` must be above 0 (id 0x263 otherwise), the +0x24 handler runs with the record and keeps its answer, and a +0x28 handler then runs with a stack word holding the record's +0 read again after that call, the depth up by one across it. Installed at +0x30 by `FUN_00501290` when its sixth argument is non-zero | no counterpart: d2d's front end reads SDL events itself and has no D2Win control callbacks |

## What belongs to it

The word at +0x50 is the whole filter, and the constructor is the only writer: a
control built with a zero sixth argument gets no handler at +0x30, so the key is
simply not read. `FUN_004f93c0` and the two chat constructors are where a non-zero
key comes from.

The re-read at 0x50125d is the one detail the disassembly makes easy to miss: the
+0x28 handler is looked up through ESI, the control loaded at 0x5011fc, while the
word it is handed comes from `[EDI]` again. A press handler that stores another
control in the record therefore changes what the release handler is told while the
lookup still uses the control the call started on.

The oracle builds a record and a control block with guard bands, plants the two
handler stubs in their own memory, seeds `DAT_007d55c4` and compares the call log
(which handler ran, the argument, the depth it saw), the answer in EAX, the depth
the call leaves and both blocks byte for byte. Eleven fixed shapes cover the type
assert, WM_CHAR, a wParam one below the key, a missing +0x24 handler at depths 1 and
0, a missing +0x28 handler, the depth at 0 and at -1, a press handler that swaps the
record's window, and a deep depth. The fixed shapes together catch all 14
planted model defects — the `WM_CHAR` shape, which skips both callbacks, cannot
catch the stale-window one by itself — so `--count 1` proves the same ground as
the default run. The count comes from `control6_key_trigger.py --mutation-check`
(run 2026-12-14).