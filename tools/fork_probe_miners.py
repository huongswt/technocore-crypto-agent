import requests,json,secrets,sys,hashlib
from concurrent.futures import ThreadPoolExecutor
SP=sys.argv[1]
known=json.load(open(SP+'/known.json'))
H=set(known.values())
H|={f"m{i:02d}.flopmesh.com" for i in range(1,80)}|{f"m{i}.flopmesh.com" for i in range(1,80)}
H|={f"m{i}.flop.outcrop.vc" for i in range(1,70)}|{f"miner{i}.anguschen.org" for i in range(1,40)}
H|={f"snipe-{i:02d}.trenddddd.com" for i in range(1,25)}|{f"neuf-{i:02d}.trenddddd.com" for i in range(1,25)}
H|={f"{i:02d}.nordgpu.trade" for i in range(1,15)}|{f"m{i}.degenerd.duckdns.org" for i in range(1,15)}
H|={f"flop-sm{i}.kevalin.tech" for i in range(1,8)}|{f"miner{i}.flopturnriver.dev" for i in range(1,40)}
A='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def b58(b):
    n=int.from_bytes(b,'big'); s=''
    while n: n,r=divmod(n,58); s=A[r]+s
    return '1'*(len(b)-len(b.lstrip(b'\0')))+s
def ss58(pub):
    d=bytes([42])+pub; return b58(d+hashlib.blake2b(b'SS58PRE'+d,digest_size=64).digest()[:2])
def probe(h):
    try:
        p=requests.post(f"https://{h}/session/info-proof",json={"challenge":secrets.token_hex(32)},timeout=10).json()
        acc=p.get('account_id') or p.get('accountId') or ''
        if isinstance(acc,str) and acc.startswith('0x') and len(acc)==66: acc=ss58(bytes.fromhex(acc[2:]))
        return h,acc,bool(p.get('ready'))
    except Exception: return None
with ThreadPoolExecutor(48) as ex: res=[r for r in ex.map(probe,sorted(H)) if r and r[1]]
out={}
for h,a,rd in res: out[a]=h
print(len(H),'probed',len(res),'answered', sum(r[2] for r in res),'ready')
json.dump(out,open(SP+'/known2.json','w'),indent=0)
