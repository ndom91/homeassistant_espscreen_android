# The screen firmware as ESPHome generated it for the host platform (tools/android/build.py), with its libraries.
# On Android this is libmain.so, which SDL's Java shell loads and starts through SDL_main (android_main.cpp).
# On a desktop (tools/android/build.py --host) it is a program of the same sources, to check them without a device.
cmake_minimum_required(VERSION 3.22)
project(tessera_screen C CXX)

if(NOT FIRMWARE_CMAKE)
  message(FATAL_ERROR "FIRMWARE_CMAKE is not set: run tools/android/build.py")
endif()
include(${FIRMWARE_CMAKE})

file(GLOB_RECURSE FIRMWARE_SOURCES CONFIGURE_DEPENDS ${FIRMWARE_SRC}/*.cpp ${FIRMWARE_SRC}/*.c)
set(LIBRARY_SOURCES)
set(LIBRARY_INCLUDES)
foreach(library ${FIRMWARE_LIBRARIES})
  # PlatformIO's layout of a library: its sources under src/, its main header in its root or in src/.
  file(GLOB_RECURSE sources CONFIGURE_DEPENDS ${library}/src/*.c ${library}/src/*.cpp)
  list(APPEND LIBRARY_SOURCES ${sources})
  list(APPEND LIBRARY_INCLUDES ${library} ${library}/src)
endforeach()

# PlatformIO gives a -std=gnu++ flag to C++ only; every other flag of the program goes to C and C++ alike.
set(FLAGS)
foreach(flag ${FIRMWARE_FLAGS})
  if(flag MATCHES "^-std=(gnu|c)\\+\\+" OR flag STREQUAL "-fno-exceptions")
    list(APPEND FLAGS "$<$<COMPILE_LANGUAGE:CXX>:${flag}>")
  else()
    list(APPEND FLAGS "${flag}")
  endif()
endforeach()

if(ANDROID)
  if(NOT SDL_DIR)
    message(FATAL_ERROR "SDL_DIR is not set: run tools/android/build.py")
  endif()
  set(SDL_SHARED ON CACHE BOOL "" FORCE)
  set(SDL_STATIC OFF CACHE BOOL "" FORCE)
  set(SDL_TEST OFF CACHE BOOL "" FORCE)
  add_subdirectory(${SDL_DIR} SDL2)
  add_library(main SHARED ${FIRMWARE_SOURCES} ${LIBRARY_SOURCES} android_main.cpp)
  set(TARGET main)
  # The host platform's own main() runs the firmware; SDL's shell calls SDL_main, which calls it under this name.
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/core.cpp PROPERTIES
                              COMPILE_DEFINITIONS "main=esphome_host_main")
  target_link_libraries(main PRIVATE SDL2 log android)
  target_compile_options(main PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include ${CMAKE_CURRENT_SOURCE_DIR}/android_compat.h>")
else()
  find_package(SDL2 REQUIRED CONFIG)
  add_executable(tessera_screen ${FIRMWARE_SOURCES} ${LIBRARY_SOURCES})
  set(TARGET tessera_screen)
  target_link_libraries(tessera_screen PRIVATE SDL2::SDL2)
endif()

target_include_directories(${TARGET} PRIVATE ${FIRMWARE_SRC} ${LIBRARY_INCLUDES})
target_compile_options(${TARGET} PRIVATE ${FLAGS})
