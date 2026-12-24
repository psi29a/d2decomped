#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052ae00: Send bytes over TCP socket [0x730ae0] with error disconnect handling.

    cd tools/emu && .venv/bin/python tcp_socket_send.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052ae00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052AE00
G_SOCK = 0x00730AE0
G_CS = 0x00882CE8
G_CONNECTED = 0x00882D04
FN_SEND = 0x006B017A
FN_WSA_ERR = 0x006B0168
FN_IS_RETRY = 0x0052B7E0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_send_flags",
    "treat_zero_as_socket_error",
    "return_minus_one_on_error",
    "clear_flag_when_retryable",
    "skip_clear_flag_on_fatal",
    "skip_leave_cs",
)


def fixed_cases():
    return [
        (0x100, 0x2000, 16, 16, 0, 0),
        (0x100, 0x2000, 16, 0, 0, 0),
        (0x100, 0x2000, 16, 0xFFFFFFFF, 10035, 1),
        (0x100, 0x2000, 16, 0xFFFFFFFF, 10054, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.randint(1, 0xFFFF),
            rng.getrandbits(32),
            rng.randint(1, 1024),
            rng.choice((0, 8, 64, 0xFFFFFFFF, 0xFFFFFFFF)),
            rng.choice((10035, 10054, 10053)),
            rng.choice((0, 1)),
        )
        for _ in range(count)
    ]


def model(sock, buf, length, send_ret, wsa_err, is_retry, defect=None):
    flags = 1 if defect == "wrong_send_flags" else 0
    events = [("send", sock, buf, length, flags)]
    is_err = (send_ret in (0, 0xFFFFFFFF)) if defect == "treat_zero_as_socket_error" else (send_ret == 0xFFFFFFFF)
    if not is_err:
        return (send_ret, 1, tuple(events))
    events.append(("wsa_err",))
    events.append(("is_retry", wsa_err))
    conn = 1
    do_clear = (is_retry != 0) if defect == "clear_flag_when_retryable" else (is_retry == 0)
    if do_clear:
        events.append(("enter_cs", G_CS))
        if defect != "skip_clear_flag_on_fatal":
            conn = 0
        if defect != "skip_leave_cs":
            events.append(("leave_cs", G_CS))
    ret = 0xFFFFFFFF if defect == "return_minus_one_on_error" else 0
    return (ret, conn, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52AE00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "send_ret": 0, "wsa_err": 0, "is_retry": 0}

    def on_send(e):
        state["events"].append(("send", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["send_ret"]

    def on_wsa_err(e):
        state["events"].append(("wsa_err",))
        return state["wsa_err"]

    def on_is_retry(e):
        state["events"].append(("is_retry", e.mu.reg_read(UC_X86_REG_EAX)))
        return state["is_retry"]

    def on_enter_cs(e):
        state["events"].append(("enter_cs", e.arg(0)))
        return 0

    def on_leave_cs(e):
        state["events"].append(("leave_cs", e.arg(0)))
        return 0

    machine.hook(FN_SEND, on_send, 4)
    machine.hook(FN_WSA_ERR, on_wsa_err, 0)
    machine.hook(FN_IS_RETRY, on_is_retry, 0)
    machine.slots[machine.r32(IAT_ENTER_CS)] = ("EnterCriticalSection", lambda e: (on_enter_cs(e), 1))
    machine.slots[machine.r32(IAT_LEAVE_CS)] = ("LeaveCriticalSection", lambda e: (on_leave_cs(e), 1))

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for sock, buf, length, send_ret, wsa_err, is_retry in cases:
        state["events"] = []
        state["send_ret"] = send_ret
        state["wsa_err"] = wsa_err
        state["is_retry"] = is_retry
        machine.w32(G_SOCK, sock)
        machine.w32(G_CONNECTED, 1)
        ret = machine.call(FUNC, ecx=buf, regs={"eax": length}, limit=CALL_LIMIT) & 0xFFFFFFFF
        act = (ret, machine.r32(G_CONNECTED), tuple(state["events"]))
        actuals.append(act)
        exp = model(sock, buf, length, send_ret, wsa_err, is_retry)
        assert act == exp, f"mismatch {(sock, length, send_ret, is_retry)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
