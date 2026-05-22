import sqlite3
import threading
import time
import json
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import os
import requests

DB_FILE = "rating_history.db"
PORT = int(os.environ.get("PORT", 8080))
FETCH_INTERVAL = 15 # Seconds
URL = "https://www.apexbot.store/api/training"

# Initialize DB
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            rating INTEGER
        )
    ''')
    conn.commit()
    conn.close()

# Background Scraper
def scrape_worker():
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36'
    }
    
    while True:
        try:
            # Fetch the API directly
            res = requests.get(URL, headers=headers, timeout=15)
            data = res.json()
            
            if 'skill_rating' in data:
                rating = int(data['skill_rating'])
                
                # Save to DB
                conn = sqlite3.connect(DB_FILE)
                c = conn.cursor()
                c.execute('INSERT INTO history (rating) VALUES (?)', (rating,))
                conn.commit()
                conn.close()
                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Fetched Rating: {rating}")
            else:
                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Rating not found in API response.")
                
        except requests.exceptions.ConnectionError as e:
            # Catch WinError 10054 Connection Reset
            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] ERROR: Connection Reset by Peer (WinError 10054).")
            print("Your ISP, Antivirus, or network is actively blocking the connection to apexbot.store.")
            print("Please enable a VPN (like Cloudflare WARP 1.1.1.1) to bypass this block.")
            
            # Insert -1 to indicate network block to the UI
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute('INSERT INTO history (rating) VALUES (?)', (-1,))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Error fetching data: {e}")
            
        time.sleep(FETCH_INTERVAL)

# HTTP Request Handler
class RequestHandler(BaseHTTPRequestHandler):
    def _set_headers(self, content_type='application/json'):
        self.send_response(200)
        self.send_header('Content-type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Requested-With')
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Requested-With')
        self.end_headers()

    def do_GET(self):
        parsed_path = urlparse(self.path)
        
        if parsed_path.path == '/':
            self._set_headers('text/html')
            try:
                with open("dashboard.html", "r", encoding="utf-8") as f:
                    self.wfile.write(f.read().encode('utf-8'))
            except FileNotFoundError:
                self.wfile.write(b"<h1>Dashboard file not found</h1>")
                
        elif parsed_path.path == '/api/latest':
            self._set_headers()
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute('SELECT rating FROM history ORDER BY id DESC LIMIT 1')
            row = c.fetchone()
            conn.close()
            
            data = {"rating": row[0] if row else None}
            self.wfile.write(json.dumps(data).encode('utf-8'))
            
        elif parsed_path.path == '/api/history':
            self._set_headers()
            
            qs = parse_qs(parsed_path.query)
            hours = qs.get('hours', [None])[0]
            
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            
            if hours and hours.isdigit():
                c.execute("SELECT timestamp, rating FROM history WHERE timestamp >= datetime('now', ?) AND rating > 0", (f'-{hours} hours',))
            else:
                c.execute("SELECT timestamp, rating FROM history WHERE rating > 0 ORDER BY id DESC LIMIT 5000")
                
            rows = c.fetchall()
            conn.close()
            
            data = [{"timestamp": r[0], "rating": r[1]} for r in rows]
            if not hours:
                data.reverse()
                
            self.wfile.write(json.dumps(data).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    
    print("Initializing Database...")
    init_db()
    
    print("Starting Requests Scraper Thread...")
    scraper_thread = threading.Thread(target=scrape_worker, daemon=True)
    scraper_thread.start()
    
    print(f"Starting HTTP Server on port {PORT}...")
    server = HTTPServer(('0.0.0.0', PORT), RequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Shutting down...")
        server.server_close()
