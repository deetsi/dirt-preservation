import sys
sys.path.insert(0, 'work/python-libs')
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
pe = pefile.PE(r'C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe')
cs = Cs(CS_ARCH_X86, CS_MODE_32)
for spec in sys.argv[1:]:
    start, size = [int(x, 16) for x in spec.split(':')]
    print('\nREGION', hex(start))
    for ins in cs.disasm(pe.get_data(start-pe.OPTIONAL_HEADER.ImageBase, size), start):
        print(f'{ins.address:08x}: {ins.mnemonic:8} {ins.op_str}')
