// bss + tables + locals of the image: zero-fill after data.bin in the same segment.
// The empty __RATTLE_TEXT section only makes ld meet that segment first, so it orders
// __RATTLE_TEXT before __RATTLE_DATA (ld orders new segments by first appearance).
// It must not carry code attributes, or ld's compact-unwind writer asserts (24-bit offsets).
.section __RATTLE_TEXT,__image
.zerofill __RATTLE_DATA,__zero,_rattle_zero,ZERO_SIZE,14
