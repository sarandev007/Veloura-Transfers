#!/usr/bin/env python3
"""Synchronize static navigation, canonical metadata and sitemaps for Cloudflare Pages."""
from pathlib import Path
import re
import json
import html
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://www.velouratransfers.ch/'
LANGUAGES = ('de', 'en', 'id', 'ar')
HOME = {'de': 'Startseite', 'en': 'Home', 'id': 'Beranda', 'ar': 'الرئيسية'}
LABEL = {'de': 'Seitenpfad', 'en': 'Breadcrumb', 'id': 'Jejak navigasi', 'ar': 'مسار التنقل'}
PAGES = sorted(p for p in ROOT.glob('*.html') if not p.stem.startswith(('navbar', 'footer')) and p.stem != '404')
def language(p):
    return next((lang for lang in LANGUAGES[1:] if p.stem.endswith('_'+lang)), 'de')
def family(p):
    lang = language(p)
    return p.stem[:-3] if lang != 'de' else p.stem
def url(p):
    return BASE + ('' if p.stem == 'index' else p.stem)
def normalize(source):
    # Cloudflare Pages redirects .html routes to extensionless URLs.
    source = re.sub(re.escape(BASE)+r'([\w-]+)\.html', lambda m: BASE+('' if m[1]=='index' else m[1]), source)
    source = re.sub(r'(href=["\'])(/?[\w-]+)\.html(?=[#?"\'])', lambda m: m[1]+('/' if m[2].lstrip('/')=='index' else m[2]), source)
    return source

for p in ROOT.glob('navbar*.html'):
    source = normalize(p.read_text())
    # Real buttons make the dropdown keyboard-accessible.
    source = re.sub(r'<a class="ct-drop-btn">(.*?)</a>', r'<button type="button" class="ct-drop-btn" aria-expanded="false" aria-controls="services-menu">\1</button>', source)
    p.write_text(source)
for p in ROOT.glob('footer*.html'):
    p.write_text(normalize(p.read_text()))

for p in PAGES:
    source = normalize(p.read_text())
    source = re.sub(r'<link rel="preconnect" href="https://unpkg.com"[^>]*>', '', source)
    lang = language(p)
    siblings = [q for q in PAGES if family(q) == family(p)]
    alternates = {language(q): url(q) for q in siblings}
    alternates['x-default'] = alternates['de']
    # Embed current shared fragments at build time rather than using runtime fetches.
    navpath = ROOT / ('navbar.html' if lang == 'de' else 'navbar_'+lang+'.html')
    nav = navpath.read_text().strip()
    def switch(match):
        links = []
        for code in LANGUAGES:
            if code in alternates:
                current = ' aria-current="page"' if code == lang else ''
                links.append(f'<a href="{alternates[code]}" hreflang="{code}" lang="{code}"{current}>{code.upper()}</a>')
        return '<li class="ct-lang">'+' <span aria-hidden="true">|</span> '.join(links)+'</li>'
    nav = re.sub(r'<li class="ct-lang">.*?</li>', switch, nav, flags=re.S)
    source = re.sub(r'<div id="navbar">.*?</header>\s*</div>', lambda m: '<div id="navbar">\n'+nav+'\n</div>', source, flags=re.S)
    footer = (ROOT / ('footer_'+lang+'.html')).read_text().strip()
    source = re.sub(r'<div id="footer">.*?</footer>\s*</div>', lambda m: '<div id="footer">\n'+footer+'\n</div>', source, flags=re.S)
    # Remove unused JS breadcrumb generators; render paths and schema statically.
    source = re.sub(r'<script>(?:(?!</script>)[\s\S])*?const bc = document.getElementById\("breadcrumbs"\);(?:(?!</script>)[\s\S])*?</script>', '', source)
    source = re.sub(r'<nav class="seo-breadcrumbs".*?</nav>', '', source, flags=re.S)
    source = re.sub(r'<script type="application/ld\+json" data-seo="page">.*?</script>', '', source, flags=re.S)
    source = re.sub(r'<link rel="alternate" hreflang="[^"]+" href="[^"]+"\s*/?>', '', source)
    hreflang = '\n'.join(f'<link rel="alternate" hreflang="{code}" href="{target}" />' for code,target in alternates.items())
    source = source.replace('</head>', hreflang+'\n</head>')
    source = source.replace('https://unpkg.com/aos@2.3.4/dist/aos.css', '/assets/vendor/aos-2.3.4.css')
    source = source.replace('https://unpkg.com/aos@2.3.4/dist/aos.js', '/assets/vendor/aos-2.3.4.js')
    if 'href="/seo.css"' not in source:
        source = source.replace('</head>', '<link rel="stylesheet" href="/seo.css" />\n<noscript><style>[data-aos]{opacity:1!important;transform:none!important;pointer-events:auto!important}</style></noscript>\n</head>')
    heading = html.unescape(re.sub('<[^>]*>', '', re.search(r'<h1\b[^>]*>(.*?)</h1>', source, re.S)[1])).strip()
    description = html.unescape(re.search(r'<meta name="description"\s+content="([^"]+)"', source)[1])
    home = BASE + ('' if lang == 'de' else 'index_'+lang)
    web = {'@context':'https://schema.org','@type':('ContactPage' if family(p) in ('kontakt','servkontakt') else 'AboutPage' if family(p)=='ueberuns' else 'WebPage'),'@id':url(p)+'#webpage','url':url(p),'name':heading,'description':description,'inLanguage':lang,'isPartOf':{'@id':BASE+'#website'}}
    if family(p) != 'index':
        breadcrumb = {'@type':'BreadcrumbList','@id':url(p)+'#breadcrumbs','itemListElement':[{'@type':'ListItem','position':1,'name':HOME[lang],'item':home},{'@type':'ListItem','position':2,'name':heading,'item':url(p)}]}
        web['breadcrumb'] = breadcrumb
        nav = f'<nav class="seo-breadcrumbs" aria-label="{LABEL[lang]}"><a href="{home}">{HOME[lang]}</a><span aria-hidden="true"> / </span><span aria-current="page">{html.escape(heading)}</span></nav>'
        source = source.replace('</header>\n</div>', '</header>\n</div>\n'+nav, 1)
    # Keep one WebPage entity, removing older partial definitions and duplicate breadcrumb schema.
    def schema(match):
        data = json.loads(match[1])
        if data.get('@type') in ('WebPage', 'ContactPage', 'AboutPage'):
            web['@type'] = data['@type']
            return ''
        def walk(value):
            if isinstance(value, dict):
                if value.get('@type') == 'LocalBusiness':
                    value['@id'] = BASE+'#business'
                    if 'sameAs' in value:
                        value['sameAs'] = ['https://www.instagram.com/velouratransfers','https://www.facebook.com/profile.php?id=61584325977990']
                if value.get('@type') == 'WebSite': value['@id'] = BASE+'#website'
                for v in value.values():walk(v)
            elif isinstance(value,list):
                for v in value:walk(v)
        walk(data)
        return '<script type="application/ld+json">\n'+json.dumps(data,ensure_ascii=False,indent=2)+'\n</script>'
    source = re.sub(r'<script type="application/ld\+json">(.*?)</script>', schema, source, flags=re.S)
    page_schema = '<script type="application/ld+json" data-seo="page">\n'+json.dumps(web,ensure_ascii=False,indent=2)+'\n</script>'
    source = source.replace('</head>',page_schema+'\n</head>')
    # Final counter values are present even for crawlers or visitors without JavaScript.
    source = re.sub(r'(<span class="counter" data-target="([\d.]+)">)[\d.]+(</span>)',lambda m:m[1]+m[2]+m[3],source)
    source = re.sub(r'\n(?:[ \t]*\n){2,}', '\n\n', source)
    source = '\n'.join(line.rstrip() for line in source.splitlines()).rstrip()+'\n'
    p.write_text(source)

NS='http://www.sitemaps.org/schemas/sitemap/0.9';X='http://www.w3.org/1999/xhtml';I='http://www.google.com/schemas/sitemap-image/1.1'
ET.register_namespace('',NS);ET.register_namespace('xhtml',X);ET.register_namespace('image',I)
def save(tree,name):
    ET.indent(tree,space='  ')
    ET.ElementTree(tree).write(ROOT/name,encoding='UTF-8',xml_declaration=True)
for lang in LANGUAGES:
    tree=ET.Element('{'+NS+'}urlset')
    for p in PAGES:
        if language(p)!=lang:continue
        entry=ET.SubElement(tree,'{'+NS+'}url');ET.SubElement(entry,'{'+NS+'}loc').text=url(p)
        for q in PAGES:
            if family(q)==family(p):ET.SubElement(entry,'{'+X+'}link',{'rel':'alternate','hreflang':language(q),'href':url(q)})
        default=next(q for q in PAGES if family(q)==family(p) and language(q)=='de')
        ET.SubElement(entry,'{'+X+'}link',{'rel':'alternate','hreflang':'x-default','href':url(default)})
    save(tree,'sitemap-'+lang+'.xml')
images=ET.Element('{'+NS+'}urlset')
for p in PAGES:
    source=p.read_text()
    assets=set(re.findall(r'(?:src|content)="(?:'+re.escape(BASE)+r')?(img/[^"?]+\.(?:webp|png|jpg))"',source))
    # Include CSS background images used by this page as well.
    for sheet in re.findall(r'<link[^>]+href="([^"?]+\.css)"',source):
        path=ROOT/sheet.lstrip('/')
        if path.exists():assets.update(re.findall(r'url\([\"\']?(img/[^\)\"\']+)',path.read_text()))
    assets={asset for asset in assets if (ROOT/asset).exists() and 'logo' not in asset and not re.search(r'-\d+\.webp$',asset)}
    if not assets:continue
    entry=ET.SubElement(images,'{'+NS+'}url');ET.SubElement(entry,'{'+NS+'}loc').text=url(p)
    for asset in sorted(assets):
        image=ET.SubElement(entry,'{'+I+'}image');ET.SubElement(image,'{'+I+'}loc').text=BASE+asset
save(images,'sitemap-images.xml')
for name in ('sitemap.xml','sitemap-main.xml','sitemap-index.xml'):
    tree=ET.Element('{'+NS+'}sitemapindex')
    for file in ('sitemap-de.xml','sitemap-en.xml','sitemap-id.xml','sitemap-ar.xml','sitemap-images.xml'):
        entry=ET.SubElement(tree,'{'+NS+'}sitemap');ET.SubElement(entry,'{'+NS+'}loc').text=BASE+file
    save(tree,name)
print(f'Synchronized {len(PAGES)} pages and all sitemaps for Cloudflare Pages.')
