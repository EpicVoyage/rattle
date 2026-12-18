// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The C entry stub of P1.1 (tools/arm64-port/P1.1/b/stub.c), as container/link.sh links it in front
// of a backend-a64 image when there is no container/start.c yet. It is generic: nothing in it is
// per program. It finds the image through the segments that ld placed with -segaddr, checks the
// layout record of the first page (container/image.h) against them, fills in the pointer list,
// and calls the entry.
//
// This is the interim stub. P1.9's container/start.c (INTERFACES.md section 8.1) also builds the
// inputs record and maps the Rattle stack; link.sh prefers it once it exists, and START_C= picks
// either. Here the entry gets the same four arguments, but only the shim table is real:
//   x0 = NULL (no inputs record), x1 = the shim table, x2 = NULL, x3 = NULL (no stack of its own).
// Its result's low byte is the exit status.

#include <signal.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "image.h"
#include "shim.h"

// Arrays of unknown size, not a const header object: the pointer fill writes far past the first
// 56 bytes, and with a `const struct` clang -O2 drops those stores as undefined behaviour.
extern char rattle_text[] __asm("segment$start$__RATTLE_TEXT");
extern char rattle_data[] __asm("segment$start$__RATTLE_DATA");
extern char rattle_data_end[] __asm("segment$end$__RATTLE_DATA");

static void refuse(const char *why) {
  static const char lead[] = "rattle start: ";
  (void)!write(2, lead, sizeof lead - 1);
  (void)!write(2, why, strlen(why));
  (void)!write(2, "\n", 1);
  exit(99);
}

typedef int image_entry(const uint64_t *in, void *const *table, char *stack_top, char *stack_low);

int main(void) {
  char *base = rattle_text;
  const struct rattle_image_header *header = (const struct rattle_image_header *)base;
  if (memcmp(header->magic, RATTLE_IMAGE_MAGIC, 8)) refuse("no image header");
  if ((uintptr_t)base % RATTLE_IMAGE_PAGE) refuse("the image base is not 16 KiB aligned");
  if (rattle_data - base != (intptr_t)header->data) refuse("data is not at its layout distance");
  if (rattle_data_end - base < (intptr_t)header->end) refuse("bss, tables or locals not mapped");
  if (header->data % RATTLE_IMAGE_PAGE || header->bss < header->data || header->end < header->bss ||
      header->pointers < RATTLE_IMAGE_PAGE || header->pointers_end < header->pointers ||
      header->pointers_end > header->data || header->entry >= header->data ||
      (header->pointers_end - header->pointers) % RATTLE_POINTER_ENTRY_SIZE)
    refuse("the layout record is inconsistent");

  // The pointer list: (where, 8, target) image offsets; each slot lies in data, which is rw.
  for (uint64_t at = header->pointers; at < header->pointers_end; at += RATTLE_POINTER_ENTRY_SIZE) {
    const uint64_t *entry = (const uint64_t *)(base + at);
    if (entry[1] != 8 || entry[0] < header->data || entry[0] + 8 > header->bss ||
        entry[2] > header->end)
      refuse("a bad entry in the pointer list");
    *(uint64_t *)(rattle_data + (entry[0] - header->data)) = (uint64_t)(base + entry[2]);
  }

  signal(SIGPIPE, SIG_IGN);
  static void *const table[2] = {(void *)rattle_linux_call, (void *)rattle_linux_syscall};
  exit(((image_entry *)(base + header->entry))(NULL, table, NULL, NULL) & 0xff);
}
