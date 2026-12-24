# SOURCE: Certificate verification cleanup funclet (`FUN_00517df5`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00517df5` (58 bytes; cited in
`docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00517df5` | `cert_verify_cleanup_funclet` | 58 bytes (`0x00517df5..0x00517e2e`), frame-based cleanup funclet (`EBP` caller frame, `EBX` sentinel, bare `RET`) calling four Win32 IAT slots (`0x006cc37c`, `0x006cc058`, `0x006cc068`, `0x006cc06c` — `LocalFree`, `CertFreeCertificateContext`, `CertCloseStore`, `CryptMsgClose`). In order, compares `[ebp-0x2c]`, `[ebp-0x28]`, `[ebp-0x30]`, and `[ebp-0x24]` against `EBX`; for each non-equal slot calls its IAT release function (`[ebp-0x30]` passes `EBX` as second flags argument). Verified by `tools/emu/cert_verify_cleanup_funclet.py --mutation-check` | not ported |

## `FUN_00517df5` (`cert_verify_cleanup_funclet`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00517df5..0x00517e02` | if `[ebp-0x2c] != ebx`: `call [0x6cc37c]([ebp-0x2c])` | release first frame handle |
| `0x00517e03..0x00517e10` | if `[ebp-0x28] != ebx`: `call [0x6cc058]([ebp-0x28])` | release second frame handle |
| `0x00517e11..0x00517e1f` | if `[ebp-0x30] != ebx`: `call [0x6cc068]([ebp-0x30], ebx)` | close cert store with flags `EBX` |
| `0x00517e20..0x00517e2e` | if `[ebp-0x24] != ebx`: `call [0x6cc06c]([ebp-0x24])`; `ret` | release fourth frame handle |

## Verification

```sh
cd tools/emu
.venv/bin/python cert_verify_cleanup_funclet.py --exe /path/to/game.exe --mutation-check
```
