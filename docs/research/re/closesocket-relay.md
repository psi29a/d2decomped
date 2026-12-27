# The closesocket relay, `FUN_0040d880`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x40d880 0x40d887`, its call target and `XrefsTo 0x40d880` (17 references) plus a local
disassembly of one call site, and a pefile pass over the import directory, on 2026-12-22. The
oracle is `tools/emu/closesocket_relay.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python closesocket_relay.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040d880` | `closesocket_relay` | Seven bytes: `push ecx`, `call 0x6b012c` — a thunk that is itself `JMP dword ptr [0x6cc5a4]`, the import slot pefile names `WS2_32.dll!closesocket` (imported by name, ordinal 3 in the table) — then `ret`. ECX becomes the one argument word under the import, which answers as a stdcall callee and cleans that word itself | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The seven bytes and the slot behind them

```
0040d880  push ecx                 ; 51 — the descriptor in ECX becomes one stack word
0040d881  call 0x006b012c          ; e8 a6 28 2a 00 — that thunk is:
006b012c  jmp dword ptr [0x6cc5a4] ; ff 25 a4 c5 6c 00 — through the import table
0040d886  ret                      ; c3 — after the import cleaned its argument word
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `closesocket`,
and a call reaching it without a handler makes the harness report
`emu: unstubbed import closesocket`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists 17 references spread over 10 distinct functions: 0x52a86e inside `FUN_0052a7e0`,
0x6c04c3 inside `d2d_qs_close_client`, five inside `d2d_bnftp_thread` (0x51f467, 0x51f654,
0x51f6cd, 0x51f725, 0x51f856), 0x6c01da inside `d2d_qs_shutdown`, 0x6c323c inside `d2d_qsnt_init`,
two inside `FUN_006c3b50` (0x6c3c32, 0x6c3c59), 0x6bc52a inside `FUN_006bc3a0`, 0x6bc33c inside
`FUN_006bc310`, 0x6c25f2 inside `d2d_qsnt_accept` and three inside `FUN_006c3470` (0x6c3920,
0x6c3961, 0x6c39ad). The one disassembled here is the close in `d2d_qs_close_client`:

```
006c04b9  MOV ECX,dword ptr [ESI + 0x10] ; a connection's descriptor field ...
006c04bc  MOV dword ptr [ESI + 0xc],0x1  ; ... its state word flips to closing ...
006c04c3  CALL 0x0040d880                ; the relay: closesocket(ECX) -> EAX holds the status
006c04c9  MOV dword ptr [EBP + -0x14],EAX ; kept on the frame for a later test
006c04cc  MOV dword ptr [ESI + 0x10],0xffffffff ; the descriptor field becomes -1 either way
```

The remaining sites close sockets the same way: load a descriptor into ECX, call through the
relay. Each site depends on the seven bytes moving ECX down as one argument word, reaching the
import through the thunk chain and giving the answer back in EAX with ESP where the relay's own
`ret` left it.

## The oracle

`tools/emu/closesocket_relay.py` checks that the stock bytes of the relay are what the item claims,
that its call target is the six-byte chain jump at 0x6b012c naming the 0x6cc5a4 slot, that the slot
resolves to `closesocket`, then calls the relay with a value preset in each of EAX through EDI plus
EBP — three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest drawn
from `--seed`. Half of the cases also hand over a caller buffer: a heap address whose twelve dwords
are filled with a pattern, passed both as ECX and as an extra stack word. A handler standing in for
the DLL function reports what it saw — the ESP offset against the entry ESP, the wrapper's return
address at that top of stack and the seven registers — then answers with a value of its own and
cleans the one argument word, as the stdcall callee does.

Each case compares that event, EAX, the six registers handed back, sixteen dwords of scratch under
the entry ESP (whose two lowest dwords hold the wrapper's return address and the pushed descriptor),
the words above the entry ESP, the buffer contents, the entry word and the final ESP against a
model written from the seven bytes alone. The buffer cases are what show the relay writing nothing
of its own beyond the push — whatever the caller left in its registers arrives for the import and
leaves by the same path, which at these sites is what keeps the stored status the real one.

The `--mutation-check` run plants 15 defects in the model, each of them caught: the call not made,
the import reached twice, a word popped before it, EAX cleared first, the entry word replaced by the
harness's word instead (`thunk_not_taken`, `import_called_twice`, `a_word_popped_first`,
`eax_cleared_before_the_jump`, `return_word_not_magic`), the answer lost or replaced by the
caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under the entry ESP or over
the caller's words, the buffer filled in, the entry word replaced and ESP left four words out
either way (`frame_written`, `words_above_zeroed`, `buffer_written`, `entry_word_replaced`,
`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that run caught 15 of 15 at the default count
of 300 and again at `--count 1`.

Re-check with:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x40d880 0x40d887 /tmp/d.txt
```
