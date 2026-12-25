# The null-safe head getter, `FUN_00553980`

One-line summary: a live object answers with its +0xdc word; a null one answers zero.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x553980 0x55398e`, `XrefsTo 0x553980` (six references) plus the caller docs in
event-node-release.md, game-frontier.md and list-head-drop-then-zero.md. The oracle is
`tools/emu/event_head_get.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python event_head_get.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00553980` | `event_head_get` | Fourteen bytes: `test ecx,ecx`, `jnz +3`, `xor eax,eax`, `ret`, then `mov eax,[ecx+0xdc]`, `ret`. A live pointer answers with its +0xdc head link; a null one answers zero and touches nothing | no counterpart: d2d has no event-list layer yet (not ported) |

## Disassembly

```
00553980  test ecx,ecx               ; a null object has no head ...
00553982  jnz  0x00553987            ; ... but a live one does have one to read
00553984  xor eax,eax                ; the null arm answers zero ...
00553986  ret
00553987  mov eax,dword ptr [ecx+0xdc]   ; the live arm reads the +0xdc head link
0055398d  ret
```

The setter at 0x553970 (`event_head_set`, event-head-set.md) writes this very field, and its
names.tsv evidence names this getter as its reader.

## The call sites

Six sites call it (XrefsTo, 2026-12-22): event_node_new (FUN_00540df0),
list_head_drop_then_zero (FUN_00540f30), owner_event_list_drop (FUN_00540ee0),
unit_event_list_drop_by_type_and_arg (FUN_00540ea0), FUN_00540e60 and FUN_005415a0. The
caller names describe the use: list_head_drop_then_zero gates its forward on this getter's
answer being non-zero, and owner_event_list_drop reads the owner's head through it before
walking the nodes.

## The oracle

`tools/emu/event_head_get.py` checks that the stock bytes of the getter are what the item
claims, then reuses one emulator across cases: each case hands it a no-zero-byte block with a
chosen word at +0xdc — or nothing for a null case, covered by one run in four — plus one
preset value in each register including EBP and EDX. The model predicts the answer (the +0xdc
word or zero), each handed-back register with ECX keeping the pointer it was given, the whole
block untouched and the final ESP after the plain RET.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x553980 0x55398e /tmp/d.txt
```