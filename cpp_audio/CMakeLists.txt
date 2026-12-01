# =============================================================================
# CMakeLists.txt – Build thư viện audio_core (C++17) + module Python (pybind11)
#
# Cách dễ nhất: chạy script  powershell -ExecutionPolicy Bypass -File cpp_audio\build.ps1
# Thủ công (MSVC):
#   cmake -S cpp_audio -B cpp_audio/build-msvc -A x64 -DPython_EXECUTABLE=<python.exe của venv>
#   cmake --build cpp_audio/build-msvc --config Release
# Kết quả: file audio_core.cp3xx-win_amd64.pyd được chép vào ai_service/
# =============================================================================
cmake_minimum_required(VERSION 3.18)
project(audio_core VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

option(AUDIO_CORE_BUILD_PYTHON "Build module Python audio_core (can pybind11)" ON)
option(AUDIO_CORE_BUILD_TESTS "Build chuong trinh tu kiem tra C++ thuan" ON)

# --- Lõi tĩnh, không phụ thuộc Python ---------------------------------------
add_library(audio_core_lib STATIC
  src/features.cpp
  src/vad.cpp
  src/mfcc.cpp
)
target_include_directories(audio_core_lib PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
set_target_properties(audio_core_lib PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(MSVC)
  # /utf-8: đọc chú thích tiếng Việt đúng mã hóa
  target_compile_options(audio_core_lib PRIVATE /utf-8 /W3 /O2)
else()
  target_compile_options(audio_core_lib PRIVATE -Wall -Wextra -O2)
endif()

# --- Chương trình tự kiểm tra (C++ thuần) ------------------------------------
if(AUDIO_CORE_BUILD_TESTS)
  add_executable(audio_core_selftest tests/selftest.cpp)
  target_link_libraries(audio_core_selftest PRIVATE audio_core_lib)
  if(MSVC)
    target_compile_options(audio_core_selftest PRIVATE /utf-8)
  elseif(MINGW)
    target_link_options(audio_core_selftest PRIVATE -static)
  endif()
endif()

# --- Module Python ------------------------------------------------------------
if(AUDIO_CORE_BUILD_PYTHON)
  find_package(Python 3.10 COMPONENTS Interpreter Development.Module REQUIRED)

  # Lấy đường dẫn CMake của pybind11 đã cài bằng pip
  if(NOT pybind11_DIR)
    execute_process(
      COMMAND "${Python_EXECUTABLE}" -m pybind11 --cmakedir
      OUTPUT_VARIABLE _pybind11_dir
      OUTPUT_STRIP_TRAILING_WHITESPACE
      RESULT_VARIABLE _pybind11_res)
    if(NOT _pybind11_res EQUAL 0)
      message(FATAL_ERROR "pybind11 not found. Run: ${Python_EXECUTABLE} -m pip install pybind11")
    endif()
    set(pybind11_DIR "${_pybind11_dir}")
  endif()
  find_package(pybind11 CONFIG REQUIRED)

  pybind11_add_module(audio_core src/bindings.cpp)
  target_link_libraries(audio_core PRIVATE audio_core_lib)

  if(MSVC)
    target_compile_options(audio_core PRIVATE /utf-8)
  elseif(MINGW)
    # MinGW + Python bản python.org: cần các định nghĩa này; liên kết tĩnh runtime
    # để file .pyd không phụ thuộc DLL của MSYS2
    target_compile_definitions(audio_core PRIVATE MS_WIN64 _hypot=hypot)
    target_link_options(audio_core PRIVATE -static-libgcc -static-libstdc++ -static)
  endif()

  # Chép file .pyd sang ai_service/ để Python import được ngay
  add_custom_command(TARGET audio_core POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:audio_core> ${CMAKE_CURRENT_SOURCE_DIR}/../ai_service/
    COMMENT "Copy audio_core module to ai_service/")
endif()
