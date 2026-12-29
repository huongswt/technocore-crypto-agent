// Fork 26/12: kiem LAN CUOI ngay truoc khi lenh mo kenh roi khoi CLI (nap bang NODE_OPTIONS --require, xem fork_guard.py).
// 26/12: 4 lenh mo hong lien tiep (moi lenh ~1.32 FLOP phi) vi agent khac dung mat offer 2-6 s truoc; luc bot chon thi offer con tot.
// Offer da bi dung / miner het cho -> tra loi JSON-RPC cho SDK thay vi gui (khong mat phi). Doc khong duoc / la dang -> GUI nhu cu.
'use strict'
const fs = require('fs')
const LOG = process.env.FORK_GUARD_LOG || '/forkguard/fork_guard.log'
const RPCS = (process.env.FORK_GUARD_RPC || 'https://testnet.flop.network/,https://flop-testnet-rpc.publicnode.com/').split(',')
const WAIT = 1500 // ms cho toi da; qua gio -> gui luon
const POOL_WAIT = Number(process.env.FORK_GUARD_POOL_MS || 2500) // ms doc hang cho giao dich (6-8 MB); 0 = tat
const USED = '0x130ba67ef498736437f36679a246a754b8692755559d74c363c1c29405f921d7', RES = '0x130ba67ef498736437f36679a246a754b9293717e522de6a6ee9f47d28822524', RATE = '0x130ba67ef498736437f36679a246a754648e6b8e92ce856eade5e985d5c8c9fe', CAP = '0x539f98b909cfe8e8302962f85ef79ea25bb3ebca2f8052bb57cc401c9814665f'
const SUBMIT = /^(author_submit(AndWatch)?Extrinsic|transaction_v1_broadcast|transactionWatch_v1_submitAndWatch)$/
const log = m => { try { fs.appendFileSync(LOG, m + '\n') } catch {} }

// blake2b-128, dau vao <= 128 byte (mot khoi)
const M64 = (1n << 64n) - 1n
const IV = ['6a09e667f3bcc908', 'bb67ae8584caa73b', '3c6ef372fe94f82b', 'a54ff53a5f1d36f1', '510e527fade682d1', '9b05688c2b3e6c1f',
  '1f83d9abfb41bd6b', '5be0cd19137e2179'].map(x => BigInt('0x' + x))
const SIG = ['0123456789abcdef', 'ea489fd61c02b753', 'b8c052fdae367194', '7931dcbe265a40f8', '905724afe1bc683d',
  '2c6a0b834d75fe19', 'c51fed4a0763928b', 'db7ec13950f4862a', '6fe9b308c2d714a5', 'a2847615fb9e3cd0'].map(s => [...s].map(c => parseInt(c, 16)))
function b2 (buf) {
  const h = IV.slice(); h[0] ^= 0x01010010n
  const m = Buffer.alloc(128); buf.copy(m)
  const w = Array.from({ length: 16 }, (_, i) => m.readBigUInt64LE(i * 8))
  const v = h.concat(IV); v[12] ^= BigInt(buf.length); v[14] ^= M64
  const rot = (x, n) => ((x >> n) | (x << (64n - n))) & M64
  const g = (a, b, c, d, x, y) => {
    v[a] = (v[a] + v[b] + x) & M64; v[d] = rot(v[d] ^ v[a], 32n); v[c] = (v[c] + v[d]) & M64; v[b] = rot(v[b] ^ v[c], 24n)
    v[a] = (v[a] + v[b] + y) & M64; v[d] = rot(v[d] ^ v[a], 16n); v[c] = (v[c] + v[d]) & M64; v[b] = rot(v[b] ^ v[c], 63n)
  }
  for (let r = 0; r < 12; r++) {
    const s = SIG[r % 10]
    g(0, 4, 8, 12, w[s[0]], w[s[1]]); g(1, 5, 9, 13, w[s[2]], w[s[3]]); g(2, 6, 10, 14, w[s[4]], w[s[5]]); g(3, 7, 11, 15, w[s[6]], w[s[7]])
    g(0, 5, 10, 15, w[s[8]], w[s[9]]); g(1, 6, 11, 12, w[s[10]], w[s[11]]); g(2, 7, 8, 13, w[s[12]], w[s[13]]); g(3, 4, 9, 14, w[s[14]], w[s[15]])
  }
  const o = Buffer.alloc(16)
  o.writeBigUInt64LE((h[0] ^ v[0] ^ v[8]) & M64, 0); o.writeBigUInt64LE((h[1] ^ v[1] ^ v[9]) & M64, 8)
  return o
}
const key = (p, ...parts) => p + Buffer.concat(parts.flatMap(x => [b2(x), x])).toString('hex')

// openChannelWithProfiledOffer = 67 34 | miner 32 | model 32 | precision 1 | enclave 32 | escrow 16 | sla 12 | hint 4 | han 4 | nonce 8 |
// forward 1 | chu ky 64 | model 32 lap lai (dung de xac nhan dung khuon)
function parse (hex) {
  if (typeof hex !== 'string' || !hex.startsWith('0x')) return null
  const b = Buffer.from(hex.slice(2), 'hex')
  for (let i = b.indexOf('6734', 70, 'hex'); i > 0; i = b.indexOf('6734', i + 1, 'hex')) {
    const p = i + 2
    if (b.length < p + 238) return null
    if (b[p + 141] === 0 && b.subarray(p + 32, p + 64).equals(b.subarray(p + 206, p + 238))) {
      return { miner: b.subarray(p, p + 32), nonce: b.subarray(p + 133, p + 141), expiry: b.readUInt32LE(p + 129), escrow: b.readBigUInt64LE(p + 97) + (b.readBigUInt64LE(p + 105) << 64n) }
    }
  }
  return null
}

// 28/12: 2 kenh mo voi coc 2 FLOP du tran chu vi la 1.15 -> chan ngay truoc khi gui. Khong dat tran -> khong chan.
const MAX = Math.round(Number(process.env.FORK_ESCROW_MAX || 0) * 1e6)
const over = o => MAX > 0 && o.escrow > BigInt(MAX) * 10n ** 12n ? `coc ${Number(o.escrow / 10n ** 12n) / 1e6} > tran ${MAX / 1e6} FLOP` : ''

const u64 = h => h ? Buffer.from(h.slice(2), 'hex').readBigUInt64LE(0) : 0n
// So cho trong (null neu doc khong chac). Dong giu cho 44 byte: channel 32 | G_n/s u64 | khoi het han u32
function free (cap, rate, raw, block) {
  const c = u64(cap), r = u64(rate)
  if (!c || !r || !block) return null
  const b = raw ? Buffer.from(raw.slice(2), 'hex') : Buffer.alloc(0)
  let held = 0n
  for (let i = b.length % 44; i < b.length; i += 44) if (b.readUInt32LE(i + 40) >= block) held += b.readBigUInt64LE(i + 32)
  return Number((c - held) / r)
}

async function ask (url, o) {
  const ks = [key(USED, o.miner, o.nonce), key(RES, o.miner), CAP + key('', o.miner), key(RATE, o.miner)]
  const body = [{ jsonrpc: '2.0', id: 1, method: 'state_queryStorageAt', params: [ks] }, { jsonrpc: '2.0', id: 2, method: 'chain_getHeader', params: [] }]
  const r = await Promise.all(body.map(x => fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(x), signal: AbortSignal.timeout(WAIT) }).then(y => y.json())))
  const q = Object.fromEntries(r[0].result[0].changes)
  if (!(ks[0] in q)) throw new Error('thieu khoa')
  if (q[ks[0]]) return 'offer da bi agent khac dung'
  const f = free(q[ks[2]], q[ks[3]], q[ks[1]], parseInt(r[1].result.number, 16))
  return f !== null && f < 1 ? 'miner het cho' : ''
}
// Hoi ca hai RPC; mot ben bao hong la du. Ben dau tien bao tot -> cho ben kia them 200 ms roi di.
function verdict (o) {
  return new Promise(resolve => {
    let left = RPCS.length, any = false
    const end = v => { clearTimeout(t); resolve(v) }
    const t = setTimeout(() => end(null), WAIT)
    for (const u of RPCS) {
      ask(u, o).then(w => {
        if (w) return end(w)
        if (!any) { any = true; setTimeout(() => end(''), 200) }
      }, () => {}).finally(() => { if (--left === 0) end(any ? '' : null) })
    }
  })
}

// 28/12: 6/7 lenh mo hong tu 26/12 la do lenh cua agent khac (cung miner + nonce offer) vao chain 1-6 khoi truoc lenh cua minh; ho ky
// truoc nen lenh da nam trong hang cho luc minh gui, nhung storage chua doi -> phep kiem `used` van bao con tot. Trong 32 lenh mo tot chi ~2 bi chan nham.
// 30/12: lenh mo tip 0 nam cho nhung khong vao khoi: 0/1065 trong hai lan do (12 phut), lenh co tip ~36%; 213/305 offer coc <= 1.5 chi co lenh
// tip 0 cho -> truoc do bi chan nham. Doc tip: do dai | 84 00 | vi 32 | loai chu ky + 64/65 | era 1-2 | nonce | tip. La dang -> null (van chan).
function tipOf (hex) {
  try {
    const b = Buffer.from(hex.slice(2, 402), 'hex')
    const size = i => [1, 2, 4][b[i] & 3] || (b[i] >> 2) + 5
    let i = size(0)
    if (b[i] !== 0x84 || b[i + 1] !== 0 || b[i + 34] > 2) return null
    i += 35 + (b[i + 34] === 2 ? 65 : 64)
    i += b[i] === 0 ? 1 : 2
    i += size(i)
    const n = size(i)
    if (!(i + n < b.length)) return null
    let v = 0n
    for (let k = n - 1; k >= 0; k--) v = (v << 8n) | BigInt(b[i + k])
    return (b[i] & 3) === 3 ? v >> 8n : v >> 2n
  } catch { return null }
}

async function poolHit (url, o, own) {
  const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{"jsonrpc":"2.0","id":1,"method":"author_pendingExtrinsics","params":[]}', signal: AbortSignal.timeout(POOL_WAIT) })
  const t = await r.text(), n = o.nonce.toString('hex'), m = o.miner.toString('hex')
  if (!/"result"\s*:\s*\[/.test(t)) throw new Error('khong doc duoc hang cho')
  for (let i = t.indexOf(n); i >= 0; i = t.indexOf(n, i + 1)) {
    const x = t.slice(t.lastIndexOf('"', i) + 1, t.indexOf('"', i))
    if (x.includes(m) && x !== own.toLowerCase() && tipOf(x) !== 0n) return true // chinh lenh nay gui lai (noi lai mang) thi khong tinh
  }
  return false
}
// true = da co lenh khac dung offer nay; false = khong thay; null = khong doc duoc (gui nhu cu)
function taken (o, own) {
  if (!(POOL_WAIT > 0)) return Promise.resolve(null)
  return new Promise(resolve => {
    let left = RPCS.length, clean = false
    const end = v => { clearTimeout(t); resolve(v) }
    const t = setTimeout(() => end(clean ? false : null), POOL_WAIT)
    for (const u of RPCS) {
      poolHit(u, o, own).then(hit => {
        if (hit) return end(true)
        if (!clean) { clean = true; setTimeout(() => end(false), 300) }
      }, () => {}).finally(() => { if (--left === 0) end(clean ? false : null) })
    }
  })
}

function guard (proto, reply, name) {
  if (!proto || proto.__forkGuard) return
  const send = proto.send
  log('nap ' + name)
  Object.defineProperty(proto, '__forkGuard', { value: true })
  proto.send = function (data, ...rest) {
    let o = null, req = null
    try {
      if (typeof data === 'string' && data.length < 1e6 && (data.includes('author_submit') || data.includes('transaction'))) {
        req = JSON.parse(data)
        if (SUBMIT.test(req.method)) o = parse(req.params[0])
      }
    } catch { o = null }
    if (!o) return send.call(this, data, ...rest)
    const t0 = Date.now()
    const dear = over(o);
    // Hang cho truoc (cham), storage sau cung (nhanh) de ket qua `used` van moi nhat luc gui
    let pool = ''
    const check = async () => {
      if (dear) return dear
      const hit = await taken(o, req.params[0]).catch(() => null)
      if (hit) return 'offer dang co lenh khac cho trong hang doi'
      pool = hit === null ? ', khong doc duoc hang cho' : ', hang cho sach'
      return verdict(o)
    }
    check().catch(() => null).then(why => {
      const ms = Date.now() - t0
      if (why) {
        log(`CHAN: ${why} (${ms} ms, ${name})`)
        return reply(this, JSON.stringify({ jsonrpc: '2.0', id: req.id, error: { code: 1010, message: 'Invalid Transaction', data: `fork guard: ${why}; not submitted` } }))
      }
      log(why === null ? `gui, khong kiem duoc (${ms} ms, ${name})${pool}` : `gui, offer con tot (${ms} ms, ${name})${pool}`)
      send.call(this, data, ...rest)
    }).catch(e => log('loi ' + (e && e.name)))
  }
}

try {
  if (globalThis.WebSocket) guard(globalThis.WebSocket.prototype, (ws, s) => ws.dispatchEvent(new MessageEvent('message', { data: s })), 'global')
  const Module = require('module'), load = Module._load
  Module._load = function (req, ...a) {
    const m = load.call(this, req, ...a)
    try {
      if (typeof m === 'function' && /(^ws$|[\\/]websocket(\.js)?$)/.test(req) && m.prototype && typeof m.prototype.send === 'function' && typeof m.prototype.emit === 'function') {
        guard(m.prototype, (ws, s) => ws.emit('message', Buffer.from(s), false), 'ws')
      }
    } catch {}
    return m
  }
  try { Module.createRequire('/app/package.json')('ws') } catch {}
  log('nap node ' + process.version + (globalThis.WebSocket ? '' : ' (khong co WebSocket san)'))
} catch (e) { log('khong nap duoc: ' + (e && e.name)) }
if (process.env.FORK_GUARD_TEST) module.exports = { b2, parse, key, free, tipOf }
