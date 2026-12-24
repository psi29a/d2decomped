# FUN_0059d7e0 — `seven_tombs_state_one`

Fastcall, no frame, no stack argument: ECX is the client object and the answer is
a byte, 0 or 1. The body is 32 bytes (`0x59d7e0..0x59d800`) and does one record
lookup. `XrefsTo 0x59d7e0` on 2026-12-18 returns a single call site, `0059f614`
inside `jerhyn_npc_ai_logic` (`FUN_0059f580`), which sets its data block's `+0x12`
byte on a nonzero answer and then requires `+0x12` to read 1
(jerhyn-npc-ai-logic.md, the "latch" row). quests-act2.md:543 names this
predicate `Q14_IsSevenTombsAtState1` next to its sibling
`Q14_IsSevenTombsNotStarted` (`FUN_0059d7c0`).

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x59d7e0..0x59d7e5 | `MOV EDX,0xd` / `CALL FUN_00543640` | the record of kind 0xd out of the client in ECX. `FUN_00543640` reads `[ECX+0x10f4]`, takes that head's `+0` as the first node and walks `+0xf4` links until a node whose `+0` equals EDX; a negative EDX would assert (line 0x77), and the constant here is 0xd |
| 0x59d7ea..0x59d7ec | `TEST EAX,EAX` / `JZ 0x0059d7fd` | no record of that kind answers 0 |
| 0x59d7ee..0x59d7f2 | `CMP byte ptr [EAX+0x9],0x0` / `JZ 0x0059d7fd` | the record's intro byte has to be set |
| 0x59d7f4..0x59d7f8 | `CMP byte ptr [EAX+0xc],0x1` / `JNZ 0x0059d7fd` | the state byte at `+0xc` has to read exactly 1 |
| 0x59d7fa..0x59d800 | `MOV AL,0x1` / `RET` / `XOR AL,AL` / `RET` | the two answers; both write AL only, so the record pointer stays in the upper bits of EAX |

The sibling's shape fixes the width: `FUN_0059d7c0` compares the same byte with
`CMP byte ptr [EAX+0xc],0x2` and `JNC`, answering 1 below 2. A record whose
`+0xc` word holds `0x100` therefore reads state 0 here and "not started" there;
a word compare would answer 0 for `0x101` and `0xFF01`, where the byte compare
answers 1, which the oracle's fixed cases pin.

The caller reads the answer as a latch on the Jerhyn data block: at `0x59f614`
the call is followed by `TEST AL,AL`, a store of 1 into `[ESI+0x12]` when it is
set, and a further `CMP byte ptr [ESI+0x12],0x1` that leaves the function when
the byte is not 1. Nothing else in the function writes state.

```sh
cd tools/emu
.venv/bin/python seven_tombs_state_one.py --exe /path/to/game.exe --mutation-check
```

## The oracle

`tools/emu/seven_tombs_state_one.py` builds the record chain in memory and runs
the function natively with no hook: a client object whose `+0x10f4` points at a
head, and a chain of nodes carrying their kind, the intro byte, the state word
and a successor link. Each node also carries a data block at `+0x18` whose intro
byte is set and whose state byte is 1, so reading the data instead of the record
answers 1 and shows up as a different answer. The three diagnostic callees of
the lookup's assert arm are hooked and a case that reaches them fails; EDX is
the constant 0xd, so that arm is out of reach from here.

The check compares the low byte of EAX against a model that reads the same
memory, and checks the stack is clean after the return. 18 fixed cases plus
random ones; the 12 mutants (the intro gate, the state bound in both directions,
a missing record answering 1, the state read as a word or a dword, either byte
of the word answering 1, both field offsets moved up one byte, the data block
read as the record, a neighbouring kind and the record pointer returned) are
caught at the default count and at `--count 1`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059d7e0` | `seven_tombs_state_one` | Fastcall (ECX the client object): 1 when `FUN_00543640` finds the record of kind 0xd, its intro byte at `+9` is set and its state byte at `+0xc` reads 1, and 0 for a missing record, a clear intro byte or any other state. The only caller is `jerhyn_npc_ai_logic` at `0x59f614`, which latches its data block's `+0x12` on the answer. No counterpart found in the tree |