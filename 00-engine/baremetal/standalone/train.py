"""Train a tiny conditional next-word network. The EFI needs only its weights."""
import os
from pathlib import Path
import re
import sys

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

# Each line supplies input vocabulary and one example completion. There is
# no question table or sentence lookup in the guest.
EXAMPLES = [
    ("model inference infer neural cpu local running weights llm assistant hello hi",
     "I run on the CPU in assembly. My small diagnostic model is inside the EFI image."),
    ("boot kernel windows linux ring uefi system operating started",
     "UEFI started this assembly console. No Windows or Linux kernel is running."),
    ("keyboard input typing keys hid xhci",
     "Try a wired keyboard on a direct rear USB port. Check the xHCI line in the log."),
    ("logs log file trace save saved logging stick usb",
     "Check log for the recording status. Use shutdown before removing the stick."),
    ("gpu card radeon amd graphics display r9700 9070xt vram",
     "Run gpu to check PCI discovery and VRAM. A detected card does not prove compute works."),
    ("absent nogpu virtual qemu missing",
     "No supported Radeon was detected. Virtual VGA is expected in QEMU."),
    ("offline nonic ethernet network nic internet wifi",
     "Check net for link and address. Local inference works without a network connection."),
    ("diagnosis diagnose debug test tests selftest health breakpoint exception",
     "Run selftest to verify Ring 0. A breakpoint followed by PASS is expected."),
    ("shutdown stop quit exit power restart reboot",
     "Type shutdown and wait for power off before removing the USB stick."),
    ("preflight compute dispatch firmware initialization",
     "Check preflight first. Active compute is experimental and may hang the machine."),
    ("help commands command capabilities",
     "Try model, diag, gpu, net, log or selftest. Ask about one topic at a time."),
    ("ok ready passed",
     "The CPU model is ready. Check the recorded hardware results before any GPU test."),
]
WIDTH = 96
STEPS = 24


def train():
    inputs = sorted({word for words, _ in EXAMPLES for word in words.split()})
    outputs = [""] + sorted({word for _, line in EXAMPLES for word in line.split()})
    offset = len(inputs) + len(outputs)
    x, y = [], []
    for words, line in EXAMPLES:
        tokens = [outputs.index(word) for word in line.split()] + [0]
        assert len(tokens) <= STEPS
        for word in words.split():
            prev = 0
            for pos, token in enumerate(tokens):
                x.append([inputs.index(word), len(inputs) + prev, offset + pos])
                y.append(token)
                prev = token
    x, y = np.array(x), np.array(y)
    rng = np.random.default_rng(42)
    params = [rng.normal(0, .1, shape).astype("<f4") for shape in
              [(offset + STEPS, WIDTH), (WIDTH, len(outputs))]]
    a, b = params
    momentum = [np.zeros_like(p) for p in params]
    variance = [np.zeros_like(p) for p in params]
    for step in range(1, 301):
        hidden = np.maximum(0, a[x].sum(axis=1))
        logits = hidden @ b
        delta = np.exp(logits - logits.max(axis=1, keepdims=True))
        delta /= delta.sum(axis=1, keepdims=True)
        if step >= 60 and delta[np.arange(len(y)), y].min() > .99:
            break
        delta[np.arange(len(y)), y] -= 1
        da = np.zeros_like(a)
        dh = (delta @ b.T) * (hidden > 0)
        for col in x.T:
            np.add.at(da, col, dh)
        for p, g, m, v in zip(params, [da, hidden.T @ delta], momentum, variance):
            m[:] = .9*m + .1*g
            v[:] = .999*v + .001*g*g
            p -= .025 * m / (1 - .9**step) / (np.sqrt(v / (1 - .999**step)) + 1e-8)
    else:
        raise RuntimeError("Training did not converge")
    return inputs, outputs, a, b.T.copy()


def export(path):
    inputs, outputs, a, b = train()
    path.mkdir(parents=True, exist_ok=True)
    (path / "M0LOG.ON").write_bytes(b"M0TRACE1\r\n")
    guide = Path(__file__).with_name("GUIDE.TXT")
    if guide.is_file():
        (path / "GUIDE.TXT").write_bytes(guide.read_bytes())
    lines = [f"%define NN_WIDTH {WIDTH}", f"%define NN_STEPS {STEPS}",
             f"%define NN_IN {len(inputs)}", f"%define NN_OUT {len(outputs)}"]
    check = 2166136261
    for word in EXAMPLES[0][1].split():
        check = ((check ^ outputs.index(word)) * 16777619) & 0xffffffff
    lines.append(f"%define NN_CHECK 0x{check:08x}")
    for label, vocab in (("nn_inputs", inputs), ("nn_outputs", outputs)):
        lines.append(label + ":")
        for word in vocab:
            assert re.fullmatch("[A-Za-z0-9,.]*", word)
            lines.append(f"    db '{word}',0" if word else "    db 0")
    (path / "vocab.inc").write_text("\n".join(lines) + "\n", encoding="ascii")
    (path / "weights.bin").write_bytes(a.tobytes() + b.tobytes())
    print(f"Trained {a.size+b.size} parameters, {len(inputs)} input words, {len(outputs)} output tokens")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
