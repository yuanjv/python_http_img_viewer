import argparse
import html
import io
import json
import os
import sys
import urllib.parse
from http.server import SimpleHTTPRequestHandler
import socketserver

# Parse command-line arguments
parser = argparse.ArgumentParser(description="Simple HTTP server for image galleries with full images and infinite zoom.")
parser.add_argument('-p', '--port', type=int, default=7868, help="Port to serve on (default: 8000)")
parser.add_argument('-d', '--dir', default='.', help="Directory to serve (default: current)")
parser.add_argument('--update-interval', type=int, default=32, help="Interval in seconds to check for updates and add new items dynamically (0 to disable; default: 0)")
args = parser.parse_args()

# Change to the root directory
os.chdir(args.dir)

# Custom handler for gallery view
class GalleryHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.gif': 'image/gif',
        '.bmp': 'image/bmp',
        **SimpleHTTPRequestHandler.extensions_map,
    }
    
    def list_directory(self, path):
        try:
            file_list = os.listdir(path)
        except OSError:
            self.send_error(404, "No permission to list directory")
            return None
        
        file_list.sort(key=lambda a: a.lower())
        r = []
        displaypath = html.escape(self.path)
        enc = sys.getfilesystemencoding()
        
        # Check for API request
        parsed_path = urllib.parse.urlparse(self.path)
        query = parsed_path.query
        if query == 'api=json':
            items = []
            if parsed_path.path != '/':
                items.append({"name": "..", "type": "dir", "href": "../", "display": ".. (Up)"})
            for name in file_list:
                fullname = os.path.join(path, name)
                if os.path.isdir(fullname):
                    items.append({"name": name, "type": "dir", "href": name + '/', "display": name + '/'})
                elif name.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp')):
                    items.append({"name": name, "type": "file", "href": name, "display": name})
            encoded = json.dumps({"items": items}).encode(enc)
            f = io.BytesIO(encoded)
            self.send_response(200)
            self.send_header("Content-type", "application/json; charset=%s" % enc)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            return f
        
        # HTML response
        r.append('<!DOCTYPE html>')
        r.append('<html><head>')
        r.append('<title>Image Gallery</title>')
        
        # LightGallery CDN (core + zoom + fullscreen)
        r.append('<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lightgallery@2.7.0/css/lightgallery-bundle.min.css">')
        r.append('<script src="https://cdn.jsdelivr.net/npm/lightgallery@2.7.0/lightgallery.min.js"></script>')
        r.append('<script src="https://cdn.jsdelivr.net/npm/lightgallery@2.7.0/plugins/zoom/lg-zoom.min.js"></script>')
        r.append('<script src="https://cdn.jsdelivr.net/npm/lightgallery@2.7.0/plugins/fullscreen/lg-fullscreen.min.js"></script>')
        
        # Basic CSS for grid
        r.append('<style>')
        r.append('.gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); grid-gap: 10px; }')
        r.append('.gallery img { width: 100%; height: auto; border-radius: 5px; object-fit: cover; }')
        r.append('.dir-link { display: block; padding: 10px; background: #f0f0f0; text-align: center; border-radius: 5px; text-decoration: none; color: #333; }')
        r.append('</style>')
        
        r.append('</head><body>')
        r.append('<h1>Image Gallery for %s</h1>' % displaypath)
        r.append('<div id="gallery" class="gallery">')
        
        # Add parent directory link if not root
        if self.path != '/':
            r.append('<a class="dir-link" href="../" data-name="..">.. (Up)</a>')
        
        for name in file_list:
            fullname = os.path.join(path, name)
            if os.path.isdir(fullname):
                r.append('<a class="dir-link" href="%s/" data-name="%s">%s/</a>' % (name, html.escape(name), name))
            elif name.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp')):
                r.append('<a href="%s" data-sub-html="%s" data-name="%s"><img src="%s" alt="%s" loading="lazy"></a>' % (name, name, html.escape(name), name, name))
        
        r.append('</div>')
        
        # Initialize LightGallery with infinite zoom
        r.append('<script>')
        r.append('const galleryEl = document.getElementById("gallery");')
        r.append('let lg = lightGallery(galleryEl, {')
        r.append('    plugins: [lgZoom, lgFullscreen],')
        r.append('    selector: "a:not(.dir-link)",')
        r.append('    preload: 16,')
        r.append('    download: true,')
        r.append('    zoom: true,')
        r.append('    fullScreen: true,')
        r.append('    actualSize: true,')
        r.append('    mode: "lg-slide",')
        # Infinite zoom configuration
        r.append('    zoom: {')
        r.append('        maxZoom: 100,')           # Allow zooming up to 100x
        r.append('        minZoom: 0.1,')            # Allow zooming out to 10%
        r.append('        zoomStep: 0.5,')            # Step size for zoom buttons
        r.append('        enableZoom: true,')
        r.append('        enableZoomAfter: 0,')      # Allow immediate zoom
        r.append('        scale: 1,')                # Starting scale
        r.append('        zoomIn: true,')
        r.append('        zoomOut: true,')
        r.append('    },')
        r.append('});')
        
        # Add dynamic update if interval > 0
        if args.update_interval > 0:
            r.append(f'''
            setInterval(async () => {{
                try {{
                    let path = location.pathname;
                    if (!path.endsWith('/')) path += '/';
                    const resp = await fetch(path + '?api=json');
                    if (!resp.ok) return;
                    const data = await resp.json();
                    const currentNames = new Set(Array.from(galleryEl.querySelectorAll('a')).map(a => a.dataset.name));
                    const fragment = document.createDocumentFragment();
                    let added = false;
                    for (const item of data.items) {{
                        if (!currentNames.has(item.name)) {{
                            added = true;
                            const a = document.createElement('a');
                            a.dataset.name = item.name;
                            if (item.type === 'dir') {{
                                a.className = 'dir-link';
                                a.href = item.href;
                                a.textContent = item.display;
                            }} else {{
                                a.href = item.href;
                                a.dataset.subHtml = item.display;
                                const img = document.createElement('img');
                                img.src = item.href;
                                img.alt = item.display;
                                img.loading = 'lazy';
                                a.appendChild(img);
                            }}
                            fragment.appendChild(a);
                        }}
                    }}
                    if (added) {{
                        galleryEl.appendChild(fragment);
                        lg.refresh();
                    }}
                }} catch (e) {{ console.error('Update error:', e); }}
            }}, {args.update_interval} * 1000);
            ''')
        
        r.append('</script>')
        
        r.append('</body></html>')
        
        encoded = '\n'.join(r).encode(enc)
        f = io.BytesIO(encoded)
        self.send_response(200)
        self.send_header("Content-type", "text/html; charset=%s" % enc)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        return f

# Run the server
with socketserver.TCPServer(("", args.port), GalleryHandler) as httpd:
    print(f"Serving gallery at http://localhost:{args.port} from directory '{args.dir}'")
    if args.update_interval > 0:
        print(f"Gallery will dynamically check for new items every {args.update_interval} seconds and append them without reloading the page or interrupting the current view.")
    print("Infinite zoom enabled: double-click, pinch, or use +/- buttons to zoom in/out up to 100x.")
    httpd.serve_forever()
