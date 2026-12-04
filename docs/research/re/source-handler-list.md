# SOURCE: a 12-byte HANDLER record appended to and deleted from the list at `0x708420`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x41c900..0x41c9b5` and `0x41ca10..0x41ca7a` with the Ghidra
`Disasm` script, 2026-12-04. In the image, `FUN_0041c900` has no caller
(XrefsTo: 0, 2026-12-04) and `FUN_0041ca10` has the one caller `FUN_0041d110`
(XrefsTo: 1, `0x41d13c`, 2026-12-04), which walks the list at `0x708420` from
`[0x708428]` and deletes the record whose `[record+8]` matches its stack word. It has the shape the Storm list
helpers of [source-list.md](source-list.md) use — `+0` the link offset, `+4` the
terminator link, `+8` the first node — and the record it holds is 12 bytes with
the tag `".?AUHANDLER@"` (`0x708434`), the same tag
`slist_new_node_2` (`FUN_0041c840`, source-list.md) allocates. The nearby
`FUN_004208e0` ([storm-file.md](storm-file.md)) allocates a 12-byte
`.?AUWNDREC@@` record the same way for the window list at `0x708860`, with no
critical section around it.

```sh
cd tools/emu && .venv/bin/python handler_record_append.py --exe /path/to/game.exe --mutation-check
cd tools/emu && .venv/bin/python handler_record_delete.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041c900` | `handler_record_append` | stdcall, one stack word (the record's payload), `ret 0x4`: lock `FUN_0041c1a0`, then `storm_mem_alloc(0xc, 0x708434, -2, 0x8000008)` (`FUN_00413020`, `storm_mem_alloc`). A non-null block gets `[block] = 0` and `[block+4] = 0` and becomes the link `EAX`; a null block sets `EBX = 0` and `EAX = 0x708424`, the terminator, so the `unlink` of `slist_link` can only run on that side, where `[EAX]` is the list's own word. Then, with the anchor `0x708424`: `[EAX] = 0x708424`, `[EAX+4] = [0x708428]`, and a negative `[0x708428]` is complemented while a positive one takes `[0x708428] + 0x708424 - [[0x708424]+4]` when the offset `[0x708420]` is negative, else `[0x708428] + [0x708420]`; the link is stored at that slot, `[0x708428]` becomes `EBX` and `[EBX+8]` the stack word, then `FUN_0041c1e0` unlocks. `EAX` at the `ret` is the unlock's answer, the record is not returned, and the null side writes its payload through address 8. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_0041ca10` | `handler_record_delete` | stdcall, one stack word (the record), `ret 0x4`: the link is the record word when it is non-zero, else `ECX + 4`, and `EDI` = `[link+4]` when that word is positive signed, else 0. When `prev = [record]` is non-zero the unlink runs: with `next = [record+4]`, a negative `next` is complemented into the slot while a positive one takes `next + record - [prev+4]`; `[slot] = prev`, `[prev+4] = next`, and `[record]`, `[record+4]` are zeroed (a store of pointers, not a field copy). `FUN_00412650` (`SMemFree`, chat-ignorelist.md) then frees the record word with `0x708434` (`".?AUHANDLER@"`), `-2`, `0`, and `EAX` at the `ret` is `EDI`. A zero record reads `[0]` as `prev`, which the image does not map; its one caller `FUN_0041d110` only calls with a positive record (XrefsTo: 1, 2026-12-04) | no counterpart |

## The disassembly of `FUN_0041c900`

39 instructions, `0x41c900..0x41c9b5`.

```text
0041c900  PUSH EBP
0041c901  MOV EBP,ESP
0041c903  PUSH EBX
0041c904  PUSH ESI
0041c905  CALL 0x0041c1a0
0041c90a  PUSH 0x8000008
0041c90f  PUSH -0x2
0041c911  PUSH 0x708434
0041c916  PUSH 0xc
0041c918  CALL 0x00413020
0041c91d  TEST EAX,EAX
0041c91f  JZ 0x0041c932
0041c921  MOV dword ptr [EAX],0x0
0041c927  MOV dword ptr [EAX + 0x4],0x0
0041c92e  MOV EBX,EAX
0041c930  JMP 0x0041c939
0041c932  XOR EBX,EBX
0041c934  MOV EAX,0x708424
0041c939  MOV ESI,dword ptr [EAX]
0041c93b  TEST ESI,ESI
0041c93d  JZ 0x0041c968
0041c93f  MOV EDX,dword ptr [EAX + 0x4]
0041c942  TEST EDX,EDX
0041c944  JGE 0x0041c94a
0041c946  NOT EDX
0041c948  JMP 0x0041c951
0041c94a  MOV ECX,EAX
0041c94c  SUB ECX,dword ptr [ESI + 0x4]
0041c94f  ADD EDX,ECX
0041c951  MOV dword ptr [EDX],ESI
0041c953  MOV ECX,dword ptr [EAX]
0041c955  MOV EDX,dword ptr [EAX + 0x4]
0041c958  MOV dword ptr [ECX + 0x4],EDX
0041c95b  MOV dword ptr [EAX],0x0
0041c961  MOV dword ptr [EAX + 0x4],0x0
0041c968  MOV dword ptr [EAX],0x708424
0041c96e  MOV ECX,dword ptr [0x00708428]
0041c974  MOV dword ptr [EAX + 0x4],ECX
0041c977  MOV EDX,dword ptr [0x00708428]
0041c97d  TEST EDX,EDX
0041c97f  MOV ECX,dword ptr [0x00708420]
0041c985  JGE 0x0041c98b
0041c987  NOT EDX
0041c989  JMP 0x0041c99f
0041c98b  TEST ECX,ECX
0041c98d  JGE 0x0041c99d
0041c98f  MOV ESI,dword ptr [0x00708424]
0041c995  MOV ECX,0x708424
0041c99a  SUB ECX,dword ptr [ESI + 0x4]
0041c99d  ADD EDX,ECX
0041c99f  MOV dword ptr [EDX],EAX
0041c9a1  MOV EDX,dword ptr [EBP + 0x8]
0041c9a4  MOV dword ptr [0x00708428],EBX
0041c9aa  MOV dword ptr [EBX + 0x8],EDX
0041c9ad  CALL 0x0041c1e0
0041c9b2  POP ESI
0041c9b3  POP EBX
0041c9b4  POP EBP
0041c9b5  RET 0x4
```

Two things the listing shows and the oracle keeps apart: the `JMP 0x0041c939` at
`0x41c930` skips `MOV EAX,0x708424`, so `EAX` is the record on the success side
and the terminator on the null side; and the slot arithmetic of the link part
starts from the constant `0x708424` and reads `[0x708424]` itself at `0x41c98f`,
while the `unlink` starts from `EAX`.

`handler_record_append.py` runs game.exe's own code with the three callees
hooked (`FUN_0041c1a0` and `FUN_0041c1e0` with a plain `RET`, `FUN_00413020`
with its four words), maps the first page and `0x7ffff000` so the null side and
the top of the positive range are runnable, and compares the hook events with
the `ESP` each callee saw, the three dwords of the list, the arena and the
record pool, both mapped pages, two guard ranges around the list, `EAX`, `ESP`
and `EIP`.

## The disassembly of `FUN_0041ca10`

44 instructions, `0x41ca10..0x41ca7a`.

```text
0041ca10  PUSH EBP
0041ca11  MOV EBP,ESP
0041ca13  MOV EAX,dword ptr [EBP + 0x8]
0041ca16  TEST EAX,EAX
0041ca18  JZ 0x0041ca1e
0041ca1a  MOV ECX,EAX
0041ca1c  JMP 0x0041ca21
0041ca1e  ADD ECX,0x4
0041ca21  MOV ECX,dword ptr [ECX + 0x4]
0041ca24  XOR EDX,EDX
0041ca26  TEST ECX,ECX
0041ca28  SETLE DL
0041ca2b  PUSH EDI
0041ca2c  SUB EDX,0x1
0041ca2f  AND EDX,ECX
0041ca31  MOV EDI,EDX
0041ca33  MOV EDX,dword ptr [EAX]
0041ca35  TEST EDX,EDX
0041ca37  JZ 0x0041ca64
0041ca39  PUSH ESI
0041ca3a  MOV ESI,dword ptr [EAX + 0x4]
0041ca3d  TEST ESI,ESI
0041ca3f  JGE 0x0041ca45
0041ca41  NOT ESI
0041ca43  JMP 0x0041ca4c
0041ca45  MOV ECX,EAX
0041ca47  SUB ECX,dword ptr [EDX + 0x4]
0041ca4a  ADD ESI,ECX
0041ca4c  MOV dword ptr [ESI],EDX
0041ca4e  MOV ECX,dword ptr [EAX]
0041ca50  MOV EDX,dword ptr [EAX + 0x4]
0041ca53  MOV dword ptr [ECX + 0x4],EDX
0041ca56  MOV dword ptr [EAX],0x0
0041ca5c  MOV dword ptr [EAX + 0x4],0x0
0041ca63  POP ESI
0041ca64  PUSH 0x0
0041ca66  PUSH -0x2
0041ca68  PUSH 0x708434
0041ca6d  PUSH EAX
0041ca6e  CALL 0x00412650
0041ca73  MOV EAX,EDI
0041ca75  POP EDI
0041ca76  POP EBP
0041ca77  RET 0x4
```

The clamp at `0x41ca24..0x41ca31` is the same `SETLE`/`SUB`/`AND` idiom the
caller `FUN_0041d110` applies to `[0x708428]` at `0x41d11d..0x41d129`: `EDI` is
`[link+4]` when that word is positive signed, else 0, and `EDI` is what the
`ret` hands back. The unlink at
`0x41ca39..0x41ca63` stores `prev` (a pointer) at the computed slot and copies
`next` into `[prev+4]` (a field copy), then zeroes the record's two words. The
`PUSH ESI` is balanced by the `POP ESI` at `0x41ca63`, so the unlink arm and
the zero-`prev` arm reach `SMemFree` with the same stack depth; the callee
pops its four words (`RET 0x10`). `handler_record_delete.py` hooks
`FUN_00412650` (`SMemFree`) with a random answer, maps the arena slots, the
first page and `0x7ffff000` (two pages, so the store at `0x7fffffff` -- the
complement of `0x80000000` -- stays inside), and compares the free call's four
words and the `ESP` it saw, the arena, both mapped pages, a guard range, the
caller's stack word, `EAX`, `ESP` and `EIP`.
