# FUN_0059aec0 — `aside_mode_two`

Fastcall, no frame, no stack argument: ECX is the client object and the answer is a
dword, 0 or 1. The body is 33 bytes (0x59aec0..0x59aee0) and does one lookup.
XrefsTo on `0x59aec0` on 2026-12-14 returns a single call site, `0x5e76b6` in the
palace guard's think `FUN_005e7590`; town-npcs.md:325 already reads the word this
function compares as the guard's second aside threshold, and `tools/emu/jarjar.py`
hooks the function as the guard's "stood aside" flag.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x59aec0..0x59aec5 | `MOV EDX,0xb` / `CALL FUN_00543640` | the record of kind 0xb out of the client in ECX. `FUN_00543640` reads `[ECX+0x10f4]`, takes that head's `+0` as the first node and walks `+0xf4` links until a node whose `+0` equals EDX; a negative EDX would assert, and the constant here is 0xb |
| 0x59aeca..0x59aecc | `TEST EAX,EAX` / `JZ 0x0059aede` | no record of that kind answers 0 |
| 0x59aece..0x59aed6 | `MOV EAX,[EAX+0x18]` / `CMP word ptr [EAX+0x40],0x2` / `JNZ 0x0059aede` | the record's data block, and its mode word against 2 |
| 0x59aed8..0x59aee0 | `MOV EAX,0x1` / `RET` / `XOR EAX,EAX` / `RET` | the two answers |

The caller keeps the result in EAX and, when it is 1, takes the words at `[EBX+0xc]`
and `[EBX+0x10]`, drops 3 off the second and asks `FUN_005dc5c0` about that spot
(`0x5e76bf`..`0x5e76cb`): the branch town-npcs.md:325 calls "over 2 once data+0x40 is 2".

```sh
cd tools/emu
.venv/bin/python aside_mode_two.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059aec0` | `aside_mode_two` | Fastcall (ECX the client object): 1 when `FUN_00543640` finds the record of kind 0xb, its data pointer at `+0x18` holds a block whose word at `+0x40` is 2, and 0 for a missing record or any other mode. The only caller is the palace guard's think `FUN_005e7590` at `0x5e76b6`. No counterpart found in the tree |