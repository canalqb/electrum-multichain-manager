#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Registro dinamico de redes EVM a partir do Chainlist (https://chainlist.org/rpcs.json).

Fonte oficial: https://github.com/DefiLlama/chainlist (README) — o arquivo rpcs.json eh
o mesmo consumido pelo site chainlist.org.  Mantemos cache local para uso offline.
"""
import json
import os
import time
import urllib.request

CHAINLIST_URL = "https://chainlist.org/rpcs.json"
DEFAULT_CACHE = os.path.join(os.path.expanduser("~"), ".multichain_manager", "chainlist_cache.json")
CACHE_TTL = 7 * 24 * 3600

# Marcadores que indicam RPC pago/com chave (nao funcionam sem credenciais)
_BAD_MARKERS = ("${", "API_KEY", "api_key", "apikey", "api-key", "YOUR_", "your_",
                "TOKEN", "token=", "secret", "SECRET", "<key>", "{key}", "[key]")

# RPCs publicos confiaveis por chainId (usados antes dos URLs do chainlist)
PUBLIC_RPC_OVERRIDES = {
    1: ["https://eth.llamarpc.com", "https://ethereum-rpc.publicnode.com", "https://1rpc.io/eth", "https://eth.drpc.org"],
    10: ["https://optimism-rpc.publicnode.com", "https://mainnet.optimism.io", "https://1rpc.io/op", "https://optimism.drpc.org"],
    56: ["https://bsc-rpc.publicnode.com", "https://bsc-dataseed.binance.org", "https://1rpc.io/bnb"],
    137: ["https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com", "https://1rpc.io/matic"],
    42161: ["https://arbitrum-one-rpc.publicnode.com", "https://arb1.arbitrum.io/rpc", "https://1rpc.io/arb"],
    43114: ["https://avalanche-c-chain-rpc.publicnode.com", "https://api.avax.network/ext/bc/C/rpc", "https://1rpc.io/avax/c"],
    8453: ["https://base-rpc.publicnode.com", "https://mainnet.base.org", "https://1rpc.io/base"],
    59144: ["https://linea-rpc.publicnode.com", "https://rpc.linea.build", "https://1rpc.io/linea"],
    534352: ["https://scroll-rpc.publicnode.com", "https://rpc.scroll.io", "https://1rpc.io/scroll"],
    324: ["https://zksync-rpc.publicnode.com", "https://mainnet.era.zksync.io", "https://1rpc.io/zksync2-era"],
    100: ["https://gnosis-rpc.publicnode.com", "https://rpc.gnosischain.com", "https://1rpc.io/gnosis"],
    42220: ["https://celo-rpc.publicnode.com", "https://forno.celo.org", "https://1rpc.io/celo"],
    250: ["https://fantom-rpc.publicnode.com", "https://rpc.ftm.tools", "https://1rpc.io/ftm"],
    1284: ["https://moonbeam-rpc.publicnode.com", "https://rpc.api.moonbeam.network", "https://1rpc.io/glmr"],
    1285: ["https://moonriver-rpc.publicnode.com", "https://rpc.api.moonriver.moonbeam.network", "https://1rpc.io/movr"],
    1101: ["https://polygon-zkevm-rpc.publicnode.com", "https://zkevm-rpc.com", "https://1rpc.io/polygon/zkevm"],
    81457: ["https://blast-rpc.publicnode.com", "https://rpc.blast.io", "https://1rpc.io/blast"],
    5000: ["https://mantle-rpc.publicnode.com", "https://rpc.mantle.xyz", "https://1rpc.io/mantle"],
    480: ["https://worldchain-mainnet-rpc.publicnode.com", "https://worldchain-mainnet.g.alchemy.com/public"],
    130: ["https://unichain-rpc.publicnode.com", "https://mainnet.unichain.org"],
    1868: ["https://soneium-rpc.publicnode.com", "https://rpc.soneium.org"],
    57073: ["https://ink-rpc.publicnode.com", "https://rpc-gel.inkonchain.com"],
    146: ["https://rpc.berachain.com", "https://berachain-rpc.publicnode.com"],
    1329: ["https://sei-evm-rpc.publicnode.com", "https://evm-rpc.sei-apis.com"],
    1135: ["https://lisk-rpc.publicnode.com", "https://rpc.api.lisk.com"],
    25: ["https://cronos-evm-rpc.publicnode.com", "https://evm.cronos.org"],
    30: ["https://rootstock-rpc.publicnode.com", "https://public-node.rsk.co"],
    61: ["https://etc-rpc.publicnode.com", "https://etc.rivet.link"],
    199: ["https://bittorrent-rpc.publicnode.com", "https://rpc.bt.io"],
    169: ["https://manta-pacific-rpc.publicnode.com", "https://pacific-rpc.manta.network/http"],
    1116: ["https://core-rpc.publicnode.com", "https://rpc.coredao.org"],
    7000: ["https://zetachain-rpc.publicnode.com", "https://zetachain-evm.blockpi.network/v1/rpc/public"],
    7777777: ["https://zora-rpc.publicnode.com", "https://rpc.zora.energy"],
    34443: ["https://mode-rpc.publicnode.com", "https://mainnet.mode.network"],
    252: ["https://frax-rpc.publicnode.com", "https://rpc.frax.com"],
    1088: ["https://metis-rpc.publicnode.com", "https://andromeda.metis.io/?owner=1088"],
    288: ["https://boba-rpc.publicnode.com", "https://mainnet.boba.network"],
    1313161554: ["https://aurora-rpc.publicnode.com", "https://mainnet.aurora.dev"],
    1280: ["https://acala-rpc.publicnode.com"],
    686: ["https://karura-rpc.publicnode.com"],
    321: ["https://kcc-rpc.publicnode.com"],
    321: ["https://kcc-rpc.publicnode.com"],
    128: ["https://heco-rpc.publicnode.com"],
    66: ["https://okc-rpc.publicnode.com", "https://exchainrpc.okex.org"],
    534352: ["https://scroll-rpc.publicnode.com", "https://rpc.scroll.io"],
}
PUBLIC_RPC_OVERRIDES[321] = ["https://kcc-rpc.publicnode.com"]
PUBLIC_RPC_OVERRIDES[128] = ["https://heco-rpc.publicnode.com"]

# Redes EVM iniciais pedidas no plano (chainId -> nome)
INITIAL_CHAINS = {
    1: "Ethereum", 42161: "Arbitrum One", 10: "Optimism", 8453: "Base",
    137: "Polygon", 324: "zkSync Era", 59144: "Linea", 534352: "Scroll",
}


def _clean_rpcs(chain_id, raw):
    out = list(PUBLIC_RPC_OVERRIDES.get(int(chain_id), []))
    for r in raw:
        url = r.get("url") if isinstance(r, dict) else None
        if not url or not url.startswith("https://"):
            continue
        if any(m in url for m in _BAD_MARKERS):
            continue
        if url not in out:
            out.append(url)
    return out


class ChainlistRegistry:
    def __init__(self, cache_path=None):
        self.cache_path = cache_path or DEFAULT_CACHE
        self.chains = {}  # chainId -> dict
        self.loaded_at = 0

    def refresh(self, force=False, timeout=30):
        """Baixa rpcs.json (ou usa cache valido). Retorna quantidade de redes."""
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
        if not force and os.path.exists(self.cache_path):
            age = time.time() - os.path.getmtime(self.cache_path)
            if age < CACHE_TTL:
                return self._load()
        req = urllib.request.Request(CHAINLIST_URL, headers={"User-Agent": "multichain-manager/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        with open(self.cache_path, "wb") as f:
            f.write(data)
        return self._load()

    def load_cached(self):
        """Carrega SOMENTE do cache local (nunca baixa). Retorna quantidade de redes."""
        if self.chains:
            return len(self.chains)
        if self.cache_path and os.path.exists(self.cache_path):
            try:
                return self._load()
            except Exception:
                return 0
        return 0

    def _load(self):
        with open(self.cache_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.chains = {}
        for c in raw:
            try:
                cid = int(c.get("chainId"))
            except (TypeError, ValueError):
                continue
            self.chains[cid] = {
                "chainId": cid, "name": c.get("name") or ("chain-%d" % cid),
                "isTestnet": bool(c.get("isTestnet")),
                "nativeCurrency": c.get("nativeCurrency") or {},
                "rpcs": _clean_rpcs(cid, c.get("rpc") or []),
                "explorers": [e.get("url") for e in (c.get("explorers") or []) if isinstance(e, dict) and e.get("url")],
            }
        self.loaded_at = time.time()
        return len(self.chains)

    def get(self, chain_id):
        return self.chains.get(int(chain_id))

    def all_chains(self, include_testnets=False):
        return [c for c in self.chains.values() if include_testnets or not c["isTestnet"]]

    def rpc_urls(self, chain_id, max_urls=3):
        c = self.get(chain_id)
        if not c:
            return []
        return [u for u in c["rpcs"] if u.startswith("https://")][:max_urls]
