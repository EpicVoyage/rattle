// P1.1 (b): a generic C main that hands control to the raw Rattle image placed by
// ld -sectcreate into two custom segments pinned by -segaddr. Nothing in it is per-program:
// it reads the image header (page 0 of __RATTLE_TEXT) and checks the layout before jumping.
#include <stdint.h>
#include <string.h>
#include <unistd.h>
struct image_header { char magic[8]; uint64_t entry, data, bss, end; };
extern const struct image_header rtext __asm("segment$start$__RATTLE_TEXT");
extern char rdata[] __asm("segment$start$__RATTLE_DATA");
extern char rend[] __asm("segment$end$__RATTLE_DATA");
#define WRITE_SLOT 0   // test convention: data+0 receives &write
static int bad(const char *why) { write(2, why, strlen(why)); return 99; }
int main(void) {
  const char *base = (const char *)&rtext;
  if (memcmp(rtext.magic, "RATTLEA6", 8)) return bad("stub: no image header\n");
  if ((uintptr_t)base & 0x3fff) return bad("stub: image base not 16 KiB aligned\n");
  if (rdata - base != (intptr_t)rtext.data) return bad("stub: data is not at its layout distance\n");
  if (rend - base < (intptr_t)rtext.end) return bad("stub: bss/locals not mapped\n");
#ifdef GIVE_WRITE
  *(void **)(rdata + WRITE_SLOT) = (void *)write;    // the stub fills the image's import slot
#endif
  return ((int (*)(void))(base + rtext.entry))();
}
