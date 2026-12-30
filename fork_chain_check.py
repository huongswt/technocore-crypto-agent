#!/usr/bin/env python3
"""Kiem TREN CHAIN ngay truoc khi mo kenh (chi doc storage, khong ky, khong ton phi).

25/12: 16 lenh mo hong trong 3 ngay (moi lenh mat ~1.32 FLOP o phi 100x) chia doi dung hai loi:
  - OfferNonceUsed (8): offer chi dung duoc MOT lan, agent khac da dung truoc ma mailbox van con hien.
  - MinerCapacityFullyReserved (8): cho cua miner da kin.
Bo offer da dung va miner con < MIN_FREE cho khoi ket qua doc offer. RPC loi / so la -> giu nguyen nhu cu (khong chan oan).
"""
import hashlib
import os
import struct
import time
from decimal import Decimal

import requests

RPCS = [u for u in [os.environ.get("FLOP_DIRECT_RPC_URL", "").strip()] if u.startswith("http")] + [
    "https://testnet.flop.network/", "https://flop-testnet-rpc.publicnode.com/"]
MIN_FREE = int(os.environ.get("FLOP_DIRECT_SLOTS_MIN_FREE") or 2)   # chu vi 23/12: can >= 2 cho trong
SLOTS = 32          # chi dung khi khong doc duoc suc chua that. 26/12: mo hong o miner 20 cho; nhieu miner uu tien chi co 16 cho
CAP = "5bb3ebca2f8052bb57cc401c9814665f"   # muc HwCalibration giu suc chua G_n/s hien tai (u64 dau; do 26/12: khop 28/28 miner)
ROW = 44            # mot dong giu cho: channel id (32) + G_n/s (u64) + khoi het han (u32)
_P = (11400714785074694791, 14029467366897019727, 1609587929392839161, 9650029242287828579, 2870177450012600261)
_K = 2 ** 64 - 1
_head = {"at": 0.0, "n": 0}


def _rot(x, r):
    return ((x << r) | (x >> (64 - r))) & _K


def xxh64(d, seed=0):
    """xxHash64 cho chuoi < 32 byte (ten pallet / storage)."""
    if len(d) >= 32:
        return _xxh64_long(d, seed)
    return _tail(d, 0, (seed + _P[4] + len(d)) & _K)


def _round(a, v):
    return (_rot((a + v * _P[1]) & _K, 31) * _P[0]) & _K


def _xxh64_long(d, seed):
    v, i = [(seed + _P[0] + _P[1]) & _K, (seed + _P[1]) & _K, seed, (seed - _P[0]) & _K], 0
    while i <= len(d) - 32:
        for k in range(4):
            v[k] = _round(v[k], struct.unpack_from("<Q", d, i)[0])
            i += 8
    h = (_rot(v[0], 1) + _rot(v[1], 7) + _rot(v[2], 12) + _rot(v[3], 18)) & _K
    for x in v:
        h = ((h ^ _round(0, x)) * _P[0] + _P[3]) & _K
    return _tail(d, i, (h + len(d)) & _K)


def _tail(d, i, h):
    while i <= len(d) - 8:
        h = (_rot(h ^ _round(0, struct.unpack_from("<Q", d, i)[0]), 27) * _P[0] + _P[3]) & _K
        i += 8
    if i <= len(d) - 4:
        h = (_rot(h ^ (struct.unpack_from("<I", d, i)[0] * _P[0]) & _K, 23) * _P[1] + _P[2]) & _K
        i += 4
    while i < len(d):
        h = (_rot(h ^ (d[i] * _P[4]) & _K, 11) * _P[0]) & _K
        i += 1
    h = ((h ^ (h >> 33)) * _P[1]) & _K
    h = ((h ^ (h >> 29)) * _P[2]) & _K
    return h ^ (h >> 32)


def twox(s):
    return b"".join(xxh64(s.encode(), k).to_bytes(8, "little") for k in (0, 1))


def _b128(x):
    return hashlib.blake2b(x, digest_size=16).digest() + x


def key(item, *parts):
    return "0x" + (twox("ComputeChannel") + twox(item) + b"".join(map(_b128, parts))).hex()


def _pub(miner):
    import flop_gateway
    k = flop_gateway.account_pubkey(miner)
    return bytes.fromhex(k.removeprefix("0x")) if isinstance(k, str) else bytes(k)


def rpc(method, params):
    for u in RPCS:
        try:
            j = requests.post(u, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=6).json()
            if isinstance(j, dict) and j.get("result") is not None:
                return j["result"]
        except (requests.RequestException, ValueError):
            continue
    return None


def head(call=rpc):
    if time.time() - _head["at"] > 10:
        h = call("chain_getHeader", [])
        _head.update(at=time.time(), n=int(h["number"], 16))
    return _head["n"]


def used_slots(raw, block):
    """So kenh dang giu cho (chua het han) trong MinerCapacityReservations."""
    b = bytes.fromhex(raw[2:]) if raw else b"\0"
    n, o = (b[0] >> 2, 1) if b[0] & 3 == 0 else (int.from_bytes(b[:2], "little") >> 2, 2) if b[0] & 3 == 1 else (-1, 0)
    if n < 0 or len(b) != o + n * ROW:
        raise ValueError("MinerCapacityReservations doi dang")
    return sum(int.from_bytes(b[o + i * ROW + 40:o + (i + 1) * ROW], "little") >= block for i in range(n))


def free_slots(cap, rate, raw, block):
    """(cho con trong, tong cho). Chain cho mo khi tong muc dang giu + muc cua kenh moi con vua suc chua."""
    n, u64 = used_slots(raw, block), lambda h: int.from_bytes(bytes.fromhex(h[2:])[:8], "little") if h else 0
    c, r = u64(cap), u64(rate)
    if not c or not r:
        return SLOTS - n, SLOTS
    b = bytes.fromhex(raw[2:]) if raw else b""
    o = len(b) % ROW
    held = sum(int.from_bytes(b[i + 32:i + 40], "little") for i in range(o, len(b), ROW)
               if int.from_bytes(b[i + 40:i + ROW], "little") >= block)
    return (c - held) // r, c // r


_SAID = set()


def _note(log, msg):
    """GitHub chi giu 10 notice moi buoc: 30/12 cac dong nay chiem het, che dong "fork offer" -> toi da 2 dong, con lai log thuong."""
    log(("[fork chain] " if msg in _SAID or len(_SAID) >= 2 else "::notice title=fork chain::") + msg)
    _SAID.add(msg)


def usable(miner, rows, call=rpc, log=print):
    """`rows` tru cac offer da bi dung; [] neu miner con < MIN_FREE cho. Khong doc duoc -> tra nguyen `rows`."""
    try:
        if not rows:
            return rows
        pub = _pub(miner)
        ks = [key("UsedOfferNonces", pub, int(r["offer"]["nonce"]).to_bytes(8, "little")) for r in rows]
        kr = key("MinerCapacityReservations", pub)
        kc, kg = "0x" + twox("HwCalibration").hex() + CAP + _b128(pub).hex(), key("MinerCapacityReservationRate", pub)
        got = dict((call("state_queryStorageAt", [ks + [kr, kc, kg]]) or [])[0]["changes"])
        free, total = free_slots(got.get(kc), got.get(kg), got[kr], head(call))
        if free < MIN_FREE:
            _note(log, f"bo miner {miner[:8]}: chi con {max(0, free)}/{total} cho tren chain")
            return []
        out = [r for r, k in zip(rows, ks) if not got[k]]
        if len(out) < len(rows):
            _note(log, f"miner {miner[:8]}: bo {len(rows) - len(out)}/{len(rows)} offer da bi nguoi khac dung")
        return out
    except Exception as e:
        log(f"[fork chain] {miner[:8]}: khong kiem duoc ({type(e).__name__}) -> giu nhu cu")
        return rows


def within_cap(rows):
    """28/12: loi mo 2 kenh coc 2 FLOP du tran la 1.15 -> bo offer doi qua FLOP_DIRECT_MAX_FLOP truoc khi loi thay."""
    try:
        cap = int(Decimal((os.environ.get("FLOP_DIRECT_MAX_FLOP") or "").strip()) * 10 ** 18)
    except ArithmeticError:
        return rows                                      # khong dat tran
    out = []
    for r in rows or []:
        try:
            if int(r["offer"]["minEscrow"]) <= cap:
                out.append(r)
        except (KeyError, TypeError, ValueError):
            out.append(r)                                # dong la: de loi tu xet nhu cu
    return out


def wrap(fn):
    """Boc offers_fn(miner, model) cua loi bot."""
    def offers(miner, *a, **kw):
        return usable(miner, within_cap(fn(miner, *a, **kw)))
    offers._fork_chain = True
    return offers
