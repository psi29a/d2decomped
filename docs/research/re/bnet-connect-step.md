# Battle.net connect step `FUN_0043bf60`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x43bf60..0x43c180` with Ghidra headless (Disasm, 2026-12-21).
`XrefsTo 0x43bf60` the same day found two call sites: `FUN_00434a00`
(frontend_char_enter) at `0x434a89` and `FUN_00435330` (bnet_login_screen) at
`0x435367`. The screen loop calls it once per frame while the Battle.net
connection is being established — bnet-login-screen.md:23 names it inside the
realm block ("then `FUN_0043bf60`, whose 0 answer goes to the epilogue"), and
frontend-mainmenus.md:384 documents the connecting box (`FUN_00437550`) it
raises. The helpers around it are named elsewhere: `sevt_connect_aborted_set` /
`sevt_connect_aborted_get` (`FUN_0042fa20` / `FUN_0042fa30`, sevt-cpp.md),
`bnet_message_box` (`FUN_0043b9f0`, frontend-mainmenus.md) and the title build
(`FUN_004336c0`, bnet-login-screen.md).

```sh
cd tools/emu
.venv/bin/python bnet_connect_step.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043bf60` | `bnet_connect_step` | No argument: with DAT_0077abf0 zero it returns 0 having touched nothing; with the step flag DAT_0077ac0c set it reports line 0x128 and exits −1. Otherwise it sets DAT_0077ac0c and DAT_00779da4 to 1, zeroes the abort global, logs the banner through OutputDebugStringA, closes the realm connection (FUN_00449ad0) and calls the method at +0x10: a zero answer raises the {code 0} box, a nonzero one clears DAT_0077ac08, raises the connecting box and hands FUN_004fa590 the table 0x4374f0; with the cancel flag DAT_0077ac04 set it sets DAT_007795f4, frees the popups, calls +0x10 again and returns 0; otherwise the message type from +0x4c gates — 0x66 takes the error entry (free the popups, the method at +0x28 writes a {code, text} pair that goes to bnet_message_box when its code is nonzero, else the method at +0x68 bool-ized decides), anything else tears the screen down (FUN_0042f890), runs FUN_004fa590 with 0x43b850 and asks the abort event — a nonzero answer, or a second +0x4c poll that no longer says 0x65, calls +0x10, returns to the title and answers 0; a 0x65 second poll asks the method at +0x48 through its out word: nonzero writes "Diablo II\UseCmdLine" = 1 and "Diablo II\Skip To Open" = (DAT_007795ec == 3), closes the renderer, calls +0x10, clears the flag, passes the pointer from +0x98 to BNGatewayAccess::SaveAndUnload and terminates the process; a zero word with a nonzero return takes the error entry, else the {code 0x12} box | bnet-login-screen.md and frontend-char-enter.md document the call sites; this oracle pins the behaviour itself |

## The disassembly

```text
0043bf60 PUSH EBP / MOV EBP,ESP / SUB ESP,0x18 / PUSH EDI / XOR EDI,EDI
0043bf69 CMP [77abf0],0 (the interface object) / JZ 0x43c029 -> return 0
0043bf75 CMP [77ac0c],0 (the step flag) / JZ 0x43bf9c
         busy: PUSH 0x128 / CALL 408090 / PUSH EAX / PUSH 6cc837 /
               CALL 408a60 / ADD ESP,0xc / PUSH -1 / CALL 681e09   ; line 0x128, exit -1
0043bf9c [77ac0c]=1 / [779da4]=1 / CALL 42fa20 (sevt_connect_aborted_set) /
         PUSH 6d4e54 ("------------------\nConnect to Battle.net\n---...") /
         CALL [6cc200] (OutputDebugStringA) / CALL 449ad0 (close the realm connection)
0043bfc5 EAX=obj / ECX=[obj+0x10] / CALL ECX                       ; method +0x10
0043bfcf TEST EAX,EAX / JNZ 0x43bfec
         zero: [77ac0c]=0 / {code 0, text 0} at [EBP-8] / CALL 43b9f0 (box) / return its result
0043bfec [77ac08]=0 / CALL 437550 (connecting box) / PUSH 4374f0 / CALL 4fa590
0043c001 CMP [77ac04],0 (cancel flag) / JZ 0x43c030
         set: [7795f4]=1 / CALL 42f880 (free the popups) / +0x10 again / [77ac0c]=0 / return 0
0043c030 EDX=[obj+0x4c] / CALL EDX / CMP EAX,0x66 / JZ 0x43c13a    ; the message type
0043c044 CALL 42f890 (tear the last screen down) / PUSH 43b850 / CALL 4fa590 /
         CALL 42fa30 (sevt_connect_aborted_get) / TEST EAX,EAX / JNZ 0x43c11d
0043c060 +0x4c polled a second time / CMP EAX,0x65 / JNZ 0x43c11d
         title path at 0x43c11d: +0x10 / [77ac0c]=0 / CALL 4336c0 (title) / return 0
0043c073 [EBP-4]=0 / EAX=[obj+0x48] / ECX=&[EBP-4] / CALL EAX       ; the event poll
0043c084 CMP dword[EBP-4],0 / JZ 0x43c0fc
         event path: ESI=([7795ec]==3) / CALL 4150e0 ("Diablo II","UseCmdLine",0,1) /
         CALL 4150e0 ("Diablo II","Skip To Open",0,ESI) / CALL 4f9030 (renderer close) /
         +0x10 / [77ac0c]=0 / ECX=[obj+0x98] / CALL ECX / PUSH EAX /
         CALL 517ed0 (BNGatewayAccess::SaveAndUnload) / PUSH 0 /
         CALL [6cc13c] (GetCurrentProcess) / PUSH EAX /
         CALL [6cc274] (TerminateProcess) / POP ESI / return 0
0043c0fc CMP EAX,0 / JNZ 0x43c13a                                    ; the poll's answer
         box path: [77ac0c]=0 / {code 0x12, text 0} at [EBP-0x10] / CALL 43b9f0 / result
0043c13a error entry: CALL 42f880 (free the popups) / EAX=[obj+0x28] /
         ECX=&[EBP-0x18] / CALL EAX                                  ; writes a pair
         CMP dword[EBP-0x18],0 / [77ac0c]=0 / JZ 0x43c165
         nonzero: CALL 43b9f0 (box with the pair) / return its result
0043c165 +0x68 called / NEG EAX / SBB EAX,EAX / NEG EAX              ; bool-ized answer
```

## What it does

The function is one step of the Battle.net connect sequence, driven by the
frontend screen loop (its two callers are the character-entry screen and the
login screen). The interface object at `DAT_0077abf0` is called through several
of its method slots; this oracle synthesises the object so each answer is
scripted. With no object nothing runs and 0 returns. While a step is in flight
(`DAT_0077ac0c` set) the call is an error: line `0x128`, the empty string at
`0x6cc837`, then exit −1.

A fresh step sets `DAT_0077ac0c` and `DAT_00779da4` to 1, zeroes the abort
global through `sevt_connect_aborted_set`, logs
"------------------/Connect to Battle.net/------------------" through
OutputDebugStringA, closes the realm connection (`FUN_00449ad0`) and asks the
method at +0x10 whether the connect could start. A zero answer clears the step
flag, raises `bnet_message_box` with {code 0, text 0} — "the connection was
aborted" — and returns the box's result. A nonzero one clears `DAT_0077ac08`,
raises the connecting box (`FUN_00437550`, frontend-mainmenus.md:384) and hands
`FUN_004fa590` the screen table `0x4374f0`.

Then the cancel flag `DAT_0077ac04` is read: set, the step sets `DAT_007795f4`,
frees the popups (`FUN_0042f880`), calls +0x10 once more and returns 0. Clear,
the message type from +0x4c decides. Type `0x66` is a connection error: the
popups are freed, the method at +0x28 writes a {code, text} pair — a nonzero
code goes to `bnet_message_box`, otherwise the method at +0x68's answer is
returned bool-ized (neg, sbb, neg). Any other type tears the last screen down
(`FUN_0042f890`), runs `FUN_004fa590` with the table `0x43b850` and asks the
abort event: a nonzero answer — or a second +0x4c poll that no longer says
`0x65` — calls +0x10, clears the step flag, returns to the title (`FUN_004336c0`)
and answers 0.

A `0x65` second poll asks the method at +0x48 through an out word. A nonzero
word writes the registry pair "Diablo II\UseCmdLine" = 1 and "Diablo II\Skip To
Open" = (`DAT_007795ec` == 3) through `FUN_004150e0`, closes the renderer
(`FUN_004f9030`), calls +0x10, clears the step flag, passes the pointer from
+0x98 to `BNGatewayAccess::SaveAndUnload` (`FUN_00517ed0`) and terminates the
process through GetCurrentProcess/TerminateProcess — so this path ends with the
game exiting. A zero word with a nonzero return takes the error entry above; a
zero answer to both raises {code 0x12} through `bnet_message_box`.

## The oracle

`tools/emu/bnet_connect_step.py` runs the real code with a synthesized interface
object — six heap dwords pointing at free STUB slots registered as handlers —
and each helper hooked: `sevt_connect_aborted_set`/`_get`, OutputDebugStringA,
GetCurrentProcess and TerminateProcess through their import slots,
`FUN_00449ad0`, the connecting box, `FUN_004fa590` (recording its table),
the popup free, `FUN_0042f890`, `bnet_message_box` (recording the pair it is
handed and answering a scripted result), `FUN_004150e0` (recording name, key
and value), `FUN_004f9030`, `BNGatewayAccess::SaveAndUnload` and the title.
The scripted object answers cover each gate: the +0x10 start result, the two
+0x4c message-type polls, the +0x48 out word and return, the +0x28 pair, the
+0x68 answer, the +0x98 pointer, the abort-event answer, the cancel flag, the
state word, the box results and the process handle. The run also reads back
`DAT_0077ac0c`, `DAT_0077ac08`, `DAT_00779da4`, `DAT_007795f4` and `DAT_0077ac04`
so the global writes are compared too. 15 fixed cases plus 80 random ones pass;
`--mutation-check` plants 12 model bugs — the object gate checked after the
step flag, the aborted-connect box's code 0 → 1, the empty-event box's code
0x12 → 0x11, the cancel path forgetting `DAT_007795f4`, the connect start
forgetting to clear `DAT_0077ac08` or set `DAT_00779da4`, the second +0x4c poll
skipped, the abort-event gate inverted, "Skip To Open" written 1 whatever the
state word says, the two registry keys exchanged, SaveAndUnload receiving 0
instead of the +0x98 pointer and the +0x68 answer returned without being
bool-ized — and catches each one (the mutation run also passes at `--count 1`).