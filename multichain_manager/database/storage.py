#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fachada de persistencia. A implementacao SQLite fica em core.db.Store."""
from ..core.db import Store, DEFAULT_DB, DEFAULT_DIR  # noqa: F401

__all__ = ["Store", "DEFAULT_DB", "DEFAULT_DIR"]
