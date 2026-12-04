"""Inspect the EW read-command tables in BenQ Setting to Share 1.1.1.0, offline.

Usage: python tools/inspect_zowie_ew_sts.py path/to/ZowieSettingToShare.exe
Optional research dependencies: pefile, capstone.
"""

import argparse
import hashlib
import struct
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_64, Cs
import pefile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    data = parser.parse_args().executable.read_bytes()
    if hashlib.sha256(data).hexdigest() != "2edd5436b26f965ba0020133ec0077678913b96b408bd07e0be311bc211296b8":
        parser.error("This layout applies only to the verified BenQ 1.1.1.0 executable")
    pe = pefile.PE(data=data, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    for name, rva in (("battery", 0x98E2570), ("connection", 0x98E5BB8), ("model", 0x98E5CD8)):
        print(name)
        for field, slot in (("prefix", 0x58), ("command", 0x10), ("payload size", 0x60)):
            address, = struct.unpack("<Q", pe.get_data(rva + slot, 8))
            ins = next(decoder.disasm(pe.get_data(address - base, 8), address))
            print(f"  {field}: {ins.mnemonic} {ins.op_str}")
    for start, end in ((0x9F9486, 0x9F94A0), (0x9F97D1, 0x9F97D5),
                       (0x9F988F, 0x9F9898), (0x9F99EF, 0x9F99F6)):
        for ins in decoder.disasm(pe.get_data(start, end - start), start):
            print(f"  RVA {ins.address:x}: {ins.mnemonic} {ins.op_str}")
    disp, = struct.unpack("<i", pe.get_data(0x9F949C, 4))
    divisor, = struct.unpack("<f", pe.get_data(0x9F94A0 + disp, 4))
    print("  Voltage divisor:", divisor)


if __name__ == "__main__":
    main()
