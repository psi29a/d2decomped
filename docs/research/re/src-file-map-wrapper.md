# SOURCE: the file-map wrapper — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x516c80 0x516ca0 0x10` for
its bytes (`grep -nE '^00516c' build/gaps/functions.tsv` lists the row). The
wrapper passes one 32-bit stack word, the incoming `ECX` and the incoming `EDX`
behind a pointer through to `FUN_00516ac0`, the helper [win32.tsv](win32.tsv)
lists with CreateFileA, CreateFileMappingA and MapViewOfFile, and answers with
the callee's `EAX`. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516c80` | `file_map_wrapper` | One stack word, cleaned by the callee (`ret 4`). `MOV EAX,[EBP + 0x8]` takes the argument, the `PUSH ECX` and the `PUSH EAX` place the callee's frame 16 bytes below the entry `ESP` and the argument reaches the callee in `EAX` and as the stack word at `[ESP + 4]` of its frame; the incoming `EDX` lands in the slot `[EBP - 0x4]` and the `LEA` hands the callee that slot's address, so the callee can read and update the word through the pointer. Nothing reads the slot back after the call, `MOV ESP, EBP` drops the frame; the callee's `EAX` answer passes through, `EDX` leaves holding the slot pointer (the `LEA` overwrites the incoming `EDX` and nothing restores it), `PUSH EBP` / `POP EBP` keep `EBP` and the other four registers keep their values. `XrefsTo 0x516c80` on 2026-12-09 lists no reference. | not compared |

## `FUN_00516c80` (`file_map_wrapper`)

25 bytes, `558bec518b45088955fc508d55fce82dfeffff8be55dc20400` (`DumpBytes
0x516c80 0x516ca0 0x10`; the `cc` bytes past the `RET` are padding):

```
00516c80  PUSH EBP                        ; 55
00516c81  MOV EBP,ESP                     ; 8b ec
00516c83  PUSH ECX                        ; 51
00516c84  MOV EAX,[EBP + 0x8]             ; 8b 45 08      x, the stack argument
00516c87  MOV [EBP - 0x4],EDX             ; 89 55 fc      the incoming EDX in a slot
00516c8a  PUSH EAX                        ; 50            the argument word
00516c8b  LEA EDX,[EBP - 0x4]             ; 8d 55 fc      EDX = &slot
00516c8e  CALL 0x00516ac0                 ; e8 2d fe ff ff
00516c93  MOV ESP,EBP                     ; 8b e5
00516c95  POP EBP                         ; 5d
00516c96  RET 0x4                         ; c2 04 00
```

The callee's frame holds the argument word at `[ESP + 4]` (the `PUSH EAX`),
the slot at `[ESP + 8]` (the word `PUSH ECX` writes, which the `EDX` store
overwrites) and the saved `EBP` at `[ESP + 12]`. The slot keeps the incoming
`EDX` for the callee to read and update through the pointer; the wrapper reads
it back nowhere, and a write the callee leaves there dies with the frame that
`MOV ESP, EBP` drops. The registers after the return: the answer in `EAX`, the
slot pointer in `EDX`, the incoming values in `EBX`, `ECX`, `ESI`, `EDI` and
`EBP`.

The oracle is `tools/emu/file_map_wrapper.py`:

```
cd tools/emu
.venv/bin/python file_map_wrapper.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python file_map_wrapper.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook event is `FUN_00516ac0` at the return address `0x516c93` with the
`ESP` at the call 16 bytes below the entry `ESP`, the argument word at
`[ESP + 4]`, the slot word the `EDX` pointer names and the seven registers;
the hook writes the case's slot word through the pointer when the case carries
one and answers with the case's answer, which the stub puts in `EAX`. The
observables of a case: the hook event, the seven registers after the return,
`ESP`, `EIP == emu.RET_MAGIC`, the 0x40 bytes below and at the entry `ESP`
(the frame — the return word, the argument, the slot and the saved `EBP` —
plus the slot write, and the caller's words above) and a heap buffer the
wrapper must not touch. The fixed cases walk twenty word values, some of them
writing the slot; the mutants cover the hook event fields, the registers, the
frame words, the slot write and the `ESP` the `RET 0x4` leaves. The `ok:` line
prints the fixed-case count and each mutant prints a `caught` line, so the totals
are the ones the commands above print, not a hand count.