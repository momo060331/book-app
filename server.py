"""
書籍管理 - ローカルフォルダサーバー
ダブルクリックで起動。タスクトレイに常駐。
"""
import json, os, subprocess, threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
import sys

PORT = 8765
ROOTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'roots.json')

def load_roots():
    if os.path.exists(ROOTS_FILE):
        with open(ROOTS_FILE, encoding='utf-8') as f:
            return json.load(f)
    return []

def save_roots(roots):
    with open(ROOTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(roots, f, ensure_ascii=False, indent=2)

def normalize(s):
    import re
    return re.sub(r'[〇●○xX×✓vwmn\s「」『』\-\+\.\(\)（）【】\[\]]+', '', str(s)).lower()

def fuzzy_score(query, target):
    q = normalize(query)
    t = normalize(target)
    if not q: return 0
    if q in t: return 100
    match = sum(1 for c in q if c in t)
    return int(match / len(q) * 80)

def search_folders(root, query, max_depth=6):
    results = []
    try:
        for dirpath, dirnames, _ in os.walk(root):
            depth = dirpath.replace(root, '').count(os.sep)
            if depth > max_depth:
                dirnames.clear()
                continue
            for d in dirnames:
                s = fuzzy_score(query, d)
                if s >= 50:
                    results.append({'path': os.path.join(dirpath, d), 'name': d, 'score': s})
    except Exception:
        pass
    results.sort(key=lambda x: -x['score'])
    return results[:20]

def search_zips(root, query, max_depth=6):
    results = []
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath.replace(root, '').count(os.sep)
            if depth > max_depth:
                dirnames.clear()
                continue
            for f in filenames:
                if f.lower().endswith('.zip'):
                    s = fuzzy_score(query, f)
                    if s >= 40:
                        results.append({'path': dirpath, 'name': f, 'score': s, 'type': 'zip'})
    except Exception:
        pass
    results.sort(key=lambda x: -x['score'])
    return results[:20]

def get_subfolders(path):
    try:
        return [{'name': d, 'path': os.path.join(path, d)}
                for d in sorted(os.listdir(path))
                if os.path.isdir(os.path.join(path, d))]
    except:
        return []

def open_folder(path):
    if sys.platform == 'win32':
        os.startfile(path)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass  # ログ抑制

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Content-Length', len(body))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == '/roots':
            self.send_json(load_roots())

        elif parsed.path == '/subfolders':
            path = unquote(qs.get('path', [''])[0])
            self.send_json(get_subfolders(path))

        elif parsed.path == '/search':
            query = unquote(qs.get('q', [''])[0])
            roots = load_roots()
            results = []
            for root in roots:
                for r in search_folders(root, query):
                    r['type'] = 'folder'
                    results.append(r)
                results += search_zips(root, query)
            results.sort(key=lambda x: -x['score'])
            self.send_json(results[:30])

        elif parsed.path == '/open':
            path = unquote(qs.get('path', [''])[0])
            if os.path.exists(path):
                open_folder(path)
                self.send_json({'ok': True})
            else:
                self.send_json({'ok': False, 'error': 'フォルダが見つかりません'})

        elif parsed.path == '/drives':
            # Windowsのドライブ一覧
            drives = []
            if sys.platform == 'win32':
                import string
                for d in string.ascii_uppercase:
                    p = f'{d}:\\'
                    if os.path.exists(p):
                        drives.append({'name': p, 'path': p})
            else:
                drives = [{'name': '/', 'path': '/'}]
            self.send_json(drives)

        else:
            self.send_json({'error': 'not found'}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get('Content-Length', 0))
        body = json.loads(self.rfile.read(length)) if length else {}

        if parsed.path == '/roots/add':
            path = body.get('path', '').strip()
            if not path or not os.path.exists(path):
                self.send_json({'ok': False, 'error': 'パスが無効です'})
                return
            roots = load_roots()
            if path not in roots:
                roots.append(path)
                save_roots(roots)
            self.send_json({'ok': True, 'roots': roots})

        elif parsed.path == '/roots/remove':
            path = body.get('path', '')
            roots = [r for r in load_roots() if r != path]
            save_roots(roots)
            self.send_json({'ok': True, 'roots': roots})

        else:
            self.send_json({'error': 'not found'}, 404)

def run_server():
    server = HTTPServer(('localhost', PORT), Handler)
    server.serve_forever()

def main():
    # サーバーをバックグラウンドで起動
    t = threading.Thread(target=run_server, daemon=True)
    t.start()

    # タスクトレイ（pystrayがあれば）
    try:
        import pystray
        from PIL import Image, ImageDraw

        # シンプルなアイコン生成
        img = Image.new('RGB', (64, 64), color='#3a7bd5')
        d = ImageDraw.Draw(img)
        d.text((16, 20), '📚', fill='white')

        def on_quit(icon, item):
            icon.stop()
            os._exit(0)

        menu = pystray.Menu(
            pystray.MenuItem('書籍管理サーバー稼働中', None, enabled=False),
            pystray.MenuItem('終了', on_quit)
        )
        icon = pystray.Icon('book_server', img, '書籍管理サーバー', menu)
        icon.run()

    except ImportError:
        # pystrayがない場合はコンソールウィンドウで待機
        print('=' * 40)
        print('書籍管理サーバー起動中')
        print(f'ポート: {PORT}')
        print('このウィンドウを閉じると停止します')
        print('=' * 40)
        try:
            while True:
                threading.Event().wait(1)
        except KeyboardInterrupt:
            pass

if __name__ == '__main__':
    main()
