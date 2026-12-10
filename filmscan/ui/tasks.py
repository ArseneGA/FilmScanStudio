"""Tâches de fond Qt avec arrêt propre.

Problème corrigé : à la fermeture, des QRunnable encore en file ou en cours émettaient vers des
objets de signal déjà détruits (« RuntimeError: Signal source has been deleted »).

Règles :
  - les résultats passent par le signal de l'exécuteur (fil principal) ; les rappels restent
    référencés jusqu'à leur livraison ;
  - `shutdown()` refuse les nouvelles tâches, retire celles qui n'ont pas démarré, demande l'arrêt
    aux tâches coopératives (jeton `cancelled`) puis attend la fin des tâches en cours (délai borné) ;
  - une tâche qui se termine après l'arrêt ne publie rien (pas d'émission vers un objet détruit).
"""
from __future__ import annotations
import threading
import traceback
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

try:
    from shiboken6 import isValid as _is_valid
except Exception:                                   # pragma: no cover
    def _is_valid(obj):
        return True


class CancelToken:
    """Jeton d'annulation coopératif, lisible depuis n'importe quel fil."""

    def __init__(self):
        self._evt = threading.Event()

    def cancel(self):
        self._evt.set()

    @property
    def cancelled(self) -> bool:
        return self._evt.is_set()


class _Task(QRunnable):
    def __init__(self, runner: "TaskRunner", tid: int, fn, token: CancelToken, pass_token: bool):
        super().__init__()
        self.runner, self.tid, self.fn, self.token, self.pass_token = runner, tid, fn, token, pass_token
        self.setAutoDelete(True)

    def run(self):
        r = self.runner
        if r.closing or self.token.cancelled:
            r._forget(self.tid)
            return
        ok = True
        try:
            res = self.fn(self.token) if self.pass_token else self.fn()
        except Exception:
            ok, res = False, traceback.format_exc()
        try:
            if not r.closing and _is_valid(r):
                r._result.emit(self.tid, ok, res)        # livré dans le fil Qt de l'exécuteur
                return
        except RuntimeError:                              # exécuteur détruit : plus personne à prévenir
            return
        r._forget(self.tid)


class TaskRunner(QObject):
    """Pool de fils + suivi des tâches actives + arrêt propre.

    Un seul objet signal (l'exécuteur lui-même, qui vit dans le fil Qt principal) : les rappels
    sont conservés dans un dictionnaire jusqu'à leur livraison, jamais libérés trop tôt.
    """
    _result = Signal(int, bool, object)

    def __init__(self, max_threads: int = 2, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(max_threads)
        self.closing = False
        self._lock = threading.Lock()
        self._next = 0
        self._active: dict[int, tuple] = {}             # tid -> (on_done, on_failed, token)
        self._result.connect(self._on_result)

    def submit(self, fn, on_done=None, on_failed=None, pass_token: bool = False) -> CancelToken | None:
        """Exécute fn() (ou fn(token)) en arrière-plan ; les rappels s'exécutent dans le fil Qt principal."""
        if self.closing:
            return None
        token = CancelToken()
        with self._lock:
            self._next += 1
            tid = self._next
            self._active[tid] = (on_done, on_failed, token)
        self.pool.start(_Task(self, tid, fn, token, pass_token))
        return token

    def _forget(self, tid):
        with self._lock:
            return self._active.pop(tid, None)

    def _on_result(self, tid, ok, res):
        entry = self._forget(tid)
        if entry is None or self.closing:
            return
        cb = entry[0] if ok else entry[1]
        if cb is not None:
            cb(res)

    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    def cancel_all(self):
        with self._lock:
            for *_, tok in self._active.values():
                tok.cancel()

    def shutdown(self, timeout_ms: int = 15000) -> bool:
        """Arrêt propre. Retourne True si toutes les tâches sont terminées dans le délai."""
        self.closing = True
        self.pool.clear()               # tâches non démarrées : abandonnées
        self.cancel_all()               # tâches coopératives : arrêt au prochain point de contrôle
        done = self.pool.waitForDone(timeout_ms)
        with self._lock:
            self._active.clear()
        return done
