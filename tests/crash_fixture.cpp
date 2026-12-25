// Crashes the way it is told to, with the app's crash report installed (tests/test_crash_report.py).
#include <sys/mman.h>
#include <unistd.h>

#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "../android/app/src/main/cpp/crash_report.h"

#ifdef __arm__
// bionic asks the kernel for 32-bit Linux before main() and ends the program without it; qemu-arm needs no such thing,
// and the kernel of a 64-bit only machine refuses. This one comes before the library's (--allow-multiple-definition).
extern "C" int personality(unsigned int) { return 0; }
#endif

extern "C" int __android_log_print(int, const char *, const char *format, ...) {
  va_list args;
  va_start(args, format);
  vprintf(format, args);
  va_end(args);
  return puts("");
}

__attribute__((noinline)) void run_off_the_end(volatile char *buffer, size_t size) {
  for (size_t i = 0; i <= size; ++i)
    buffer[i] = 1;
}

__attribute__((noinline)) void draw_a_chart() {
  const size_t page = static_cast<size_t>(sysconf(_SC_PAGESIZE));
  auto *buffer = static_cast<char *>(mmap(nullptr, 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
  mprotect(buffer + page, page, PROT_NONE);
  run_off_the_end(buffer, page);
  puts("still here");
}

__attribute__((noinline)) int overflow(int depth) {
  volatile char frame[4096];
  frame[0] = static_cast<char>(depth);
  return overflow(depth + 1) + frame[0];
}

int main(int, char **argv) {
  crash_report::install(argv[1], "the test's header");
  printf("last: %s\n", crash_report::last().c_str());
  fflush(stdout);
  if (strcmp(argv[2], "overrun") == 0) draw_a_chart();
  if (strcmp(argv[2], "abort") == 0) abort();
  if (strcmp(argv[2], "overflow") == 0) return overflow(0);
  return 0;
}
