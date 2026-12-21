// SPDX-License-Identifier: Apache-2.0
// Differential fixture for the real Darwin bootstrap loader. No program is entered.
#define RATTLE_START_NO_MAIN
#include "start.c"
#include <stddef.h>
#include <stdio.h>

#define REQUIRE(p) do { if (!(p)) { fprintf(stderr, "layout check failed at %d\n", __LINE__); return 1; } } while (0)
#define OFFSET(field, n) _Static_assert(offsetof(struct rattle_image_header, field) == n, #field)
OFFSET(magic, 0);
OFFSET(entry, 8);
OFFSET(data, 16);
OFFSET(bss, 24);
OFFSET(end, 32);
OFFSET(pointers, 40);
OFFSET(pointers_end, 48);
_Static_assert(RATTLE_IMAGE_PAGE == 16384 && RATTLE_POINTER_ENTRY_SIZE == 24, "geometry");

int main(void) {
  // Sizes: pointers=24, rodata=0, text=4, variables=8, bss=0, locals=0.
  const size_t p = RATTLE_IMAGE_PAGE;
  char *base = NULL;
  REQUIRE(posix_memalign((void **)&base, p, 8*p) == 0);
  memset(base, 0, 8*p);
  struct rattle_image_header *h = (void *)base;
  *h = (struct rattle_image_header){{0}, 3*p, 4*p, 5*p, 8*p, p, p+24};
  memcpy(h->magic, RATTLE_IMAGE_MAGIC, sizeof h->magic);
  char *data = base + h->data, *end = base + h->end;
  REQUIRE(!rattle_layout_error(base, data, end));
  REQUIRE(rattle_layout_error(base, data, end-1));
  REQUIRE(rattle_layout_error(base, data+1, end));
  h->entry++;
  REQUIRE(rattle_layout_error(base, data, end));
  h->entry--;
  h->pointers_end--;
  REQUIRE(rattle_layout_error(base, data, end));
  h->pointers_end++;
  uint64_t *row = (void *)(base + p);
  row[0] = h->bss - 8;
  row[1] = 8;
  row[2] = h->entry;
  REQUIRE(!rattle_fill_pointers(base, data));
  uint64_t address;
  memcpy(&address, base + row[0], 8);
  REQUIRE(address == (uintptr_t)(base + h->entry));
  row[0]++;
  REQUIRE(rattle_fill_pointers(base, data));
  REQUIRE(fwrite(base, 1, sizeof *h, stdout) == sizeof *h);
  free(base);
  return 0;
}
