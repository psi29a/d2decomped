# FUN_0044b190 — `id_table_handler_dispatch`

The handler dispatch of the MCP poll path: buffer byte 0 is an id, and ids under
0x1a select a slot of the table at `0x70ed00`. ECX a buffer, EDX a count; no stack
word. Its only caller is `mcp_poll_dispatch` (XrefsTo 2026-12-17: 0x449ba9 in
FUN_00449b70), which passes a stack buffer and the low word of a received count
(read at the call site) and answers 1 whatever this returns.

## The disassembly (0x44b190..0x44b1bc)

| Address  | Instruction                       | Role                                              |
|----------|-----------------------------------|---------------------------------------------------|
| 0x44b190 | `xor eax,eax; test edx,edx`       | a null count answers 0 without reading anything   |
| 0x44b194 | `ja` over the body                | a non-zero count continues                        |
| 0x44b198 | `push ebx; mov bl,[ecx]`          | saves EBX, reads the id byte of the buffer        |
| 0x44b19d | `cmp bl,0x1a; jc`                 | an id of 26 or more answers 0                     |
| 0x44b1a7 | `movzx esi,bl; mov esi,[esi*4+0x70ed00]` | the handler slot for the id                |
| 0x44b1b0 | `test esi,esi; jz`                | a null slot answers 0                             |
| 0x44b1b2 | `call esi`                        | the handler runs; its answer comes back in EAX    |
| 0x44b1b4 | `pop esi; pop ebx; ret`           | restores, then answers with what came back        |

So EAX is the handler's answer or 0. The table holds 26 slots; mcp-connect.md:118
documents it as "the handler at `0x70ed00 + 4 * id` for an id (buffer[0]) under
0x1a". Slots past the bound are not read by this function — the bound stops
before the lookup.

## The oracle

`tools/emu/id_table_handler_dispatch.py` reads the real table out of the image at
run time, hooks each non-null in-bound handler with a per-case random answer and
compares which handler ran (id plus the untouched ECX/EDX), EAX, the restored
EBX/ESI against their incoming values, EDI, ESP, EIP at RET_MAGIC and the
sentinel-filled buffer. Five fixed cases pin the gated path, an id whose slot is
null, an id past the bound whose slot holds a pointer, the null count and a
second gated shape; random ids and counts fill out to `--count`.

```
cd tools/emu && .venv/bin/python id_table_handler_dispatch.py --exe /path/to/game.exe --mutation-check
```

The seven mutants (`null_edx_test_dropped`, `id_bound_dropped`,
`id_read_from_second_byte`, `handler_answer_not_propagated`,
`null_entry_answers_nonzero`, `ebx_restore_dropped`, `esi_restore_dropped`) are
each caught at the default count and at `--count 1` (run of 2026-12-17).