#!/usr/bin/env python3
"""Self-contained custom error page server for Traefik (Zelda theme).

Serves:
- GET /healthz          -> 200 ok
- GET /error/{code}     -> 200 HTML/JSON (Traefik preserves the original 4xx/5xx status)
- GET /preview          -> 200 index of preview links and resolved SVG sources
- GET /preview/{code}   -> 200 HTML preview for status code
- GET <any other path>  -> 404 HTML/JSON (used by Traefik catch-all IngressRoute)

Pure Python stdlib so it runs cleanly with readOnlyRootFilesystem=true (`python3 -B`).
"""

from __future__ import annotations

import argparse
import base64
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from typing import Dict, Tuple
from urllib.parse import urlparse

ERROR_RE = re.compile(r"^/error/([45][0-9]{2})(?:\.html)?$")
PREVIEW_RE = re.compile(r"^/preview/([45][0-9]{2})$")
PREVIEW_CODES = (403, 404, 410, 500, 502, 503, 504)

STATUS_META: Dict[int, Tuple[str, str]] = {
    400: ("Requête invalide", "Le serveur n'a pas compris cette incantation."),
    401: ("Accès protégé", "Une clé ou une authentification est requise pour entrer."),
    403: ("Accès interdit", "Ce sanctuaire est scellé. Vous n'avez pas la permission d'entrer."),
    404: ("Page introuvable", "Ce lien s'est perdu dans les Bois Perdus d'Hyrule."),
    405: ("Méthode non autorisée", "Cette action n'est pas permise sur ce chemin."),
    408: ("Délai dépassé", "L'écho de la requête s'est éteint avant toute réponse."),
    410: ("Ressource disparue", "Cette relique n'existe plus dans ce royaume."),
    429: ("Trop de requêtes", "Doucement aventurier, reprenez votre souffle quelques instants."),
    500: ("Erreur interne", "Une faille inattendue s'est ouverte côté serveur."),
    502: ("Passerelle invalide", "Le service en arrière-plan n'a pas répondu correctement."),
    503: ("Service indisponible", "Ce service se repose au feu de camp pour le moment."),
    504: ("Délai de passerelle dépassé", "Le service distant a mis trop de temps à répondre."),
}

FONT_CANDIDATES: Tuple[Tuple[str, str, str], ...] = (
    ("zelda.woff2", "font/woff2", "woff2"),
    ("zelda.ttf", "font/ttf", "truetype"),
    ("zelda.otf", "font/otf", "opentype"),
)

FALLBACK_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" fill="none">'
    b'<g transform="translate(200,150)">'
    b'<polygon points="0,-95 -52,-5 52,-5" fill="#e6c255" opacity="0.92"/>'
    b'<polygon points="-56,3 -108,93 -4,93" fill="#e6c255" opacity="0.72"/>'
    b'<polygon points="56,3 4,93 108,93" fill="#e6c255" opacity="0.72"/>'
    b"</g></svg>"
)


def status_info(status_code: int) -> Tuple[str, str]:
    if status_code in STATUS_META:
        return STATUS_META[status_code]
    if 400 <= status_code < 500:
        return ("Erreur client", "Ce lien semble cassé ou inaccessible.")
    return ("Erreur serveur", "Un problème est survenu côté serveur.")


def resolve_svg(svg_dir: Path, status_code: int) -> Tuple[str, bytes]:
    """Resolve SVG asset using priority: {code}.svg -> {family}xx.svg -> default.svg -> built-in."""
    family = f"{status_code // 100}xx.svg"
    for filename in (f"{status_code}.svg", family, "default.svg"):
        candidate = svg_dir / filename
        if candidate.is_file():
            try:
                return filename, candidate.read_bytes()
            except OSError:
                continue
    return "built-in-fallback", FALLBACK_SVG


def load_optional_font_css(fonts_dir: Path) -> str:
    """Return an inline @font-face rule if a local Zelda font file is mounted."""
    if not fonts_dir.is_dir():
        return ""
    for filename, mime_type, font_format in FONT_CANDIDATES:
        candidate = fonts_dir / filename
        if candidate.is_file():
            try:
                encoded = base64.b64encode(candidate.read_bytes()).decode("ascii")
            except OSError:
                continue
            return (
                "@font-face {"
                " font-family: 'ZeldaCustom';"
                f" src: url('data:{mime_type};base64,{encoded}') format('{font_format}');"
                " font-weight: 400 700;"
                " font-style: normal;"
                " font-display: swap;"
                "}"
            )
    return ""


def wants_json(accept_header: str) -> bool:
    """Return True only when client explicitly requests JSON without HTML or wildcard."""
    lowered = accept_header.lower()
    if "application/json" not in lowered:
        return False
    if "text/html" in lowered or "*/*" in lowered:
        return False
    return True


def _base_styles(font_css: str) -> str:
    return f"""
    {font_css}
    :root {{
      --bg-deep: #07100d;
      --bg-mid: #0f1f1a;
      --gold-light: #fff6c2;
      --gold-mid: #e6c255;
      --gold-dark: #b58624;
      --text-muted: #b8c4bc;
      --border-gold: rgba(230, 194, 85, 0.35);
    }}
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}
    html, body {{
      min-height: 100%;
      background:
        radial-gradient(circle at 50% 34%, rgba(230, 194, 85, 0.11) 0%, transparent 48%),
        radial-gradient(circle at 50% 100%, rgba(20, 74, 52, 0.28) 0%, transparent 60%),
        linear-gradient(180deg, var(--bg-deep) 0%, var(--bg-mid) 52%, var(--bg-deep) 100%);
      color: #f3eed9;
      font-family: 'Palatino Linotype', 'Book Antiqua', Georgia, serif;
      -webkit-font-smoothing: antialiased;
    }}
    body {{
      min-height: 100dvh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: clamp(1.25rem, 3vw, 2.5rem);
      overflow-x: hidden;
    }}
    .scene {{
      width: 100%;
      max-width: 860px;
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
      gap: clamp(0.85rem, 2.2vh, 1.5rem);
      position: relative;
    }}
    .hero-wrap {{
      width: 100%;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .hero-svg {{
      display: block;
      width: min(86vw, 720px);
      max-height: 55vh;
      height: auto;
      object-fit: contain;
      filter: drop-shadow(0 18px 40px rgba(0, 0, 0, 0.55));
    }}
    .headline {{
      font-family: 'ZeldaCustom', 'Cinzel Decorative', 'Trajan Pro', 'Palatino Linotype', 'Book Antiqua', Georgia, serif;
      font-size: clamp(2rem, 6vw, 4.25rem);
      font-weight: 700;
      font-variant-caps: small-caps;
      letter-spacing: 0.08em;
      line-height: 1.1;
      background: linear-gradient(180deg, var(--gold-light) 0%, var(--gold-mid) 55%, var(--gold-dark) 100%);
      -webkit-background-clip: text;
      background-clip: text;
      color: transparent;
      filter: drop-shadow(0 0 18px rgba(230, 194, 85, 0.35)) drop-shadow(0 4px 10px rgba(0, 0, 0, 0.75));
      text-wrap: balance;
    }}
    .divider {{
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 0.85rem;
      width: min(360px, 75vw);
      color: var(--gold-mid);
      opacity: 0.8;
    }}
    .divider::before,
    .divider::after {{
      content: "";
      flex: 1;
      height: 1px;
      background: linear-gradient(90deg, transparent, var(--border-gold), transparent);
    }}
    .status-pill {{
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.42rem 1.1rem;
      border-radius: 999px;
      border: 1px solid var(--border-gold);
      background: rgba(7, 16, 13, 0.72);
      color: var(--gold-light);
      font-size: clamp(0.85rem, 1.8vw, 0.98rem);
      letter-spacing: 0.06em;
    }}
    .status-code {{
      color: var(--gold-mid);
      font-weight: 700;
    }}
    .description {{
      max-width: 52ch;
      color: var(--text-muted);
      font-size: clamp(0.95rem, 2vw, 1.05rem);
      line-height: 1.5;
    }}
    .actions {{
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 0.75rem;
      margin-top: 0.25rem;
    }}
    .btn {{
      appearance: none;
      border: 1px solid var(--border-gold);
      background: rgba(15, 31, 26, 0.75);
      color: var(--gold-light);
      padding: 0.55rem 1.25rem;
      border-radius: 999px;
      font-family: inherit;
      font-size: 0.9rem;
      letter-spacing: 0.05em;
      cursor: pointer;
      text-decoration: none;
      transition: background 180ms ease, border-color 180ms ease, transform 180ms ease;
    }}
    .btn:hover {{
      background: rgba(230, 194, 85, 0.14);
      border-color: rgba(230, 194, 85, 0.7);
      transform: translateY(-1px);
    }}
    .btn:focus-visible {{
      outline: 2px solid var(--gold-mid);
      outline-offset: 2px;
    }}
    """


def render_error_html(status_code: int, svg_bytes: bytes, font_css: str) -> str:
    title, description = status_info(status_code)
    escaped_title = html.escape(title)
    escaped_desc = html.escape(description)
    svg_b64 = base64.b64encode(svg_bytes).decode("ascii")
    styles = _base_styles(font_css)

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>{status_code} — This Link is dead</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cinzel+Decorative:wght@700&display=swap">
  <style>{styles}</style>
</head>
<body>
  <main class="scene" role="main">
    <div class="hero-wrap">
      <img
        class="hero-svg"
        src="data:image/svg+xml;base64,{svg_b64}"
        alt="This Link is dead ({status_code} — {escaped_title})"
      >
    </div>
    <h1 class="headline">This Link is dead</h1>
    <div class="divider" aria-hidden="true">
      <svg width="24" height="21" viewBox="0 0 24 21" fill="currentColor" aria-hidden="true">
        <polygon points="12,0 6.5,9.5 17.5,9.5"/>
        <polygon points="6,10.5 0.5,20 11.5,20"/>
        <polygon points="18,10.5 12.5,20 23.5,20"/>
      </svg>
    </div>
    <div class="status-pill">
      <span class="status-code">{status_code}</span>
      <span aria-hidden="true">—</span>
      <span>{escaped_title}</span>
    </div>
    <p class="description">{escaped_desc}</p>
    <div class="actions">
      <button type="button" class="btn" onclick="if (history.length > 1) {{ history.back(); }} else {{ location.href = '/'; }}">Retour</button>
      <button type="button" class="btn" onclick="location.reload()">Réessayer</button>
    </div>
  </main>
</body>
</html>
"""


def render_preview_index(svg_dir: Path, font_css: str) -> str:
    rows = []
    for code in PREVIEW_CODES:
        title, _ = status_info(code)
        matched, _ = resolve_svg(svg_dir, code)
        rows.append(
            f'<li><a class="preview-link" href="/preview/{code}">'
            f'<span class="status-code">{code}</span>'
            f'<span>{html.escape(title)}</span>'
            f'<span class="svg-match">{html.escape(matched)}</span>'
            f"</a></li>"
        )
    styles = _base_styles(font_css) + """
    .preview-list {
      list-style: none;
      width: min(560px, 92vw);
      display: grid;
      gap: 0.6rem;
      margin-top: 0.5rem;
    }
    .preview-link {
      display: grid;
      grid-template-columns: 3.5rem 1fr auto;
      align-items: center;
      gap: 1rem;
      text-align: left;
      padding: 0.7rem 1.1rem;
      border-radius: 12px;
      border: 1px solid var(--border-gold);
      background: rgba(7, 16, 13, 0.72);
      color: #f3eed9;
      text-decoration: none;
      transition: background 180ms ease, border-color 180ms ease;
    }
    .preview-link:hover {
      background: rgba(230, 194, 85, 0.12);
      border-color: rgba(230, 194, 85, 0.7);
    }
    .svg-match {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.8rem;
      color: var(--text-muted);
    }
    """
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Prévisualisation — Pages d'erreur Traefik</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cinzel+Decorative:wght@700&display=swap">
  <style>{styles}</style>
</head>
<body>
  <main class="scene">
    <h1 class="headline">This Link is dead</h1>
    <p class="description">Prévisualisation des codes HTTP et du fichier SVG associé dans <code>{html.escape(str(svg_dir))}</code>.</p>
    <ul class="preview-list">
      {"".join(rows)}
    </ul>
  </main>
</body>
</html>
"""


def make_handler(svg_dir: Path, fonts_dir: Path):
    font_css = load_optional_font_css(fonts_dir)

    class ErrorPageHandler(BaseHTTPRequestHandler):
        def _send(self, status_code: int, content_type: str, body: bytes, head_only: bool) -> None:
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _respond_error(self, error_code: int, http_status: int, head_only: bool) -> None:
            accept = self.headers.get("Accept", "")
            if wants_json(accept):
                title, _ = status_info(error_code)
                payload = json.dumps(
                    {
                        "status": error_code,
                        "title": title,
                        "message": "This Link is dead",
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                self._send(http_status, "application/json; charset=utf-8", payload, head_only)
                return

            _, svg_bytes = resolve_svg(svg_dir, error_code)
            page = render_error_html(error_code, svg_bytes, font_css).encode("utf-8")
            self._send(http_status, "text/html; charset=utf-8", page, head_only)

        def _handle(self, head_only: bool) -> None:
            path = urlparse(self.path).path

            if path == "/healthz":
                self._send(200, "text/plain; charset=utf-8", b"ok\n", head_only)
                return

            error_match = ERROR_RE.match(path)
            if error_match:
                code = int(error_match.group(1))
                # Return 200 so Traefik's errors middleware preserves the original status code.
                self._respond_error(code, 200, head_only)
                return

            if path == "/preview" or path == "/preview/":
                page = render_preview_index(svg_dir, font_css).encode("utf-8")
                self._send(200, "text/html; charset=utf-8", page, head_only)
                return

            preview_match = PREVIEW_RE.match(path)
            if preview_match:
                code = int(preview_match.group(1))
                _, svg_bytes = resolve_svg(svg_dir, code)
                page = render_error_html(code, svg_bytes, font_css).encode("utf-8")
                self._send(200, "text/html; charset=utf-8", page, head_only)
                return

            # Catch-all for unmatched hosts/paths forwarded by Traefik IngressRoute.
            self._respond_error(404, 404, head_only)

        def do_GET(self) -> None:  # noqa: N802
            self._handle(head_only=False)

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle(head_only=True)

        def log_message(self, format: str, *args) -> None:
            if urlparse(self.path).path == "/healthz":
                return
            super().log_message(format, *args)

    return ErrorPageHandler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Traefik custom error page server")
    parser.add_argument("--port", type=int, default=8080, help="HTTP listen port")
    parser.add_argument("--svg-dir", type=Path, default=Path("/app/svg"), help="Directory containing SVG files")
    parser.add_argument("--fonts-dir", type=Path, default=Path("/app/fonts"), help="Optional directory containing zelda.woff2/ttf/otf")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    handler = make_handler(args.svg_dir, args.fonts_dir)
    server = ThreadingHTTPServer(("0.0.0.0", args.port), handler)
    print(f"[error-pages] Listening on 0.0.0.0:{args.port} (svg-dir={args.svg_dir}, fonts-dir={args.fonts_dir})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
