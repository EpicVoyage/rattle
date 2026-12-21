// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The C main of a backend-a64 executable on arm64 macOS (variant (b) of
// tools/arm64-port/P1.1/NOTE.md; INTERFACES.md section 8.1). container/link.sh links it in front
// of the image with the shim (compiler/backend/runtime/darwin/shim.c). Nothing in it is per program.
//
// In order, it
//   1. finds the image through the segments that ld placed with -segaddr and checks the layout
//      record of its first page (image.h) against them;
//   2. fills in the pointer list: for each (where, 8, target), base+where gets base+target;
//   3. ignores SIGPIPE, as the x86 Start does;
//   4. copies the arguments and the environment into one fresh region and builds the six words that
//      the x86 Start stores in static 2001 (Inputs.antt `input_bounds`);
//   5. maps the Rattle stack: RATTLE_STACK_BYTES if set, else 64 MiB, with a 16 KiB guard below;
//   6. calls the image's Start as an AAPCS64 function:
//        x0 = the six words, x1 = the shim's table, x2 = the stack's top, x3 = its bottom,
//      and exits with the low byte that Start answers (main's u8).
// A program that calls exit_group leaves through the shim's _exit instead.
//
// Any failure before Start writes a line to fd 2 and exits with 99.
//
// RATTLE_START_NO_MAIN leaves out main and the segment symbols, so that a test can include this
// file and call the steps on an image of its own.

#include <signal.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "image.h"
#include "shim.h"

enum {
  RATTLE_STACK_DEFAULT = 64 << 20,
  RATTLE_STACK_GUARD = RATTLE_IMAGE_PAGE,
  // Start sets the stack limit x27 at 64 KiB above the bottom; leave the program some room.
  RATTLE_STACK_LEAST = 128 << 10,
};

// What is wrong with the layout record, or NULL. `data` and `data_end` are where ld put the
// __RATTLE_DATA segment.
static const char *rattle_layout_error(const char *base, const char *data, const char *data_end) {
  const struct rattle_image_header *header = (const struct rattle_image_header *)base;
  if (memcmp(header->magic, RATTLE_IMAGE_MAGIC, 8)) return "no image header";
  if ((uintptr_t)base % RATTLE_IMAGE_PAGE) return "the image base is not 16 KiB aligned";
  if (data - base != (intptr_t)header->data) return "data is not at its layout distance";
  if (data_end - base < (intptr_t)header->end) return "bss, tables or locals are not mapped";
  if (header->data % RATTLE_IMAGE_PAGE || header->bss < header->data ||
      header->end < header->bss || header->pointers < RATTLE_IMAGE_PAGE ||
      header->pointers_end < header->pointers || header->pointers_end > header->data ||
      header->entry < RATTLE_IMAGE_PAGE || header->entry >= header->data ||
      header->entry % 4 ||
      (header->pointers_end - header->pointers) % RATTLE_POINTER_ENTRY_SIZE)
    return "the layout record is inconsistent";
  return NULL;
}

// Fills in the pointer list. The slots lie in data, so they are written through `data`, not
// through `base`, which is the r-x text (and which the compiler may take for a const object).
static const char *rattle_fill_pointers(const char *base, char *data) {
  const struct rattle_image_header *header = (const struct rattle_image_header *)base;
  for (uint64_t at = header->pointers; at < header->pointers_end;
       at += RATTLE_POINTER_ENTRY_SIZE) {
    const uint64_t *entry = (const uint64_t *)(base + at);
    if (entry[1] != 8 || entry[0] < header->data || entry[0] > header->bss - 8 ||
        entry[2] > header->end)
      return "a bad entry in the pointer list";
    uint64_t target = (uint64_t)(uintptr_t)(base + entry[2]);
    memcpy(data + (entry[0] - header->data), &target, 8);
  }
  return NULL;
}

// The inputs, in one fresh region: the list `argv... NULL envp... NULL`, then the argument
// strings, then the environment strings, each with its NUL. `in` gets
//   [0] the first byte of the argument strings, [1] the first byte of the environment strings
//   (the end of the argument strings), [2] the end of all strings, [3] the list (argv),
//   [4] [3] + 8 (argc + 1) (envp), [5] [4] + 8 (envc + 1).
static const char *rattle_inputs(int argc, char *const *argv, char *const *envp, uint64_t in[6]) {
  size_t envc = 0, bytes = 0;
  if (argc < 0) return "a negative argc";
  while (envp && envp[envc]) bytes += strlen(envp[envc++]) + 1;
  for (int i = 0; i < argc; i++) bytes += strlen(argv[i]) + 1;
  size_t list = 8 * ((size_t)argc + 1 + envc + 1);
  void *region = mmap(NULL, list + bytes + 1, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  if (region == MAP_FAILED) return "no memory for the inputs";
  char **pointers = region;
  char *at = (char *)region + list;
  in[0] = (uint64_t)(uintptr_t)at;
  for (int i = 0; i < argc; i++) {
    size_t size = strlen(argv[i]) + 1;
    memcpy(at, argv[i], size);
    *pointers++ = at;
    at += size;
  }
  *pointers++ = NULL;
  in[1] = (uint64_t)(uintptr_t)at;
  for (size_t i = 0; i < envc; i++) {
    size_t size = strlen(envp[i]) + 1;
    memcpy(at, envp[i], size);
    *pointers++ = at;
    at += size;
  }
  *pointers = NULL;
  in[2] = (uint64_t)(uintptr_t)at;
  in[3] = (uint64_t)(uintptr_t)region;
  in[4] = in[3] + 8 * ((uint64_t)argc + 1);
  in[5] = in[4] + 8 * ((uint64_t)envc + 1);
  return NULL;
}

// The stack's size in bytes, from RATTLE_STACK_BYTES (decimal or 0x hex) or the default, rounded
// up to a page and to at least RATTLE_STACK_LEAST; 0 if the variable is not a number.
static uint64_t rattle_stack_bytes(const char *setting) {
  uint64_t size = RATTLE_STACK_DEFAULT;
  if (setting && *setting) {
    char *end;
    unsigned long long value = strtoull(setting, &end, 0);
    if (*end || setting[0] == '-' || value > (1ull << 40)) return 0;
    size = value;
  }
  if (size < RATTLE_STACK_LEAST) size = RATTLE_STACK_LEAST;
  return (size + RATTLE_IMAGE_PAGE - 1) / RATTLE_IMAGE_PAGE * RATTLE_IMAGE_PAGE;
}

// Maps the stack with a PROT_NONE guard page below it.
static const char *rattle_stack(uint64_t size, char **top, char **low) {
  char *map = mmap(NULL, size + RATTLE_STACK_GUARD, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANON, -1, 0);
  if (map == MAP_FAILED) return "no memory for the stack";
  if (mprotect(map, RATTLE_STACK_GUARD, PROT_NONE)) return "cannot protect the stack's guard";
  *low = map + RATTLE_STACK_GUARD;
  *top = *low + size;
  return NULL;
}

#ifndef RATTLE_START_NO_MAIN

// The shim's entry points, in the order Start and the routines expect (Settings+64 holds the
// table's address; table[0] is what every system-call routine calls). New slots go at the end.
static void *const rattle_shim_table[2] = {(void *)rattle_linux_call,
                                           NULL};  // retired slot, reserved for ABI stability

typedef int rattle_start(const uint64_t *in, void *const *table, char *stack_top,
                         char *stack_low);

static void rattle_refuse(const char *why) {
  static const char lead[] = "rattle start: ";
  (void)!write(2, lead, sizeof lead - 1);
  (void)!write(2, why, strlen(why));
  (void)!write(2, "\n", 1);
  exit(99);
}

// Calls Start at `entry` and answers its low byte.
static int rattle_enter(const char *entry, const uint64_t in[6], char *stack_top, char *stack_low) {
  return ((rattle_start *)(uintptr_t)entry)(in, rattle_shim_table, stack_top, stack_low) & 0xff;
}

// Arrays of unknown size, not a const header object (see rattle_fill_pointers).
extern char rattle_text[] __asm("segment$start$__RATTLE_TEXT");
extern char rattle_data[] __asm("segment$start$__RATTLE_DATA");
extern char rattle_data_end[] __asm("segment$end$__RATTLE_DATA");

int main(int argc, char **argv, char **envp) {
  const char *base = rattle_text, *why;
  if ((why = rattle_layout_error(base, rattle_data, rattle_data_end))) rattle_refuse(why);
  if ((why = rattle_fill_pointers(base, rattle_data))) rattle_refuse(why);
  signal(SIGPIPE, SIG_IGN);
  uint64_t in[6];
  if ((why = rattle_inputs(argc, argv, envp, in))) rattle_refuse(why);
  uint64_t size = rattle_stack_bytes(getenv("RATTLE_STACK_BYTES"));
  if (!size) rattle_refuse("RATTLE_STACK_BYTES is not a number of bytes up to 2^40");
  char *top, *low;
  if ((why = rattle_stack(size, &top, &low))) rattle_refuse(why);
  const struct rattle_image_header *header = (const struct rattle_image_header *)base;
  exit(rattle_enter(base + header->entry, in, top, low));
}

#endif
