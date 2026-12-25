// A native crash, kept for the next start. Android writes a backtrace only for a debuggable app, so a release that
// crashes on somebody's tablet left nothing to go by (docs/ANDROID.md, "Crash reports"). A handler writes the report to
// the app's storage as the process dies and then lets Android go on as before; nothing leaves the tablet.
#pragma once

#include <string>

namespace crash_report {

// Logs the report of the last crash if there is a new one, and catches the next. `storage` is the app's own folder,
// `about` says in one line which app runs here. Called once, before the firmware starts.
void install(const std::string &storage, const std::string &about);

// The last crash in one line, for Home Assistant: when, the signal and where. "None" without one.
std::string last();

}  // namespace crash_report
