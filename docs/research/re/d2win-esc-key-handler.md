# D2Win: Escape key message handler (`FUN_004fa760`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fa760` (63 bytes; cited in
`docs/research/re/d2win-messages.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fa760` | `d2win_esc_key_handler` | 63 bytes (`0x004fa760..0x004fa79e`), `__stdcall int(msg)`, `RET 4`, three callees (`FUN_004f9bf0`, `FUN_00500ab0`, `FUN_00420290`). When `DAT_007d55d0` (the Esc button) is non-null and either the modal list `DAT_007d55d4` is empty or contains `DAT_007d55d0` along its `+0x3c` chain, writes `[msg] = DAT_007d55d0`, calls `FUN_00500ab0(ECX=msg)` and `FUN_00420290(msg)`; otherwise tail-jumps to the default key handler `FUN_004f9bf0(msg)`. Verified by `tools/emu/d2win_esc_key_handler.py --mutation-check` | replaced (SDL frontend) |

## `FUN_004fa760` (`d2win_esc_key_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fa760..0x004fa786` | `check [0x7d55d0], walk [0x7d55d4] (+0x3c), else jmp 0x4f9bf0` | fall back to default handler if Esc button absent or blocked by modal |
| `0x004fa787..0x004fa793` | `[msg]=ecx; FUN_00500ab0(ECX=msg)` | target Esc button and dispatch control action |
| `0x004fa794..0x004fa79e` | `FUN_00420290(msg); ret 4` | run post-dispatch handler and return its result |

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_esc_key_handler.py --exe /path/to/game.exe --mutation-check
```
