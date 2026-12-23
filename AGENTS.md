# llm.asm project handoff

This fork develops AMD support on `amd-rdna4-multi-variant`. The current
work targets `origin` at `ginxy/llm.asm`. The upstream project is separate.
Check the current branch and worktree before editing, since more than one
agent may use this checkout. The development machine also has a private
handoff at `~/.codex/memories/llm.asm/MEMORY.md` with local artifact paths.

## AMD boot work in progress

At the December 23, 2026 checkpoint, the next validation is a physical
R9700 boot and review of the first USB transcript. See the
[USB procedure](R9700_USB_BOOT.md) and [checklist](00-engine/baremetal/drivers/amd_rdna4/R9700-checklist.pdf).
QEMU passed the standalone CPU model, USB keyboard, log recovery across two
boots and altered-sector rejection. Physical Radeon initialization and
native Radeon LLM inference remain unverified and unimplemented, respectively.

| Image | Execution path |
| --- | --- |
| [Standalone](00-engine/baremetal/standalone/README.md) | After firmware handoff, NASM runs a 33,504-parameter CPU diagnostic model covering 12 topics. The R9700 edition also runs read-only preflight. Active `compute` is a separate experimental test. |
| [Companion](00-engine/baremetal/agent/README.md) | The guest uses COM1 to reach a local model on the companion. It supports open-ended chat and bounded diagnostic reads. |
| [Host HIP](00-engine/baremetal/drivers/amd_rdna4/README.md) | A Windows helper runs two GPU programs. Here `infer` queries a running host server. |

For log review, identify the removable FAT32 volume again. From the repo
root, run `python 00-engine/baremetal/standalone/recover.py X:/` with its
current letter. Only `M0xxxxxx.LOG` files are relevant. The logs may contain
typed input and hardware details. Keep raw transcripts and local builds
private. A vector 3 followed by `Ring-0 selftest PASS` is intentional.
The last saved checkpoint can precede a freeze. If a log has a damaged
sector or truncated tail, run the reader with `--salvage` to inspect only
the contiguous prefix. Its sector headers do not validate payload contents.

From `00-engine/baremetal`, run `make TARGET=amd-rdna4 standalone-verify`
for the firmware-free QEMU and Unicorn suites. The R9700 edition needs the
[pinned firmware](00-engine/baremetal/drivers/amd_rdna4/README.md#build-locally)
and also runs [test_coldstart.py](00-engine/baremetal/standalone/test_coldstart.py)
against a multi-xHCI cold-start twin (`--usb X:/` checks live workstation tables
and mounted USB media). Use the dedicated test medium for physical work.

The shell shows commands with `help`, including `clear`, `Up`/`Down` command
history, and strictly read-only FAT32 root `ls` and `cat <8.3-file>` (with
paging, for example `cat GUIDE.TXT`). Sector writes remain limited to the
preallocated diagnostic log file.

The [Muse Glimmer CPU experiment](08-muse-glimmer-cpu/README.md) is a
separate Windows microbenchmark. The recorded runs support retaining the
existing llama.cpp CPU implementation.
