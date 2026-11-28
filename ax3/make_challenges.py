"""Create small, versioned framing challenges from teaching packets for native compatibility checks."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def make(examples, dest, archive):
    direct=(examples/"sample-01.bin").read_bytes()
    packed=(examples/"sample-05.bin").read_bytes()
    standard=direct[:1024]
    compact=bytearray(standard[:512])
    struct.pack_into("<H",compact,2,508)
    expanded=bytearray(standard+b"\xff"*1024)
    struct.pack_into("<H",expanded,2,2044)
    cases={"short-lead":bytes(compact)+direct[1024:],
           "long-lead":bytes(expanded)+direct[1024:]}
    pieces=[]
    original_direct=[direct[k:k+512] for k in range(1024,len(direct),512)]
    original_packed=[packed[k:k+512] for k in range(1024,3072,512)]
    base=datetime(2024,8,3,12,5)
    for i,src in enumerate((original_direct[-1],original_packed[0],original_direct[1],original_packed[1])):
        f=bytearray(src)
        d=base+timedelta(seconds=2*i)
        civil=((d.year-2000)<<26)|(d.month<<22)|(d.day<<17)|(d.hour<<12)|(d.minute<<6)|d.second
        struct.pack_into("<I",f,10,i)
        struct.pack_into("<I",f,14,civil)
        struct.pack_into("<h",f,26,0)
        if i==1:
            f[38:42]=b"AX\xfc\x01"
        struct.pack_into("<H",f,510,-sum(struct.unpack("<255H",f[:510]))&65535)
        pieces.append(f)
    cases["mixed-interior"]=standard+b"".join(pieces)
    with ZipFile(archive,"x") as z:
        for name,b in cases.items():
            (dest/(name+".cwa")).write_bytes(b)
            item=ZipInfo(name+".cwa",(2020,1,1,0,0,0))
            item.compress_type=ZIP_DEFLATED
            z.writestr(item,b)
    return [dict(id=n,group="constructed",sha256=sha256(b).hexdigest(),bytes=len(b)) for n,b in cases.items()]


if __name__=="__main__":
    ex,dest,archive,manifest=(Path(s).resolve() for s in sys.argv[1:])
    with manifest.open("x",encoding="utf-8") as out:
        json.dump({"files":make(ex,dest,archive)},out,indent=2)
        out.write("\n")
