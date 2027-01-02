#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0053b220 (send 1-byte 0xb0 system packet) and FUN_0052cc10 in game.exe 1.14d.

# gaps-runs: 0052cc10 0053b220

FUN_0053b220 (26 bytes; ECX = client_id, RET 0):
  Writes 0xb0 to a 1-byte stack buffer and calls FUN_0052b330(0, client_id,
  &byte_b0, 1) (RET 0x10), returning FUN_0052b330's answer in EAX.

FUN_0052cc10 (16 bytes; ECX = client_id, RET 0):
  Calls FUN_0053b220(ECX = client_id) to send the 1-byte 0xb0 packet, then
  calls FUN_0052b570(client_id) (qserver_socket_close, RET 4), which invokes
  FUN_006c06b0(DAT_00882d08, client_id, 0x6e0474, 0x1d4).

--mutation-check injects seven bytecode defects into stock game.exe memory
and confirms the oracle catches each one.
"""
import argparse
import hashlib
import sys
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

FN_SEND_RAW = 0x52B330
FN_FLUSH_AND_CLOSE = 0x52CC10
FN_SEND_B0 = 0x53B220
FN_QS_DISCONNECT = 0x6C06B0

STR_SERVER_CPP = 0x6E0474
DAT_QSERVER_HANDLE = 0x882D08

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("wrong_opcode_byte", 0x53B22D, b"\xc6\x45\xff\xb0", b"\xc6\x45\xff\xaf"),
    ("wrong_length", 0x53B224, b"\x6a\x01", b"\x6a\x02"),
    ("wrong_arg0_nonzero", 0x53B22B, b"\x6a\x00", b"\x6a\x01"),
    ("wrong_client_id_arg", 0x53B22A, b"\x51", b"\x50"),
    ("skip_b0_flush_in_cc10", 0x52CC13, b"\xe8\x08\xe6\x00\x00", b"\x90" * 5),
    ("skip_close_in_cc10", 0x52CC18, b"\x56\xe8\x52\xe9\xff\xff", b"\x90" * 6),
    ("ret_stack_mismatch", 0x53B239, b"\xc3\xcc\xcc", b"\xc2\x04\x00"),
)


def executable(args):
    path = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    return path


def apply_patch(engine, patch):
    if patch is None:
        return
    addr, orig, mutated = patch
    actual = bytes(engine.mu.mem_read(addr, len(orig)))
    if actual != orig:
        raise RuntimeError(f"patch mismatch at {addr:#x}: {actual.hex()} != {orig.hex()}")
    engine.mu.mem_write(addr, mutated)


def call_checked(engine, addr, *args, ecx=0, edx=0):
    ret = engine.call(addr, *args, ecx=ecx, edx=edx, require_return=True)
    sp = engine.mu.reg_read(uc.UC_X86_REG_ESP)
    assert sp == BASE_SP, f"ESP mismatch after {addr:#x}: {sp:#x} != {BASE_SP:#x}"
    return ret


def run_cases(path, patch=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)

    state = {"send_ret": 1, "disc_ret": 0x42}
    log = []

    def on_send(cur):
        buf_ptr = cur.arg(2)
        length = cur.arg(3)
        payload = bytes(cur.mu.mem_read(buf_ptr, min(length, 16)))
        log.append(("send", cur.arg(0), cur.arg(1), payload, length))
        return state["send_ret"]

    engine.hook(FN_SEND_RAW, on_send, 4)
    engine.hook(
        FN_QS_DISCONNECT,
        lambda cur: log.append((
            "qs_disconnect",
            cur.arg(0),
            cur.arg(1),
            cur.arg(2),
            cur.arg(3),
        )) or state["disc_ret"],
        4,
    )

    cases = 0

    # 1..3. Direct FUN_0053b220 across representative client ids and return values.
    for client_id, send_ret in ((0, 0), (17, 1), (0xFFFFFFFF, 0x1337)):
        log.clear()
        state["send_ret"] = send_ret
        got = call_checked(engine, FN_SEND_B0, ecx=client_id)
        assert got == send_ret
        assert log == [("send", 0, client_id, b"\xb0", 1)]
        cases += 1

    # 4..5. FUN_0052cc10 runs real FUN_0053b220 then real FUN_0052b570 -> qs_disconnect.
    for handle, client_id, disc_ret in ((0x12007000, 9, 0x55), (0, 0xABCDEF01, 0)):
        log.clear()
        engine.w32(DAT_QSERVER_HANDLE, handle)
        state["send_ret"] = 1
        state["disc_ret"] = disc_ret
        got = call_checked(engine, FN_FLUSH_AND_CLOSE, ecx=client_id)
        assert got == disc_ret
        assert log == [
            ("send", 0, client_id, b"\xb0", 1),
            ("qs_disconnect", handle, client_id, STR_SERVER_CPP, 0x1D4),
        ]
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases across FUN_0053b220 and FUN_0052cc10")

    if args.mutation_check:
        for name, addr, orig, mutated in MUTATIONS:
            try:
                run_cases(path, patch=(addr, orig, mutated))
            except AssertionError:
                print(f"mutation {name}: caught as required")
            except (RuntimeError, SystemExit) as err:
                print(f"mutation {name}: emulator fault ({err})", file=sys.stderr)
                raise SystemExit(1) from err
            else:
                raise SystemExit(f"mutation {name} was not caught")
        print(f"ok: all {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()
