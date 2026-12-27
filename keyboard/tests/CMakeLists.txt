# SPDX-License-Identifier: GPL-3.0-only
# Tests of the parts that need no screen:
#   cmake -S keyboard/tests -B build && cmake --build build && ctest --test-dir build --output-on-failure
cmake_minimum_required(VERSION 3.16)
project(legion-touch-tests)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 REQUIRED COMPONENTS Core Test)
enable_testing()

function(add_unit_test name source)
    add_executable(${name} ${name}.cpp ../src/${source}.cpp ../src/${source}.h)
    target_include_directories(${name} PRIVATE ../src)
    target_link_libraries(${name} PRIVATE Qt6::Core Qt6::Test)
    target_compile_definitions(${name} PRIVATE KEYBOARD_DIR="${CMAKE_CURRENT_SOURCE_DIR}/.." QT_NO_CAST_FROM_ASCII)
    target_compile_options(${name} PRIVATE -Wall -Wextra)
    add_test(NAME ${name} COMMAND ${name})
endfunction()

add_unit_test(gamestest games)
add_unit_test(typingtest typing)
add_unit_test(physicalkeyboardtest physicalkeyboard)
