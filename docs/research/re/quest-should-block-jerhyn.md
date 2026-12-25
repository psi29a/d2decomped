# The Jerhyn block boolean, `FUN_0059f570`

One-line summary: normalise `jerhyn_block_check`'s fastcall answer to a plain 0/1 — one only when its low byte is exactly 1.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x59f570 0x59f580`, `XrefsTo 0x59f570` (one reference) plus the call-site
disassembly. The oracle is `tools/emu/quest_should_block_jerhyn.py`; it runs game.exe's
own code:

```sh
cd tools/emu && .venv/bin/python quest_should_block_jerhyn.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0059f570` | `quest_should_block_jerhyn` | Fifteen bytes: `call 0x59f510`, then the `sub al,1 / neg al / sbb eax,eax / add eax,1` idiom and a plain `ret`. Returns 1 exactly when the low byte of `jerhyn_block_check`'s EAX is 1, else 0; the upper bytes of that answer do not matter | no counterpart: the C++ port has no quest gate for Jerhyn yet |

## Disassembly

```
0059f570  call 0x59f510            ; jerhyn_block_check, fastcall with ECX the quest context
0059f575  sub al,0x1               ; ... and compare its answer's low byte with 1
0059f577  neg al                   ; the carry of that comparison feeds the SBB
0059f579  sbb eax,eax              ; zero when the low byte was exactly 1, minus one otherwise
0059f57b  add eax,0x1              ; so the answer is 1 only for a low byte of 1
0059f57e  ret
```

No argument of its own: ECX arrives from the caller and passes straight through to
`jerhyn_block_check` (names.tsv: record kind 0xb over the quest context, plus the state
gates it reads). Nothing else on the stack is touched and the RET is plain. The MSVC idiom
leaves EAX as a boolean of the `(answer & 0xff) == 1` test; `sub al,1` sets ZF for that
match, `neg al` turns a non-matching low byte's wrap-around into CF=1 so the SBB yields
-1 and the following add brings it back to 0.

## The call site

One site calls it (XrefsTo, 2026-12-22), inside FUN_005e7130 — the town-NPC think that
town-npcs.md walks:

```
005e71a9  MOV ECX,EDI              ; the Jerhyn quest context ...
005e71ab  CALL 0x0059f570          ; ... through QUEST_ShouldBlockJerhyn (the game's symbol)
005e71b0  TEST EAX,EAX             ; a clear answer stands Jerhyn down,
005e71b4  JNZ 0x005e71c8           ; a set one runs QUEST_JerhynNpcAILogic (FUN_0059f580)
```

The zero-arm is `push 0x28; mov ecx,edi; call 0x5de080` — the NPC's next think in 40
frames — and town-npcs.md names this wrapper `QUEST_ShouldBlockJerhyn`, gating
`QUEST_JerhynNpcAILogic` for class 0xc9 (Jerhyn, A2Q4/A2Q7). The oracle therefore treats a
set answer as the AI-run signal and a clear one as the stand-down.

## The oracle

`tools/emu/quest_should_block_jerhyn.py` checks that the stock bytes of the wrapper are what
the item claims, then reuses one emulator across cases: `jerhyn_block_check` is hooked to
answer with a chosen 32-bit value while the wrapper runs natively over it. Each case hands
the wrapper a quest-context pointer in ECX plus caller-shaped register presets, and pairs
them with answers that sweep the low bytes around the equality point (0..3, 0xff), cross
the 0x100 boundary (`0x00010001`, `0x00010000`) and carry garbage high bytes; random cases
bias their low bytes onto the edges the same way. The model predicts the boolean in EAX,
each handed-back register — ECX keeps the context pointer because nothing between the call
and the RET touches it — and the final ESP after the plain RET.

Fifteen planted model bugs (the equality pinned to one or to none, a whole-word
equality test, off-by-one against 2, reading the second-lowest byte, a complemented arm,
the wrong arm's constant, a raw passthrough of EAX, register drops and an ESP cleaned by an
extra word) are each caught.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
  tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript Disasm 0x59f570 0x59f580 /tmp/d.txt
```

```sh
cd tools/emu && .venv/bin/python quest_should_block_jerhyn.py --exe ../../../deps/bin/game.exe --mutation-check   # ok, 15/15 caught
```