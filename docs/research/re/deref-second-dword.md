# The second-dword getter, `FUN_006611d0`

One-line summary: answer with the dword at the stack argument's +4 and clean that word with a RET 4.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x6611d0 0x6611dd`, `XrefsTo 0x6611d0` (seven references) plus local disassemblies of
three call sites. The oracle is `tools/emu/deref_second_dword.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python deref_second_dword.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_006611d0` | `deref_second_dword` | Thirteen bytes: `push ebp`, `mov ebp,esp`, `mov eax,[ebp+8]`, `mov eax,[eax+4]`, `pop ebp`, `ret 4`. The stack argument is a record pointer; the answer is its second dword and the word is cleaned with the return | no counterpart: d2d reads the same fields inline (not ported) |

## Disassembly

```
006611d0  push ebp                   ; the caller's frame pointer goes down ...
006611d1  mov ebp,esp                ; ... and becomes the frame base for one word
006611d3  mov eax,[ebp+8]            ; the stack argument is a record pointer
006611d6  mov eax,[eax+4]            ; answer with its second dword
006611d9  pop ebp                    ; the caller's frame pointer comes back untouched
006611da  ret 4                      ; and the argument word is cleaned with it
```

The sibling at 0x6611c0 (`deref_first_dword`, unnamed-frontier.md) answers the first dword of
the same kind of record; this one answers the second.

## The call sites

Seven sites call it (XrefsTo, 2026-12-22), and three were disassembled locally. Each passes a
node or record pointer taken from a `+0xa4` field or an argument, and each compares the answer
against another word before acting:

```
00580b85  PUSH EDI                    ; a node taken from [ESI + 0xa4] ...
00580b86  CALL 0x006611d0             ; ... its second dword becomes the answer ...
00580b8b  CMP EAX,dword ptr [EBX + 0xa8] ; ... compared against a record field, then an item drops
```

ai_speech_trigger (FUN_005de330) pushes the value as an event argument after playing sound
event 6's setup, and the sites in FUN_004a0a00, FUN_0054a290 (twice), FUN_00580b70,
FUN_00581620 and FUN_005a7f00 gate on it the same way. chat.md describes these nodes as
overhead message nodes carrying an expiry frame and a list link; the callers here read those
words and compare before acting on it. The FUN_005a7f00 gate is verified: at or below the
record's +0xa8 word the node drops (freed, the container's slot cleared, +0xc4 gains 0x100),
above it a type-6 dispatch runs — `tools/emu/monster_event6_speech_expire.py
--mutation-check` (2026-12-29).

## The oracle

`tools/emu/deref_second_dword.py` checks that the stock bytes of the getter are what the item
claims, then reuses one emulator across cases: each case hands it a no-zero-byte record with a
chosen second dword at +4, sixteen pattern bytes below the pointer so an out-of-range read stays
mapped, one preset value in each register including ECX and EBP, and checks the answer, each
handed-back register, the two stack words left above the entry ESP (the return word and the
cleaned argument), the whole record block and the final ESP after the RET 4.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6611d0 0x6611dd /tmp/d.txt
```