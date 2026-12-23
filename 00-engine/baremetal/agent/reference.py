"""Optional, operator-selected reference lookups. No prompts or device IDs go out."""
from html.parser import HTMLParser
from http.client import HTTPSConnection
import re

SOURCES = {
    "gpu": ("rocm.docs.amd.com", "/en/latest/reference/gpu-specs.html"),
    "nic": ("raw.githubusercontent.com", "/pciutils/pciids/master/pci.ids"),
}


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def fetch(topic):
    domain, path = SOURCES[topic]
    for _ in range(4):
        client = HTTPSConnection(domain, timeout=8)
        try:
            client.request("GET", path, headers={"Connection": "close", "User-Agent": "llm.asm-companion/1.0"})
            response = client.getresponse()
            if response.status in (301, 302, 307, 308):
                loc = response.getheader("Location") or ""
                if loc.startswith("/"):
                    path = loc
                    continue
                prefix = f"https://{domain}/"
                if loc.startswith(prefix):
                    path = "/" + loc[len(prefix):]
                    continue
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            data = response.read(3_000_001)
            if len(data) > 3_000_000:
                raise ValueError("Reference too large")
            return data.decode("utf-8")
        finally:
            client.close()
    raise ValueError("Too many redirects")


def lookup(topic):
    data = fetch(topic)
    if topic == "gpu":
        parser = Table()
        parser.feed(data)
        text = " ".join(" ".join(parser.parts).split())
        rows = re.findall(r"Radeon (AI PRO R9700|RX 9070 XT) (RDNA ?\d) (gfx\d+) (\d+) ", text)
        if not rows:
            raise ValueError("Missing Radeon table")
        return "AMD GPU specs / " + " / ".join(f"{name} {gen.replace(' ', '')} {gfx} {mem} GiB"
                                                for name, gen, gfx, mem in rows[:2])
    intel = re.search(r"(?ms)^8086  .*?(?=^[0-9a-f]{4}  )", data)
    if not intel:
        raise ValueError("Missing Intel records")
    rows = re.findall(r"(?m)^\t(100e|1563|2723)  ([^\r\n]+)", intel[0])
    if not rows:
        raise ValueError("Missing adapter names")
    return "PCI ID Repository / " + " / ".join(f"8086:{dev} {name[:96]}" for dev, name in rows[:3])
