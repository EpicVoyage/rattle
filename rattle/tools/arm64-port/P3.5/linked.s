.section __TEXT,__text,regular,pure_instructions
.globl _main
.p2align 2
_main:
    mov w0, #0
    ret
    nop
Lback0:
_back0:
    nop
    .space 1044480
_s0:
    b _hi_code
_s1:
    bl _hi_code
_s2:
    b _hi_code+4
_s3:
    bl _hi_code+4
_s4:
    b _hi_code+64
_s5:
    bl _hi_code+64
_s6:
    b _hi_code+4096
_s7:
    bl _hi_code+4096
_s8:
    b _lo_code
_s9:
    bl _lo_code
_s10:
    b _lo_code+4
_s11:
    bl _lo_code+4
_s12:
    b _lo_code+64
_s13:
    bl _lo_code+64
_s14:
    b _lo_code+4096
_s15:
    bl _lo_code+4096
_s16:
    b _main
_s17:
    bl _main
_s18:
    b _main+8
_s19:
    bl _main+8
_s20:
    b _hi_code_end
_s21:
    bl _hi_code_end
_s22:
    b _hi_code_end+4
_s23:
    bl _hi_code_end+4
_s24:
    b _hi_code_end+64
_s25:
    bl _hi_code_end+64
_s26:
    b _hi_code_end+4096
_s27:
    bl _hi_code_end+4096
_s28:
    adrp x20, _hi_data+7@PAGE
    add x10, x20, _hi_data+7@PAGEOFF
_s29:
    adrp x10, _hi_data+4096@PAGE
    add x4, x10, _hi_data+4096@PAGEOFF
_s30:
    adrp x13, _hi_data@PAGE
    add x8, x13, _hi_data@PAGEOFF
_s31:
    adrp x19, _hi_data+4097@PAGE
    add x8, x19, _hi_data+4097@PAGEOFF
_s32:
    adrp x30, _hi_data+1@PAGE
    add x21, x30, _hi_data+1@PAGEOFF
_s33:
    adrp x11, _hi_data@PAGE
    add x0, x11, _hi_data@PAGEOFF
_s34:
    adrp x3, _lo_data+4097@PAGE
    add x15, x3, _lo_data+4097@PAGEOFF
_s35:
    adrp x0, _lo_data+100@PAGE
    add x10, x0, _lo_data+100@PAGEOFF
_s36:
    adrp x1, _lo_data+4095@PAGE
    add x0, x1, _lo_data+4095@PAGEOFF
_s37:
    adrp x10, _lo_data+7@PAGE
    add x2, x10, _lo_data+7@PAGEOFF
_s38:
    adrp x10, _lo_data+1@PAGE
    add x5, x10, _lo_data+1@PAGEOFF
_s39:
    adrp x15, _lo_data+1@PAGE
    add x11, x15, _lo_data+1@PAGEOFF
_s40:
    adrp x9, _near_data+1@PAGE
    add x5, x9, _near_data+1@PAGEOFF
_s41:
    adrp x29, _near_data+100@PAGE
    add x4, x29, _near_data+100@PAGEOFF
_s42:
    adrp x15, _near_data+12345@PAGE
    add x10, x15, _near_data+12345@PAGEOFF
_s43:
    adrp x27, _near_data@PAGE
    add x12, x27, _near_data@PAGEOFF
_s44:
    adrp x8, _near_data+100@PAGE
    add x27, x8, _near_data+100@PAGEOFF
_s45:
    adrp x19, _near_data@PAGE
    add x20, x19, _near_data@PAGEOFF
_s46:
    adrp x3, _hi_code+4096@PAGE
    add x29, x3, _hi_code+4096@PAGEOFF
_s47:
    adrp x20, _hi_code@PAGE
    add x15, x20, _hi_code@PAGEOFF
_s48:
    adrp x2, _hi_code+12344@PAGE
    add x12, x2, _hi_code+12344@PAGEOFF
_s49:
    adrp x6, _hi_code+12344@PAGE
    add x14, x6, _hi_code+12344@PAGEOFF
_s50:
    adrp x29, _hi_code+4096@PAGE
    add x0, x29, _hi_code+4096@PAGEOFF
_s51:
    adrp x21, _hi_code+4092@PAGE
    add x7, x21, _hi_code+4092@PAGEOFF
_s52:
    adrp x21, _lo_code@PAGE
    add x5, x21, _lo_code@PAGEOFF
_s53:
    adrp x29, _lo_code@PAGE
    add x2, x29, _lo_code@PAGEOFF
_s54:
    adrp x3, _lo_code+4@PAGE
    add x30, x3, _lo_code+4@PAGEOFF
_s55:
    adrp x0, _lo_code+100@PAGE
    add x4, x0, _lo_code+100@PAGEOFF
_s56:
    adrp x27, _lo_code@PAGE
    add x27, x27, _lo_code@PAGEOFF
_s57:
    adrp x29, _lo_code+4@PAGE
    add x14, x29, _lo_code+4@PAGEOFF
_s58:
    adrp x20, _hi_data+7241@PAGE
    ldrb w9, [x20, _hi_data+7241@PAGEOFF]
_s59:
    adrp x12, _hi_data+6385@PAGE
    ldrb w1, [x12, _hi_data+6385@PAGEOFF]
_s60:
    adrp x19, _hi_data+2780@PAGE
    ldrsb x8, [x19, _hi_data+2780@PAGEOFF]
_s61:
    adrp x10, _hi_data+4751@PAGE
    ldrsb x15, [x10, _hi_data+4751@PAGEOFF]
_s62:
    adrp x15, _hi_data+5638@PAGE
    strb w3, [x15, _hi_data+5638@PAGEOFF]
_s63:
    adrp x20, _hi_data+5753@PAGE
    strb w2, [x20, _hi_data+5753@PAGEOFF]
_s64:
    adrp x14, _hi_data+59@PAGE
    ldr b12, [x14, _hi_data+59@PAGEOFF]
_s65:
    adrp x14, _hi_data+1689@PAGE
    ldr b14, [x14, _hi_data+1689@PAGEOFF]
_s66:
    adrp x7, _hi_data+2654@PAGE
    ldrh w11, [x7, _hi_data+2654@PAGEOFF]
_s67:
    adrp x14, _hi_data+3984@PAGE
    ldrh w3, [x14, _hi_data+3984@PAGEOFF]
_s68:
    adrp x9, _hi_data+4084@PAGE
    ldrsh w3, [x9, _hi_data+4084@PAGEOFF]
_s69:
    adrp x13, _hi_data+6752@PAGE
    ldrsh w1, [x13, _hi_data+6752@PAGEOFF]
_s70:
    adrp x11, _hi_data+436@PAGE
    strh w14, [x11, _hi_data+436@PAGEOFF]
_s71:
    adrp x5, _hi_data+8082@PAGE
    strh w3, [x5, _hi_data+8082@PAGEOFF]
_s72:
    adrp x10, _hi_data+4032@PAGE
    ldr h3, [x10, _hi_data+4032@PAGEOFF]
_s73:
    adrp x29, _hi_data+3984@PAGE
    ldr h14, [x29, _hi_data+3984@PAGEOFF]
_s74:
    adrp x4, _hi_data+6540@PAGE
    ldr w6, [x4, _hi_data+6540@PAGEOFF]
_s75:
    adrp x6, _hi_data+3756@PAGE
    ldr w8, [x6, _hi_data+3756@PAGEOFF]
_s76:
    adrp x20, _hi_data+7420@PAGE
    ldrsw x12, [x20, _hi_data+7420@PAGEOFF]
_s77:
    adrp x6, _hi_data+7228@PAGE
    ldrsw x4, [x6, _hi_data+7228@PAGEOFF]
_s78:
    adrp x3, _hi_data+3428@PAGE
    str w14, [x3, _hi_data+3428@PAGEOFF]
_s79:
    adrp x21, _hi_data+5868@PAGE
    str w0, [x21, _hi_data+5868@PAGEOFF]
_s80:
    adrp x13, _hi_data+3612@PAGE
    ldr s8, [x13, _hi_data+3612@PAGEOFF]
_s81:
    adrp x6, _hi_data+5988@PAGE
    ldr s11, [x6, _hi_data+5988@PAGEOFF]
_s82:
    adrp x1, _hi_data+840@PAGE
    ldr x5, [x1, _hi_data+840@PAGEOFF]
_s83:
    adrp x14, _hi_data+4720@PAGE
    ldr x10, [x14, _hi_data+4720@PAGEOFF]
_s84:
    adrp x3, _hi_data+6384@PAGE
    str x2, [x3, _hi_data+6384@PAGEOFF]
_s85:
    adrp x21, _hi_data+856@PAGE
    str x15, [x21, _hi_data+856@PAGEOFF]
_s86:
    adrp x1, _hi_data+7008@PAGE
    ldr d12, [x1, _hi_data+7008@PAGEOFF]
_s87:
    adrp x0, _hi_data+4288@PAGE
    ldr d11, [x0, _hi_data+4288@PAGEOFF]
_s88:
    adrp x0, _hi_data+2264@PAGE
    str d4, [x0, _hi_data+2264@PAGEOFF]
_s89:
    adrp x14, _hi_data+2008@PAGE
    str d15, [x14, _hi_data+2008@PAGEOFF]
_s90:
    adrp x9, _hi_data+7504@PAGE
    ldr q10, [x9, _hi_data+7504@PAGEOFF]
_s91:
    adrp x12, _hi_data+464@PAGE
    ldr q3, [x12, _hi_data+464@PAGEOFF]
_s92:
    adrp x21, _hi_data+2464@PAGE
    str q2, [x21, _hi_data+2464@PAGEOFF]
_s93:
    adrp x11, _hi_data+640@PAGE
    str q9, [x11, _hi_data+640@PAGEOFF]
_s94:
    adrp x6, _lo_data+7348@PAGE
    ldrb w10, [x6, _lo_data+7348@PAGEOFF]
_s95:
    adrp x28, _lo_data+6352@PAGE
    ldrb w11, [x28, _lo_data+6352@PAGEOFF]
_s96:
    adrp x13, _lo_data+1001@PAGE
    ldrsb x2, [x13, _lo_data+1001@PAGEOFF]
_s97:
    adrp x3, _lo_data+1090@PAGE
    ldrsb x11, [x3, _lo_data+1090@PAGEOFF]
_s98:
    adrp x1, _lo_data+6935@PAGE
    strb w6, [x1, _lo_data+6935@PAGEOFF]
_s99:
    adrp x7, _lo_data+6146@PAGE
    strb w2, [x7, _lo_data+6146@PAGEOFF]
_s100:
    adrp x9, _lo_data+5820@PAGE
    ldr b2, [x9, _lo_data+5820@PAGEOFF]
_s101:
    adrp x21, _lo_data+2492@PAGE
    ldr b10, [x21, _lo_data+2492@PAGEOFF]
_s102:
    adrp x8, _lo_data+4532@PAGE
    ldrh w15, [x8, _lo_data+4532@PAGEOFF]
_s103:
    adrp x5, _lo_data+7304@PAGE
    ldrh w6, [x5, _lo_data+7304@PAGEOFF]
_s104:
    adrp x14, _lo_data+1166@PAGE
    ldrsh w11, [x14, _lo_data+1166@PAGEOFF]
_s105:
    adrp x15, _lo_data+8090@PAGE
    ldrsh w5, [x15, _lo_data+8090@PAGEOFF]
_s106:
    adrp x4, _lo_data+6866@PAGE
    strh w11, [x4, _lo_data+6866@PAGEOFF]
_s107:
    adrp x19, _lo_data+6984@PAGE
    strh w4, [x19, _lo_data+6984@PAGEOFF]
_s108:
    adrp x7, _lo_data+3428@PAGE
    ldr h1, [x7, _lo_data+3428@PAGEOFF]
_s109:
    adrp x7, _lo_data+3800@PAGE
    ldr h8, [x7, _lo_data+3800@PAGEOFF]
_s110:
    adrp x0, _lo_data+676@PAGE
    ldr w5, [x0, _lo_data+676@PAGEOFF]
_s111:
    adrp x9, _lo_data+3028@PAGE
    ldr w14, [x9, _lo_data+3028@PAGEOFF]
_s112:
    adrp x9, _lo_data+8116@PAGE
    ldrsw x10, [x9, _lo_data+8116@PAGEOFF]
_s113:
    adrp x1, _lo_data+5116@PAGE
    ldrsw x13, [x1, _lo_data+5116@PAGEOFF]
_s114:
    adrp x10, _lo_data+8188@PAGE
    str w8, [x10, _lo_data+8188@PAGEOFF]
_s115:
    adrp x27, _lo_data+4364@PAGE
    str w11, [x27, _lo_data+4364@PAGEOFF]
_s116:
    adrp x21, _lo_data+2884@PAGE
    ldr s5, [x21, _lo_data+2884@PAGEOFF]
_s117:
    adrp x9, _lo_data+6376@PAGE
    ldr s4, [x9, _lo_data+6376@PAGEOFF]
_s118:
    adrp x6, _lo_data+1824@PAGE
    ldr x6, [x6, _lo_data+1824@PAGEOFF]
_s119:
    adrp x2, _lo_data+3080@PAGE
    ldr x11, [x2, _lo_data+3080@PAGEOFF]
_s120:
    adrp x5, _lo_data+2312@PAGE
    str x5, [x5, _lo_data+2312@PAGEOFF]
_s121:
    adrp x8, _lo_data+7408@PAGE
    str x15, [x8, _lo_data+7408@PAGEOFF]
_s122:
    adrp x4, _lo_data+3312@PAGE
    ldr d10, [x4, _lo_data+3312@PAGEOFF]
_s123:
    adrp x21, _lo_data+7784@PAGE
    ldr d0, [x21, _lo_data+7784@PAGEOFF]
_s124:
    adrp x14, _lo_data+6784@PAGE
    str d9, [x14, _lo_data+6784@PAGEOFF]
_s125:
    adrp x27, _lo_data+7920@PAGE
    str d3, [x27, _lo_data+7920@PAGEOFF]
_s126:
    adrp x13, _lo_data+7488@PAGE
    ldr q4, [x13, _lo_data+7488@PAGEOFF]
_s127:
    adrp x28, _lo_data+4720@PAGE
    ldr q10, [x28, _lo_data+4720@PAGEOFF]
_s128:
    adrp x1, _lo_data+8032@PAGE
    str q4, [x1, _lo_data+8032@PAGEOFF]
_s129:
    adrp x21, _lo_data+5104@PAGE
    str q7, [x21, _lo_data+5104@PAGEOFF]
_s130:
    adrp x21, _near_data+1041@PAGE
    ldrb w2, [x21, _near_data+1041@PAGEOFF]
_s131:
    adrp x5, _near_data+5994@PAGE
    ldrb w4, [x5, _near_data+5994@PAGEOFF]
_s132:
    adrp x9, _near_data+3297@PAGE
    ldrsb x0, [x9, _near_data+3297@PAGEOFF]
_s133:
    adrp x2, _near_data+4086@PAGE
    ldrsb x6, [x2, _near_data+4086@PAGEOFF]
_s134:
    adrp x4, _near_data+4138@PAGE
    strb w11, [x4, _near_data+4138@PAGEOFF]
_s135:
    adrp x27, _near_data+2460@PAGE
    strb w4, [x27, _near_data+2460@PAGEOFF]
_s136:
    adrp x0, _near_data+7574@PAGE
    ldr b10, [x0, _near_data+7574@PAGEOFF]
_s137:
    adrp x8, _near_data+906@PAGE
    ldr b5, [x8, _near_data+906@PAGEOFF]
_s138:
    adrp x14, _near_data+6548@PAGE
    ldrh w15, [x14, _near_data+6548@PAGEOFF]
_s139:
    adrp x10, _near_data+6038@PAGE
    ldrh w12, [x10, _near_data+6038@PAGEOFF]
_s140:
    adrp x8, _near_data+458@PAGE
    ldrsh w2, [x8, _near_data+458@PAGEOFF]
_s141:
    adrp x27, _near_data+6778@PAGE
    ldrsh w15, [x27, _near_data+6778@PAGEOFF]
_s142:
    adrp x29, _near_data+4204@PAGE
    strh w8, [x29, _near_data+4204@PAGEOFF]
_s143:
    adrp x19, _near_data+6460@PAGE
    strh w11, [x19, _near_data+6460@PAGEOFF]
_s144:
    adrp x2, _near_data+4770@PAGE
    ldr h7, [x2, _near_data+4770@PAGEOFF]
_s145:
    adrp x11, _near_data+1422@PAGE
    ldr h14, [x11, _near_data+1422@PAGEOFF]
_s146:
    adrp x10, _near_data+3128@PAGE
    ldr w6, [x10, _near_data+3128@PAGEOFF]
_s147:
    adrp x19, _near_data+1264@PAGE
    ldr w12, [x19, _near_data+1264@PAGEOFF]
_s148:
    adrp x0, _near_data+2128@PAGE
    ldrsw x15, [x0, _near_data+2128@PAGEOFF]
_s149:
    adrp x6, _near_data+2308@PAGE
    ldrsw x4, [x6, _near_data+2308@PAGEOFF]
_s150:
    adrp x20, _near_data+2672@PAGE
    str w14, [x20, _near_data+2672@PAGEOFF]
_s151:
    adrp x29, _near_data+3568@PAGE
    str w8, [x29, _near_data+3568@PAGEOFF]
_s152:
    adrp x3, _near_data+4056@PAGE
    ldr s9, [x3, _near_data+4056@PAGEOFF]
_s153:
    adrp x27, _near_data+4108@PAGE
    ldr s7, [x27, _near_data+4108@PAGEOFF]
_s154:
    adrp x20, _near_data+7664@PAGE
    ldr x12, [x20, _near_data+7664@PAGEOFF]
_s155:
    adrp x13, _near_data+3488@PAGE
    ldr x9, [x13, _near_data+3488@PAGEOFF]
_s156:
    adrp x3, _near_data+5376@PAGE
    str x2, [x3, _near_data+5376@PAGEOFF]
_s157:
    adrp x0, _near_data+6344@PAGE
    str x10, [x0, _near_data+6344@PAGEOFF]
_s158:
    adrp x19, _near_data+728@PAGE
    ldr d4, [x19, _near_data+728@PAGEOFF]
_s159:
    adrp x5, _near_data+7952@PAGE
    ldr d10, [x5, _near_data+7952@PAGEOFF]
_s160:
    adrp x5, _near_data+2936@PAGE
    str d13, [x5, _near_data+2936@PAGEOFF]
_s161:
    adrp x0, _near_data+5712@PAGE
    str d4, [x0, _near_data+5712@PAGEOFF]
_s162:
    adrp x19, _near_data+6560@PAGE
    ldr q12, [x19, _near_data+6560@PAGEOFF]
_s163:
    adrp x6, _near_data+2016@PAGE
    ldr q8, [x6, _near_data+2016@PAGEOFF]
_s164:
    adrp x4, _near_data+5584@PAGE
    str q12, [x4, _near_data+5584@PAGEOFF]
_s165:
    adrp x21, _near_data+704@PAGE
    str q9, [x21, _near_data+704@PAGEOFF]
_s166:
    cbz x5, Lback0
_s167:
    b.lo Lback0
_s168:
    b.eq Lback0
_s169:
    cbz x13, Lback0
_s170:
    ldr w11, Lback0
_s171:
    b.lt Lback0
_s172:
    cbz x0, Lback0
_s173:
    cbnz w12, Lback0
_s174:
    ldr x2, Lback0
_s175:
    ldr x0, Lback0
_s176:
    ldr x5, Lback0
_s177:
    ldr w0, Lback0
_s178:
    ldr x8, Lfwd0
_s179:
    ldr w14, Lfwd0
_s180:
    cbnz w10, Lfwd0
_s181:
    b.al Lfwd0
_s182:
    b Lfwd0
_s183:
    b Lfwd0
_s184:
    b Lfwd0
_s185:
    b Lfwd0
_s186:
    cbz x0, Lfwd0
_s187:
    b.le Lfwd0
_s188:
    cbz x13, Lfwd0
_s189:
    b.gt Lfwd0
    .space 1044416
Lfwd0:
_fwd0:
    nop
    ret

.section __TEXT,__zeros,regular,pure_instructions
.p2align 2
_z0:
    b #0
_z1:
    bl #0
_z2:
    b #0
_z3:
    bl #0
_z4:
    b #0
_z5:
    bl #0
_z6:
    b #0
_z7:
    bl #0
_z8:
    b #0
_z9:
    bl #0
_z10:
    b #0
_z11:
    bl #0
_z12:
    b #0
_z13:
    bl #0
_z14:
    b #0
_z15:
    bl #0
_z16:
    b #0
_z17:
    bl #0
_z18:
    b #0
_z19:
    bl #0
_z20:
    b #0
_z21:
    bl #0
_z22:
    b #0
_z23:
    bl #0
_z24:
    b #0
_z25:
    bl #0
_z26:
    b #0
_z27:
    bl #0
_z28:
    adrp x20, #0
    add x10, x20, #0
_z29:
    adrp x10, #0
    add x4, x10, #0
_z30:
    adrp x13, #0
    add x8, x13, #0
_z31:
    adrp x19, #0
    add x8, x19, #0
_z32:
    adrp x30, #0
    add x21, x30, #0
_z33:
    adrp x11, #0
    add x0, x11, #0
_z34:
    adrp x3, #0
    add x15, x3, #0
_z35:
    adrp x0, #0
    add x10, x0, #0
_z36:
    adrp x1, #0
    add x0, x1, #0
_z37:
    adrp x10, #0
    add x2, x10, #0
_z38:
    adrp x10, #0
    add x5, x10, #0
_z39:
    adrp x15, #0
    add x11, x15, #0
_z40:
    adrp x9, #0
    add x5, x9, #0
_z41:
    adrp x29, #0
    add x4, x29, #0
_z42:
    adrp x15, #0
    add x10, x15, #0
_z43:
    adrp x27, #0
    add x12, x27, #0
_z44:
    adrp x8, #0
    add x27, x8, #0
_z45:
    adrp x19, #0
    add x20, x19, #0
_z46:
    adrp x3, #0
    add x29, x3, #0
_z47:
    adrp x20, #0
    add x15, x20, #0
_z48:
    adrp x2, #0
    add x12, x2, #0
_z49:
    adrp x6, #0
    add x14, x6, #0
_z50:
    adrp x29, #0
    add x0, x29, #0
_z51:
    adrp x21, #0
    add x7, x21, #0
_z52:
    adrp x21, #0
    add x5, x21, #0
_z53:
    adrp x29, #0
    add x2, x29, #0
_z54:
    adrp x3, #0
    add x30, x3, #0
_z55:
    adrp x0, #0
    add x4, x0, #0
_z56:
    adrp x27, #0
    add x27, x27, #0
_z57:
    adrp x29, #0
    add x14, x29, #0
_z58:
    adrp x20, #0
    ldrb w9, [x20, #0]
_z59:
    adrp x12, #0
    ldrb w1, [x12, #0]
_z60:
    adrp x19, #0
    ldrsb x8, [x19, #0]
_z61:
    adrp x10, #0
    ldrsb x15, [x10, #0]
_z62:
    adrp x15, #0
    strb w3, [x15, #0]
_z63:
    adrp x20, #0
    strb w2, [x20, #0]
_z64:
    adrp x14, #0
    ldr b12, [x14, #0]
_z65:
    adrp x14, #0
    ldr b14, [x14, #0]
_z66:
    adrp x7, #0
    ldrh w11, [x7, #0]
_z67:
    adrp x14, #0
    ldrh w3, [x14, #0]
_z68:
    adrp x9, #0
    ldrsh w3, [x9, #0]
_z69:
    adrp x13, #0
    ldrsh w1, [x13, #0]
_z70:
    adrp x11, #0
    strh w14, [x11, #0]
_z71:
    adrp x5, #0
    strh w3, [x5, #0]
_z72:
    adrp x10, #0
    ldr h3, [x10, #0]
_z73:
    adrp x29, #0
    ldr h14, [x29, #0]
_z74:
    adrp x4, #0
    ldr w6, [x4, #0]
_z75:
    adrp x6, #0
    ldr w8, [x6, #0]
_z76:
    adrp x20, #0
    ldrsw x12, [x20, #0]
_z77:
    adrp x6, #0
    ldrsw x4, [x6, #0]
_z78:
    adrp x3, #0
    str w14, [x3, #0]
_z79:
    adrp x21, #0
    str w0, [x21, #0]
_z80:
    adrp x13, #0
    ldr s8, [x13, #0]
_z81:
    adrp x6, #0
    ldr s11, [x6, #0]
_z82:
    adrp x1, #0
    ldr x5, [x1, #0]
_z83:
    adrp x14, #0
    ldr x10, [x14, #0]
_z84:
    adrp x3, #0
    str x2, [x3, #0]
_z85:
    adrp x21, #0
    str x15, [x21, #0]
_z86:
    adrp x1, #0
    ldr d12, [x1, #0]
_z87:
    adrp x0, #0
    ldr d11, [x0, #0]
_z88:
    adrp x0, #0
    str d4, [x0, #0]
_z89:
    adrp x14, #0
    str d15, [x14, #0]
_z90:
    adrp x9, #0
    ldr q10, [x9, #0]
_z91:
    adrp x12, #0
    ldr q3, [x12, #0]
_z92:
    adrp x21, #0
    str q2, [x21, #0]
_z93:
    adrp x11, #0
    str q9, [x11, #0]
_z94:
    adrp x6, #0
    ldrb w10, [x6, #0]
_z95:
    adrp x28, #0
    ldrb w11, [x28, #0]
_z96:
    adrp x13, #0
    ldrsb x2, [x13, #0]
_z97:
    adrp x3, #0
    ldrsb x11, [x3, #0]
_z98:
    adrp x1, #0
    strb w6, [x1, #0]
_z99:
    adrp x7, #0
    strb w2, [x7, #0]
_z100:
    adrp x9, #0
    ldr b2, [x9, #0]
_z101:
    adrp x21, #0
    ldr b10, [x21, #0]
_z102:
    adrp x8, #0
    ldrh w15, [x8, #0]
_z103:
    adrp x5, #0
    ldrh w6, [x5, #0]
_z104:
    adrp x14, #0
    ldrsh w11, [x14, #0]
_z105:
    adrp x15, #0
    ldrsh w5, [x15, #0]
_z106:
    adrp x4, #0
    strh w11, [x4, #0]
_z107:
    adrp x19, #0
    strh w4, [x19, #0]
_z108:
    adrp x7, #0
    ldr h1, [x7, #0]
_z109:
    adrp x7, #0
    ldr h8, [x7, #0]
_z110:
    adrp x0, #0
    ldr w5, [x0, #0]
_z111:
    adrp x9, #0
    ldr w14, [x9, #0]
_z112:
    adrp x9, #0
    ldrsw x10, [x9, #0]
_z113:
    adrp x1, #0
    ldrsw x13, [x1, #0]
_z114:
    adrp x10, #0
    str w8, [x10, #0]
_z115:
    adrp x27, #0
    str w11, [x27, #0]
_z116:
    adrp x21, #0
    ldr s5, [x21, #0]
_z117:
    adrp x9, #0
    ldr s4, [x9, #0]
_z118:
    adrp x6, #0
    ldr x6, [x6, #0]
_z119:
    adrp x2, #0
    ldr x11, [x2, #0]
_z120:
    adrp x5, #0
    str x5, [x5, #0]
_z121:
    adrp x8, #0
    str x15, [x8, #0]
_z122:
    adrp x4, #0
    ldr d10, [x4, #0]
_z123:
    adrp x21, #0
    ldr d0, [x21, #0]
_z124:
    adrp x14, #0
    str d9, [x14, #0]
_z125:
    adrp x27, #0
    str d3, [x27, #0]
_z126:
    adrp x13, #0
    ldr q4, [x13, #0]
_z127:
    adrp x28, #0
    ldr q10, [x28, #0]
_z128:
    adrp x1, #0
    str q4, [x1, #0]
_z129:
    adrp x21, #0
    str q7, [x21, #0]
_z130:
    adrp x21, #0
    ldrb w2, [x21, #0]
_z131:
    adrp x5, #0
    ldrb w4, [x5, #0]
_z132:
    adrp x9, #0
    ldrsb x0, [x9, #0]
_z133:
    adrp x2, #0
    ldrsb x6, [x2, #0]
_z134:
    adrp x4, #0
    strb w11, [x4, #0]
_z135:
    adrp x27, #0
    strb w4, [x27, #0]
_z136:
    adrp x0, #0
    ldr b10, [x0, #0]
_z137:
    adrp x8, #0
    ldr b5, [x8, #0]
_z138:
    adrp x14, #0
    ldrh w15, [x14, #0]
_z139:
    adrp x10, #0
    ldrh w12, [x10, #0]
_z140:
    adrp x8, #0
    ldrsh w2, [x8, #0]
_z141:
    adrp x27, #0
    ldrsh w15, [x27, #0]
_z142:
    adrp x29, #0
    strh w8, [x29, #0]
_z143:
    adrp x19, #0
    strh w11, [x19, #0]
_z144:
    adrp x2, #0
    ldr h7, [x2, #0]
_z145:
    adrp x11, #0
    ldr h14, [x11, #0]
_z146:
    adrp x10, #0
    ldr w6, [x10, #0]
_z147:
    adrp x19, #0
    ldr w12, [x19, #0]
_z148:
    adrp x0, #0
    ldrsw x15, [x0, #0]
_z149:
    adrp x6, #0
    ldrsw x4, [x6, #0]
_z150:
    adrp x20, #0
    str w14, [x20, #0]
_z151:
    adrp x29, #0
    str w8, [x29, #0]
_z152:
    adrp x3, #0
    ldr s9, [x3, #0]
_z153:
    adrp x27, #0
    ldr s7, [x27, #0]
_z154:
    adrp x20, #0
    ldr x12, [x20, #0]
_z155:
    adrp x13, #0
    ldr x9, [x13, #0]
_z156:
    adrp x3, #0
    str x2, [x3, #0]
_z157:
    adrp x0, #0
    str x10, [x0, #0]
_z158:
    adrp x19, #0
    ldr d4, [x19, #0]
_z159:
    adrp x5, #0
    ldr d10, [x5, #0]
_z160:
    adrp x5, #0
    str d13, [x5, #0]
_z161:
    adrp x0, #0
    str d4, [x0, #0]
_z162:
    adrp x19, #0
    ldr q12, [x19, #0]
_z163:
    adrp x6, #0
    ldr q8, [x6, #0]
_z164:
    adrp x4, #0
    str q12, [x4, #0]
_z165:
    adrp x21, #0
    str q9, [x21, #0]
_z166:
    cbz x5, #0
_z167:
    b.lo #0
_z168:
    b.eq #0
_z169:
    cbz x13, #0
_z170:
    ldr w11, #0
_z171:
    b.lt #0
_z172:
    cbz x0, #0
_z173:
    cbnz w12, #0
_z174:
    ldr x2, #0
_z175:
    ldr x0, #0
_z176:
    ldr x5, #0
_z177:
    ldr w0, #0
_z178:
    ldr x8, #0
_z179:
    ldr w14, #0
_z180:
    cbnz w10, #0
_z181:
    b.al #0
_z182:
    b #0
_z183:
    b #0
_z184:
    b #0
_z185:
    b #0
_z186:
    cbz x0, #0
_z187:
    b.le #0
_z188:
    cbz x13, #0
_z189:
    b.gt #0

.section __FARHI,__code,regular,pure_instructions
.globl _hi_code
.p2align 4
_hi_code:
    mov w0, #7
    ret
    .space 4096
.globl _hi_code_end
_hi_code_end:
    ret

.section __FARLO,__code,regular,pure_instructions
.globl _lo_code
.p2align 4
    .space 256
_lo_code:
    mov w0, #9
    ret
    .space 4096

.section __DHI,__data
.globl _hi_data
.p2align 4
    .space 4096
_hi_data:
    .space 16384

.section __DLO,__data
.globl _lo_data
.p2align 4
    .space 4096
_lo_data:
    .space 16384

.section __DATA,__data
.globl _near_data
.p2align 4
    .space 4096
_near_data:
    .space 16384

.section __DATA,__ptrs
.p2align 3
_p0:
    .quad _hi_data
_p1:
    .quad _lo_data+24
_p2:
    .quad _near_data-8
_p3:
    .quad _hi_code
_p4:
    .quad _main
_p5:
    .quad _lo_code+4
