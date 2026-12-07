"""Assinatura digital e informações de versão de executáveis. SOMENTE LEITURA.

Assinatura: Get-AuthenticodeSignature do PowerShell, que também valida assinaturas por
catálogo (a maioria dos arquivos do Windows). É lento (~0,15 s por arquivo), por isso:
- roda em segundo plano, em lotes, com prioridade baixa;
- resultados ficam em cache por (caminho, tamanho, data de modificação);
- quem consulta recebe "pendente" até o resultado chegar.

Os caminhos vão para o PowerShell como JSON pelo stdin (nunca interpolados no comando).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

from ..core.logging_setup import get_logger

log = get_logger("collectors.signatures")

BATCH_SIZE = 20
TIMEOUT_S = 120
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

PS_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$p = [Console]::In.ReadToEnd() | ConvertFrom-Json;"
    "@(Get-AuthenticodeSignature -LiteralPath $p -ErrorAction SilentlyContinue | ForEach-Object {"
    " [pscustomobject]@{path=$_.Path; status=[string]$_.Status;"
    " signer=$(if($_.SignerCertificate){$_.SignerCertificate.Subject}); type=[string]$_.SignatureType} })"
    " | ConvertTo-Json -Compress -Depth 2"
)

STATUS_PT = {
    "Valid": "Válida",
    "NotSigned": "Não assinado",
    "HashMismatch": "Arquivo alterado após a assinatura",
    "NotTrusted": "Certificado não confiável",
    "NotSupportedFileFormat": "Formato não suportado",
    "UnknownError": "Não foi possível verificar",
    "Incompatible": "Assinatura incompatível",
}

# Assinantes que identificam componentes do próprio Windows (não drivers WHQL de terceiros).
WINDOWS_SIGNERS = {"microsoft windows", "microsoft windows publisher", "microsoft windows production pca 2011"}


def cn_of(subject: str | None) -> str | None:
    if not subject:
        return None
    m = re.search(r"(?:^|,\s*)CN=(\"[^\"]+\"|[^,]+)", subject)
    return m.group(1).strip('"').strip() if m else None


@dataclass(frozen=True)
class Signature:
    status: str           # Valid, NotSigned, ... ou "Pending"/"Unavailable"
    signer: str | None    # CN do certificado
    kind: str | None      # Authenticode / Catalog / None

    @property
    def valid(self) -> bool:
        return self.status == "Valid"

    @property
    def is_windows(self) -> bool:
        return self.valid and (self.signer or "").lower() in WINDOWS_SIGNERS

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "status_text": STATUS_PT.get(self.status, "Verificando…" if self.status == "Pending" else "Indisponível"),
            "signer": self.signer,
            "kind": {"Catalog": "Catálogo do Windows", "Authenticode": "Embutida no arquivo"}.get(self.kind or "", None),
        }


PENDING = Signature("Pending", None, None)
UNAVAILABLE = Signature("Unavailable", None, None)


def file_key(path: str) -> tuple[str, int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (os.path.normcase(path), st.st_size, int(st.st_mtime))


def run_powershell(paths: list[str]) -> dict[str, Signature]:
    """Verifica um lote. Caminhos não retornados ficam como UNAVAILABLE."""
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
        input=json.dumps(paths),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_S,
        creationflags=CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
    )
    out: dict[str, Signature] = {}
    text = proc.stdout.strip()
    if text:
        data = json.loads(text)
        if isinstance(data, dict):
            data = [data]
        for d in data:
            if d.get("path"):
                out[os.path.normcase(d["path"])] = Signature(d.get("status") or "UnknownError", cn_of(d.get("signer")), d.get("type"))
    return out


class SignatureVerifier:
    def __init__(self, runner=run_powershell) -> None:
        self._runner = runner
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, int, int], Signature] = {}
        self._queue: list[tuple[str, tuple[str, int, int]]] = []
        self._queued: set[tuple[str, int, int]] = set()
        self._worker: threading.Thread | None = None

    def get(self, path: str | None) -> Signature:
        """Resultado do cache; se ainda não verificado, agenda e retorna PENDING."""
        if not path or not os.path.isabs(path):
            return UNAVAILABLE
        key = file_key(path)
        if key is None:
            return UNAVAILABLE
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            if key not in self._queued:
                self._queued.add(key)
                self._queue.append((path, key))
            self._ensure_worker()
        return PENDING

    def get_now(self, path: str | None, timeout: float = 30.0) -> Signature:
        """Como get(), mas espera a verificação terminar (até `timeout`). Usado antes de alterar algo:
        nenhuma decisão de segurança é tomada com a assinatura ainda "em verificação"."""
        import time

        deadline = time.monotonic() + timeout
        sig = self.get(path)
        while sig.status == "Pending" and time.monotonic() < deadline:
            time.sleep(0.1)
            sig = self.get(path)
        return sig

    def pending_count(self) -> int:
        with self._lock:
            return len(self._queue) + (1 if self._worker and self._worker.is_alive() else 0)

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run, name="wop-signatures", daemon=True)
            self._worker.start()

    def _run(self) -> None:
        while True:
            with self._lock:
                batch = self._queue[:BATCH_SIZE]
                del self._queue[:BATCH_SIZE]
                if not batch:
                    return
            try:
                results = self._runner([p for p, _ in batch])
            except Exception as exc:  # PowerShell ausente/bloqueado, timeout, JSON inválido
                log.warning("Verificação de assinaturas falhou: %s", exc)
                results = {}
            with self._lock:
                for path, key in batch:
                    self._cache[key] = results.get(os.path.normcase(path), UNAVAILABLE)
                    self._queued.discard(key)


_shared: SignatureVerifier | None = None
_shared_lock = threading.Lock()


def shared_verifier() -> SignatureVerifier:
    """Um único verificador (e cache) para todas as telas: cada arquivo é verificado uma vez."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = SignatureVerifier()
        return _shared


# ------------------------------------------------------------------ informações de versão

_version_cache: dict[tuple[str, int, int], dict[str, str | None]] = {}
_version_lock = threading.Lock()


def version_info(path: str | None) -> dict[str, str | None]:
    """CompanyName e FileDescription do recurso de versão do executável."""
    empty = {"company": None, "description": None, "product": None}
    if not path or not os.path.isabs(path):
        return empty
    key = file_key(path)
    if key is None:
        return empty
    with _version_lock:
        if key in _version_cache:
            return _version_cache[key]
    result = dict(empty)
    try:
        import win32api

        langs = win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation") or []
        for lang, codepage in langs[:1]:
            base = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\"
            for field, name in (("company", "CompanyName"), ("description", "FileDescription"), ("product", "ProductName")):
                try:
                    value = win32api.GetFileVersionInfo(path, base + name)
                    result[field] = str(value).strip() or None
                except Exception:
                    pass
    except Exception:
        pass  # sem recurso de versão ou acesso negado
    with _version_lock:
        _version_cache[key] = result
    return result
