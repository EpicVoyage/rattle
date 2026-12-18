// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The layout record at image offset 0 of a backend-a64 image (src/Linker/Header.antt writes it),
// for the C entry stub that link.sh links in front of the image. See INTERFACES.md section 7 and
// tools/arm64-port/P1.1/NOTE.md, variant (b).
//
// The image is one flat run of bytes, [0, end). link.sh hands [0, data) to ld as the r-x segment
// __RATTLE_TEXT and [data, bss) as the rw segment __RATTLE_DATA, and zero-fills [bss, end) in
// __RATTLE_DATA, so that the address of image offset o is always base + o. All values are image
// offsets, little-endian.

#ifndef RATTLE_IMAGE_H
#define RATTLE_IMAGE_H

#include <stdint.h>

#define RATTLE_IMAGE_MAGIC "RATTLEA6"
#define RATTLE_IMAGE_PAGE 16384u          // every section starts on a multiple of this
#define RATTLE_IMAGE_HEADER_SIZE 56u      // the record; the rest of the first page is zero
#define RATTLE_POINTER_ENTRY_SIZE 24u     // u64 where, u64 size (8), u64 target

struct rattle_image_header {
  char magic[8];          //  0: "RATTLEA6"
  uint64_t entry;         //  8: offset of Runtime Start
  uint64_t data;          // 16: start of Data; text.bin = [0, data), r-x
  uint64_t bss;           // 24: end of the file; data.bin = [data, bss), rw
  uint64_t end;           // 32: end of the image; zero-fill [bss, end), rw
  uint64_t pointers;      // 40: PointersStart = 16384
  uint64_t pointers_end;  // 48: PointersEnd
};

_Static_assert(sizeof(struct rattle_image_header) == RATTLE_IMAGE_HEADER_SIZE, "header size");

#endif
