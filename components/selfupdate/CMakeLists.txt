# SPDX-License-Identifier: GPL-3.0-or-later
# The launcher's own update without the network or Qt: the release asset for
# this build, its SHA-256, the swap into the install folder.
# docs/design/self-update.md.
add_library(selfupdate STATIC selfupdate.cpp)
target_include_directories(selfupdate PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(selfupdate PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
