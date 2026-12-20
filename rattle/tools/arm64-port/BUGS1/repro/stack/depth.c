// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// How deep C gets on a Rattle stack: `pages` frames of a 4 KiB array each, whose address escapes, so that
// no optimization level shrinks them (unlike tests/ffi/probes' use_stack at -O2).

#include <stdint.h>
#include <stdio.h>

static uintptr_t top, low;

static uint32_t down(uint32_t pages) {
  volatile uint8_t page[4096];
  page[0] = 1;
  if ((uintptr_t)&page[0] < low) low = (uintptr_t)&page[0];
  return pages == 0 ? 0 : down(pages - 1) + page[0];
}

uint32_t measure(uint32_t pages) {
  volatile int here;
  top = low = (uintptr_t)&here;
  uint32_t r = down(pages);
  fprintf(stderr, "c: %u frames, %lu bytes, %lu per frame\n", pages + 1, (unsigned long)(top - low),
          (unsigned long)((top - low) / (pages + 1)));
  return r;
}
