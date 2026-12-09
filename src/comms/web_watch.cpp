// ============================================================================
// web_watch.cpp — the one instance (see web_watch.h for why each counter
// exists and who is allowed to write it). Host-built on purpose: the class is
// pure counters; the plumbing that FEEDS it (middleware, esp_log hook) lives
// in comms/web_server.cpp, which the native env filters out.
// ============================================================================
#include "comms/web_watch.h"

proto::WebWatch g_webWatch;
