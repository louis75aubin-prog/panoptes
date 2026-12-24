"""Un petit serveur pour ouvrir la carte sur TON ordinateur seulement.

    python -m panoptes.serveur        puis ouvrir http://localhost:8471
"""

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from panoptes import config

# Seuls ces deux dossiers sont visibles : ni le .env, ni les données brutes.
SITE = config.RACINE / "web"
DONNEES_WEB = config.DONNEES / "web"

# Le navigateur refusera de contacter un autre site que celui-ci.
REGLES = (
    "default-src 'self'; script-src 'self'; worker-src 'self' blob:; "
    "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'"
)


class Carte(SimpleHTTPRequestHandler):
    extensions_map = SimpleHTTPRequestHandler.extensions_map | {
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".geojson": "application/json",
        ".txt": "text/plain; charset=utf-8",  # sans ça, le navigateur abîme les accents
    }

    def translate_path(self, path: str) -> str:
        racine, prefixe = (DONNEES_WEB, "/donnees") if path.startswith("/donnees/") else (SITE, "")
        self.directory = str(racine)
        chemin = Path(super().translate_path(path.removeprefix(prefixe)))
        # Même un lien symbolique ne doit pas faire sortir du dossier autorisé.
        return str(chemin) if chemin.resolve().is_relative_to(racine.resolve()) else str(SITE / "absent")

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("Content-Security-Policy", REGLES)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format, *args):
        if args and str(args[1:2]).find("404") >= 0:
            super().log_message(format, *args)


class Serveur(ThreadingHTTPServer):
    # La carte demande une quinzaine de fichiers d'un coup. Par défaut, Python refuse au-delà de 5 en attente.
    request_queue_size = 128


def ouvrir(port: int) -> Serveur:
    return Serveur(("127.0.0.1", port), Carte)


if __name__ == "__main__":
    lecteur = argparse.ArgumentParser(description="Ouvre la carte sur cet ordinateur")
    lecteur.add_argument("--port", type=int, default=8471)
    options = lecteur.parse_args()
    if not (DONNEES_WEB / "journee.json").exists():
        raise SystemExit("Pas encore de données : lance d'abord panoptes.carte_exporter.")
    print(f"Carte prête : http://localhost:{options.port}   (Ctrl+C pour arrêter)")
    ouvrir(options.port).serve_forever()
