# The pair copy behind two pointers, `FUN_00572540`

One-line summary: store the source's first word at the block behind two pointer levels and its second word four bytes higher.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x572540 0x57254f`, `XrefsTo 0x572540` (two references) plus local disassemblies of
both call sites. The oracle is `tools/emu/copy_pair_via_indirection.py`; it runs game.exe's
own code:

```sh
cd tools/emu && .venv/bin/python copy_pair_via_indirection.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00572540` | `copy_pair_via_indirection` | Fifteen bytes: `mov eax,[ecx]`, `mov ecx,[edx]`, `mov eax,[eax]`, `mov [eax],ecx`, `mov edx,[edx+4]`, `mov [eax+4],edx`, `ret`. The context slot holds a pointer whose own first word is the destination; the source's two dwords land there four bytes apart | no counterpart: d2d copies the flags through its own save layer (not ported) |

## Disassembly

```
00572540  mov eax,[ecx]            ; one slot holds a pointer ...
00572542  mov ecx,[edx]            ; ... and the source's first word becomes ECX
00572544  mov eax,[eax]            ; ... whose own first word is the copy destination
00572546  mov [eax],ecx            ; the source's first word lands there ...
00572548  mov edx,[edx+4]          ; ... along with its second word,
0057254b  mov [eax+4],edx          ; four bytes higher in the same block
0057254e  ret
```

Both arguments arrive in registers: ECX is a context slot, EDX a source block; nothing on the
stack is touched and the RET is plain.

## The call sites

Two sites call it (XrefsTo, 2026-12-22), both flag-copy loops over three difficulty levels,
each pair followed immediately by its sibling getter FUN_00572550:

```
00532d52  MOV ECX,dword ptr [EAX + ESI*0x1] ; oldsave_npc_flags walks player data ...
00532d55  CALL 0x00572540                   ; ... one difficulty's pair through two pointers
0056a4b5  CALL 0x00572540                   ; d2s_load_npc_flags reads the same pairs from a save blob
```

The caller names in names.tsv (oldsave_npc_flags, d2s_load_npc_flags) document both loops;
the 8-byte sets are quest and difficulty flag pairs.

## The oracle

`tools/emu/copy_pair_via_indirection.py` checks that the stock bytes of the copy are what the
item claims, then reuses one emulator across cases: each case lays out a context slot whose
pointer leads to an intermediate block whose first word is the target, a source block with a
chosen word pair and a no-zero-byte target. The model predicts the eight bytes that land in the
target and each other word of the three blocks, EAX (the destination address), each handed-back
register — ECX ends holding the source's first word because the copy itself loaded it — and the
final ESP after the plain RET.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x572540 0x57254f /tmp/d.txt
```