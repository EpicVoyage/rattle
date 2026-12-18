.text
  movz x3, #0x1234
  movz x3, #0xbeef, lsl #48
  movk w17, #0xffff, lsl #16
  movn x0, #0
  movn w30, #7, lsl #16
  add x1, x2, #4095
  add sp, sp, #4096
  sub w5, w6, #1
  subs x9, sp, #0x123, lsl #12
  cmp x2, #42
  cmn w4, #1
  mov x29, sp
  mov sp, x16
  mov x0, x19
  add x0, x1, x2
  add x0, x1, x2, lsl #3
  sub w7, w8, w9, asr #31
  subs x10, x11, x12, lsr #63
  cmp x6, x1
  neg x3, x4
  add sp, sp, x16
  add x0, x1, w2, sxtw #2
  sub x3, sp, w4, uxtb
  adds x0, x2, x4
  adcs x1, x3, x5
  adc w1, w3, w5
  sbcs x7, x8, x9
  and x0, x1, x2
  orr w3, w4, w5, lsl #4
  eor x6, x7, x8, ror #13
  bic x9, x10, x11
  orn w12, w13, w14
  ands x15, x16, x17
  tst x1, x2
  mvn x0, x1
  and x0, x1, #0xff
  and x0, x1, #0xfffffffffffffffe
  orr w2, w3, #0xf0f0f0f0
  eor x4, x5, #0x5555555555555555
  ands w6, w7, #0x80000001
  and sp, x0, #0xfffffffffffffff0
  orr x8, xzr, #0x00ff00ff00ff00ff
  lsl x0, x1, #3
  lsl w0, w1, #31
  lsr x2, x3, #60
  asr w4, w5, #7
  ror x6, x7, #9
  sxtb x0, w1
  sxth x2, w3
  sxtw x4, w5
  uxtb w6, w7
  uxth w8, w9
  ubfx x0, x1, #8, #4
  bfi x2, x3, #16, #8
  lsl x0, x1, x2
  lsr w3, w4, w5
  asr x6, x7, x8
  ror x9, x10, x11
  mul x0, x1, x2
  madd w3, w4, w5, w6
  msub x7, x8, x9, x10
  umulh x0, x1, x2
  smulh x3, x4, x5
  udiv x0, x1, x2
  sdiv w3, w4, w5
  clz x0, x1
  clz w2, w3
  rbit x4, x5
  rev x6, x7
  rev w8, w9
  rev16 x10, x11
  rev32 x12, x13
  cls x14, x15
  csel x0, x1, x2, eq
  csinc w3, w4, w5, hi
  csneg x6, x7, x8, lt
  cset x0, ne
  cset w1, lo
  csetm x2, ge
  ccmp x1, x2, #4, eq
  ccmp w3, #31, #0, hs
  ccmn x4, #1, #15, le
  ldr x0, [x1]
  ldr x0, [sp, #32760]
  ldr w2, [x3, #16380]
  ldrh w4, [x5, #2]
  ldrb w6, [x7, #4095]
  ldrsb x8, [x9, #1]
  ldrsb w8, [x9]
  ldrsh x10, [x11, #6]
  ldrsh w10, [x11]
  ldrsw x12, [x13, #8]
  str x0, [x29, #16]
  str wzr, [x1, #4]
  strh w2, [x3, #8190]
  strb w4, [sp]
  ldur x0, [x29, #-8]
  ldur w1, [x2, #-256]
  stur x3, [x29, #255]
  ldursh x4, [x5, #-1]
  ldr x0, [x1], #8
  strb w2, [x3], #1
  str x4, [sp, #-16]!
  ldrb w5, [x6, #-1]!
  ldr x0, [x1, x2]
  ldr x0, [x1, x2, lsl #3]
  str w3, [x4, w5, sxtw #2]
  ldrb w6, [sp, w7, uxtw]
  ldrh w8, [x9, x10, lsl #1]
  ldr d0, [x1, #8]
  str s2, [sp, #4]
  ldr q30, [x3, #32]
  str q31, [x4], #32
  ldur d5, [x29, #-24]
  stp x29, x30, [sp, #-16]!
  ldp x29, x30, [sp], #16
  stp x0, x1, [x2, #504]
  ldp w3, w4, [x5, #-256]
  ldpsw x6, x7, [x8, #8]
  ldp q30, q31, [x0, #64]
  stp d8, d9, [sp, #-16]!
  ldar x0, [x1]
  ldarb w2, [sp]
  stlr w3, [x4]
  stlrh w5, [x6]
  ldaddal x0, x1, [x2]
  ldaddal w3, w4, [sp]
  ldaddalb w5, w6, [x7]
  swpal x8, x9, [x10]
  swpalh w11, w12, [x13]
  ldclral x0, x1, [x2]
  ldsetal w0, w1, [x2]
  ldeoral x0, x1, [x2]
  ldadd x0, x1, [x2]
  casal x0, x1, [x2]
  casal w3, w4, [x5]
  casalb w6, w7, [sp]
  cas x8, x9, [x10]
  dmb ish
  dmb ishld
  dmb sy
  isb
  nop
  brk #0
  brk #0xf000
  udf #0
  udf #0x1234
  svc #0x80
  adr x0, .+16
  adr x1, .-3
  adr x2, .+1048575
  adrp x3, #8192
  adrp x4, #0x7ffff000
  adrp x5, #-4096
  b .+8
  b .-4
  b .+0x7fffffc
  bl .+0x1000
  bl .-0x8000000
  b.eq .+8
  b.ne .-8
  b.hs .+0xffffc
  b.lt .-0x100000
  b.vs .+4
  cbz x0, .+12
  cbnz w5, .-12
  tbz x1, #63, .+16
  tbnz w2, #3, .-16
  br x16
  blr x17
  ret
  ret x5
  fmov d0, x1
  fmov x2, d3
  fmov s4, w5
  fmov w6, s7
  fmov d1, d2
  fadd d0, d1, d2
  fadd s3, s4, s5
  fsub d6, d7, d30
  fmul s0, s1, s31
  fdiv d2, d3, d4
  fmaxnm d0, d1, d2
  fmin s0, s1, s2
  fneg d5, d6
  fabs s7, s8
  fsqrt d9, d10
  frintz d0, d1
  frintm s2, s3
  fcmp d0, d1
  fcmp s2, s3
  fcmp d4, #0.0
  fcsel d0, d1, d2, mi
  fcvt d0, s1
  fcvt s2, d3
  fcvtzs x0, d1
  fcvtzu w2, s3
  fcvtzs w4, d5
  scvtf d0, x1
  ucvtf s2, x3
  scvtf d4, w5
  cnt v0.8b, v1.8b
  addv b2, v3.8b
  mov v30.16b, v31.16b
  movz x0, #0
  movn x1, #0
  movz x2, #0x5678
  movk x2, #0x1234, lsl #16
  movz x3, #0xbeef, lsl #32
  movn x4, #0x1233, lsl #16
  movz x5, #0x4444
  movk x5, #0x3333, lsl #16
  movk x5, #0x2222, lsl #32
  movk x5, #0x1111, lsl #48
  movn x6, #0xedcb, lsl #32
  movn x7, #0xedcb, lsl #16
  movk x7, #0x0, lsl #32
