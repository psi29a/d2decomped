# The screen-loop clear, `FUN_004f9190`

One-line summary: zeroes `DAT_0072ddd4`, the dword the screen loop uses as its live handle,
and answers 1.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x4f9190 0x4f91a8`, `XrefsTo 0x4f9190` (thirty-seven call sites in twelve caller
functions) and `XrefsTo 0x72ddd4` (five references). The oracle is
`tools/emu/clear_72ddd4_answer_one.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python clear_72ddd4_answer_one.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_004f9190` | `clear_72ddd4_answer_one` | Sixteen bytes: `mov dword ptr [0x72ddd4],0`, `mov eax,1`, `ret`. No argument of its own; the answer is a fixed 1 | no counterpart (the frontend loop-end step) |

## Disassembly

```
004f9190  mov dword ptr [0x72ddd4],0 ; the screen-loop handle clears ...
004f919a  mov eax,1                  ; ... and the call answers 1
004f919f  ret
```

Stock bytes: `c7 05 d4 dd 72 00 00 00 00 00 b8 01 00 00 00 c3` (read from the image on
2026-12-22).

## The global it writes

XrefsTo on `DAT_0072ddd4` lists this single write plus four accesses inside `FUN_004fa590`,
the Storm screen pump (`Disasm 0x4fa590 0x4fa6b0`, 2026-12-22): a null check at `0x4fa5a7`
(`CMP dword ptr [0x72ddd4],EDI` with EDI zeroed), a store of a call result into it at
`0x4fa5de`, a retest at `0x4fa67a` that loops back while it stays nonzero, and a set-to-1
write at `0x4fa699` on the exit path. The pump holds the dword live for the duration of its
loop; clearing it from outside is how the callers end that loop.

## The call sites

Twelve caller functions reach it (XrefsTo, 2026-12-22). The five named callers use the call
as an "end this step" trigger:

- `bnet_poll` (`FUN_00441500`) runs it on its state-2 accept path after `set_7d5594(0)`, and
  the poll answers 1 from there (bn-poll.md).
- `mainmenu_bnet_poll` (`FUN_00431c90`) calls it on packet tags `0xaf` and `0xb0` of the
  0x200-byte menu poll and whenever the connect-status flags are set (mainmenu-bnet-poll.md).
- `frontend_char_enter` (`FUN_00434a00`) tail calls it from its state-0/2 config dance
  (names.tsv, frontend-menu-table.md: the EXIT DIABLO II button handler at `0x431c30` also
  ends with this call).
- `frontend_bnet_poll_a` / `_b` (`FUN_0043b8e0` / `FUN_0043b940`) use it as the flush step
  after each vtable poll (frontend-bnet-poll-a.md, frontend-bnet-poll-b.md).

The seven unnamed callers are screen-loop steps and their dispatchers: `FUN_00435e10`,
`FUN_004365b0` (three sites), `FUN_00437620`, `FUN_0043f590`, `FUN_0043fe40`, `FUN_0043ffa0`
and `FUN_00443840`. The two chat-dialog steps that call it are documented in chatdlg.md: a
nonzero interface answer, or `DAT_0077ada4` set, ends the loop through this call. The MCP
document (mcp-connect.md) describes the same shape for its screen steps: "ends its loop
(`FUN_004f9190`) once the flag is set, the realm connection is down or the screen is
cancelled".

## The oracle

`tools/emu/clear_72ddd4_answer_one.py` checks that the stock bytes of the function are what
the item claims, then reuses one emulator across cases with no hook: there is no callee to
stand in for. Each case reseeds `DAT_0072ddd4` with a pattern — including nonzero low and
high bytes so a byte-only store differs from the real dword write, plus zero and 0x5A5A1234
seeds — hands it caller-shaped register presets and checks that the dword ends at 0 whatever
it held, that EAX comes back as 1, that each other register survives the plain RET and that
the final ESP sits one word above entry.

Fifteen planted model bugs (a store that keeps its seed or takes one or only a byte, an EAX
that is zeroed, answered from the old global or set to two, dropped registers per name plus
EBP reset and an ESP cleaned by an extra word) are each caught.