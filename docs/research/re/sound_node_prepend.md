# FUN_00516950 — `sound_node_prepend`

Fastcall: ECX a list head slot, EDX the node data, plain `RET`. Measured 2026-12-14
over `0x516950..0x51697f`: it allocates an 8-byte node, fills it and links it in front
of the list. collision.md:2567 describes the list this serves — the unit's own list of
playing sounds at unit `+0x78`, "a linked list, next pointer at node `+4`, data at node
`+0`" — and structs.tsv:343 names that slot `sound_nodes`.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x516950..0x516967 | `PUSH ESI` / `PUSH EDI` / `PUSH 0x0` / `MOV EDI,EDX` / `MOV ESI,ECX` / `PUSH 0xd5` / `MOV EDX,0x6deb68` / `MOV ECX,0x8` / `CALL 0x0040b380` | the debug allocator (collision.md:4224: ECX the size, EDX the file, the line, 0) for 8 bytes; the file string at `0x6deb68` is `.\Src\D2SoundUtil.cpp` (`DumpBytes`, 2026-12-14) and the line is 0xd5 |
| 0x51696c..0x516972 | `XOR ECX,ECX` / `MOV dword ptr [EAX],ECX` / `MOV dword ptr [EAX + 0x4],ECX` | the node starts zeroed, both words are then overwritten below |
| 0x516973..0x51697d | `MOV ECX,[ESI]` / `MOV dword ptr [EAX],EDI` / `MOV dword ptr [EAX + 0x4],ECX` / `POP EDI` | the data at `+0`, the old head at `+4` — the order collision.md:2567 reads |
| 0x51697b..0x51697e | `MOV dword ptr [ESI],EAX` / `POP ESI` / `RET` | the head slot takes the new node, so it becomes the first node |

## The callers

| Caller | Call site |
|---|---|
| `sound_slot_alloc` (`FUN_004b93f0`, names.tsv) | `0x4b9424` |
| `FUN_004b9a00` | `0x4b9afa` |
| `FUN_004ba020` | `0x4ba1f7`, `0x4ba4de`, `0x4ba50f`, `0x4ba596` |
| `unit_sound_list_add` (`FUN_004ca8a0`, names.tsv) | `0x4ca8c6`, a tail jump after `ADD ECX,0x78` |
| `FUN_00515530` | `0x5155ad` |

## The oracle

`tools/emu/sound_node_prepend.py` hooks `FUN_0040b380` so the node comes from the
oracle and its four arguments are recorded. It checks the allocator arguments, the
head slot, the node's two words and that the old node stays put. The mutants
`size_wrong`, `file_wrong`, `line_wrong`, `fields_swapped`, `old_head_dropped`,
`head_not_updated` and `appended` are caught at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python sound_node_prepend.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516950` | `sound_node_prepend` | Fastcall (ECX a head slot, EDX the node data), plain `RET`: the debug allocator `FUN_0040b380` gives 8 bytes from `.\Src\D2SoundUtil.cpp` line 0xd5, the node takes the data at `+0` and the old head at `+4`, and the head slot takes the new node. Seven call sites in five functions, `sound_slot_alloc` and `unit_sound_list_add` among them. No counterpart found in the tree |