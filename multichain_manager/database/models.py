#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Constantes de estado usadas pelo banco e pela interface."""
STATE_PENDING = "pending"
STATE_LOADED = "loaded"
STATE_ERROR = "error"
VERDICT_TX = "tx"
VERDICT_CLEAN = "clean"
VERDICT_INCONCLUSIVE = "inconclusive"
VERDICT_LABEL = {
    VERDICT_TX: "Com transações",
    VERDICT_CLEAN: "Sem transações",
    VERDICT_INCONCLUSIVE: "Inconclusiva",
}
