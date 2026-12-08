# The screen firmware as ESPHome generated it for the host platform (tools/android/build.py), with its libraries.
# On Android this is libmain.so, which SDL's Java shell loads and starts through SDL_main (android_main.cpp).
# On a desktop (tools/android/build.py --host) it is a program of the same sources, to check them without a device.
cmake_minimum_required(VERSION 3.22)
project(tessera_screen C CXX)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

if(NOT FIRMWARE_CMAKE)
  message(FATAL_ERROR "FIRMWARE_CMAKE is not set: run tools/android/build.py")
endif()
include(${FIRMWARE_CMAKE})

# PlatformIO gives a -std=gnu++ flag to C++ only; every other flag of the program goes to C and C++ alike.
set(FLAGS)
foreach(flag ${FIRMWARE_FLAGS})
  if(flag MATCHES "^-std=(gnu|c)\\+\\+" OR flag STREQUAL "-fno-exceptions")
    list(APPEND FLAGS "$<$<COMPILE_LANGUAGE:CXX>:${flag}>")
  else()
    list(APPEND FLAGS "${flag}")
  endif()
endforeach()

# As PlatformIO builds a library: the program's flags and its own, every library's include folders on every path, and an
# archive (a static library) unless it says libArchive: false, so the linker takes only the objects in use.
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
  add_library(main SHARED ${FIRMWARE_SOURCES} android_main.cpp)
  set(TARGET main)
  # The host platform's own main() runs the firmware; SDL's shell calls SDL_main, which calls it under this name. Its
  # arch_restart() ends the process, which on Android closes the app; android_main.cpp has the one that relaunches it.
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/core.cpp PROPERTIES
                              COMPILE_DEFINITIONS "main=esphome_host_main")
  set_source_files_properties(${FIRMWARE_SRC}/esphome/components/host/hal.cpp PROPERTIES
                              COMPILE_DEFINITIONS "arch_restart=esphome_host_arch_restart")
  target_link_libraries(main PRIVATE SDL2 log android)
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
target_include_directories(${TARGET} PRIVATE ${FIRMWARE_SRC} ${LIBRARY_INCLUDES})
target_compile_options(${TARGET} PRIVATE ${FLAGS}
                       "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include ${CMAKE_CURRENT_SOURCE_DIR}/screen_host.h>")
