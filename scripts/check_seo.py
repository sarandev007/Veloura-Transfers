#!/usr/bin/env python3
"""Dependency-free technical SEO checks. Run from any working directory."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
from collections import Counter
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://www.velouratransfers.ch/'
NS = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9',
      'x': 'http://www.w3.org/1999/xhtml',
      'i': 'http://www.google.com/schemas/sitemap-image/1.1'}
errors = []
def check(ok, message):
    if not ok:
        errors.append(message)

class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.feed(source)
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
    def attrs(self, tag, key, value):
        return [a for t, a in self.tags if t == tag and a.get(key) == value]

def local_path(url):
    parsed = urlsplit(url)
    if parsed.netloc and parsed.netloc != urlsplit(BASE).netloc:
        return None
    if parsed.scheme and parsed.scheme not in ('https', 'http'):
        return None
    path = ROOT / (unquote(parsed.path).lstrip('/') or 'index.html')
    return path.with_suffix('.html') if not path.exists() and not path.suffix else path

pages = {}
titles = []
for path in sorted(ROOT.glob('*.html')):
    if path.stem.startswith(('navbar', 'footer')) or path.stem == '404':
        continue
    source = path.read_text()
    doc = Document(source)
    label = path.name
    title = re.findall(r'<title>(.*?)</title>', source, re.S)
    check(len(title) == 1 and bool(title[0].strip()), f'{label}: title')
    titles.extend(title)
    description = doc.attrs('meta', 'name', 'description')
    check(len(description) == 1 and bool(description[0].get('content')), f'{label}: description')
    check(len(re.findall(r'<h1\b', source)) == 1, f'{label}: exactly one H1')
    check(len(doc.attrs('meta', 'name', 'viewport')) == 1, f'{label}: viewport')
    canonical = doc.attrs('link', 'rel', 'canonical')
    expected = BASE + ('' if label == 'index.html' else path.stem)
    check(len(canonical) == 1 and canonical[0].get('href') == expected, f'{label}: canonical')
    check(doc.attrs('meta', 'property', 'og:url')[0].get('content') == expected, f'{label}: og:url')
    robots = doc.attrs('meta', 'name', 'robots')
    check(len(robots) == 1 and 'noindex' not in robots[0].get('content', ''), f'{label}: indexability')
    language = next(a['lang'] for t, a in doc.tags if t == 'html')
    alternates = {a['hreflang']: a['href'] for t, a in doc.tags if t == 'link' and 'hreflang' in a}
    check(alternates.get(language) == expected, f'{label}: self hreflang')
    check('x-default' in alternates, f'{label}: default language')
    check('<nav ' in source and '<footer' in source, f'{label}: static navigation/footer')
    check(not re.search(r'fetch\(["\'](?:navbar|footer)', source), f'{label}: navigation fetch remains')
    check(len(doc.attrs('script', 'src', 'navbar.js')) == 1, f'{label}: navbar initialization')
    for tag, attrs in doc.tags:
        if tag == 'img':
            check('alt' in attrs, f'{label}: image without alt')
            check('width' in attrs and 'height' in attrs, f'{label}: image without dimensions')
        for key in ('src', 'href'):
            value = attrs.get(key)
            if not value or value.startswith('#'):
                continue
            target = local_path(value)
            check(target is None or target.exists(), f'{label}: missing target {value}')
    for raw in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', source, re.S):
        try:
            data = json.loads(raw)
            check(data.get('@type') not in ('LimousineService', 'PrivacyPolicy'), f'{label}: invalid schema type')
            check('Mo-So' not in raw, f'{label}: invalid opening hours')
        except ValueError as exc:
            errors.append(f'{label}: invalid JSON-LD: {exc}')
    check('window.location.href' not in source or 'BreadcrumbList' not in source.split('window.location.href')[0][-300:], f'{label}: runtime-dependent breadcrumb')
    ids = [a['id'] for _, a in doc.tags if 'id' in a]
    check(len(ids) == len(set(ids)), f'{label}: duplicate HTML IDs')
    for tag, attrs in doc.tags:
        if tag == 'a' and 'href' in attrs:
            parsed = urlsplit(attrs['href'])
            target = local_path(attrs['href'])
            if parsed.fragment and target is not None and target.exists():
                target_doc = Document(target.read_text())
                check(any(a.get('id') == unquote(parsed.fragment) for _, a in target_doc.tags), f"{label}: missing anchor {attrs['href']}")
        if tag == 'img' and 'srcset' in attrs:
            for candidate in attrs['srcset'].split(','):
                target = local_path(candidate.strip().split()[0])
                check(target is None or target.exists(), f'{label}: missing responsive image {candidate}')
    pages[expected] = alternates
check(len(set(titles)) == len(titles), 'Duplicate page titles')
for url, alternates in pages.items():
    for language, target in alternates.items():
        check(target in pages, f'{url}: missing language target {target}')
        if target in pages:
            check(pages[target] == alternates, f'{url}: inconsistent reciprocal hreflang at {target}')

sitemap_urls = []
for path in sorted(ROOT.glob('sitemap*.xml')):
    tree = ET.parse(path)
    for loc in tree.findall('.//s:loc', NS) + tree.findall('.//i:loc', NS):
        check(loc.text.startswith(BASE), f'{path.name}: non-absolute URL')
        target = local_path(loc.text)
        check(target is not None and target.exists(), f'{path.name}: missing URL {loc.text}')
    for entry in tree.findall('s:url', NS):
        url = entry.find('s:loc', NS).text
        check(url in pages, f'{path.name}: noncanonical page {url}')
        if path.name != 'sitemap-images.xml':
            sitemap_urls.append(url)
            alternates = {a.attrib['hreflang']: a.attrib['href'] for a in entry.findall('x:link', NS)}
            check(alternates == pages.get(url), f'{path.name}: sitemap hreflang differs from HTML')
check(set(sitemap_urls) == set(pages), 'Sitemaps must cover exactly all content pages')
check(all(count == 1 for count in Counter(sitemap_urls).values()), 'Duplicate language sitemap URLs')
check((ROOT / '404.html').exists(), 'Cloudflare requires a root 404.html to avoid SPA soft-404 fallback')
check('noindex' in (ROOT / '404.html').read_text(), '404 page must not be indexed')
robots = (ROOT / 'robots.txt').read_text()
check('User-agent: *\nAllow: /' in robots, 'Public crawlers must be allowed')
check('Sitemap: ' + BASE + 'sitemap-index.xml' in robots, 'Missing sitemap discovery')
if errors:
    print('\n'.join(errors))
    raise SystemExit(1)
print(f'PASS: {len(pages)} pages; titles, descriptions, H1, canonicals, reciprocal hreflang, JSON-LD, local links/assets, static navigation, robots.txt and all sitemap XML files.')
