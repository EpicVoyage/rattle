// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// P5.2's trap in front of the shim, for tests. make-trap.sh compiles shim.c with
// -Drattle_linux_call=rattle_linux_call_inner and links this file with it (ld -r) into one shim
// object: every call that a program's routines make goes here first. If its Linux number is in
// RATTLE_SHIM_TRAP (numbers, comma-separated), the process says so on standard error and ends
// with SIGABRT, so a moved call that still reaches the shim can't go unseen.
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

long rattle_linux_call_inner(long a0, long a1, long a2, long a3, long a4, long a5, long number);
const char *rattle_linux_call_name(long number);

static int trapped(long number) {
  const char *list = getenv("RATTLE_SHIM_TRAP");
  if (!list) return 0;
  while (*list) {
    char *end;
    long n = strtol(list, &end, 10);
    if (end == list) return 0;
    if (n == number) return 1;
    list = *end == ',' ? end + 1 : end;
  }
  return 0;
}

long rattle_linux_call(long a0, long a1, long a2, long a3, long a4, long a5, long number) {
  if (trapped(number)) {
    char text[128];
    const char *name = rattle_linux_call_name(number);
    int size = snprintf(text, sizeof text, "p52-trap: %s (%ld) reached the shim\n", name ? name : "?", number);
    if (size > 0) {
      ssize_t ignored = write(2, text, (size_t)size);
      (void)ignored;
    }
    abort();
  }
  return rattle_linux_call_inner(a0, a1, a2, a3, a4, a5, number);
}
