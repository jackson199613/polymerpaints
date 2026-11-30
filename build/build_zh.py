# -*- coding: utf-8 -*-
"""Chinese mirror of the English site (/zh/...), generated from the built English pages.

Run after build.py:
    python3 build/build_zh.py extract   -> writes build/i18n/_todo_zh.json (segments without a translation)
    python3 build/build_zh.py build     -> writes /zh/... pages, adds the EN/中文 switch and hreflang to English pages,
                                           rewrites sitemap.xml with language alternates

Translations live in build/i18n/zh/*.json as {english_segment: chinese_segment}.
A segment is a run of text with inline markup; inline tags are written as numbered placeholders,
e.g.  "Which powder coating system <em1>suits your part?</em1>"  ->  "哪种粉末涂料体系<em1>适合您的工件？</em1>"
Placeholders keep the original tag and attributes (links are rewritten to /zh/ afterwards).
Missing translations fall back to English and are listed by `extract`/`build`.
"""
import os, re, sys, json, glob, html
from bs4 import BeautifulSoup, NavigableString, Tag, Comment, Doctype

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 'https://polymerpaints.com'
I18N = os.path.join(ROOT, 'build', 'i18n', 'zh')
INLINE = {'a', 'em', 'i', 'b', 'strong', 'span', 'small', 'br', 'time', 'sup', 'sub', 'abbr', 'u', 's', 'mark', 'q', 'cite', 'code'}
SKIP = {'script', 'style', 'svg', 'noscript', 'canvas', 'template', 'textarea'}
ATTRS = ('alt', 'title', 'aria-label', 'placeholder', 'data-lb-cap')
META = {('name', 'description'), ('name', 'keywords'), ('property', 'og:title'), ('property', 'og:description'),
        ('property', 'og:image:alt'), ('name', 'twitter:title'), ('name', 'twitter:description')}
KEEP_RE = re.compile(r'^(\S+@\S+\.\w+|\+?[\d ()/+-]{6,}|https?://\S+|[\d.,:;/×–—·+%≥≤°µ\s-]+|EN|RU|ES|POLYMER|ISO \d+(:\d+)?|PLM\d+|P-\d+|RAL \d+)$')
JSON_SKIP_KEYS = {'@context', '@type', '@id', 'url', 'item', 'image', 'logo', 'contentUrl', 'mainEntityOfPage', 'sameAs', 'email',
                  'telephone', 'datePublished', 'dateModified', 'startDate', 'foundingDate', 'encodingFormat', 'inLanguage',
                  'addressCountry', 'postalCode', 'envSys', 'main', 'opt', 'position', 'wordCount', 'isAccessibleForFree', 'faxNumber',
                  'identifier', 'taxID', 'vatID', 'iso6523Code', 'priceCurrency'}
SLUG_RE = re.compile(r'^[a-z0-9-]+$')


# ------------------------------------------------------------------ dictionary
def load_dict():
    d = {}
    for f in sorted(glob.glob(os.path.join(I18N, '*.json'))):
        d.update(json.load(open(f, encoding='utf-8')))
    return d


def plain(s):
    s = re.sub(r'</?[a-z]+\d*>|<br>', ' ', s)
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()


def plain_zh(s):
    s = re.sub(r'</?[a-z]+\d*>', '', s).replace('<br>', ' ')
    return re.sub(r'[ \t]+', ' ', html.unescape(s)).strip()


# ------------------------------------------------------------------ segmentation
def is_inline(n):
    if isinstance(n, (Comment, Doctype)):
        return False
    if isinstance(n, NavigableString):
        return True
    if not isinstance(n, Tag) or n.name not in INLINE or 'lng' in (n.get('class') or []):
        return False
    return all(isinstance(c, NavigableString) or (isinstance(c, Tag) and c.name in INLINE and is_inline(c)) for c in n.descendants if not isinstance(c, Comment))


def runs_of(el):
    """yield lists of consecutive inline nodes that carry text"""
    cur = []
    out = []
    for c in list(el.children):
        if is_inline(c):
            cur.append(c)
        else:
            if cur: out.append(cur)
            cur = []
    if cur: out.append(cur)
    res = []
    for r in out:
        has_text = any(isinstance(n, NavigableString) and n.strip() for n in r)
        tags = [n for n in r if isinstance(n, Tag)]
        if not has_text and len(tags) > 1:       # a row of links / chips: one segment each
            res.extend([[t] for t in tags])
        else:
            res.append(r)
    return res


def encode(nodes):
    """nodes -> (key with placeholders, list of start tags)"""
    tags = []

    def enc(n):
        if isinstance(n, NavigableString):
            return html.escape(str(n), quote=False)
        if n.name == 'br':
            return '<br>'
        tags.append(n)
        k = len(tags)
        inner = ''.join(enc(c) for c in n.children if not isinstance(c, Comment))
        return f'<{n.name}{k}>{inner}</{n.name}{k}>'
    s = ''.join(enc(n) for n in nodes)
    return re.sub(r'\s+', ' ', s).strip(), tags


def start_tag(t):
    a = ''.join(f' {k}="{html.escape(" ".join(v) if isinstance(v, list) else str(v))}"' for k, v in t.attrs.items())
    return f'<{t.name}{a}>'


def decode(zh, tags):
    def rep(m):
        close, name, k = m.group(1), m.group(2), int(m.group(3))
        if k > len(tags) or tags[k - 1].name != name:
            raise ValueError(f'placeholder {m.group(0)} does not match source')
        return f'</{name}>' if close else start_tag(tags[k - 1])
    return re.sub(r'<(/?)([a-z]+)(\d+)>', rep, zh)


def wanted(key):
    p = plain(key)
    return bool(p) and re.search(r'[A-Za-z]', p) and not KEEP_RE.match(p)


def walk(el, fn):
    for r in runs_of(el):
        fn(r)
    for c in list(el.children):
        if isinstance(c, Tag) and c.name not in SKIP and not is_inline(c) and 'lng' not in (c.get('class') or []) and not c.has_attr('data-no-zh'):
            walk(c, fn)


def json_strings(o, key=None):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in JSON_SKIP_KEYS:
                continue
            yield from json_strings(v, k)
    elif isinstance(o, list):
        for v in o:
            yield from json_strings(v, key)
    elif isinstance(o, str):
        if not o.startswith(('http', '/', '#')) and not SLUG_RE.match(o) and re.search(r'[A-Za-z]', o) and not KEEP_RE.match(o.strip()):
            yield o


def en_pages():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, '**', 'index.html'), recursive=True)):
        rel = os.path.relpath(f, ROOT)
        if rel.startswith(('build', 'ru/', 'es/', 'zh/', 'node_modules', 'netlify')):
            continue
        p = '/' + rel[:-len('index.html')]
        out.append((p, f))
    out.append(('/404.html', os.path.join(ROOT, '404.html')))
    return out


# ------------------------------------------------------------------ translation helpers
class Tr:
    def __init__(self, d):
        self.d = d
        self.missing = {}
        self.kind = {}
        self.pd = {}
        for k, v in d.items():
            self.pd.setdefault(plain(k), plain_zh(v))

    def miss(self, key, page, kind='seg'):
        self.missing.setdefault(key, page)
        self.kind.setdefault(key, kind)

    def seg(self, key, page):
        if key in self.d:
            return self.d[key]
        self.miss(key, page)
        return None

    def text(self, s, page):
        """plain string (attributes, JSON): exact, then plain-text table, then sentence decomposition"""
        k = re.sub(r'\s+', ' ', s).strip()
        if not k or not re.search(r'[A-Za-z]', k) or KEEP_RE.match(k):
            return s
        if k in self.d:
            return plain_zh(self.d[k])
        if k in self.pd:
            return self.pd[k]
        parts = self.decompose(k)
        if parts is not None:
            return ''.join(parts)
        self.miss(k, page, 'text')
        return s

    def decompose(self, k):
        """k == ' '.join(known plain segments) -> their translations"""
        n = len(k)
        best = {0: []}
        for i in range(n + 1):
            if i not in best:
                continue
            for j in range(n, i, -1):
                piece = k[i:j]
                if piece in self.pd and (j == n or k[j] == ' '):
                    nj = j + 1 if j < n else j
                    if nj not in best:
                        best[nj] = best[i] + [self.pd[piece]]
        return best.get(n)


def zh_path(p):
    return '/zh' + p if p != '/404.html' else '/zh/404.html'


# ------------------------------------------------------------------ build one page
def translate_page(p, src, tr, zh_set):
    soup = BeautifulSoup(open(src, encoding='utf-8').read(), 'html.parser')
    page = p
    # text runs
    def fn(r):
        key, tags = encode(r)
        if not wanted(key):
            return
        zh = tr.seg(key, page)
        if zh is None:
            return
        frag = BeautifulSoup(decode(zh, tags), 'html.parser')
        first = r[0]
        if isinstance(r[0], NavigableString) and r[0][:1].isspace():
            first.insert_before(NavigableString(' '))
        if isinstance(r[-1], NavigableString) and str(r[-1])[-1:].isspace():
            r[-1].insert_after(NavigableString(' '))
        for node in list(frag.contents):
            first.insert_before(node)
        for n in r:
            n.extract()
    walk(soup, fn)
    # attributes
    for t in soup.find_all(True):
        for a in ATTRS:
            if t.has_attr(a) and isinstance(t[a], str):
                t[a] = tr.text(t[a], page)
        if t.name == 'meta':
            for (ak, av) in META:
                if t.get(ak) == av and t.has_attr('content'):
                    t['content'] = tr.text(t['content'], page)
        if t.name == 'input' and t.get('type') in ('submit', 'button') and t.has_attr('value'):
            t['value'] = tr.text(t['value'], page)
    # JSON (structured data + selector data)
    for sc in soup.find_all('script'):
        typ = sc.get('type', '')
        if typ == 'application/ld+json' or sc.get('id') == 'sel-data':
            data = json.loads(sc.string)
            data = tr_json(data, tr, page, zh_set)
            sc.string = json.dumps(data, ensure_ascii=False, separators=(',', ':') if typ != 'application/ld+json' else (', ', ': '))
    return soup


def tr_json(o, tr, page, zh_set, key=None):
    if isinstance(o, dict):
        return {k: (v if k in ('@context', '@type') else tr_json(v, tr, page, zh_set, k)) for k, v in o.items()}
    if isinstance(o, list):
        return [tr_json(v, tr, page, zh_set, key) for v in o]
    if isinstance(o, str):
        if key == 'inLanguage' and o == 'en':
            return 'zh-CN'
        if key in ('url', 'item', 'mainEntityOfPage', '@id') and o.startswith(BASE):
            path, _, frag = o[len(BASE):].partition('#')
            if path in zh_set and frag not in ('org', 'brand'):
                return BASE + '/zh' + path + ('#' + frag if frag else '')
            return o
        if key in JSON_SKIP_KEYS or o.startswith(('http', '/', '#')) or SLUG_RE.match(o):
            return o
        return tr.text(o, page)
    return o


def localise(soup, p, zh_set, js_dict):
    zp = zh_path(p)
    soup.html['lang'] = 'zh-CN'
    # links
    for t in soup.find_all(['a', 'form', 'link']):
        attr = 'action' if t.name == 'form' else 'href'
        v = t.get(attr)
        if not v or not v.startswith('/') or v.startswith('//'):
            continue
        if t.name == 'link' and t.get('rel') and ('alternate' in t['rel'] or 'canonical' in t['rel'] or 'stylesheet' in t['rel'] or 'preload' in t['rel'] or 'icon' in t['rel']):
            continue
        path, q = re.match(r'^([^?#]*)(.*)$', v).groups()
        if path in zh_set:
            t[attr] = '/zh' + path + q
    # head: canonical, og:url, hreflang
    for t in soup.find_all('link', rel='canonical'):
        t['href'] = BASE + zp
    for t in soup.find_all('meta', property='og:url'):
        t['content'] = BASE + zp
    for t in soup.find_all('meta', property='og:locale'):
        t['content'] = 'zh_CN'
    for t in soup.find_all('link', rel='alternate', hreflang=True):
        t.decompose()
    can = soup.find('link', rel='canonical')
    if can is not None and p != '/404.html':
        for hl, u in alternates(p):
            can.insert_after(BeautifulSoup(f'<link rel="alternate" hreflang="{hl}" href="{u}">', 'html.parser'))
    # language switch
    lng = soup.find('span', class_='lng')
    if lng is not None:
        lng.clear()
        lng.append(BeautifulSoup(switch_html(p, 'zh'), 'html.parser'))
    for h4 in soup.find_all('h4'):
        if h4.get_text(strip=True) in ('Language', '语言'):
            sib = h4.find_next_sibling()
            while sib is not None and sib.name == 'a' and sib.get('href', '').rstrip('/').split('?')[0] in ('', '/', '/ru', '/es', '/zh') + tuple():
                nxt = sib.find_next_sibling(); sib.decompose(); sib = nxt
            h4.insert_after(BeautifulSoup(mobile_switch_html(p, 'zh'), 'html.parser'))
    # scripts: site JS dictionary
    for sc in soup.find_all('script', src=True):
        if re.search(r'/assets/js/(polymer|intro)-v\d+\.js', sc['src']):
            sc.insert_before(BeautifulSoup('<script>window.PL_I18N=' + json.dumps(js_dict, ensure_ascii=False) + '</script>', 'html.parser'))
            break
    soup = brand_zh(soup)
    return soup


# ------------------------------------------------------------------ brand name: POLYMER -> 玻利玛 on Chinese pages (client decision 2026-11-29)
CJK = r'[　-〿㐀-鿿＀-￯]'
BRAND_SKIP_KEYS = {'alternateName', 'legalName'}


def brand_text(s):
    if 'POLYMER' not in s:
        return s
    s = s.replace('§POLYMER§', '\x00')
    s = s.replace('POLYMER Powder Coatings', '玻利玛粉末涂料')
    s = re.sub(rf'(?<={CJK}) ?POLYMER ?(?={CJK})', '玻利玛', s)
    s = re.sub(rf'(?<={CJK}) POLYMER\b', '玻利玛', s)
    s = re.sub(rf'\bPOLYMER (?={CJK})', '玻利玛', s)
    s = re.sub(r'\bPOLYMER\b', '玻利玛', s)
    return s.replace('\x00', '§POLYMER§')


def brand_json(o, key=None):
    if isinstance(o, dict):
        return {k: (v if k in BRAND_SKIP_KEYS else brand_json(v, k)) for k, v in o.items()}
    if isinstance(o, list):
        return [brand_json(v, key) for v in o]
    if isinstance(o, str) and key not in ('url', 'item', '@id', 'mainEntityOfPage', 'image', 'logo', 'contentUrl', 'email'):
        return brand_text(o)
    return o


WA_ZH = 'text=' + 'Hello%20POLYMER%2C%20I%27m%20interested%20in%20your%20powder%20coatings.'


def brand_zh(soup):
    # intro wordmark: letter-by-letter spans
    for b in soup.find_all('b'):
        sp = b.find_all('span', recursive=False)
        if len(sp) == 7 and ''.join(x.get_text() for x in sp) == 'POLYMER':
            b.clear()
            for i, ch in enumerate('玻利玛'):
                t = soup.new_tag('span', style=f'transition-delay:{0.12 * i:.2f}s'); t.string = ch; b.append(t)
            b['class'] = (b.get('class') or []) + ['pi-zh']
    for node in soup.find_all(string=True):
        if node.parent is not None and node.parent.name in ('script', 'style'):
            continue
        if 'POLYMER' in node:
            txt = brand_text(str(node))
            if txt.endswith('玻利玛 ') and node.next_sibling is not None and getattr(node.next_sibling, 'name', None):
                txt = txt[:-1]
            node.replace_with(txt)
    for t in soup.find_all(True):
        for a in ('alt', 'title', 'aria-label', 'content', 'data-lb-cap'):
            if t.has_attr(a) and isinstance(t[a], str) and 'POLYMER' in t[a]:
                t[a] = brand_text(t[a])
        if t.name == 'a' and t.get('href', '').startswith('https://wa.me/') and WA_ZH in t['href']:
            t['href'] = t['href'].replace(WA_ZH, 'text=' + '%E6%82%A8%E5%A5%BD%EF%BC%8C%E7%8E%BB%E5%88%A9%E7%8E%9B%EF%BC%8C%E6%88%91%E5%AF%B9%E8%B4%B5%E5%8F%B8%E7%9A%84%E7%B2%89%E6%9C%AB%E6%B6%82%E6%96%99%E6%84%9F%E5%85%B4%E8%B6%A3%E3%80%82')
    for sc in soup.find_all('script', type='application/ld+json'):
        sc.string = json.dumps(brand_json(json.loads(sc.string)), ensure_ascii=False, separators=(', ', ': '))
    for node in soup.find_all(string=lambda x: x and '§POLYMER§' in x):
        node.replace_with(str(node).replace('§POLYMER§', 'POLYMER'))
    return soup


def alternates(p):
    alts = [('en', BASE + p), ('zh-Hans', BASE + zh_path(p))]
    if p == '/':
        alts += [('ru', BASE + '/ru/'), ('es', BASE + '/es/')]
    alts.append(('x-default', BASE + p))
    return alts


def switch_html(p, cur):
    en = f'<a href="{p}" hreflang="en"{" aria-current=\"true\"" if cur == "en" else ""}>EN</a>'
    zh = f'<a href="{zh_path(p)}" hreflang="zh-Hans" lang="zh-CN"{" aria-current=\"true\"" if cur == "zh" else ""}>中文</a>'
    return en + zh + '<a href="/ru/" hreflang="ru" lang="ru">RU</a><a href="/es/" hreflang="es" lang="es">ES</a>'


def mobile_switch_html(p, cur):
    return (f'<a href="{p}" hreflang="en">English</a><a href="{zh_path(p)}" hreflang="zh-Hans" lang="zh-CN">中文</a>'
            '<a href="/ru/" lang="ru">Русский</a><a href="/es/" lang="es">Español</a>')


def patch_en(p, f):
    """English page: EN/中文 switch pointing at the same page, hreflang alternates"""
    s = open(f, encoding='utf-8').read()
    s2 = re.sub(r'<span class="lng">.*?</span>', '<span class="lng">' + switch_html(p, 'en') + '</span>', s, count=1, flags=re.S)
    s2 = re.sub(r'(<h4>Language</h4>)(?:<a [^>]*>[^<]*</a>)+', lambda m: m.group(1) + mobile_switch_html(p, 'en'), s2, count=1)
    if p != '/404.html':
        s2 = re.sub(r'<link rel="alternate" hreflang="[^"]+" href="[^"]+">\n?', '', s2)
        alt = ''.join(f'<link rel="alternate" hreflang="{hl}" href="{u}">\n' for hl, u in alternates(p))
        s2 = re.sub(r'(<link rel="canonical" href="[^"]+">\n?)', lambda m: m.group(1) + alt, s2, count=1)
    if s2 != s:
        open(f, 'w', encoding='utf-8').write(s2)


def sitemap(pages):
    rows = []
    sm = open(os.path.join(ROOT, 'sitemap.xml'), encoding='utf-8').read()
    last = dict(re.findall(r'<loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>', sm))
    for p, f in pages:
        u = BASE + p
        if u not in last:
            continue
        alts = ''.join(f'<xhtml:link rel="alternate" hreflang="{hl}" href="{href}"/>' for hl, href in alternates(p))
        for loc in (u, BASE + zh_path(p)):
            rows.append(f'<url><loc>{loc}</loc><lastmod>{last[u]}</lastmod>{alts}</url>')
    for u in ('/ru/', '/es/'):
        if BASE + u in last:
            rows.append(f'<url><loc>{BASE + u}</loc><lastmod>{last[BASE + u]}</lastmod></url>')
    out = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
           + '\n'.join(rows) + '\n</urlset>\n')
    open(os.path.join(ROOT, 'sitemap.xml'), 'w', encoding='utf-8').write(out)
    return len(rows)


# ------------------------------------------------------------------ main
JS_KEYS = ['For ', ', ', ' is not our usual recommendation. Send us the part so we can confirm.', 'Industry:', 'System:', 'Finish:', 'Gloss:', 'Cure:', 'Environment:',
           'Automotive parts and wheels are selective projects, evaluated against your coating system and specification.',
           'Recommendation', 'Choose an environment or industry', 'The result updates as you select.', ' is available in all three systems; confirmed on a panel.',
           'Low-cure', 'Standard cure', 'Suggested system', 'Also used: ', 'Request a sample with these choices', 'About ', 'From the selector: ',
           'Part / substrate / environment / current product:', 'industry', 'system', 'finish', 'gloss', 'cure',
           'Close', 'Next page', 'Previous page', 'Page ', 'Fujian Polymer Industry & Trade Co., Ltd.',
           'Charge', 'Cure', 'Electrostatic application', 'Powder', 'Epoxy · Polyester · Hybrid', 'Melt, flow, film', 'Colour', 'RAL and custom shades', 'Approved', 'Every batch true to the approved panel']


def main(mode):
    d = load_dict()
    tr = Tr(d)
    pages = [(p, f) for p, f in en_pages() if os.path.exists(f)]
    zh_set = {p for p, f in pages if p != '/404.html'}
    js_all = json.load(open(os.path.join(ROOT, 'build', 'i18n', 'zh_js.json'), encoding='utf-8')) if os.path.exists(os.path.join(ROOT, 'build', 'i18n', 'zh_js.json')) else {}
    js_dict = {k: js_all[k] for k in JS_KEYS if k in js_all}
    built = 0
    for p, f in pages:
        soup = translate_page(p, f, tr, zh_set)
        if mode == 'build':
            soup = localise(soup, p, zh_set, js_dict)
            out = os.path.join(ROOT, zh_path(p).lstrip('/'))
            out = os.path.join(out, 'index.html') if out.endswith('/') else out
            os.makedirs(os.path.dirname(out), exist_ok=True)
            txt = str(soup)
            if not txt.lstrip().lower().startswith('<!doctype'):
                txt = '<!doctype html>\n' + txt
            open(out, 'w', encoding='utf-8').write(txt)
            built += 1
    missing_js = [k for k in JS_KEYS if k not in js_all]
    if mode == 'build':
        for p, f in pages:
            patch_en(p, f)
        n = sitemap(pages)
        print(f'zh pages: {built}; sitemap urls: {n}')
    todo = {}
    for k, pg in tr.missing.items():
        todo.setdefault(tr.kind[k] + ' ' + pg, []).append(k)
    json.dump(todo, open(os.path.join(ROOT, 'build', 'i18n', '_todo_zh.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'untranslated segments: {len(tr.missing)} (words {sum(len(plain(k).split()) for k in tr.missing)}); js missing: {len(missing_js)}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'extract')
