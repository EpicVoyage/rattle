.text
add x0, x1, #42
sub w2, w3, #1, lsl #12
adds x4, x5, #4095
subs xzr, x6, #7
cmp w6, #4095, lsl #12
add sp, sp, #16
sub sp, sp, #16, lsl #12
mov x29, sp
mov sp, x29
and x0, x1, #0xff
orr w2, wzr, #0x0f0f0f0f
eor x3, x4, #0x5555555555555555
ands xzr, x5, #0x8000000000000000
orr sp, xzr, #0xfffffffffffffff0
and wsp, w7, #0xfffffffe
movz x0, #0x1234, lsl #48
movn w1, #0
movk x2, #0xbeef, lsl #16
movz w3, #0xffff, lsl #16
movn x4, #0x8000, lsl #32
movk w30, #1
sbfm x0, x1, #3, #7
bfm w2, w3, #4, #2
ubfm x4, x5, #60, #59
extr x0, x1, x2, #13
extr w3, w4, w5, #31
lsl x0, x1, #3
lsl w2, w3, #31
lsl x4, x5, #0
lsl x4, x5, #63
lsr x6, x7, #63
lsr w8, w9, #1
asr x10, x11, #32
asr w12, w13, #7
ror x6, x7, #17
ror w8, w9, #5
ubfx x0, x1, #8, #16
sxtb w2, w3
sxtw x0, w1
sxth x0, w1
uxtb w0, w1
uxth w0, w1
sbfx x4, x5, #60, #4
bfi x0, x1, #40, #8
bfxil w2, w3, #0, #1
bfi w2, w3, #31, #1
adr x0, . + 8
adr x1, . - 4
adr x2, . + 1048575
adr x3, . - 1048576
and x0, x1, x2
bic w3, w4, w5, lsl #3
orr x6, x7, x8, lsr #10
orn w9, w10, w11, asr #31
eor x12, x13, x14, ror #63
eon x0, x1, x2
ands w3, w4, w5
bics x6, x7, x8, lsl #1
mvn x9, x10
tst x1, x2
mov x0, x1
mov w2, w3
add x0, x1, x2
sub w3, w4, w5, lsl #31
adds x6, x7, x8, lsr #1
subs w9, w10, w11, asr #2
neg x0, x1
cmp x1, x2
cmp w3, w4
add x0, sp, w1, uxtw
add x2, x3, w4, sxtw #2
sub sp, sp, x5, uxtx
adds x6, x7, w8, uxtb #1
subs w9, w10, w11, sxth #4
add x0, x1, x2, sxtx #3
cmp sp, x3
adc x0, x1, x2
adcs w3, w4, w5
sbc x6, x7, x8
sbcs w9, w10, w11
udiv x0, x1, x2
sdiv w3, w4, w5
lsl x6, x7, x8
lsr w9, w10, w11
asr x12, x13, x14
ror w15, w16, w17
rbit x0, x1
rbit w2, w3
rev16 x4, x5
rev16 w4, w5
rev32 x6, x7
rev x8, x9
rev w10, w11
clz x12, x13
clz w14, w15
cls x16, x17
madd x0, x1, x2, x3
msub w4, w5, w6, w7
smaddl x8, w9, w10, x11
smsubl x0, w1, w2, x3
smulh x12, x13, x14
umaddl x15, w16, w17, x19
umsubl x0, w1, w2, x3
umulh x20, x21, x22
mul x0, x1, x2
mul w3, w4, w5
msub x6, x7, x8, x9
csel x0, x1, x2, eq
csinc w3, w4, w5, ne
csinv x6, x7, x8, hs
csneg w9, w10, w11, lt
csel x12, x13, x14, nv
cset x0, eq
cset w1, hi
cset x2, vs
cset w3, le
cset x4, lo
csetm x2, lt
csetm w5, mi
ccmp x0, x1, #4, ne
ccmn w2, w3, #15, eq
ccmp x4, #31, #0, ge
ccmn w5, #1, #2, lo
b .
bl . - 4
b . + 0x7fffffc
b . - 0x8000000
bl . + 1024
b.eq . + 8
b.ne . - 1048576
b.hi . + 1048572
b.le . + 4
b.ge . - 4
b.vc . + 64
b.al .
cbz x0, . + 16
cbnz w1, . - 8
cbnz x30, . + 1048572
tbz x0, #63, . + 32
tbnz w1, #5, . - 32768
tbz w2, #0, . + 32764
tbnz x3, #32, .
tbz w4, #31, . + 4
br x16
blr x8
ret
ret x1
svc #0x80
svc #0
hvc #1
brk #0
brk #0xf000
hlt #0x3c
udf #0
udf #65535
nop
yield
hint #34
dmb ish
dmb ishld
dmb ishst
dsb ish
dsb sy
isb
mrs x0, nzcv
msr nzcv, x1
mrs x2, tpidr_el0
mrs x3, cntvct_el0
mrs x4, fpcr
msr fpsr, x5
ldr x0, [x1]
ldr x0, [x1, #32760]
str w2, [x3, #16380]
ldrb w4, [x5, #4095]
strb w6, [sp]
ldrh w7, [x8, #8190]
strh w9, [x10, #2]
ldrsb x11, [x12, #1]
ldrsb w13, [x14]
ldrsh x15, [x16, #2]
ldrsh w17, [x19]
ldrsw x20, [x21, #4]
ldr q0, [x1, #65520]
str q2, [sp, #16]
ldr d3, [x4, #8]
str s5, [x6, #4]
ldr b7, [x8, #1]
str h9, [x10, #2]
str x30, [x29, #24]
ldur x0, [x1, #-8]
stur w2, [x3, #255]
ldurb w4, [x5, #-256]
ldursw x6, [x7, #-4]
ldur q8, [x9, #1]
stur d10, [x11, #-1]
ldursh w12, [x13, #3]
ldr x0, [x1], #8
str w2, [x3], #-4
ldrb w4, [x5], #255
ldr q6, [x7], #-256
str x0, [sp, #-16]!
ldr w1, [x2, #4]!
strh w3, [x4, #-2]!
ldr d5, [x6, #8]!
ldr x0, [x1, x2]
ldr x0, [x1, x2, lsl #3]
ldr w3, [x4, w5, uxtw]
ldr w3, [x4, w5, uxtw #2]
strb w6, [x7, x8]
ldrsb x9, [x10, w11, sxtw]
ldrh w12, [x13, x14, sxtx #1]
str q0, [x1, x2, lsl #4]
ldr d1, [x2, w3, sxtw #3]
ldrsw x4, [x5, x6, lsl #2]
str x7, [sp, x8, sxtx]
ldr w0, . + 8
ldr x1, . - 4
ldrsw x2, . + 1048572
ldr s3, . + 4
ldr d4, .
ldr q5, . - 1048576
stp x29, x30, [sp, #-16]!
ldp x29, x30, [sp], #16
stp w0, w1, [x2, #252]
ldp x3, x4, [x5, #-512]
ldpsw x6, x7, [x8, #8]
stp q0, q1, [sp, #-1024]!
ldp d2, d3, [x4], #504
stp s4, s5, [x6, #-256]
ldp q6, q7, [x8, #1008]
ldp w0, w1, [x2], #-4
stp x19, x20, [sp, #16]
ldar x0, [x1]
ldar w2, [x3]
ldarb w4, [x5]
ldarh w6, [sp]
stlr x7, [x8]
stlrb w9, [x10]
stlr w9, [x10]
ldxr x11, [x12]
ldaxr w13, [x14]
stxr w15, x16, [x17]
stlxr w0, w1, [x2]
ldaxrb w3, [x4]
stlxrh w5, w6, [x7]
cas x0, x1, [x2]
casa w3, w4, [x5]
casl x6, x7, [x8]
casal w9, w10, [x11]
casalb w0, w1, [x2]
casah w3, w4, [x5]
ldaddal x0, x1, [x2]
ldadd w3, w4, [x5]
ldclral x6, x7, [x8]
ldeora w9, w10, [x11]
ldsetl x12, x13, [x14]
ldsmax x0, x1, [x2]
ldsmin w3, w4, [x5]
ldumax x6, x7, [x8]
lduminal w9, w10, [x11]
swpal x12, x13, [x14]
swp w0, w1, [x2]
ldaddalb w3, w4, [x5]
swpalh w6, w7, [x8]
ldaddal xzr, xzr, [x2]
fmul d0, d1, d2
fdiv s3, s4, s5
fadd d6, d7, d8
fsub s9, s10, s11
fmax d12, d13, d14
fmin s15, s16, s17
fmaxnm d18, d19, d20
fminnm s21, s22, s23
fnmul d24, d25, d26
fmov d0, d1
fabs s2, s3
fneg d4, d5
fsqrt s6, s7
fcvt s8, d9
fcvt d10, s11
frintn d12, d13
frintp s14, s15
frintm d16, d17
frintz s18, s19
frinta d20, d21
frintx s22, s23
frinti d24, d25
fcmp d0, d1
fcmpe s2, s3
fcmp d4, #0.0
fcmpe s5, #0.0
fcsel d0, d1, d2, eq
fcsel s3, s4, s5, lt
fmadd d0, d1, d2, d3
fmsub s4, s5, s6, s7
fnmadd d8, d9, d10, d11
fnmsub s12, s13, s14, s15
fmov d0, #1.0
fmov s1, #-0.5
fmov d2, #31.0
fmov d3, #0.125
scvtf d0, x1
scvtf s2, w3
ucvtf d4, w5
ucvtf s6, x7
fcvtzs x8, d9
fcvtzs w10, s11
fcvtzu x12, s13
fcvtzu w14, d15
fcvtns x0, d1
fcvtas w2, s3
fcvtms x4, d5
fcvtps w6, s7
fmov x8, d9
fmov w10, s11
fmov d12, x13
fmov s14, w15
fmov x0, v1.d[1]
fmov v2.d[1], x3
cnt v0.8b, v1.8b
addv b2, v3.8b
orr v4.16b, v5.16b, v6.16b
mov v7.16b, v8.16b
eor v9.16b, v10.16b, v11.16b
movi v12.2d, #0
mov v13.d[1], x14
mov v15.d[0], x16
mov x17, v18.d[1]
mov x0, v1.d[0]
movz x9, #0xdef0
movk x9, #0x9abc, lsl #16
movk x9, #0x5678, lsl #32
movk x9, #0x1234, lsl #48
mov x10, #-60876
mov x11, #0x00ff00ff00ff00ff
mov w12, #-1
mov x13, #0
movn x14, #0xedcb
movk x14, #0x0, lsl #32
