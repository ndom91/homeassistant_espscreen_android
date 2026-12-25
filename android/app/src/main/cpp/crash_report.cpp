#include "crash_report.h"

#include <android/log.h>
#include <elf.h>
#include <fcntl.h>
#include <link.h>
#include <pthread.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>
#include <unwind.h>

#include <atomic>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>

namespace crash_report {
namespace {

constexpr int SIGNALS[] = {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGFPE};
constexpr int FRAMES = 48;
constexpr int STACK_WORDS = 2048;  // how far up the stack is searched for code when unwinding got nowhere

struct sigaction before[NSIG];
char path[512];
char header[512];
std::string last_line = "None";
std::atomic<bool> writing{false};

// ---- Written as the process dies: no heap, no stdio, no locks but the linker's ----

// What went wrong while the report was written must not keep a dead app on the screen: alarm() ends it.
constexpr unsigned PATIENCE_S = 5;

struct Out {
  int fd;
  // snprintf of bionic takes no lock and no heap for these formats.
  __attribute__((format(printf, 2, 3))) void line(const char *format, ...) const {
    char text[512];
    va_list args;
    va_start(args, format);
    int n = vsnprintf(text, sizeof text - 1, format, args);
    va_end(args);
    if (n < 0)
      return;
    n = n < static_cast<int>(sizeof text) - 1 ? n : static_cast<int>(sizeof text) - 2;
    text[n++] = '\n';
    for (int done = 0; done < n;) {
      ssize_t wrote = write(fd, text + done, n - done);
      if (wrote <= 0)
        return;
      done += static_cast<int>(wrote);
    }
  }
};

const char *base_name(const char *name) {
  const char *slash = strrchr(name, '/');
  return slash != nullptr ? slash + 1 : name;
}

const char *signal_name(int number) {
  switch (number) {
    case SIGSEGV: return "SIGSEGV";
    case SIGBUS: return "SIGBUS";
    case SIGABRT: return "SIGABRT";
    case SIGILL: return "SIGILL";
    case SIGFPE: return "SIGFPE";
    default: return "signal";
  }
}

// The library an address is code of, and the address as the library's own file counts it, which is what
// tools/android/symbolize.py asks for.
struct Place {
  uintptr_t address;
  uintptr_t offset = 0;
  char name[96] = "";
  char build_id[41] = "";
};

void read_build_id(const dl_phdr_info *info, char (&out)[41]) {
  for (int i = 0; i < info->dlpi_phnum; ++i) {
    const auto &segment = info->dlpi_phdr[i];
    if (segment.p_type != PT_NOTE)
      continue;
    const auto *at = reinterpret_cast<const uint8_t *>(info->dlpi_addr + segment.p_vaddr), *end = at + segment.p_memsz;
    while (at + sizeof(ElfW(Nhdr)) <= end) {
      const auto *note = reinterpret_cast<const ElfW(Nhdr) *>(at);
      const uint8_t *name = at + sizeof *note, *data = name + ((note->n_namesz + 3) & ~3u);
      if (note->n_type == NT_GNU_BUILD_ID && note->n_namesz == 4 && memcmp(name, "GNU", 4) == 0) {
        const unsigned n = note->n_descsz < 20 ? note->n_descsz : 20;
        for (unsigned b = 0; b < n; ++b)
          snprintf(out + b * 2, 3, "%02x", data[b]);
        return;
      }
      at = data + ((note->n_descsz + 3) & ~3u);
    }
  }
}

int match(dl_phdr_info *info, size_t, void *wanted) {
  auto *place = static_cast<Place *>(wanted);
  for (int i = 0; i < info->dlpi_phnum; ++i) {
    const auto &segment = info->dlpi_phdr[i];
    if (segment.p_type != PT_LOAD || (segment.p_flags & PF_X) == 0)
      continue;
    const uintptr_t start = info->dlpi_addr + segment.p_vaddr;
    if (place->address < start || place->address >= start + segment.p_memsz)
      continue;
    place->offset = place->address - info->dlpi_addr;
    const bool named = info->dlpi_name != nullptr && info->dlpi_name[0] != '\0';
    snprintf(place->name, sizeof place->name, "%s", named ? base_name(info->dlpi_name) : "program");
    read_build_id(info, place->build_id);
    return 1;
  }
  return 0;
}

Place place_of(uintptr_t address) {
  Place place{address};
  dl_iterate_phdr(match, &place);
  return place;
}

struct Registers {
  uintptr_t pc = 0, link = 0, stack = 0;
};

Registers registers_of(const ucontext_t *context) {
  const auto &machine = context->uc_mcontext;
#if defined(__aarch64__)
  return {static_cast<uintptr_t>(machine.pc), static_cast<uintptr_t>(machine.regs[30]), static_cast<uintptr_t>(machine.sp)};
#elif defined(__arm__)
  // Bit 0 of the link register only says that the caller is Thumb code.
  return {machine.arm_pc, machine.arm_lr & ~1u, machine.arm_sp};
#elif defined(__x86_64__)
  return {static_cast<uintptr_t>(machine.gregs[REG_RIP]), 0, static_cast<uintptr_t>(machine.gregs[REG_RSP])};
#else
#error "crash_report.cpp does not know this processor"
#endif
}

struct Trace {
  uintptr_t frames[FRAMES];
  int count = 0;
};

_Unwind_Reason_Code collect(_Unwind_Context *context, void *into) {
  auto *trace = static_cast<Trace *>(into);
  const uintptr_t pc = _Unwind_GetIP(context);
  if (pc == 0 || trace->count == FRAMES)
    return _URC_END_OF_STACK;
  trace->frames[trace->count++] = pc;
  return _URC_NO_REASON;
}

void write_frame(const Out &out, const char *kind, uintptr_t address) {
  const Place place = place_of(address);
  if (place.name[0] != '\0')
    out.line("%s %s+0x%zx", kind, place.name, static_cast<size_t>(place.offset));
  else
    out.line("%s 0x%zx", kind, static_cast<size_t>(address));
}

// The maps around the fault: what the address belonged to, and what lies right before it. A run off the end of a buffer
// faults on the first byte of the next mapping.
void write_maps(const Out &out, uintptr_t fault) {
  const int maps = open("/proc/self/maps", O_RDONLY | O_CLOEXEC);
  if (maps < 0)
    return;
  char text[512], previous[512] = "", block[1024];
  size_t length = 0;
  bool past = false;
  for (ssize_t n; !past && (n = read(maps, block, sizeof block)) > 0;) {
    for (ssize_t i = 0; i < n && !past; ++i) {
      if (block[i] != '\n') {
        if (length < sizeof text - 1)
          text[length++] = block[i];
        continue;
      }
      text[length] = '\0';
      length = 0;
      uintptr_t start = 0, end = 0;
      const char *at = text;
      for (uintptr_t *value : {&start, &end}) {
        for (; *at != '\0' && *at != '-' && *at != ' '; ++at)
          *value = *value * 16 + static_cast<uintptr_t>(*at <= '9' ? *at - '0' : *at - 'a' + 10);
        if (*at != '\0')
          ++at;
      }
      if (end > fault) {
        if (previous[0] != '\0')
          out.line("map before: %s", previous);
        out.line(start <= fault ? "map at the fault: %s" : "map after (none at the fault): %s", text);
        past = true;
      }
      memcpy(previous, text, sizeof previous);
    }
  }
  close(maps);
}

void write_report(int number, const siginfo_t *info, const ucontext_t *context) {
  const int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
  if (fd < 0)
    return;
  const Out out{fd};
  const Registers registers = registers_of(context);
  const Place at = place_of(registers.pc);
  // The first line is what a crash inside the rest of this still leaves.
  char where[160];
  if (at.name[0] != '\0')
    snprintf(where, sizeof where, "%s+0x%zx", at.name, static_cast<size_t>(at.offset));
  else
    snprintf(where, sizeof where, "0x%zx", static_cast<size_t>(registers.pc));
  char thread[17] = "";
  prctl(PR_GET_NAME, thread);
  // Seconds since 1970: localtime() is not for a signal handler, so read_last() makes a date of it.
  out.line("%lld %s in %s (%s)", static_cast<long long>(time(nullptr)), signal_name(number), where, thread);
  out.line("%s", header);
  const auto fault = reinterpret_cast<uintptr_t>(info->si_addr);
  if (info->si_code > 0)
    out.line("code %d, fault address 0x%zx", info->si_code, static_cast<size_t>(fault));
  else
    out.line("no fault: abort() or a signal from elsewhere (code %d)", info->si_code);
  const Place own = place_of(reinterpret_cast<uintptr_t>(&write_report));
  out.line("build %s %s", own.name, own.build_id);

  write_frame(out, "at", registers.pc);
  if (registers.link != 0)
    write_frame(out, "link", registers.link);
  Trace trace;
  _Unwind_Backtrace(collect, &trace);
  // The unwinder starts here, in the handler: the crash is where it reaches the interrupted function.
  int first = 0;
  while (first < trace.count && (trace.frames[first] & ~uintptr_t{1}) != (registers.pc & ~uintptr_t{1}))
    ++first;
  for (int i = first + 1; i < trace.count; ++i)
    write_frame(out, "called from", trace.frames[i]);
  if (first == trace.count) {
    // It did not get through the signal's own frame, as on 32-bit ARM. Then every word on the stack that points into
    // the app's code: the calls that led here, among some that are over.
    int found = 0;
    const auto *word = reinterpret_cast<const uintptr_t *>(registers.stack & ~(sizeof(uintptr_t) - 1));
    const auto *limit = word + STACK_WORDS;
    pthread_attr_t attributes;
    if (pthread_getattr_np(pthread_self(), &attributes) == 0) {
      void *base = nullptr;
      size_t size = 0;
      pthread_attr_getstack(&attributes, &base, &size);
      const auto *top = reinterpret_cast<const uintptr_t *>(static_cast<char *>(base) + size);
      limit = word >= base && word < top ? (limit < top ? limit : top) : word;
    }
    for (; word < limit && found < FRAMES; ++word) {
      const Place place = place_of(*word & ~uintptr_t{1});
      if (strcmp(place.name, own.name) == 0 || strncmp(place.name, "libSDL2", 7) == 0) {
        out.line("on the stack %s+0x%zx", place.name, static_cast<size_t>(place.offset));
        ++found;
      }
    }
  }
  if (info->si_code > 0)
    write_maps(out, fault);
  fsync(fd);
  close(fd);
}

void handle(int number, siginfo_t *info, void *context) {
  // Two threads can crash at once; the first one writes.
  if (!writing.exchange(true)) {
    signal(SIGALRM, SIG_DFL);
    alarm(PATIENCE_S);
    write_report(number, info, static_cast<ucontext_t *>(context));
    alarm(0);
  }
  // Back to whoever handled it before (Android's own report): the instruction runs again and faults again. A signal
  // somebody sent, abort() among them, comes only once and is sent on.
  sigaction(number, &before[number], nullptr);
  if (info->si_code <= 0)
    syscall(SYS_tgkill, getpid(), gettid(), number);
}

// ---- The next start ----

void read_last(const std::string &file) {
  std::ifstream report(file);
  std::string line;
  if (!std::getline(report, line))
    return;
  char *rest = nullptr;
  const time_t when = static_cast<time_t>(strtoll(line.c_str(), &rest, 10));
  char date[32] = "?";
  tm local{};
  if (localtime_r(&when, &local) != nullptr)
    strftime(date, sizeof date, "%Y-%m-%d %H:%M", &local);
  last_line = std::string(date) + rest;
}

}  // namespace

void install(const std::string &storage, const std::string &about) {
  const std::string fresh = storage + "/crash.new", kept = storage + "/crash.txt";
  if (rename(fresh.c_str(), kept.c_str()) == 0) {
    __android_log_print(ANDROID_LOG_WARN, "tessera", "the app crashed the last time it ran:");
    std::ifstream report(kept);
    for (std::string line; std::getline(report, line);)
      __android_log_print(ANDROID_LOG_WARN, "tessera", "crash: %s", line.c_str());
  }
  read_last(kept);
  snprintf(path, sizeof path, "%s", fresh.c_str());
  snprintf(header, sizeof header, "%s", about.c_str());

  // A stack of its own, or a stack that overflowed leaves no room to say so. Of this thread, which runs the firmware;
  // Android gives every other thread a small one.
  static uint8_t stack[64 * 1024];
  stack_t alternative{};
  alternative.ss_sp = stack;
  alternative.ss_size = sizeof stack;
  sigaltstack(&alternative, nullptr);
  struct sigaction action{};
  action.sa_sigaction = handle;
  action.sa_flags = SA_SIGINFO | SA_ONSTACK;
  sigemptyset(&action.sa_mask);
  for (int number : SIGNALS)
    sigaction(number, &action, &before[number]);
}

std::string last() { return last_line; }

}  // namespace crash_report
