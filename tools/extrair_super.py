"""Extrai arquivos de um super.img esparso do Android (sparse -> LP -> ext4). Uso: extrair.py super.fex saida_dir"""
import os, struct, sys

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
raw = os.path.join(out, "super.raw")

if not os.path.exists(raw):
    with open(src, "rb") as f, open(raw, "wb") as o:
        h = f.read(28)
        magic, _, _, fhs, chs, blk, total, chunks, _ = struct.unpack("<IHHHHIIII", h)
        assert magic == 0xED26FF3A
        f.seek(fhs)
        for _i in range(chunks):
            typ, _, n, tsz = struct.unpack("<HHII", f.read(12))
            f.seek(chs - 12, 1)
            size = n * blk
            if typ == 0xCAC1:
                o.write(f.read(size))
            elif typ == 0xCAC2:
                fill = f.read(4)
                if fill == b"\0\0\0\0":
                    o.seek(size, 1)
                else:
                    o.write(fill * (size // 4))
            elif typ == 0xCAC3:
                o.seek(size, 1)
            else:
                f.seek(tsz - chs, 1)
        o.truncate(total * blk)

r = open(raw, "rb")


def rd(off, n):
    r.seek(off)
    return r.read(n)


# metadados LP
m = rd(12288, 65536)
assert struct.unpack_from("<I", m)[0] == 0x414C5030, "sem metadados LP"
hsize = struct.unpack_from("<I", m, 8)[0]
desc = [struct.unpack_from("<III", m, 80 + 12 * i) for i in range(3)]
(po, pn, ps), (eo, en, es) = desc[0], desc[1]
extents = [struct.unpack_from("<QIQI", m, hsize + eo + i * es) for i in range(en)]
parts = {}
for i in range(pn):
    name, attr, first, num, grp = struct.unpack_from("<36sIIII", m, hsize + po + i * ps)
    parts[name.rstrip(b"\0").decode()] = [(extents[k][2] * 512, extents[k][0] * 512) for k in range(first, first + num)]
print("particoes:", {k: sum(l for _, l in v) >> 20 for k, v in parts.items()}, "MiB")


class Ext4:
    def __init__(self, segs):
        self.segs = segs
        sb = self.read(1024, 1024)
        assert struct.unpack_from("<H", sb, 56)[0] == 0xEF53, "nao e ext4"
        self.bs = 1024 << struct.unpack_from("<I", sb, 24)[0]
        self.ipg = struct.unpack_from("<I", sb, 40)[0]
        self.isz = struct.unpack_from("<H", sb, 88)[0]
        inc = struct.unpack_from("<I", sb, 96)[0]
        self.dsz = struct.unpack_from("<H", sb, 254)[0] if inc & 0x80 else 32
        self.gdt = (2 if self.bs == 1024 else 1) * self.bs

    def read(self, off, n):
        res = b""
        base = 0
        for start, length in self.segs:
            if n and off < base + length:
                take = min(n, base + length - off)
                res += rd(start + off - base, take)
                off += take
                n -= take
            base += length
        return res

    def inode(self, n):
        g, i = divmod(n - 1, self.ipg)
        d = self.read(self.gdt + g * self.dsz, self.dsz)
        tbl = struct.unpack_from("<I", d, 8)[0]
        if self.dsz >= 64:
            tbl |= struct.unpack_from("<I", d, 40)[0] << 32
        return self.read(tbl * self.bs + i * self.isz, self.isz)

    def blocks(self, node, res):
        magic, entries, _, depth = struct.unpack_from("<HHHH", node)
        assert magic == 0xF30A, "inode sem extents"
        for k in range(entries):
            off = 12 + 12 * k
            if depth == 0:
                lblk, ln, hi, lo = struct.unpack_from("<IHHI", node, off)
                res.append((lblk, ln if ln <= 32768 else ln - 32768, (hi << 32) | lo, ln > 32768))
            else:
                _, lo, hi = struct.unpack_from("<IIH", node, off)
                self.blocks(self.read(((hi << 32) | lo) * self.bs, self.bs), res)
        return res

    def data(self, n):
        ino = self.inode(n)
        mode = struct.unpack_from("<H", ino)[0]
        size = struct.unpack_from("<I", ino, 4)[0] | (struct.unpack_from("<I", ino, 108)[0] << 32)
        flags = struct.unpack_from("<I", ino, 32)[0]
        if flags & 0x10000000 or (mode & 0xF000 == 0xA000 and size < 60):
            return mode, ino[40:40 + size]
        buf = bytearray(size)
        for lblk, ln, phys, uninit in self.blocks(ino[40:100], []):
            start = lblk * self.bs
            if start < size and not uninit:
                chunk = self.read(phys * self.bs, ln * self.bs)[: size - start]
                buf[start:start + len(chunk)] = chunk
        return mode, bytes(buf)

    def walk(self, n=2, path=""):
        _, d = self.data(n)
        off = 0
        while off + 8 <= len(d):
            ino, rec, nl, ft = struct.unpack_from("<IHBB", d, off)
            if rec < 8:
                break
            name = d[off + 8:off + 8 + nl].decode("utf-8", "replace")
            off += rec
            if ino and name not in (".", "..", "lost+found"):
                p = path + "/" + name
                yield p, ino, ft
                if ft == 2:
                    yield from self.walk(ino, p)


with open(os.path.join(out, "arquivos.txt"), "w", encoding="utf-8") as lista:
    for pname, segs in parts.items():
        if not segs:
            continue
        try:
            fs = Ext4(segs)
        except AssertionError as e:
            print(pname, e)
            continue
        for p, ino, ft in fs.walk():
            full = pname + p
            lista.write(full + "\n")
            low = p.lower()
            want = ft == 1 and (
                low.endswith(("/framework/services.jar", "/framework/framework.jar", "/framework/android.policy.jar"))
                or (low.endswith((".apk", ".rc", ".sh", ".prop", ".kl", ".xml"))
                    and any(w in low for w in ("hotack", "hyk", "htc", "aging", "fan", "build.prop", "sunxi", "init.")))
            )
            if want:
                dst = os.path.join(out, full)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as o:
                    o.write(fs.data(ino)[1])
                print("extraido", full)
