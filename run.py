#!/usr/bin/env python3
"""Optional local helper for Engineering Drawing Studio (Python 3.8+, standard library only).

Serves the app at http://127.0.0.1:8765 and compiles its LaTeX output with the pdflatex installed on this computer,
so that the export dialog can show a real LaTeX preview. Nothing is reachable from other computers.
Usage:  python run.py [--port 8765] [--no-browser]
"""
import argparse, json, os, re, shutil, subprocess, tempfile, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = next((p for p in (HERE / 'EngineeringDrawingStudio.html', HERE / 'dist' / 'index.html') if p.exists()), None)
LATEX = shutil.which('pdflatex')
LIMIT, TIMEOUT = 20_000_000, 90
busy = threading.Semaphore(2)


def compile_tex(tex: bytes):
    """Return (pdf, None) or (None, message)."""
    with tempfile.TemporaryDirectory(prefix='eds-') as d:
        Path(d, 'figure.tex').write_bytes(tex)
        env = dict(os.environ, openin_any='p', openout_any='p', shell_escape='f')
        flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
        try:
            r = subprocess.run([LATEX, '-no-shell-escape', '-halt-on-error', '-interaction=nonstopmode', 'figure.tex'], cwd=d, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT, **flags)
        except subprocess.TimeoutExpired:
            return None, f'pdflatex did not finish within {TIMEOUT} seconds.'
        pdf = Path(d, 'figure.pdf')
        if r.returncode == 0 and pdf.exists():
            return pdf.read_bytes(), None
        lines = r.stdout.decode('utf-8', 'replace').splitlines()
        at = next((i for i, l in enumerate(lines) if l.startswith('!')), max(0, len(lines) - 25))
        text = '\n'.join(lines[at:at + 25])
        m = re.search(r"File [`']([^']+\.sty)' not found", text)
        return None, (f'The LaTeX package {m.group(1)} is not installed.\n\n' if m else '') + text


class Handler(BaseHTTPRequestHandler):
    server_version = 'EDS'
    def reply(self, code, body, kind='text/plain; charset=utf-8'):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
    def trusted(self):
        """Only pages served by this program may use it (blocks other web sites and DNS rebinding)."""
        ok = {f'{h}:{self.server.server_port}' for h in ('127.0.0.1', 'localhost')}
        origin = self.headers.get('Origin')
        return self.headers.get('Host') in ok and (origin is None or origin in {'http://' + h for h in ok})
    def do_GET(self):
        if not self.trusted(): return self.reply(403, 'Forbidden')
        path = self.path.split('?')[0]
        if path == '/api/status': return self.reply(200, json.dumps({'app': 'engineering-drawing-studio', 'latex': bool(LATEX)}), 'application/json')
        if path in ('/', '/index.html') and APP: return self.reply(200, APP.read_bytes(), 'text/html; charset=utf-8')
        self.reply(404, 'Not found')
    def do_POST(self):
        if not self.trusted() or self.headers.get('X-EDS') != '1': return self.reply(403, 'Forbidden')
        if self.path != '/api/latex': return self.reply(404, 'Not found')
        if not LATEX: return self.reply(501, 'pdflatex was not found on this computer.')
        try: n = int(self.headers.get('Content-Length', ''))
        except ValueError: return self.reply(411, 'Length required')
        if not 0 < n <= LIMIT: return self.reply(413, 'The document is too large.')
        tex = self.rfile.read(n)
        with busy: pdf, err = compile_tex(tex)
        self.reply(200, pdf, 'application/pdf') if pdf else self.reply(422, err)
    def log_message(self, *a): pass


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--port', type=int, default=8765); a.add_argument('--no-browser', action='store_true')
    o = a.parse_args()
    if not APP: raise SystemExit('EngineeringDrawingStudio.html was not found next to run.py. From source, run "npm run build" first.')
    try: s = ThreadingHTTPServer(('127.0.0.1', o.port), Handler)
    except OSError: raise SystemExit(f'Port {o.port} is in use. Try: python run.py --port {o.port + 1}')
    url = f'http://127.0.0.1:{s.server_port}/'
    print(f'Engineering Drawing Studio: {url}\nLaTeX preview: {"using " + LATEX if LATEX else "off, pdflatex was not found"}\nPress Ctrl+C to stop.', flush=True)
    if not o.no_browser: threading.Timer(0.4, webbrowser.open, [url]).start()
    try: s.serve_forever()
    except KeyboardInterrupt: pass


if __name__ == '__main__': main()
