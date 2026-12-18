.text
b #0x7fffffc
b #-0x8000000
bl #-4
b.ne #0xffffc
cbz x3, #-0x100000
adrp x0, #0xfffff000
adrp x0, #-0x100000000
movz x5, #0xbeef, lsl #48
movk x5, #0x1234, lsl #16
ldr q1, [x2, #4080]
ldrh w1, [x2, #4094]
adrp x16, #0
add x16, x16, #0
br x16
