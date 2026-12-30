#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agendador simples (opcional): dispara verificacoes periodicas em thread de fundo.
Usa threading.Timer; nao toca na interface (chamadas via callback)."""
import threading


class Scheduler:
    def __init__(self):
        self._timer = None
        self._stop = threading.Event()
        self.interval = None
        self.job = None

    def start(self, interval_seconds, job):
        self.stop()
        self.interval = interval_seconds
        self.job = job
        self._stop.clear()
        self._tick()

    def _tick(self):
        if self._stop.is_set() or not self.interval:
            return
        try:
            self.job()
        except Exception:
            pass
        if not self._stop.is_set():
            self._timer = threading.Timer(self.interval, self._tick)
            self._timer.daemon = True
            self._timer.start()

    def stop(self):
        self._stop.set()
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def is_running(self):
        return self._timer is not None and not self._stop.is_set()
