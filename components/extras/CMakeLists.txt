# SPDX-License-Identifier: GPL-3.0-or-later
# d2d's own on/off options, one list for d2d and the launcher. Header-only.
add_library(extras INTERFACE)
target_include_directories(extras INTERFACE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(extras INTERFACE userdir)
target_compile_features(extras INTERFACE cxx_std_${CMAKE_CXX_STANDARD})
d2d_check_headers(extras_headers LINK extras)
