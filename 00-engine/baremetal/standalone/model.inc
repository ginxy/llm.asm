; Conditional next-word decoder. All weights live in the read-only EFI image.
; h = ReLU(mean(prompt embeddings) + prev_token + position)
; next = argmax(output_matrix * h), with token zero used as BOS/EOS.
%include "build/standalone/vocab.inc"
align 16, db 0
nn_a: incbin "build/standalone/weights.bin"
nn_b equ nn_a + (NN_IN + NN_OUT + NN_STEPS) * NN_WIDTH * 4
%if ($-nn_a) != (NN_IN + NN_OUT*2 + NN_STEPS)*NN_WIDTH*4
    %error Invalid network dimensions
%endif
nn_model: db 'model',0
nn_infer: db 'infer',0
nn_diag: db 'diag',0
nn_log: db 'log',0
nn_intro: db 'Onboard CPU model / 33504 FP32 parameters / NASM / no server',13,10,0
nn_label: db 'CPU > ',0
nn_limit: db '[generation stopped]',13,10,0
nn_unknown: db 'Unknown topic. Try ask model, ask boot, ask keyboard or ask gpu.',13,10,0
nn_good: db 'CPU inference PASS / greedy decoding',13,10,0
nn_bad: db 'CPU inference FAIL',13,10,0
nn_ask_net: db 'network',0
nn_ask_gpu: db 'gpu',0
nn_ask_none: db 'nogpu',0
nn_ask_key: db 'keyboard',0
nn_success: db 'ready',0
nn_info:
    say nn_intro
    ret

; rsi = NUL-terminated ASCII prompt. Accept alphanumeric words.
nn_answer:
    lea rdi,[nn_prompt]
    mov ecx,NN_WIDTH
    xor eax,eax
    rep stosd
    xor r12d,r12d
.scan:
    mov al,[rsi]
    test al,al
    jz .encode
    mov rdx,rsi
.word:
    mov al,[rsi]
    cmp al,'0'
    jb .end
    cmp al,'9'
    jbe .next
    or al,32
    cmp al,'a'
    jb .end
    cmp al,'z'
    ja .end
.next:
    inc rsi
    jmp .word
.end:
    mov r8,rsi
    sub r8,rdx
    jnz .look
    inc rsi
    jmp .scan
.look:
    lea rdi,[nn_inputs]
    xor r9d,r9d
.compare:
    xor ecx,ecx
.char:
    cmp rcx,r8
    je .length
    mov al,[rdx+rcx]
    or al,32
    cmp al,[rdi+rcx]
    jne .skip
    inc ecx
    jmp .char
.length:
    cmp byte [rdi+rcx],0
    je .found
.skip:
    cmp byte [rdi],0
    lea rdi,[rdi+1]
    jne .skip
    inc r9d
    cmp r9d,NN_IN
    jb .compare
    jmp .scan
.found:
    inc r12d
    imul eax,r9d,NN_WIDTH*4
    lea rdi,[nn_a]
    add rdi,rax
    lea rbx,[nn_prompt]
    xor ecx,ecx
.add:
    movaps xmm0,[rdi+rcx]
    addps xmm0,[rbx+rcx]
    movaps [rbx+rcx],xmm0
    add ecx,16
    cmp ecx,NN_WIDTH*4
    jb .add
    jmp .scan
.encode:
    test r12d,r12d
    jnz .start
    say nn_unknown
    ret
.start:
    say nn_label
    cvtsi2ss xmm5,r12d
    shufps xmm5,xmm5,0
    xor r12d,r12d                       ; position
    xor r13d,r13d                       ; previous token
    mov r15d,2166136261                 ; fingerprint the generated token IDs
.token:
    lea rsi,[nn_a+NN_IN*NN_WIDTH*4]
    imul eax,r13d,NN_WIDTH*4
    lea rdi,[rsi+rax]
    imul eax,r12d,NN_WIDTH*4
    lea rsi,[rsi+rax+NN_OUT*NN_WIDTH*4]
    lea rbx,[nn_prompt]
    lea rdx,[nn_hidden]
    xorps xmm4,xmm4
    xor ecx,ecx
.hidden:
    movaps xmm0,[rbx+rcx]
    divps xmm0,xmm5
    addps xmm0,[rdi+rcx]
    addps xmm0,[rsi+rcx]
    maxps xmm0,xmm4
    movaps [rdx+rcx],xmm0
    add ecx,16
    cmp ecx,NN_WIDTH*4
    jb .hidden
    lea rdi,[nn_b]
    xor r8d,r8d
    mov eax,0xff800000
    movd xmm3,eax
.logits:
    xorps xmm0,xmm0
    xor ecx,ecx
.dot:
    movaps xmm1,[rdi+rcx]
    mulps xmm1,[rdx+rcx]
    addps xmm0,xmm1
    add ecx,16
    cmp ecx,NN_WIDTH*4
    jb .dot
    movhlps xmm1,xmm0
    addps xmm0,xmm1
    movaps xmm1,xmm0
    shufps xmm1,xmm1,0x55
    addss xmm0,xmm1
    ucomiss xmm0,xmm3
    jbe .less
    movss xmm3,xmm0
    mov r13d,r8d
.less:
    add rdi,NN_WIDTH*4
    inc r8d
    cmp r8d,NN_OUT
    jb .logits
    test r13d,r13d
    jz .eos
    xor r15d,r13d
    imul r15d,16777619
    test r12d,r12d
    jz .first
    mov al,' '
    call emit
.first:
    lea rdi,[nn_outputs]
    mov ecx,r13d
.find:
    cmp byte [rdi],0
    lea rdi,[rdi+1]
    jne .find
    loop .find
    call puts
    inc r12d
    cmp r12d,NN_STEPS
    jb .token
    say nn_limit
    xor r15d,r15d
    ret
.eos:
    jmp nl

nn_test:
    call nn_info
    lea rsi,[nn_model]
    call nn_answer
    cmp r15d,NN_CHECK
    jne .bad
    say nn_good
    ret
.bad:
    say nn_bad
    ret

nn_diagnose:
    call net_print_status
    lea rsi,[nn_ask_none]
    cmp qword [gpu_pci_record],0
    je .gpu
    lea rsi,[nn_ask_gpu]
.gpu:
    call nn_answer
    call disk_has_keyboard
    jne .network
    lea rsi,[nn_ask_key]
    call nn_answer
.network:
    lea rsi,[nn_ask_net]
    cmp byte [net_up],0
    je nn_answer
    lea rsi,[nn_success]
    jmp nn_answer
