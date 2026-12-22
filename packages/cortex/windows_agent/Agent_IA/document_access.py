"""Accès documentaire sécurisé (lecture/écriture multi-formats) pour Agent_IA Windows.

Toutes les fonctions de ce module supposent que le chemin a DÉJÀ été validé contre
`LBG_DESKTOP_FILE_ALLOWLIST_DIRS` et le jeton d'approbation `LBG_DESKTOP_APPROVAL_TOKEN`
par l'appelant (`main.py` / `/invoke`).
"""

from __future__ import annotations

import base64
import html
import io
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

# Extensions refusées en écriture (protection anti-exécution)
FORBIDDEN_WRITE_EXTENSIONS = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".msi",
        ".msp",
        ".dll",
        ".sys",
        ".scr",
        ".com",
        ".pif",
        ".reg",
        ".hta",
        ".jar",
        ".lnk",
        ".cpl",
        ".inf",
    }
)

_TEXT_EXTENSIONS = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".tsv",
        ".json",
        ".yaml",
        ".yml",
        ".xml",
        ".html",
        ".htm",
        ".ini",
        ".cfg",
        ".conf",
        ".log",
        ".py",
        ".css",
        ".sql",
        ".tex",
        ".env",
    }
)

_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic"}
)

_IGNORED_NAMES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


def list_dir_safe(
    root: Path,
    *,
    max_depth: int = 2,
    max_entries: int = 200,
) -> dict[str, Any]:
    """Liste les fichiers et sous-dossiers sous `root` de façon bornée."""
    if not root.exists():
        return {"ok": False, "outcome": "not_found", "error": f"Dossier introuvable : {root}"}
    if not root.is_dir():
        return {"ok": False, "outcome": "bad_request", "error": f"Le chemin n'est pas un dossier : {root}"}

    depth_limit = max(1, min(int(max_depth), 4))
    entry_limit = max(1, min(int(max_entries), 500))
    entries: list[dict[str, Any]] = []
    truncated = False

    def _walk(current: Path, depth: int) -> None:
        nonlocal truncated
        if depth > depth_limit or truncated:
            return
        try:
            children = sorted(
                current.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            )
        except OSError:
            return
        for child in children:
            name_low = child.name.lower()
            if name_low in _IGNORED_NAMES or child.name.startswith("~$"):
                continue
            if len(entries) >= entry_limit:
                truncated = True
                return
            try:
                st = child.stat()
                is_dir = child.is_dir()
                mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
                size_bytes = 0 if is_dir else int(st.st_size)
            except OSError:
                is_dir = False
                mtime = ""
                size_bytes = 0

            try:
                rel = str(child.relative_to(root))
            except ValueError:
                rel = child.name

            entries.append(
                {
                    "name": child.name,
                    "rel_path": rel,
                    "path": str(child),
                    "is_dir": is_dir,
                    "size_bytes": size_bytes,
                    "ext": "" if is_dir else child.suffix.lower(),
                    "mtime": mtime,
                }
            )
            if is_dir and depth < depth_limit:
                _walk(child, depth + 1)

    _walk(root, 1)
    return {
        "ok": True,
        "outcome": "ok",
        "path": str(root),
        "count": len(entries),
        "truncated": truncated,
        "entries": entries,
    }


def _read_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_docx_text(path: Path) -> str:
    """Extrait le texte d'un fichier .docx sans dépendance externe (stdlib zipfile + XML)."""
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        xml_targets = [
            n
            for n in ("word/header1.xml", "word/document.xml", "word/footer1.xml")
            if n in zf.namelist()
        ]
        for target in xml_targets:
            data = zf.read(target)
            root = ET.fromstring(data)
            for elem in root.iter():
                if elem.tag == f"{w_ns}p":
                    texts = [t.text for t in elem.iter(f"{w_ns}t") if t.text]
                    line = "".join(texts).strip()
                    if line:
                        parts.append(line)
    return "\n".join(parts)


def _extract_odt_text(path: Path) -> str:
    """Extrait le texte d'un fichier LibreOffice .odt via stdlib zipfile + XML."""
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "content.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("content.xml"))
        for elem in root.iter():
            tag_local = elem.tag.split("}")[-1]
            if tag_local in ("p", "h"):
                line = "".join(elem.itertext()).strip()
                if line:
                    parts.append(line)
    return "\n".join(parts)


def _extract_rtf_text(raw_text: str) -> str:
    """Conversion simple RTF → texte lisible."""
    # Décodage hex \'xx (Windows-1252)
    def _hex_sub(match: re.Match[str]) -> str:
        try:
            return bytes([int(match.group(1), 16)]).decode("cp1252", errors="replace")
        except Exception:
            return ""

    text = re.sub(r"\\'([0-9a-fA-F]{2})", _hex_sub, raw_text)
    text = re.sub(r"\\par\b|\\line\b", "\n", text)
    text = re.sub(r"\\tab\b", "\t", text)
    # Supprime les destinations ignorées (fonttbl, colortbl, stylesheet, info, \*)
    text = re.sub(r"\{\\\*[^{}]*\}", "", text)
    text = re.sub(r"\{\\(?:fonttbl|colortbl|stylesheet|info|pict)[^{}]*\}", "", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d*\s?", "", text)
    text = text.replace("{", "").replace("}", "")
    lines = [ln.strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_pdf_text(path: Path) -> tuple[str | None, str | None]:
    """Tente d'extraire le texte d'un PDF via pypdf, PyMuPDF (fitz) ou pdfplumber."""
    # 1) pypdf / PyPDF2
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            return "\n\n".join(p for p in pages if p), None
        except ImportError:
            continue
        except Exception as exc:
            return None, f"Erreur lecture PDF ({mod_name}) : {exc}"

    # 2) PyMuPDF (fitz)
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        pages = [page.get_text("text").strip() for page in doc]
        doc.close()
        return "\n\n".join(p for p in pages if p), None
    except ImportError:
        pass
    except Exception as exc:
        return None, f"Erreur lecture PDF (fitz) : {exc}"

    # 3) pdfplumber
    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(str(path)) as pdf:
            pages = [(p.extract_text() or "").strip() for p in pdf.pages]
        return "\n\n".join(p for p in pages if p), None
    except ImportError:
        pass
    except Exception as exc:
        return None, f"Erreur lecture PDF (pdfplumber) : {exc}"

    return (
        None,
        "Aucune bibliothèque PDF installée sur l'agent Windows (installer `pypdf` via `pip install pypdf`).",
    )


def read_document_safe(path: Path, *, max_chars: int = 24000) -> dict[str, Any]:
    """Lit un document local (texte, .docx, .odt, .rtf, .pdf) et renvoie son contenu borné."""
    if not path.exists():
        return {"ok": False, "outcome": "not_found", "error": f"Fichier introuvable : {path}"}
    if not path.is_file():
        return {"ok": False, "outcome": "bad_request", "error": f"Le chemin n'est pas un fichier : {path}"}

    limit = max(500, min(int(max_chars), 100000))
    ext = path.suffix.lower()
    size_bytes = path.stat().st_size

    if size_bytes > 25 * 1024 * 1024:
        return {
            "ok": False,
            "outcome": "too_large",
            "error": f"Fichier trop volumineux ({size_bytes} octets, max 25 Mo).",
            "path": str(path),
            "ext": ext,
        }

    if ext in _IMAGE_EXTENSIONS:
        return {
            "ok": True,
            "outcome": "ok",
            "path": str(path),
            "ext": ext,
            "format": "image",
            "size_bytes": size_bytes,
            "chars": 0,
            "truncated": False,
            "content": f"[Image {ext} — {size_bytes} octets : contenu visuel non textuel]",
        }

    try:
        if ext == ".docx":
            text = _extract_docx_text(path)
            fmt = "docx"
        elif ext == ".odt":
            text = _extract_odt_text(path)
            fmt = "odt"
        elif ext == ".rtf":
            text = _extract_rtf_text(_read_text_bytes(path.read_bytes()))
            fmt = "rtf"
        elif ext == ".pdf":
            pdf_text, pdf_err = _extract_pdf_text(path)
            if pdf_err is not None:
                return {
                    "ok": False,
                    "outcome": "unsupported_format",
                    "error": pdf_err,
                    "path": str(path),
                    "ext": ext,
                }
            text = pdf_text or ""
            fmt = "pdf"
        elif ext in _TEXT_EXTENSIONS or ext == "":
            text = _read_text_bytes(path.read_bytes())
            fmt = "text"
        else:
            # Tentative de lecture texte si le fichier ne contient pas de NUL bytes
            raw = path.read_bytes()
            if b"\x00" in raw[:4096]:
                return {
                    "ok": False,
                    "outcome": "unsupported_format",
                    "error": f"Format binaire non pris en charge en lecture directe : {ext or '(sans extension)'}",
                    "path": str(path),
                    "ext": ext,
                }
            text = _read_text_bytes(raw)
            fmt = "text"
    except Exception as exc:
        return {
            "ok": False,
            "outcome": "error",
            "error": f"Erreur lecture {path.name} : {type(exc).__name__}: {exc}",
            "path": str(path),
            "ext": ext,
        }

    truncated = len(text) > limit
    out_text = text[:limit]
    if truncated:
        out_text += f"\n\n[... contenu tronqué à {limit} caractères sur {len(text)}]"

    return {
        "ok": True,
        "outcome": "ok",
        "path": str(path),
        "ext": ext,
        "format": fmt,
        "size_bytes": size_bytes,
        "chars": len(text),
        "truncated": truncated,
        "content": out_text,
    }


def _build_minimal_docx_bytes(markdown_text: str) -> bytes:
    """Construit un fichier .docx OOXML valide à partir de texte / Markdown léger (100 % stdlib)."""

    def _run_xml(text: str, *, bold: bool = False, size_half_pt: int | None = None, color: str | None = None) -> str:
        rpr_parts: list[str] = []
        if bold:
            rpr_parts.append("<w:b/>")
        if size_half_pt is not None:
            rpr_parts.append(f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>')
        if color:
            rpr_parts.append(f'<w:color w:val="{color}"/>')
        rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>" if rpr_parts else ""
        esc = html.escape(text, quote=False)
        return f'<w:r>{rpr}<w:t xml:space="preserve">{esc}</w:t></w:r>'

    def _inline_runs(line: str, *, base_bold: bool = False, size_half_pt: int | None = None, color: str | None = None) -> str:
        tokens = re.split(r"(\*\*[^*]+\*\*)", line)
        runs: list[str] = []
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                runs.append(_run_xml(tok[2:-2], bold=True, size_half_pt=size_half_pt, color=color))
            else:
                runs.append(_run_xml(tok, bold=base_bold, size_half_pt=size_half_pt, color=color))
        return "".join(runs)

    paragraphs: list[str] = []
    for raw_line in markdown_text.replace("\r\n", "\n").split("\n"):
        line = raw_line.rstrip()
        if not line.strip():
            paragraphs.append("<w:p/>")
            continue
        if line.startswith("# "):
            ppr = '<w:pPr><w:spacing w:before="120" w:after="120"/></w:pPr>'
            paragraphs.append(
                f"<w:p>{ppr}{_inline_runs(line[2:].strip(), base_bold=True, size_half_pt=36, color='1F3864')}</w:p>"
            )
        elif line.startswith("## "):
            ppr = '<w:pPr><w:spacing w:before="180" w:after="80"/><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="2F5496"/></w:pBdr></w:pPr>'
            paragraphs.append(
                f"<w:p>{ppr}{_inline_runs(line[3:].strip(), base_bold=True, size_half_pt=26, color='2F5496')}</w:p>"
            )
        elif line.startswith("### "):
            ppr = '<w:pPr><w:spacing w:before="120" w:after="40"/></w:pPr>'
            paragraphs.append(
                f"<w:p>{ppr}{_inline_runs(line[4:].strip(), base_bold=True, size_half_pt=22, color='333333')}</w:p>"
            )
        elif re.match(r"^\s*[-*•]\s+", line):
            bullet_txt = re.sub(r"^\s*[-*•]\s+", "", line)
            ppr = '<w:pPr><w:ind w:left="360"/><w:spacing w:after="40"/></w:pPr>'
            paragraphs.append(f"<w:p>{ppr}{_run_xml('• ' )}{_inline_runs(bullet_txt, size_half_pt=20)}</w:p>")
        else:
            ppr = '<w:pPr><w:spacing w:after="80"/></w:pPr>'
            paragraphs.append(f"<w:p>{ppr}{_inline_runs(line, size_half_pt=20)}</w:p>")

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr>'
        "</w:body></w:document>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def write_document_safe(
    path: Path,
    content: str,
    *,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Écrit un document (texte, Markdown, HTML, ou .docx OOXML) en refusant toute extension exécutable."""
    ext = path.suffix.lower()
    if ext in FORBIDDEN_WRITE_EXTENSIONS:
        return {
            "ok": False,
            "outcome": "forbidden_extension",
            "error": f"Extension refusée par sécurité en écriture : {ext}",
            "path": str(path),
        }
    if path.exists() and not overwrite:
        return {
            "ok": False,
            "outcome": "already_exists",
            "error": f"Le fichier existe déjà et overwrite=False : {path}",
            "path": str(path),
        }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if ext == ".docx":
            raw = _build_minimal_docx_bytes(content)
            path.write_bytes(raw)
            written_bytes = len(raw)
            fmt = "docx"
        else:
            raw = content.encode("utf-8")
            path.write_bytes(raw)
            written_bytes = len(raw)
            fmt = ext.lstrip(".") or "text"
        return {
            "ok": True,
            "outcome": "ok",
            "path": str(path),
            "bytes": written_bytes,
            "format": fmt,
        }
    except Exception as exc:
        return {
            "ok": False,
            "outcome": "error",
            "error": f"Erreur écriture {path} : {type(exc).__name__}: {exc}",
            "path": str(path),
        }


_IMAGE_MIME_BY_EXT: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

_MAX_RAW_IMAGE_BYTES = 2 * 1024 * 1024


def read_image_thumbnail_safe(
    path: Path,
    *,
    max_dim: int = 768,
    jpeg_quality: int = 82,
) -> dict[str, Any]:
    """Lit une image et retourne une miniature JPEG encodée en base64 (bornée en taille)."""
    if not path.exists():
        return {"ok": False, "outcome": "not_found", "error": f"Image introuvable : {path}", "path": str(path)}
    if not path.is_file():
        return {"ok": False, "outcome": "bad_request", "error": f"Le chemin n'est pas un fichier : {path}", "path": str(path)}
    ext = path.suffix.lower()
    if ext not in _IMAGE_EXTENSIONS:
        return {
            "ok": False,
            "outcome": "unsupported_format",
            "error": f"Extension image non supportée : {ext}",
            "path": str(path),
        }

    dim = max(128, min(int(max_dim), 1536))
    quality = max(50, min(int(jpeg_quality), 95))

    try:
        from PIL import Image, ImageOps  # type: ignore[import-not-found]
    except Exception:
        Image = None  # type: ignore[assignment]
        ImageOps = None  # type: ignore[assignment]

    if Image is not None:
        try:
            with Image.open(path) as img:
                if ImageOps is not None:
                    img = ImageOps.exif_transpose(img)
                orig_w, orig_h = img.size
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                elif img.mode == "L":
                    img = img.convert("RGB")
                img.thumbnail((dim, dim))
                width, height = img.size
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=quality, optimize=True)
                raw = buf.getvalue()
            return {
                "ok": True,
                "outcome": "ok",
                "path": str(path),
                "mime": "image/jpeg",
                "width": width,
                "height": height,
                "orig_width": orig_w,
                "orig_height": orig_h,
                "size_bytes": len(raw),
                "b64": base64.b64encode(raw).decode("ascii"),
            }
        except Exception as exc:
            return {
                "ok": False,
                "outcome": "error",
                "error": f"Erreur décodage image {path} : {type(exc).__name__}: {exc}",
                "path": str(path),
            }

    # Fallback sans Pillow : lecture brute bornée à 2 Mo
    try:
        size = path.stat().st_size
        if size > _MAX_RAW_IMAGE_BYTES:
            return {
                "ok": False,
                "outcome": "file_too_large",
                "error": f"Pillow absent et image > {_MAX_RAW_IMAGE_BYTES} octets ({size})",
                "path": str(path),
            }
        raw = path.read_bytes()
        mime = _IMAGE_MIME_BY_EXT.get(ext, "application/octet-stream")
        return {
            "ok": True,
            "outcome": "ok",
            "path": str(path),
            "mime": mime,
            "width": None,
            "height": None,
            "orig_width": None,
            "orig_height": None,
            "size_bytes": len(raw),
            "b64": base64.b64encode(raw).decode("ascii"),
        }
    except Exception as exc:
        return {
            "ok": False,
            "outcome": "error",
            "error": f"Erreur lecture image {path} : {type(exc).__name__}: {exc}",
            "path": str(path),
        }


def move_file_safe(
    src: Path,
    dst: Path,
    *,
    overwrite: bool = False,
    deduplicate: bool = True,
    create_parents: bool = True,
) -> dict[str, Any]:
    """Déplace un fichier sans jamais supprimer/écraser silencieusement (déduplication _1.._999)."""
    if not src.exists():
        return {"ok": False, "outcome": "not_found", "error": f"Source introuvable : {src}", "src": str(src), "dst": str(dst)}
    if not src.is_file():
        return {
            "ok": False,
            "outcome": "bad_request",
            "error": f"La source n'est pas un fichier : {src}",
            "src": str(src),
            "dst": str(dst),
        }

    src_ext = src.suffix.lower()
    dst_ext = dst.suffix.lower()
    if src_ext in FORBIDDEN_WRITE_EXTENSIONS or dst_ext in FORBIDDEN_WRITE_EXTENSIONS:
        bad_ext = src_ext if src_ext in FORBIDDEN_WRITE_EXTENSIONS else dst_ext
        return {
            "ok": False,
            "outcome": "forbidden_extension",
            "error": f"Extension refusée par sécurité en déplacement : {bad_ext}",
            "src": str(src),
            "dst": str(dst),
        }

    if src.resolve() == dst.resolve():
        return {"ok": True, "outcome": "noop", "src": str(src), "dst": str(dst), "deduplicated": False}

    final_dst = dst
    if final_dst.exists() and not overwrite:
        if not deduplicate:
            return {
                "ok": False,
                "outcome": "already_exists",
                "error": f"Destination déjà existante : {final_dst}",
                "src": str(src),
                "dst": str(final_dst),
            }
        found_slot: Path | None = None
        for idx in range(1, 1000):
            cand = dst.with_name(f"{dst.stem}_{idx}{dst.suffix}")
            if not cand.exists():
                found_slot = cand
                break
        if found_slot is None:
            return {
                "ok": False,
                "outcome": "already_exists",
                "error": f"Impossible de dédupliquer la destination : {dst}",
                "src": str(src),
                "dst": str(dst),
            }
        final_dst = found_slot

    try:
        if create_parents:
            final_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(final_dst))
        return {
            "ok": True,
            "outcome": "ok",
            "src": str(src),
            "dst": str(final_dst),
            "deduplicated": final_dst != dst,
        }
    except Exception as exc:
        return {
            "ok": False,
            "outcome": "error",
            "error": f"Erreur déplacement {src} -> {final_dst} : {type(exc).__name__}: {exc}",
            "src": str(src),
            "dst": str(final_dst),
        }
