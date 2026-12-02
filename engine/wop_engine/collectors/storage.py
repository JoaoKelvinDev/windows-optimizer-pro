"""Análise de armazenamento (spec 9). SOMENTE LEITURA: nada é excluído, movido ou alterado.

- Varre uma unidade (ou pasta) em segundo plano, com prioridade baixa de disco e CPU
  (THREAD_MODE_BACKGROUND do Windows), e pode ser cancelada.
- Respeita permissões: o que o Windows nega é pulado e contado; nada tenta contornar.
- Não segue pontos de junção/links de pasta (evita contar duas vezes e ciclos).
- Arquivos só na nuvem (OneDrive "sob demanda") não ocupam disco e não são somados.
- Tamanho = tamanho lógico do arquivo (pode diferir do espaço alocado em arquivos
  compactados/esparsos; links físicos contam uma vez por caminho).
"""

from __future__ import annotations

import ctypes
import heapq
import os
import stat
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from ..core.logging_setup import get_logger

log = get_logger("collectors.storage")

MIN_NODE_BYTES = 1024**2          # pastas menores que isto viram "itens menores" no resultado
LARGE_FILE_BYTES = 100 * 1024**2  # arquivos grandes: 100 MB ou mais
LARGE_FILES_KEPT = 100

FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_ONLY = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS

THREAD_MODE_BACKGROUND_BEGIN = 0x00010000
THREAD_MODE_BACKGROUND_END = 0x00020000

CATEGORIES = {
    "system": "Sistema Windows",
    "system_files": "Arquivos do sistema na raiz (memória virtual e hibernação)",
    "apps": "Aplicativos e jogos",
    "appdata": "Dados e caches de aplicativos (AppData)",
    "personal": "Arquivos pessoais",
    "recycle": "Lixeira",
    "other": "Outras pastas",
}

TYPE_GROUPS = {
    "video": ("Vídeos", {"mp4", "mkv", "avi", "mov", "wmv", "webm", "flv", "m4v", "mpg", "mpeg", "m2ts"}),
    "image": ("Imagens", {"jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "tif", "tiff", "raw", "cr2", "nef", "psd", "svg", "ico"}),
    "audio": ("Áudio", {"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus"}),
    "document": ("Documentos", {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "txt", "rtf", "csv", "md", "epub"}),
    "archive": ("Compactados", {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "cab", "zst"}),
    "installer": ("Instaladores e imagens de disco", {"msi", "msix", "msixbundle", "appx", "appxbundle", "iso", "img"}),
    "vdisk": ("Discos virtuais", {"vhd", "vhdx", "vmdk", "vdi", "qcow2"}),
    "binary": ("Programas e bibliotecas", {"exe", "dll", "sys", "so", "pyd", "lib", "node", "jar", "ocx", "mui", "wasm"}),
    "game_data": ("Pacotes de dados de jogos e apps", {"pak", "bundle", "assets", "upk", "wad", "vpk", "dat", "bin", "pck", "ucas", "utoc"}),
    "code": ("Código-fonte e scripts", {"js", "mjs", "cjs", "ts", "tsx", "jsx", "json", "map", "py", "pyc", "pyi", "css",
                                        "scss", "html", "htm", "xml", "yml", "yaml", "toml", "c", "h", "cpp", "hpp", "cs",
                                        "java", "go", "rs", "rb", "php", "sh", "ps1", "bat", "cmd", "lua", "sql", "mts", "cts"}),
    "ai_model": ("Modelos de IA", {"onnx", "gguf", "safetensors", "pt", "pth", "ckpt", "tflite", "mlmodel"}),
    "database": ("Bancos de dados e caches", {"db", "sqlite", "sqlite3", "ldb", "log", "etl", "edb", "mdb", "tmp", "cache"}),
}
EXT_TO_GROUP = {ext: g for g, (_label, exts) in TYPE_GROUPS.items() for ext in exts}

PERSONAL_DIRS = {"desktop", "documents", "downloads", "pictures", "videos", "music", "área de trabalho", "documentos", "imagens", "vídeos", "músicas"}
ROOT_SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp"}


class Node:
    __slots__ = ("name", "parent", "size", "files", "children", "small_bytes", "small_count", "denied", "category")

    def __init__(self, name: str, parent: "Node | None", category: str) -> None:
        self.name = name
        self.parent = parent
        self.size = 0
        self.files = 0
        self.children: dict[str, Node] = {}
        self.small_bytes = 0   # pastas pequenas agrupadas
        self.small_count = 0
        self.denied = 0
        self.category = category


def child_category(parent: Node, name: str, depth: int, windir_name: str | None) -> str:
    """Categoria de uma pasta a partir da pasta pai (depth = profundidade da pasta nova; raiz = 0)."""
    low = name.lower()
    if depth == 1:
        if windir_name and low == windir_name:
            return "system"
        if low in ("program files", "program files (x86)", "programdata", "xboxgames"):
            return "apps"
        if low == "$recycle.bin":
            return "recycle"
        if low == "users":
            return "users"
        return "other"
    cat = parent.category
    if cat == "users":
        return "user_home" if depth == 2 else "other"
    if cat == "user_home":
        if low == "appdata":
            return "appdata"
        if low in PERSONAL_DIRS or low.startswith("onedrive"):
            return "personal"
        return "other"
    if cat == "appdata" and depth == 4 and low == "local":
        return "appdata_local"
    if cat == "appdata_local":
        return "apps" if low == "programs" else "appdata"
    return cat


def public_category(cat: str) -> str:
    return {"users": "other", "user_home": "other", "appdata_local": "appdata"}.get(cat, cat)


def file_group(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return EXT_TO_GROUP.get(ext, "other")


def _background(begin: bool) -> None:
    try:
        k32 = ctypes.windll.kernel32
        k32.SetThreadPriority(k32.GetCurrentThread(), THREAD_MODE_BACKGROUND_BEGIN if begin else THREAD_MODE_BACKGROUND_END)
    except (AttributeError, OSError):
        pass


class StorageScan:
    """Uma varredura. Rode com start(); acompanhe com progress(); cancele com cancel()."""

    def __init__(self, root: str, *, windir: str | None = None, background: bool = True,
                 on_done: Callable[["StorageScan"], None] | None = None) -> None:
        self.root_path = os.path.abspath(root)
        if not self.root_path.endswith("\\") and len(self.root_path) == 2:
            self.root_path += "\\"
        win = windir or os.environ.get("SystemRoot", r"C:\Windows")
        same_drive = os.path.splitdrive(win)[0].lower() == os.path.splitdrive(self.root_path)[0].lower()
        # categorias por caminho (Windows, Usuários, Arquivos de Programas…) só valem na raiz da unidade
        self.is_drive_root = len(self.root_path) <= 3
        self.windir_name = os.path.basename(win.rstrip("\\")).lower() if same_drive and self.is_drive_root else None
        self._background = background
        self._on_done = on_done
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self.state = "pending"  # pending → running → done | cancelled | error
        self.error: str | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.files = 0
        self.dirs = 0
        self.bytes = 0
        self.denied = 0
        self.skipped_links = 0
        self.cloud_only = 0
        self.current = ""
        self.root: Node | None = None
        self.large_files: list[tuple[int, str, float]] = []
        self.types: dict[str, list[int]] = {}
        self.categories: dict[str, int] = {}
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ controle

    def start(self) -> None:
        self.state = "running"
        self.started_at = time.time()
        self._thread = threading.Thread(target=self._run, name="wop-storage-scan", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def progress(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.state, "root": self.root_path, "files": self.files, "dirs": self.dirs, "bytes": self.bytes,
                "denied": self.denied, "skipped_links": self.skipped_links, "cloud_only": self.cloud_only,
                "current": self.current, "error": self.error,
                "started_at": self.started_at, "finished_at": self.finished_at,
                "elapsed_s": round((self.finished_at or time.time()) - self.started_at, 1) if self.started_at else 0,
            }

    # ------------------------------------------------------------------ varredura

    def _run(self) -> None:
        if self._background:
            _background(True)
        state, error = "done", None
        try:
            self._scan()
            self.finished_at = time.time()
            if self._cancel.is_set():
                state = "cancelled"
            elif self._on_done:
                try:
                    self._on_done(self)  # antes de marcar "done": quem consultar já encontra o histórico salvo
                except Exception:
                    log.exception("Falha ao concluir a análise")
        except Exception as exc:  # nunca derrubar o motor
            log.exception("Falha na varredura de %s", self.root_path)
            state, error = "error", f"Falha inesperada na análise: {exc}"
        finally:
            if self._background:
                _background(False)
            with self._lock:
                self.finished_at = self.finished_at or time.time()
                self.state, self.error = state, error

    def _scan(self) -> None:
        root = Node(self.root_path, None, "other")
        order: list[Node] = [root]
        stack: list[tuple[Node, str, int]] = [(root, self.root_path, 0)]
        heap: list[tuple[int, str, float]] = []
        types: dict[str, list[int]] = {}
        cats: dict[str, int] = {}
        last_update = 0.0
        while stack:
            if self._cancel.is_set():
                return
            node, path, depth = stack.pop()
            try:
                it = os.scandir(path)
            except OSError:
                node.denied += 1
                with self._lock:
                    self.denied += 1
                continue
            files = size = denied = links = cloud = 0
            with it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        denied += 1
                        continue
                    attrs = getattr(st, "st_file_attributes", 0)
                    if stat.S_ISDIR(st.st_mode):
                        if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            links += 1  # junção/link de pasta: não seguir
                            continue
                        cat = child_category(node, entry.name, depth + 1, self.windir_name)
                        child = Node(entry.name, node, cat)
                        node.children[entry.name] = child
                        order.append(child)
                        stack.append((child, entry.path, depth + 1))
                        continue
                    if attrs & CLOUD_ONLY:
                        cloud += 1  # só na nuvem: não ocupa disco
                        continue
                    n = st.st_size
                    files += 1
                    size += n
                    g = types.setdefault(file_group(entry.name), [0, 0])
                    g[0] += n
                    g[1] += 1
                    fcat = "system_files" if depth == 0 and entry.name.lower() in ROOT_SYSTEM_FILES else public_category(node.category)
                    cats[fcat] = cats.get(fcat, 0) + n
                    if n >= LARGE_FILE_BYTES:
                        item = (n, entry.path, st.st_mtime)
                        if len(heap) < LARGE_FILES_KEPT:
                            heapq.heappush(heap, item)
                        elif n > heap[0][0]:
                            heapq.heapreplace(heap, item)
            node.size += size
            node.files += files
            node.denied += denied
            now = time.monotonic()
            with self._lock:
                self.files += files
                self.bytes += size
                self.dirs += 1
                self.denied += denied
                self.skipped_links += links
                self.cloud_only += cloud
                if now - last_update > 0.25:
                    self.current = path
                    last_update = now

        # soma de baixo para cima (filhos sempre aparecem depois do pai em `order`)
        for n in reversed(order):
            if n.parent is not None:
                n.parent.size += n.size
                n.parent.files += n.files
                n.parent.denied += n.denied
        # agrupa pastas pequenas para economizar memória
        for n in order:
            small = [k for k, c in n.children.items() if c.size < MIN_NODE_BYTES]
            for k in small:
                c = n.children.pop(k)
                n.small_bytes += c.size
                n.small_count += 1
        self.root = root
        self.large_files = sorted(heap, reverse=True)
        self.types = types
        self.categories = cats

    # ------------------------------------------------------------------ consultas

    def find(self, path: str) -> Node | None:
        """Nó de uma pasta analisada (caminho absoluto, sem diferenciar maiúsculas)."""
        if self.root is None:
            return None
        base = self.root_path.rstrip("\\").lower()
        target = os.path.normpath(path).rstrip("\\").lower()
        if target == base:
            return self.root
        if not target.startswith(base + "\\"):
            return None
        node = self.root
        for part in target[len(base) + 1 :].split("\\"):
            nxt = next((c for k, c in node.children.items() if k.lower() == part), None)
            if nxt is None:
                return None
            node = nxt
        return node

    def path_of(self, node: Node) -> str:
        parts = []
        n: Node | None = node
        while n is not None and n.parent is not None:
            parts.append(n.name)
            n = n.parent
        return os.path.join(self.root_path, *reversed(parts)) if parts else self.root_path

    def folders_for_history(self, min_bytes: int = 500 * 1024**2, max_depth: int = 6) -> list[tuple[str, int]]:
        """Pastas grandes (para comparar o crescimento entre análises)."""
        out: list[tuple[str, int]] = []
        if self.root is None:
            return out
        stack: list[tuple[Node, int]] = [(self.root, 0)]
        while stack:
            node, depth = stack.pop()
            if node.size < min_bytes:
                continue
            out.append((self.path_of(node), node.size))
            if depth < max_depth:
                stack.extend((c, depth + 1) for c in node.children.values())
        return out


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
