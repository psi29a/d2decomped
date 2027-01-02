# Calc Compiler, Lexer, Push-Op, and VM Verification

End-to-end differential verification of `game.exe` 1.14d's calc subsystem
(4,201 bytes total) against `d2d::rules::compile_calc`, `d2d::rules::decode_calc`,
`d2d::rules::eval_calc`, and `d2d::rules::eval_item_calc` in
`components/rules/combat/skills.cpp`.

Oracle: `tools/emu/calc_compiler.py` (zero-MPQ, synthetic tables matching
`tests/test_calc_compiler.cpp`; frozen cases in `tests/calc_compiler_cases.inc`).

## Verified Functions (in address order)

| Address | Size | Role | Calling convention |
| --- | ---: | --- | --- |
| `0x006c0bc0` | 1,444 B | VM evaluator | `ret 0x18`: `(code, len, operand_cb, fn_table, fn_count, ctx)` -> `int` |
| `0x006c11c0` | 1,423 B | Lexer | `ret 0x10`: `(ctx, cursor, tok_out, val_out)`, `ECX=fn_lookup`, `EDX=name_lookup` -> `next_cursor` or `0` |
| `0x006c18a0` | 274 B | Shunting-yard `push_op` | `ret 0x14`: `(out_buf, out_size, incoming, fn_arity, ctx)`, `EAX=cursor`, `ESI=pending` -> `next_cursor` or `0` |
| `0x006c1ae0` | 1,060 B | Calc compiler | `ret 0x18`: `(text, out_buf, out_size, fn_lookup, fn_arity, name_lookup)` -> bytes written (incl. NUL) or `0` |

### Key Details Checked Against `game.exe`

- **VM (`0x006c0bc0`)**
  - Jump table at `0x6c1164` indexed by `opcode - 1` (`0x01..0x16`).
  - `0x00`, `0x02`, `0x03`, and `> 0x16` return top of stack (or `0` if empty). Falling off the end without a terminator returns `0`.
  - Operand encodings: `0x04` (`movzx byte`), `0x05` (`movsx word`), `0x06` (`dword`). Constant encodings: `0x07` (`movsx byte`), `0x08` (`movsx word`), `0x09` (`dword`).
  - `0x01` (`Call`): reads 1-byte function index `esi`. When `esi >= fn_count` (`0x6c0d0c..0x6c0d25`), pushes `0` **without popping** any operands. Otherwise dispatches by `fn_table[esi].arity` (`0..3`).
  - `0x13` (`Div`): zero divisor pushes `0`.
  - `0x14` (`Pow`): exponent `<= 0` returns `1`; `== 1` returns base; `> 1` multiplies `exponent - 1` times with 32-bit wrap.
  - `0x15` (`Neg`): 32-bit two's complement negate.
  - `0x16` (`Cond`): pops `if_false`, `if_true`, and `cond` (0 on underflow); selects `if_true` when `cond != 0`, else `if_false`.
- **Lexer (`0x006c11c0`)**
  - Calls CRT `_isspace` (`0x687006`), `_isdigit` (`0x686f0f`), `_isalpha` (`0x686da5`), and `_isalnum` (`0x6870fb`); hooked in the oracle to exact C-locale ASCII predicates so no MPQ locale file is required.
  - Skips whitespace and `"`.
  - Character dispatch table at `0x6c1798` / jump table at `0x6c1754`. Lone `=` or `!` (not followed by `=`) returns `0` (terminates expression).
  - Unquoted/quoted identifier lookup uses `name_lookup`: operand 4-byte keys are compared **case-sensitively** (`0x6bd130`, space-padded by `0x611760` / inline at `0x611b4c..0x611b99`); unknown operand names yield constant `0`, while unknown `.name` returns `0` (terminates expression).
  - In `0x6c11c0`, `'` reads `src[1]` before checking for `'` or NUL and `.` reads `src[1]` without checking NUL; the oracle double-NUL-pads input buffers so EOF read-ahead is deterministic.
- **Push-op (`0x006c18a0`)**
  - Stack precedence table at `0x6fc874` (`0x0a..0x0f`: `15`, `0x10..0x11`: `17`, `0x12..0x13`: `19`, `0x14`: `20`, `0x15`: `21`, `0x16`: `22`, `0x17` (`:`): not pushed and pops nothing).
  - Pending operator stack cap is `0x40` (64).
  - Calls `0x6c1820` for arity; fails (returns `0`, writes NUL at `out_buf[0]`) on operand underflow or overflow.
- **Compiler (`0x006c1ae0`)**
  - Token jump table at `0x6c1f0c` (`0x00..0x12`).
  - Pending cap `0x40` on `(` (`0x6c1b7a`), function calls (`0x6c1cd1`), and operators (`0x6c1942`).
  - Constant-folds via `0x6c0bc0` at `0x6c1eb8` when no operand or function token was seen (`[ebp - 0x15c] == 0`); `d2d` does not constant-fold because evaluation yields the same value. The test compares opcode-for-opcode in skill mode whenever the compiled bytecode contains an operand or call and no open-`(` mark (`0x02`).
  - Both skill mode (7 functions: `min max rand skill miss stat sklvl`) and item mode (4 functions: `min max rand stat`) are verified.

## Bugs Fixed

- **`components/rules/combat/skills.cpp` (`run_calc`):** On `Calc::Call`, `d2d` unconditionally popped 2 (or 3 for `kCalcSkillLevel`) values before checking whether the function id was valid. Stock `game.exe` (`0x6c0d0c..0x6c0d25`) pushes `0` without popping when `fn_id >= fn_count`. Caught by fuzz case `V[674]` (item mode, function id `0xff`) and fixed to check validity against the active mode's function set before popping.
- **`components/rules/combat/skills.cpp` (`decode_calc`):** In item mode (`fn_count = 4`, `0x74465c`), `decode_calc` only remapped raw function id `3` to `kCalcStat` (`5`), letting raw function id `5` alias `kCalcStat` instead of pushing `0` without popping. Fixed to map raw ids `>= 4` in item mode to `-1`.

## Verification

Commands and results (run on `2027-01-02`, re-checkable on a local 1.14d copy):

- `cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe inc 720 1 > ../../tests/calc_compiler_cases.inc`
- `./build/tests/test_calc_compiler` -> `OK: 720 cases, 0 differ`
- `cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe cases 2000 7 > /tmp/calc_live.txt && ../../build/tests/test_calc_compiler --cases /tmp/calc_live.txt` -> `OK: 2000 cases, 0 differ`
- `cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe --mutation-check` -> `mutants: 21/21 caught` (across `0x6c0bc0`, `0x6c11c0`, `0x6c18a0`/`0x6fc874`, and `0x6c1ae0`)
