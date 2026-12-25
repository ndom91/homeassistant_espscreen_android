# The screen firmware as ESPHome generated it for the host platform (tools/android/build.py), with its libraries.
# On Android this is libmain.so, which SDL's Java shell loads and starts through SDL_main (android_main.cpp).
# On a desktop (tools/android/build.py --host) it is a program of the same sources, to check them without a device.
cmake_minimum_required(VERSION 3.24)  # $<LINK_GROUP>
project(tessera_screen C CXX ASM)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

if(NOT FIRMWARE_CMAKE)
  message(FATAL_ERROR "FIRMWARE_CMAKE is not set: run tools/android/build.py")
endif()
include(${FIRMWARE_CMAKE})

# ESPHome's host build gives C (and its assembly) and C++ flags of their own (build.py writes them as it reads them).
set(FLAGS)
foreach(flag ${FIRMWARE_C_FLAGS})
  list(APPEND FLAGS "$<$<COMPILE_LANGUAGE:C,ASM>:${flag}>")
endforeach()
foreach(flag ${FIRMWARE_CXX_FLAGS})
  list(APPEND FLAGS "$<$<COMPILE_LANGUAGE:CXX>:${flag}>")
endforeach()

# As ESPHome's host build builds a library: the program's flags and its own, every library's include folders on every
# path, and an archive (a static library) unless it says otherwise (libArchive: false), so the linker takes only the
# objects in use.
set(LIBRARY_INCLUDES)
foreach(library ${FIRMWARE_LIBRARIES})
  list(APPEND LIBRARY_INCLUDES ${LIBRARY_${library}_INCLUDES})
endforeach()
set(LIBRARY_TARGETS)
foreach(library ${FIRMWARE_LIBRARIES})
  if(LIBRARY_${library}_SOURCES)
    if(LIBRARY_${library}_ARCHIVE)
      add_library(library_${library} STATIC ${LIBRARY_${library}_SOURCES})
    else()
      add_library(library_${library} OBJECT ${LIBRARY_${library}_SOURCES})
    endif()
    target_include_directories(library_${library} PRIVATE ${FIRMWARE_SRC} ${LIBRARY_INCLUDES})
    target_compile_options(library_${library} PRIVATE ${FLAGS} ${LIBRARY_${library}_FLAGS})
    list(APPEND LIBRARY_TARGETS library_${library})
  endif()
endforeach()

file(GLOB_RECURSE FIRMWARE_SOURCES CONFIGURE_DEPENDS ${FIRMWARE_SRC}/*.cpp ${FIRMWARE_SRC}/*.c)

if(ANDROID)
  if(NOT SDL_DIR)
    message(FATAL_ERROR "SDL_DIR is not set: run tools/android/build.py")
  endif()
  set(SDL_SHARED ON CACHE BOOL "" FORCE)
  set(SDL_STATIC OFF CACHE BOOL "" FORCE)
  set(SDL_TEST OFF CACHE BOOL "" FORCE)
  add_subdirectory(${SDL_DIR} SDL2)
  add_library(main SHARED ${FIRMWARE_SOURCES} android_main.cpp crash_report.cpp strnlen.c)
  set(TARGET main)
  # The host platform's functions android_main.cpp replaces, renamed in their own file: main() runs the firmware and
  # SDL's shell calls SDL_main, which calls it under the new name; arch_restart() ends the process, which on Android
  # closes the app; get_mac_address_raw() returns one MAC fixed in the build for every host program. Should ESPHome
  # move one to another file, the link fails on a duplicate symbol instead of a tablet quietly losing it.
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/core.cpp PROPERTIES
                              COMPILE_DEFINITIONS "main=esphome_host_main")
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/hal.cpp PROPERTIES
                              COMPILE_DEFINITIONS "arch_restart=esphome_host_arch_restart")
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/helpers.cpp PROPERTIES
                              COMPILE_DEFINITIONS "get_mac_address_raw=esphome_host_get_mac_address_raw")
  target_link_libraries(main PRIVATE SDL2 log android dl)
else()
  find_package(SDL2 REQUIRED CONFIG)
  add_executable(tessera_screen ${FIRMWARE_SOURCES})
  set(TARGET tessera_screen)
  target_link_libraries(tessera_screen PRIVATE SDL2::SDL2)
endif()

# One group the linker searches again until nothing is left to find: noise-c uses libsodium, whichever comes first.
# Apple's linker searches archives again by itself, and knows no such group.
if(APPLE)
  target_link_libraries(${TARGET} PRIVATE ${LIBRARY_TARGETS})
else()
  list(JOIN LIBRARY_TARGETS "," LIBRARY_GROUP)
  target_link_libraries(${TARGET} PRIVATE "$<LINK_GROUP:RESCAN,${LIBRARY_GROUP}>")
endif()
# esp_shims: the few ESP-IDF headers Tessera's glass includes (components/host_glass). Last, and nothing else of the host
# build includes them: their users are ESP32-only.
target_include_directories(${TARGET} PRIVATE ${FIRMWARE_SRC} ${LIBRARY_INCLUDES} ${CMAKE_CURRENT_SOURCE_DIR}/esp_shims)
target_compile_options(${TARGET} PRIVATE ${FLAGS}
                       "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include ${CMAKE_CURRENT_SOURCE_DIR}/screen_host.h>")
