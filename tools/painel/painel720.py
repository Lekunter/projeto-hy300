import re, zlib
src = r'C:/Users/ianga/Desktop/Projetor/scratch_stock_fw/Reserve0.fex'
d = open(src, 'rb').read()
old = d[0x23600:0x23600 + 2708]
new_vals = dict(ProjectID=52, PanelWidth=1280, PanelHeight=720, PanelDualPort=0,
                PanelHTotal=1360, PanelMaxHTotal=1360, PanelMinHTotal=1360,
                PanelVTotal=760, PanelMaxVTotal=760, PanelMinVTotal=760,
                PanelDCLK=62000000, PanelMaxDCLK=62000000, PanelMinDCLK=62000000,
                PanelHsync=20, PanelVsync=2, PanelHsyncPol=0, PanelVsyncPol=0,
                PanelHBP=40, PanelVBP=20)
new = old
for k, v in new_vals.items():
    pat = re.compile(rb'^([ \t]*' + k.encode() + rb'[ \t]*=[ \t]*)(\d+)', re.M)
    assert len(pat.findall(new)) == 1, k
    assert len(str(v)) <= len(pat.search(new)[2]), k
    new = pat.sub(lambda m: m[1] + str(v).encode().ljust(len(m[2])), new)
assert len(new) == len(old)
open('panel_config_720p.ini', 'wb').write(new)
open('panel_config_original.ini', 'wb').write(old)
BASE = 0x45000000
cmds, i = [], 0
while i < len(old):
    if old[i] == new[i]:
        i += 1
        continue
    j = i
    while j + 1 < len(old) and old[j + 1] != new[j + 1]:
        j += 1
    k = i
    while k <= j:
        n = k
        while n < j and new[n + 1] == new[k]:
            n += 1
        cmds.append('mw.b %x %02x %x' % (BASE + k, new[k], n - k + 1))
        k = n + 1
    i = j + 1
open('mw_cmds.txt', 'w').write('\n'.join(cmds) + '\n')
print('comandos mw:', len(cmds), ' crc original %08x  crc novo %08x  tamanho %x' % (zlib.crc32(old), zlib.crc32(new), len(new)))
