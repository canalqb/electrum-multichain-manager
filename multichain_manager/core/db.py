#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Registro persistente (SQLite) do MultiChain Wallet Manager.

Guarda:
  - chaves privadas normalizadas (hex) e WIFs equivalentes;
  - enderecos BTC derivados (5 tipos) e seus scripthashes;
  - resultados por provedor (BTC / TRX / EVM), veredictos por rede e por chave;
  - trilha de auditoria (audit).

Nenhum dado sai do computador: o banco fica em ~/.multichain_manager/registry.db
(NUNCA dentro da pasta de plugins nem junto com a carteira).
"""
import json
import os
import sqlite3
import threading
import time

DEFAULT_DIR = os.path.join(os.path.expanduser("~"), ".multichain_manager")
DEFAULT_DB = os.path.join(DEFAULT_DIR, "registry.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS keys (
    priv_hex   TEXT PRIMARY KEY,
    wif_c      TEXT,
    wif_u      TEXT,
    eth_address TEXT,
    trx_address TEXT,
    source     TEXT DEFAULT '',
    origin     TEXT DEFAULT 'user',
    added_at   REAL,
    load_state TEXT DEFAULT 'pending',
    load_error TEXT DEFAULT '',
    loaded_at  REAL
);
CREATE TABLE IF NOT EXISTS btc_addresses (
    priv_hex   TEXT NOT NULL,
    kind       TEXT NOT NULL,
    address    TEXT NOT NULL,
    scripthash TEXT NOT NULL,
    PRIMARY KEY (priv_hex, kind)
);
CREATE INDEX IF NOT EXISTS ix_btc_addr_sh ON btc_addresses(scripthash);
CREATE TABLE IF NOT EXISTS btc_checks (
    priv_hex   TEXT NOT NULL,
    kind       TEXT NOT NULL,
    provider   TEXT NOT NULL,
    tx_count   INTEGER,
    balance_sat INTEGER,
    status     TEXT,
    error      TEXT,
    checked_at REAL,
    PRIMARY KEY (priv_hex, kind, provider)
);
CREATE TABLE IF NOT EXISTS btc_verdicts (
    priv_hex   TEXT PRIMARY KEY,
    verdict    TEXT,
    tx_count   INTEGER,
    detail     TEXT,
    checked_at REAL
);
CREATE TABLE IF NOT EXISTS evm_checks (
    priv_hex   TEXT NOT NULL,
    chain_id   INTEGER NOT NULL,
    provider   TEXT NOT NULL,
    status     TEXT,
    tx_count   INTEGER,
    nonce      INTEGER,
    balance    TEXT,
    error      TEXT,
    checked_at REAL,
    PRIMARY KEY (priv_hex, chain_id, provider)
);
CREATE TABLE IF NOT EXISTS evm_verdicts (
    priv_hex   TEXT NOT NULL,
    chain_id   INTEGER NOT NULL,
    verdict    TEXT,
    detail     TEXT,
    checked_at REAL,
    PRIMARY KEY (priv_hex, chain_id)
);
CREATE TABLE IF NOT EXISTS trx_checks (
    priv_hex   TEXT NOT NULL,
    provider   TEXT NOT NULL,
    tx_count   INTEGER,
    trc20_count INTEGER,
    balance_sun INTEGER,
    status     TEXT,
    error      TEXT,
    checked_at REAL,
    PRIMARY KEY (priv_hex, provider)
);
CREATE TABLE IF NOT EXISTS key_verdicts (
    priv_hex   TEXT PRIMARY KEY,
    verdict    TEXT,
    reason     TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         REAL,
    action     TEXT,
    priv_hex   TEXT,
    detail     TEXT,
    mode       TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key        TEXT PRIMARY KEY,
    value      TEXT
);
"""


class Store:
    def __init__(self, path=None):
        self.path = path or DEFAULT_DB
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._lock = threading.RLock()
        self._con = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._con.row_factory = sqlite3.Row
        try:
            self._con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        with self._lock:
            self._con.executescript(_SCHEMA)
            self._con.commit()

    def close(self):
        with self._lock:
            try:
                self._con.close()
            except Exception:
                pass

    # ---------------- meta ----------------
    def get_meta(self, key, default=None):
        with self._lock:
            row = self._con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return row["value"]

    def set_meta(self, key, value):
        with self._lock:
            self._con.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))
            self._con.commit()

    # ---------------- keys ----------------
    def add_key(self, priv_hex, wif_c, wif_u, eth_address, trx_address,
                source="", origin="user"):
        """Insere (ou ignora) uma chave. Retorna True se era nova."""
        with self._lock:
            cur = self._con.execute(
                "INSERT OR IGNORE INTO keys(priv_hex, wif_c, wif_u, eth_address, trx_address, "
                "source, origin, added_at, load_state) VALUES(?,?,?,?,?,?,?,?, 'pending')",
                (priv_hex, wif_c, wif_u, eth_address, trx_address, source, origin, time.time()))
            self._con.commit()
            return cur.rowcount > 0

    def add_keys_bulk(self, rows):
        """Insere varias chaves numa unica transacao (rapido para importacoes grandes).
        rows: (priv_hex, wif_c, wif_u, eth_address, trx_address, source, origin).
        Retorna quantas eram novas."""
        if not rows:
            return 0
        now = time.time()
        with self._lock:
            before = self._con.total_changes
            self._con.executemany(
                "INSERT OR IGNORE INTO keys(priv_hex, wif_c, wif_u, eth_address, trx_address, "
                "source, origin, added_at, load_state) VALUES(?,?,?,?,?,?,?,?, 'pending')",
                [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], now) for r in rows])
            self._con.commit()
            return self._con.total_changes - before

    def all_priv_hexes(self):
        """Conjunto de todas as chaves ja registradas (consulta unica)."""
        with self._lock:
            return {r[0] for r in self._con.execute("SELECT priv_hex FROM keys").fetchall()}

    def known_btc_addresses(self):
        """Conjunto de todos os enderecos BTC derivados ja registrados (5 tipos por chave)."""
        with self._lock:
            return {r[0] for r in self._con.execute(
                "SELECT DISTINCT address FROM btc_addresses").fetchall()}

    def mark_loaded(self, priv_hex, btc_addresses):
        """btc_addresses: dict kind -> (address, scripthash)."""
        self.mark_loaded_many([(priv_hex, btc_addresses, None, None)])

    def mark_loaded_many(self, items):
        """items: lista de (priv_hex, btc_addresses, eth_address, trx_address).
        Grava enderecos BTC e marca como loaded numa unica transacao."""
        if not items:
            return
        now = time.time()
        addr_rows = []
        upd_rows = []
        for ph, addrs, eth, trx in items:
            for kind, (addr, sh) in (addrs or {}).items():
                addr_rows.append((ph, kind, addr, sh))
            upd_rows.append((now, eth, trx, ph))
        with self._lock:
            if addr_rows:
                self._con.executemany(
                    "INSERT OR REPLACE INTO btc_addresses(priv_hex, kind, address, scripthash) "
                    "VALUES(?,?,?,?)", addr_rows)
            self._con.executemany(
                "UPDATE keys SET load_state='loaded', load_error='', loaded_at=?, "
                "eth_address=COALESCE(NULLIF(eth_address,''), ?), "
                "trx_address=COALESCE(NULLIF(trx_address,''), ?) WHERE priv_hex=?",
                upd_rows)
            self._con.commit()

    def mark_load_error(self, priv_hex, error):
        with self._lock:
            self._con.execute(
                "UPDATE keys SET load_state='error', load_error=?, loaded_at=? WHERE priv_hex=?",
                (str(error)[:300], time.time(), priv_hex))
            self._con.commit()

    def pending_keys(self, limit=None):
        q = "SELECT priv_hex, wif_c, wif_u, source, origin FROM keys WHERE load_state='pending' ORDER BY added_at"
        if limit:
            q += " LIMIT %d" % int(limit)
        with self._lock:
            return [dict(r) for r in self._con.execute(q).fetchall()]

    def pending_priv_hexes(self, limit=500):
        with self._lock:
            rows = self._con.execute(
                "SELECT priv_hex FROM keys WHERE load_state='pending' ORDER BY added_at LIMIT ?",
                (int(limit),)).fetchall()
            return [r[0] for r in rows]

    def loaded_priv_hexes(self):
        with self._lock:
            return [r[0] for r in self._con.execute(
                "SELECT priv_hex FROM keys WHERE load_state='loaded' ORDER BY added_at").fetchall()]

    def uncertain_priv_hexes(self):
        """Chaves carregadas sem veredicto ou com veredicto 'inconclusive'."""
        with self._lock:
            return [r[0] for r in self._con.execute(
                "SELECT k.priv_hex FROM keys k LEFT JOIN key_verdicts v ON v.priv_hex = k.priv_hex "
                "WHERE k.load_state='loaded' AND (v.verdict IS NULL OR v.verdict='inconclusive') "
                "ORDER BY k.added_at").fetchall()]

    def loaded_keys(self, limit=None):
        q = ("SELECT k.*, v.verdict AS key_verdict, v.reason AS verdict_reason, v.updated_at AS verdict_at "
             "FROM keys k LEFT JOIN key_verdicts v ON v.priv_hex = k.priv_hex "
             "WHERE k.load_state='loaded' ORDER BY k.added_at DESC")
        with self._lock:
            if limit:
                rows = self._con.execute(q + " LIMIT ?", (int(limit),)).fetchall()
            else:
                rows = self._con.execute(q).fetchall()
            return [dict(r) for r in rows]

    def evm_chain_totals(self):
        """Agregado por rede: {chain_id: {'tx': n, 'clean': n, 'inconclusive': n}}."""
        with self._lock:
            rows = self._con.execute(
                "SELECT chain_id, verdict, COUNT(*) AS n FROM evm_verdicts "
                "GROUP BY chain_id, verdict").fetchall()
        out = {}
        for r in rows:
            out.setdefault(int(r["chain_id"]), {})[r["verdict"]] = int(r["n"])
        return out

    def get_key(self, priv_hex):
        with self._lock:
            r = self._con.execute("SELECT * FROM keys WHERE priv_hex=?", (priv_hex,)).fetchone()
            return dict(r) if r else None

    def btc_addresses_for(self, priv_hex):
        with self._lock:
            rows = self._con.execute(
                "SELECT kind, address, scripthash FROM btc_addresses WHERE priv_hex=?",
                (priv_hex,)).fetchall()
            return {r["kind"]: (r["address"], r["scripthash"]) for r in rows}

    def all_btc_scripthashes(self):
        """Retorna lista de (priv_hex, kind, address, scripthash)."""
        with self._lock:
            rows = self._con.execute(
                "SELECT priv_hex, kind, address, scripthash FROM btc_addresses").fetchall()
            return [(r["priv_hex"], r["kind"], r["address"], r["scripthash"]) for r in rows]

    # ---------------- results ----------------
    def save_btc_check(self, priv_hex, kind, provider, tx_count, balance_sat, status, error=""):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO btc_checks(priv_hex, kind, provider, tx_count, balance_sat, "
                "status, error, checked_at) VALUES(?,?,?,?,?,?,?,?)",
                (priv_hex, kind, provider, tx_count, balance_sat, status, (error or "")[:200],
                 time.time()))
            self._con.commit()

    def btc_checks_for(self, priv_hex):
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM btc_checks WHERE priv_hex=?", (priv_hex,)).fetchall()
            return [dict(r) for r in rows]

    def save_btc_verdict(self, priv_hex, verdict, tx_count, detail):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO btc_verdicts(priv_hex, verdict, tx_count, detail, checked_at) "
                "VALUES(?,?,?,?,?)",
                (priv_hex, verdict, tx_count, detail, time.time()))
            self._con.commit()

    def get_btc_verdict(self, priv_hex):
        with self._lock:
            r = self._con.execute("SELECT * FROM btc_verdicts WHERE priv_hex=?",
                                  (priv_hex,)).fetchone()
            return dict(r) if r else None

    def save_evm_check(self, priv_hex, chain_id, provider, status, tx_count, nonce, balance, error=""):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO evm_checks(priv_hex, chain_id, provider, status, tx_count, "
                "nonce, balance, error, checked_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (priv_hex, int(chain_id), provider, status, tx_count, nonce, str(balance),
                 (error or "")[:200], time.time()))
            self._con.commit()

    def save_evm_verdict(self, priv_hex, chain_id, verdict, detail):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO evm_verdicts(priv_hex, chain_id, verdict, detail, checked_at) "
                "VALUES(?,?,?,?,?)",
                (priv_hex, int(chain_id), verdict, detail, time.time()))
            self._con.commit()

    def evm_verdicts_for(self, priv_hex):
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM evm_verdicts WHERE priv_hex=?", (priv_hex,)).fetchall()
            return {r["chain_id"]: dict(r) for r in rows}

    def save_trx_check(self, priv_hex, provider, tx_count, trc20_count, balance_sun, status, error=""):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO trx_checks(priv_hex, provider, tx_count, trc20_count, "
                "balance_sun, status, error, checked_at) VALUES(?,?,?,?,?,?,?,?)",
                (priv_hex, provider, tx_count, trc20_count, balance_sun, status,
                 (error or "")[:200], time.time()))
            self._con.commit()

    def trx_checks_for(self, priv_hex):
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM trx_checks WHERE priv_hex=?", (priv_hex,)).fetchall()
            return [dict(r) for r in rows]

    def save_key_verdict(self, priv_hex, verdict, reason):
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO key_verdicts(priv_hex, verdict, reason, updated_at) "
                "VALUES(?,?,?,?)", (priv_hex, verdict, (reason or "")[:500], time.time()))
            self._con.commit()

    def counts(self):
        """Resumo para o painel."""
        with self._lock:
            q = lambda sql, *a: self._con.execute(sql, a).fetchone()[0]
            return {
                "keys": q("SELECT COUNT(*) FROM keys"),
                "loaded": q("SELECT COUNT(*) FROM keys WHERE load_state='loaded'"),
                "pending": q("SELECT COUNT(*) FROM keys WHERE load_state='pending'"),
                "errors": q("SELECT COUNT(*) FROM keys WHERE load_state='error'"),
                "with_tx": q("SELECT COUNT(*) FROM key_verdicts WHERE verdict='tx'"),
                "clean": q("SELECT COUNT(*) FROM key_verdicts WHERE verdict='clean'"),
                "inconclusive": q("SELECT COUNT(*) FROM key_verdicts WHERE verdict='inconclusive'"),
                "unverified": q("SELECT COUNT(*) FROM keys k WHERE k.load_state='loaded' AND NOT EXISTS "
                                "(SELECT 1 FROM key_verdicts v WHERE v.priv_hex=k.priv_hex)"),
            }

    # ---------------- audit ----------------
    def audit(self, action, priv_hex="", detail="", mode="simulacao"):
        with self._lock:
            self._con.execute(
                "INSERT INTO audit(ts, action, priv_hex, detail, mode) VALUES(?,?,?,?,?)",
                (time.time(), action, priv_hex, (detail or "")[:1000], mode))
            self._con.commit()

    def audit_list(self, limit=200):
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
            return [dict(r) for r in rows]

    # ---------------- maintenance ----------------
    def reset_verifications(self):
        with self._lock:
            for t in ("btc_checks", "btc_verdicts", "evm_checks", "evm_verdicts",
                      "trx_checks", "key_verdicts"):
                self._con.execute("DELETE FROM %s" % t)
            self._con.commit()

    def forget_key(self, priv_hex):
        with self._lock:
            for t in ("keys", "btc_addresses", "btc_checks", "btc_verdicts", "evm_checks",
                      "evm_verdicts", "trx_checks", "key_verdicts"):
                col = "priv_hex"
                self._con.execute("DELETE FROM %s WHERE %s=?" % (t, col), (priv_hex,))
            self._con.commit()
