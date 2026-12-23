; QEMU-only test console. COM1 carries fixed requests to the launcher.
; The host owns the GPU, selects the kernels and checks every output.
; No device programming or native firmware is included in this build.
c_preflight: db 'preflight',0
c_compute: db 'compute',0
c_infer: db 'infer',0
hip_info: db 'QEMU virtual VGA / no Radeon passthrough',13,10
          db 'preflight and compute use Windows host HIP on the R9700.',13,10
          db 'infer uses the local model server on the host.',13,10,0
hip_probe: db 'Checking Windows host GPU...',13,10,0
hip_run: db 'Running hello and RMSNorm via Windows host HIP...',13,10,0
hip_ready: db 'Host HIP ready / AMD Radeon AI PRO R9700',13,10,0
hip_pass: db 'Host HIP PASS / 1024 integers + 1024 RMSNorm floats',13,10,0
hip_fail: db 'Host HIP failed. See build/rdna4-hip-host.log',13,10,0
hip_offline: db 'Host link unavailable. Restart the QEMU HIP launcher.',13,10,0
hip_ping: db 30,'R9700:PROBE',13,10,0
hip_test: db 30,'R9700:TEST',13,10,0

model_test: db 30,'R9700:INFER',13,10,0
model_prompt: db 'Host model / What is 17 plus 25?',13,10,0
model_answer: db 'Host model returned ',0
model_pass: db ' / PASS',13,10,0
model_wrong: db ' / unexpected answer',13,10,0
model_fail: db 'Check host model at 127.0.0.1 port 18080 and host log.',13,10,0

rdna_infer:
    say model_prompt
    lea rsi,[model_test]
    mov bl,0xa3
    jmp hip_request

rdna_preflight:
    say hip_probe
    lea rsi,[hip_ping]
    mov bl,0xa1
    jmp hip_request

rdna_compute:
    say hip_run
    lea rsi,[hip_test]
    mov bl,0xa2

hip_request:
    cmp byte [serial_present],0
    je .offline
    cmp byte [hip_timeout],0
    jne .offline
.send:
    lodsb
    test al,al
    jz .wait
    call emit_serial_only
    jmp .send
.wait:
    call net_now_ms
    mov r8,rax
.poll:
    mov dx,0x3fd
    in al,dx
    test al,1
    jz .delay
    mov dx,0x3f8
    in al,dx
    cmp bl,0xa3
    jne .hip
    cmp al,0xff
    je .no_model
    ; The helper encodes the two-digit answer in one byte (0x80 + n).
    sub al,0x80
    cmp al,10
    jb .delay
    cmp al,99
    ja .delay
    movzx eax,al
    push rax
    say model_answer
    mov rax,[rsp]
    call print_dec
    pop rax
    cmp eax,17+25
    jne .wrong
    say model_pass
    ret
.wrong:
    say model_wrong
    ret
.no_model:
    say model_fail
    ret
.hip:
    cmp al,0xaf
    je .failure
    cmp al,bl
    je .success
.delay:
    ; Avoid hammering the emulated UART while HIP starts.
    mov ecx,256
.spin:
    pause
    loop .spin
    call net_now_ms
    sub rax,r8
    cmp rax,30000
    jb .poll
    mov byte [hip_timeout],1       ; never accept a late reply on a retry
.offline:
    say hip_offline
    ret
.failure:
    say hip_fail
    ret
.success:
    cmp bl,0xa1
    je .ready
    say hip_pass
    ret
.ready:
    say hip_ready
    ret
