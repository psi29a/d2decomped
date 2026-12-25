# SPDX-License-Identifier: GPL-3.0-or-later
add_library(picture INTERFACE)
target_include_directories(picture INTERFACE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(picture INTERFACE cxx_std_${CMAKE_CXX_STANDARD})
