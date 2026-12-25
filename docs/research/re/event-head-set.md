# The null-guarded head setter, `FUN_00553970`

One-line summary: store EDX into the object's +0xdc word when the pointer is live; leave a null object alone.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x553970 0x55397f`, `XrefsTo 0x553970` (four references) plus a local disassembly of
one site. The oracle is `tools/emu/event_head_set.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python event_head_set.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00553970` | `event_head_set` | Eleven bytes: `test ecx,ecx`, `jz +6`, `mov dword ptr [ecx+0xdc],edx`, `ret`. A live pointer takes EDX as its +0xdc head link; a null pointer changes nothing and EAX rides through untouched | no counterpart: d2d has no event-list layer yet (not ported) |

## Disassembly

```
00553970  test ecx,ecx               ; a null object has no head to set ...
00553972  jz   0x0055397a            ; ... and leaves it alone entirely
00553974  mov  dword ptr [ecx+0xdc],edx   ; otherwise the +0xdc head link becomes EDX
0055397a  ret
```

A plain `ret`: no stack argument, no cleanup. The setter writes one dword; the rest of the block
is untouched, which is what the oracle checks by comparing the whole block against a no-zero-byte
pattern with only that word replaced.

## The call sites

`XrefsTo 0x553970` reports four references, and names.tsv already documents them:
event_node_release (FUN_00540cd0) uses the setter for a head's owner word,
list_head_drop_then_zero (FUN_00540f30) tail-calls it with 0 so +0xdc ends unset, and
owner_event_list_drop (FUN_00540ee0) zeroes +0xdc after dropping each node of a list. One site:

```
00540db2  MOV EDX,dword ptr [ESI + 0x24] ; the predecessor's link word becomes the new head ...
00540db5  MOV ECX,dword ptr [ESI + 0x8]  ; ... and its owner takes it as the setter's object
00540db8  CALL 0x00553970                ; event_node_release's null-safe head store
```

## The oracle

`tools/emu/event_head_set.py` checks that the stock bytes of the setter are what the item claims,
then reuses one emulator across cases: each case hands a no-zero-byte block in ECX (or nothing for
a null-pointer case), one preset value in each register and one word in EDX, and compares the
final EAX, the registers handed back, the whole block against the model and the final ESP. The
model is written from the eleven bytes and the inputs alone, including that a zero value still
changes the word from its pattern and that a null case reads no memory.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x553970 0x55397f /tmp/d.txt
```