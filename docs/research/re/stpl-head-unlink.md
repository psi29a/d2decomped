# SOURCE: the list head unlink wrappers — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function (`grep -nE '^0060(e|f)' build/gaps/functions.tsv` lists the rows).
These are thin wrappers that drain a list header with one of the two unlink
helpers already named in [h-lists.md](h-lists.md) — `FUN_0060e820` and
`FUN_0060ecb0` — and then repeat that helper's last unlink step on the header's
own pair at `+0x4`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0060ec40` | `stpl_list_head_unlink` | 60 bytes, one callee, `ECX` in, no stack word, bare `RET`. `FUN_0060e820` (`stpl_list_unlink_all`, h-lists.md line 46) drains the header at `ECX`, then `LEA EAX,[ESI + 0x4]` takes the header's own pair: a zero first word leaves, otherwise the second word picks the address the first word is written to (signed-positive it is an offset off the pair, negative it is the complement), the written node's `+0x4` takes that second word and the pair is cleared. `XrefsTo 0x60ec40` on 2026-12-10 lists no reference, call or data. `tools/emu/stpl_list_head_unlink.py` replaces the helper and lets the rest run | not compared |

## `FUN_0060ec40` (`stpl_list_head_unlink`)

60 bytes, `0x60ec40..0x60ec7b`:

```
0060ec40  PUSH ESI
0060ec41  MOV ESI,ECX                  ; the header
0060ec43  CALL 0x0060e820              ; stpl_list_unlink_all
0060ec48  LEA EAX,[ESI + 0x4]          ; the header's pair
0060ec4b  MOV ESI,[EAX]                ; the head
0060ec4d  TEST ESI,ESI
0060ec4f  JZ 0x0060ec7a                ; an empty pair
0060ec51  MOV EDX,[EAX + 0x4]          ; the pair's second word
0060ec54  TEST EDX,EDX
0060ec56  JGE 0x0060ec5c               ; signed-positive: an offset
0060ec58  NOT EDX                      ; negative: the complement
0060ec5a  JMP 0x0060ec63
0060ec5c  MOV ECX,EAX
0060ec5e  SUB ECX,[ESI + 0x4]          ; the pair less the head's link
0060ec61  ADD EDX,ECX
0060ec63  MOV dword ptr [EDX],ESI      ; the head at that address
0060ec65  MOV ECX,[EAX]                ; the head again
0060ec67  MOV EDX,[EAX + 0x4]
0060ec6a  MOV dword ptr [ECX + 0x4],EDX
0060ec6d  MOV dword ptr [EAX],0x0
0060ec73  MOV dword ptr [EAX + 0x4],0x0
0060ec7a  POP ESI
0060ec7b  RET
```

The helper runs first and takes the header in `ECX` with no stack word. What is
left of the header afterwards is the pair at `+0x4`, and the last six
instructions are the unlink step the helper itself applies to each of its nodes:
store the head at the address the second word names, copy that second word into
the head's `+0x4` and zero the pair. `EAX` on the way out holds the pair, the
`LEA` at `0x60ec48`, and `ECX` holds the head because of the reload at
`0x60ec65`. The two branches differ only in how the second word becomes an
address, the same signed-positive/complement pair encoding
[h-lists.md](h-lists.md) records for the list fields.

`XrefsTo 0x60ec40` on 2026-12-10 lists no reference, call or data, so the entry
is reached from a table or from code Ghidra did not tie back. Its helper is
`FUN_0060e820`, named `stpl_list_unlink_all` in names.tsv and described at
[h-lists.md](h-lists.md) line 46.

The oracle is `tools/emu/stpl_list_head_unlink.py`:

```
cd tools/emu
.venv/bin/python stpl_list_head_unlink.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python stpl_list_head_unlink.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

`FUN_0060e820` is hooked so a case controls its answer and records the header it
was entered with. The observables of a case are that call, the seven registers,
`ESP`, the 0x20 bytes below and at the entry `ESP`, the header, both head node
buffers, the two addresses the second word can name and a guard buffer. The six
fixed cases walk the two headers, both head buffers, the empty pair and both
signs; the 28 mutants cover the two tests, the helper call, both address
branches, the three registers the body writes, the pair clear, the head link,
the stored word, the saved `ESI`, the return address the `CALL` pushed, `ESP`
and the guard.