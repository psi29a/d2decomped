#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the GPU renderer's shader for Vulkan, Direct3D 12 and Metal.

    tools/shaders.py [--shadercross PATH]

Run it after changing apps/d2d/render/shaders/world.comp; commit the
world_shader.hpp it writes. Building d2d doesn't need it. It needs glslc
(shaderc) and SDL's converter, built with its DXC option on:
https://github.com/libsdl-org/SDL_shadercross
"""
import argparse
import hashlib
import subprocess
import tempfile
from pathlib import Path

SHADERS = Path(__file__).resolve().parent.parent / "apps/d2d/render/shaders"
SOURCE, HEADER = SHADERS / "world.comp", SHADERS / "world_shader.hpp"


def as_array(name: str, code: bytes) -> str:
    lines = (",".join(str(byte) for byte in code[at : at + 40]) for at in range(0, len(code), 40))
    return f"alignas(4) inline constexpr std::uint8_t {name}[] = {{\n" + ",\n".join(lines) + "\n};\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shadercross", default="shadercross", help="SDL_shadercross' command line tool")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        spirv = Path(folder) / "world.spv"
        subprocess.run(["glslc", "-O", str(SOURCE), "-o", str(spirv)], check=True)
        code = {"SPIRV": spirv.read_bytes()}
        for wanted in ("DXIL", "MSL"):
            made = Path(folder) / wanted
            subprocess.run([options.shadercross, str(spirv), "-s", "SPIRV", "-t", "compute", "-d", wanted, "-o", str(made)],
                           check=True, stderr=subprocess.DEVNULL)
            code[wanted] = made.read_bytes()
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    HEADER.write_text(
        "// SPDX-License-Identifier: GPL-3.0-or-later\n"
        f"// Made by tools/shaders.py from world.comp (sha256 {digest}): don't edit.\n"
        "#pragma once\n\n#include <cstdint>\n\nnamespace d2d::client::world_shader {\n\n"
        + "\n".join(as_array(f"k{name.capitalize()}", code[name]) for name in ("SPIRV", "DXIL", "MSL"))
        + "\n}  // namespace d2d::client::world_shader\n"
    )
    print(f"{HEADER.name}: " + ", ".join(f"{name} {len(data)} bytes" for name, data in code.items()))


if __name__ == "__main__":
    main()
