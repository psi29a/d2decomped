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
| `FUN_0060ec40` | `stpl_list_head_unlink` | 60 bytes, one callee, `ECX` in, no stack word, bare `RET`. `FUN_0060e820` (`stpl_list_unlink_all`, h-lists.md line 46) drains the header at `ECX`, then `LEA EAX,[ESI + 0x4]` takes the header's own pair: a zero first word leaves, otherwise the second word picks the address the first word is written to: zero or a signed-positive second word names `pair + second_word - [head + 0x4]`, a negative one names the second word's complement; the written node's `+0x4` takes that second word and the pair is cleared. `XrefsTo 0x60ec40` on 2026-12-10 lists no reference, call or data. `tools/emu/stpl_list_head_unlink.py` replaces the helper and lets the rest run | not compared |
| `FUN_0060efc0` | `stpl_list_head_unlink_free` | 96 bytes, two callees, `ECX` a header and one stack word a flag (`ret 4`), the header back in `EAX`. `FUN_0060e820` (`stpl_list_unlink_all`) drains the header, the header's own pair at `+0x4` is unlinked the way `FUN_0060ec40` unlinks it, and a flag bit 0 with a non-null pointer hands the header, the string at `0x6cc824` ("delete"), -1 and 0 to `FUN_00412650` (`SMemFree`). The `TEST EDI,EDI` at 0x60f007 cannot fire in a run because `MOV ESI,[EDI + 0x4]` at 0x60efcc already reads through the header. `XrefsTo 0x60efc0` on 2026-12-10 lists no reference, call or data. `tools/emu/stpl_list_head_unlink_free.py` replaces the drain and the free and lets the rest run | not compared |
| `FUN_0060f190` | `stpl_list_head_unlink_2` | 60 bytes, one callee, `ECX` in, no stack word, bare `RET`: the same 60 bytes as `FUN_0060ec40` (`stpl_list_head_unlink`) except for that one `CALL`'s displacement, which targets `0x60ecb0`, the second `stpl_list_unlink_all` instantiation [chat-ignorelist.md](chat-ignorelist.md) line 293 describes, and the same unlink of the header's own pair at `+0x4` afterwards. `XrefsTo 0x60f190` on 2026-12-10 lists one reference, the `CALL` at `0x6ca356` inside the synthetic `Unwind@006ca350` entry. `tools/emu/stpl_list_head_unlink_2.py` replaces the helper and lets the rest run | not compared |
| `FUN_0060f2c0` | `stpl_list_head_unlink_3` | 60 bytes, one callee, `ECX` in, no stack word, bare `RET`: the same 60 bytes as `FUN_0060ec40` (`stpl_list_head_unlink`) except for that one `CALL`'s displacement, down to the same target `0x0060e820` (`stpl_list_unlink_all`), and the same unlink of the header's own pair at `+0x4` afterwards. `XrefsTo 0x60f2c0` on 2026-12-10 lists no reference, call or data. `tools/emu/stpl_list_head_unlink_3.py` replaces the helper and lets the rest run | not compared |
| `FUN_0060f300` | `stpl_list_head_unlink_free_2` | 96 bytes, two callees, the same 96 bytes as `FUN_0060efc0` (`stpl_list_head_unlink_free`) with the drain aimed at `0x60ecb0`, the second `stpl_list_unlink_all` instantiation chat-ignorelist.md line 293 describes beside `FUN_0060ef30`, and the same free of the header under a flag bit 0. `XrefsTo 0x60f300` on 2026-12-10 lists no reference, call or data. `tools/emu/stpl_list_head_unlink_free_2.py` replaces the drain and the free and lets the rest run | not compared |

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
`LEA` at `0x60ec48`. `ECX` holds the head only on the path that takes the pair,
because of the reload at `0x60ec65`; a zero first word jumps to the epilogue
before it, so there `ECX` keeps the value the helper left. The two branches differ only in how the second word becomes an
address, the same signed-positive/complement pair encoding
[h-lists.md](h-lists.md) records for the list fields.

`XrefsTo 0x60ec40` on 2026-12-10 lists no reference, call or data; whether
anything reaches the entry through a table or an indirect call is untraced. Its helper is
`FUN_0060e820`, named `stpl_list_unlink_all` in names.tsv and described at
[h-lists.md](h-lists.md) line 46.

The oracle is `tools/emu/stpl_list_head_unlink.py`:

```
cd tools/emu
.venv/bin/python stpl_list_head_unlink.py --exe /path/to/game.exe --count 300 --mutation-check
.venv/bin/python stpl_list_head_unlink.py --exe /path/to/game.exe --count 1 --mutation-check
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

## `FUN_0060f190` (`stpl_list_head_unlink_2`)

60 bytes, `0x60f190..0x60f1cb`, `56 8bf1 e818fbffff` at the head and the same
60 bytes as `FUN_0060ec40` (`stpl_list_head_unlink`) past it:

```
0060f190  PUSH ESI
0060f191  MOV ESI,ECX                  ; the header
0060f193  CALL 0x0060ecb0              ; the second unlink_all
0060f198  LEA EAX,[ESI + 0x4]          ; the header's pair
0060f19b  MOV ESI,[EAX]                ; the head
0060f19d  TEST ESI,ESI
0060f19f  JZ 0x0060f1ca                ; an empty pair
0060f1a1  MOV EDX,[EAX + 0x4]          ; the pair's second word
0060f1a4  TEST EDX,EDX
0060f1a6  JGE 0x0060f1ac               ; signed-positive: an offset
0060f1a8  NOT EDX                      ; negative: the complement
0060f1aa  JMP 0x0060f1b3
0060f1ac  MOV ECX,EAX
0060f1ae  SUB ECX,[ESI + 0x4]          ; the pair less the head's link
0060f1b1  ADD EDX,ECX
0060f1b3  MOV dword ptr [EDX],ESI      ; the head at that address
0060f1b5  MOV ECX,[EAX]                ; the head again
0060f1b7  MOV EDX,[EAX + 0x4]
0060f1ba  MOV dword ptr [ECX + 0x4],EDX
0060f1bd  MOV dword ptr [EAX],0x0
0060f1c3  MOV dword ptr [EAX + 0x4],0x0
0060f1ca  POP ESI
0060f1cb  RET
```

The helper here is `FUN_0060ecb0`, which has no names.tsv row;
[chat-ignorelist.md](chat-ignorelist.md) line 293 places it with `FUN_0060edb0`
and its copy `FUN_0060eef0` as the call that unlinks each node behind
`FUN_0060ef30`. `XrefsTo 0x60f190` on 2026-12-10 lists the `CALL` at `0x6ca356`
in `Unwind@006ca350`, a synthetic unwind entry rather than a caller; any other
reachability is untraced.

The oracle is `tools/emu/stpl_list_head_unlink_2.py`, which carries the same
28 mutants and the same observables as the `FUN_0060ec40` one:

```
cd tools/emu
.venv/bin/python stpl_list_head_unlink_2.py --exe /path/to/game.exe --count 300 --mutation-check
.venv/bin/python stpl_list_head_unlink_2.py --exe /path/to/game.exe --count 1 --mutation-check
```

## `FUN_0060f2c0` (`stpl_list_head_unlink_3`)

60 bytes, `0x60f2c0..0x60f2fb`, `56 8bf1 e858f5ffff` at the head. These are the
same 60 bytes as `FUN_0060ec40` (`stpl_list_head_unlink`) except for the
displacement of that `CALL`, which differs only because the call site sits
elsewhere: both target `0x60e820`.

```
0060f2c0  PUSH ESI
0060f2c1  MOV ESI,ECX                  ; the header
0060f2c3  CALL 0x0060e820              ; stpl_list_unlink_all
0060f2c8  LEA EAX,[ESI + 0x4]          ; the header's pair
0060f2cb  MOV ESI,[EAX]                ; the head
0060f2cd  TEST ESI,ESI
0060f2cf  JZ 0x0060f2fa                ; an empty pair
0060f2d1  MOV EDX,[EAX + 0x4]          ; the pair's second word
0060f2d4  TEST EDX,EDX
0060f2d6  JGE 0x0060f2dc               ; signed-positive: an offset
0060f2d8  NOT EDX                      ; negative: the complement
0060f2da  JMP 0x0060f2e3
0060f2dc  MOV ECX,EAX
0060f2de  SUB ECX,[ESI + 0x4]          ; the pair less the head's link
0060f2e1  ADD EDX,ECX
0060f2e3  MOV dword ptr [EDX],ESI      ; the head at that address
0060f2e5  MOV ECX,[EAX]                ; the head again
0060f2e7  MOV EDX,[EAX + 0x4]
0060f2ea  MOV dword ptr [ECX + 0x4],EDX
0060f2ed  MOV dword ptr [EAX],0x0
0060f2f3  MOV dword ptr [EAX + 0x4],0x0
0060f2fa  POP ESI
0060f2fb  RET
```

`XrefsTo 0x60f2c0` on 2026-12-10 lists no reference, call or data; whether
anything reaches this copy is untraced.

The oracle is `tools/emu/stpl_list_head_unlink_3.py`, which carries the same
28 mutants and the same observables as the `FUN_0060ec40` one:

```
cd tools/emu
.venv/bin/python stpl_list_head_unlink_3.py --exe /path/to/game.exe --count 300 --mutation-check
.venv/bin/python stpl_list_head_unlink_3.py --exe /path/to/game.exe --count 1 --mutation-check
```
