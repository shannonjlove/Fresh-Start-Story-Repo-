"""Archive published Fresh Start agendas. No browser credentials required."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = 'shannonjlove/shannonjlove.github.io'
ROOT = Path('200000_PROJECTS/210000_FRESH_START/211000_MEETINGS/211100_AGENDAS')

def get(url):
    with urlopen(Request(url, headers={'User-Agent': 'FreshStart-Agenda-Archive'}), timeout=45) as r:
        return r.read()

def save(root, name, data, source_commit, render):
    match = re.fullmatch(r'agenda-(\d{4}-\d{2}-\d{2})\.html', name)
    if not match:
        raise ValueError('Unrecognized agenda filename')
    date = match[1]
    datetime.strptime(date, '%Y-%m-%d')
    if b'</html>' not in data.lower() or len(data) < 500:
        raise ValueError('Incomplete agenda HTML')
    digest = hashlib.sha256(data).hexdigest()
    folder = root / ('211100_' + date)
    manifest_path = folder / '211100_manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'agenda_date': date, 'versions': []}
    if manifest['versions'] and manifest['versions'][-1]['sha256'] == digest:
        last = folder / manifest['versions'][-1]['pdf']
        if last.exists() and last.read_bytes().startswith(b'%PDF'):
            return False
    version = len(manifest['versions']) + 1
    stem = f'211100__{date}__fresh-start-team-agenda__FS-AGENDA-{date}__v{version:03d}__{digest[:8]}'
    folder.mkdir(parents=True, exist_ok=True)
    html = folder / (stem + '.html')
    pdf = folder / (stem + '.pdf')
    if html.exists() or pdf.exists():
        raise FileExistsError('Archive version already exists; inspect incomplete run before retrying')
    # Render before writing archive files so a render failure cannot produce a partial version.
    pdf_bytes = render(data)
    if not pdf_bytes.startswith(b'%PDF'):
        raise ValueError('Invalid PDF output')
    html.write_bytes(data)
    pdf.write_bytes(pdf_bytes)
    manifest['versions'].append({'version': version, 'sha256': digest, 'pdf_sha256': hashlib.sha256(pdf_bytes).hexdigest(), 'html': html.name, 'pdf': pdf.name, 'source_commit': source_commit, 'source_path': 'fresh-start/' + name, 'saved_at_utc': datetime.now(timezone.utc).isoformat()})
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    return True

def main():
    from playwright.sync_api import sync_playwright
    # Pin all reads to one source commit so listing and downloaded content agree.
    commit = json.loads(get(f'https://api.github.com/repos/{SOURCE}/commits/main'))['sha']
    entries = json.loads(get(f'https://api.github.com/repos/{SOURCE}/contents/fresh-start?ref={commit}'))
    sources = [e for e in entries if e['type'] == 'file' and re.fullmatch(r'agenda-\d{4}-\d{2}-\d{2}\.html', e['name'])]
    if not sources:
        raise RuntimeError('No published agendas found; check source path')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(java_script_enabled=False)
        # Rendering needs only font files/stylesheets. No arbitrary document network calls.
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(('https://fonts.googleapis.com/', 'https://fonts.gstatic.com/')) else route.abort())
        page = context.new_page()
        def render(data):
            page.set_content(data.decode('utf-8'), wait_until='networkidle')
            page.emulate_media(media='print')
            return page.pdf(format='Letter', print_background=True, prefer_css_page_size=True, margin={'top':'0.4in','bottom':'0.4in','left':'0.4in','right':'0.4in'})
        for item in sorted(sources, key=lambda e: e['name']):
            data = get(f'https://raw.githubusercontent.com/{SOURCE}/{commit}/fresh-start/{item["name"]}')
            changed = save(ROOT, item['name'], data, commit, render)
            print(('Saved: ' if changed else 'Unchanged: ') + item['name'])
        browser.close()
    lines = ['# Fresh Start agenda archive', '', 'Automatically captured from the published team agendas. Each link below opens the latest saved version. Earlier versions remain in the date folder.', '']
    for m in sorted(ROOT.glob('*/211100_manifest.json'), reverse=True):
        v = json.loads(m.read_text())['versions'][-1]
        lines.append(f'- {m.parent.name[7:]}: [HTML]({m.parent.name}/{v["html"]}) · [PDF]({m.parent.name}/{v["pdf"]}) · saved version {v["version"]}')
    (ROOT / '211100_INDEX.md').write_text('\n'.join(lines) + '\n')

if __name__ == '__main__':
    main()
