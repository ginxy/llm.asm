// Windows x64. One Q8_K vector shared across contiguous Q4_K rows.
// rcx = weights, rdx = vector, r8 = outputs, r9d = blocks/row, stack = rows.
.intel_syntax noprefix
.section .rdata,"dr"
.p2align 5
.Lshuffle:
.irp i,0,1,2,3,4,5,6,7
    .fill 16,2,0x8000+\i
.endr
.Lmask: .fill 32,1,15
.Lsix:  .fill 16,1,63
.Ltop:  .fill 16,1,48

.text
.globl muse_gemv
.seh_proc muse_gemv
muse_gemv:
    sub rsp,104
    .seh_stackalloc 104
.irp i,6,7,8,9,10,11
    vmovaps [rsp+16*(\i-6)],xmm\i
    .seh_savexmm xmm\i,16*(\i-6)
.endr
    .seh_endprologue
    mov r10d,[rsp+144]
    test r10d,r10d
    jle .Ldone
    test r9d,r9d
    jle .Ldone
    vmovdqa ymm11,[rip+.Lmask]
.Lrow:
    vxorps ymm0,ymm0,ymm0
    vxorps xmm1,xmm1,xmm1
    mov r11,rdx
    mov eax,r9d
.p2align 5
.Lblock:
    // First eight metadata bytes carry six low bits for groups 0..3
    // and two high bits for 4..7. Final four bytes supply paired nibbles.
    vmovdqu xmm2,[rcx+4]
    vpsrlw xmm3,xmm2,2
    vpand xmm3,xmm3,[rip+.Ltop]
    vpshufd xmm4,xmm2,0xaa
    vpsrlw xmm5,xmm4,4
    vpunpckldq xmm4,xmm4,xmm5
    vpand xmm4,xmm4,xmm11
    vpor xmm3,xmm3,xmm4
    vpand xmm2,xmm2,[rip+.Lsix]
    vpunpckldq xmm2,xmm2,xmm3
    vinserti128 ymm2,ymm2,xmm2,1

    // Half scales d and dmin multiplied by the activation scale.
    vmovd xmm3,[rcx]
    vcvtph2ps xmm3,xmm3
    vbroadcastss xmm4,[r11]
    vmulps xmm3,xmm3,xmm4
    vpsrldq xmm4,xmm2,8
    vpmovzxbw xmm4,xmm4
    vmovdqu xmm5,[r11+260]
    vphaddw xmm5,xmm5,[r11+276]
    vpmaddwd xmm5,xmm4,xmm5
    vcvtdq2ps xmm5,xmm5
    vshufps xmm4,xmm3,xmm3,0x55
    vfnmadd231ps xmm1,xmm4,xmm5
    vbroadcastss ymm3,xmm3

    // Four 64-weight groups. Expand each scale directly into 16 words.
.irp j,0,1,2,3
    vmovdqu ymm4,[rcx+16+32*\j]
    vpand ymm5,ymm4,ymm11
    vpsrlw ymm4,ymm4,4
    vpand ymm4,ymm4,ymm11
    vpmaddubsw ymm5,ymm5,[r11+4+64*\j]
    vpmaddubsw ymm4,ymm4,[r11+36+64*\j]
    vpshufb ymm6,ymm2,[rip+.Lshuffle+64*\j]
    vpshufb ymm7,ymm2,[rip+.Lshuffle+64*\j+32]
    vpmaddwd ymm5,ymm5,ymm6
    vpmaddwd ymm4,ymm4,ymm7
    vpaddd ymm8,ymm5,ymm4
.if \j == 0
    vmovdqa ymm9,ymm8
.elseif \j == 2
    vmovdqa ymm10,ymm8
.elseif \j == 1
    vpaddd ymm9,ymm9,ymm8
.else
    vpaddd ymm10,ymm10,ymm8
.endif
.endr
    vpaddd ymm9,ymm9,ymm10
    vcvtdq2ps ymm9,ymm9
    vfmadd231ps ymm0,ymm3,ymm9
    add rcx,144
    add r11,292
    dec eax
    jnz .Lblock
    vextractf128 xmm2,ymm0,1
    vaddps xmm0,xmm0,xmm2
.irp i,0,1
    vmovhlps xmm2,xmm\i,xmm\i
    vaddps xmm\i,xmm\i,xmm2
    vmovshdup xmm2,xmm\i
    vaddss xmm\i,xmm\i,xmm2
.endr
    vaddss xmm0,xmm0,xmm1
    vmovss [r8],xmm0
    add r8,4
    dec r10d
    jnz .Lrow
.Ldone:
.irp i,6,7,8,9,10,11
    vmovaps xmm\i,[rsp+16*(\i-6)]
.endr
    vzeroupper
    add rsp,104
    ret
.seh_endproc
