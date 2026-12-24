#!/usr/bin/env python3
"""Builds the static site.

Each file in src/pages/ starts with a JSON header comment:
    <!--{"path": "about/", "title": "About", "nav": "about", "description": "..."}-->
The rest of the file is the page body. This script wraps every body in the
shared layout (src/layout.html), replaces {{root}} with the relative path back
to the site root, and writes <path>/index.html.

Run from the repository root:  python3 tools/build.py
"""
import datetime
import hashlib
import json
import pathlib
import re
import zoneinfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
HEADER_RE = re.compile(r"^\s*<!--(\{.*?\})-->\s*", re.S)

ASSET_RE = re.compile(r'(assets/(?:css|js)/[\w-]+\.(?:css|js))"')

NAV_KEYS = ["home", "about", "ministries", "ireland", "resources", "blog", "connect", "give"]
POSTS = []  # filled by main() before pages are built


def asset_hash(rel):
    return hashlib.sha1((ROOT / rel).read_bytes()).hexdigest()[:8]


def build_page(src_file, layout):
    return build_text(src_file.name, src_file.read_text(encoding="utf-8"), layout)


def build_text(name, text, layout):
    match = HEADER_RE.match(text)
    if not match:
        raise SystemExit(f"{name}: missing JSON header comment")
    meta = json.loads(match.group(1))
    body = text[match.end():]

    path = meta["path"]  # "" for home, "about/" etc. or "404.html"
    if path.endswith(".html"):
        out = ROOT / path
        depth = path.count("/")
    else:
        out = ROOT / path / "index.html"
        depth = path.count("/")
    root = meta.get("root") or ("../" * depth if depth else "./")

    title = meta["title"]
    full_title = "Dare Ministries" if meta.get("nav") == "home" else f"{title} · Dare Ministries"

    html = body.lstrip() if meta.get("standalone") else layout.replace("{{body}}", body)
    html = html.replace("{{title}}", full_title)
    html = html.replace("{{description}}", meta.get("description", ""))
    html = html.replace("{{og_image}}", meta.get("og_image", "https://dareministries.org/assets/img/old-site/2016-04-Dare-34.jpg"))
    html = html.replace("{{page_class}}", meta.get("class", ""))
    html = html.replace("{{canonical_path}}", "" if path.endswith(".html") else path)
    html = html.replace("{{robots}}", '<meta name="robots" content="noindex, nofollow">' if meta.get("noindex") else "")
    for key in NAV_KEYS:
        current = ' aria-current="page"' if meta.get("nav") == key else ""
        html = html.replace("{{current_" + key + "}}", current)
    html = html.replace("{{latest_posts}}", post_cards(POSTS[:3]))
    html = html.replace("{{all_posts}}", post_cards(POSTS))
    html = html.replace("{{root}}", root)
    # Version stylesheet/script URLs by content so browsers never pair new HTML with stale CSS/JS.
    html = ASSET_RE.sub(lambda m: f'{m.group(1)}?v={asset_hash(m.group(1))}"', html)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out.relative_to(ROOT)


def inline(text):
    """Escape HTML, then turn [label](url) into links."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)


def post_body(raw):
    """Plain text -> HTML. Blank line = new paragraph, '## ' = heading, '> ' = quote."""
    out = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = block.split("\n")
        if block.startswith("### "):
            out.append(f'<h4 class="h4">{inline(block[4:].strip())}</h4>')
        elif block.startswith("## "):
            out.append(f'<h3 class="h3">{inline(block[3:].strip())}</h3>')
        elif all(re.match(r"- ", l) for l in lines):
            items = "".join(f"<li>{inline(l[2:].strip())}</li>" for l in lines)
            out.append(f"<ul>{items}</ul>")
        elif all(re.match(r"\d+\. ", l) for l in lines):
            items = "".join(f"<li>{inline(re.sub(r'^\d+\. ', '', l).strip())}</li>" for l in lines)
            out.append(f"<ol>{items}</ol>")
        elif all(l.startswith(">") for l in lines):
            quote = "<br>\n".join(inline(l[1:].strip()) for l in lines)
            out.append(f"<blockquote><p>{quote}</p></blockquote>")
        else:
            out.append("<p>" + "<br>\n".join(inline(l.strip()) for l in lines) + "</p>")
    return "\n        ".join(out)


def load_posts():
    """src/posts/<slug>.txt: 'key: value' header lines, a line with ---, then the article."""
    posts = []
    for f in sorted((SRC / "posts").glob("*.txt")):
        head, _, body = f.read_text(encoding="utf-8").partition("\n---\n")
        meta = dict(line.split(": ", 1) for line in head.strip().split("\n"))
        meta["slug"] = f.stem
        meta["body"] = body
        posts.append(meta)
    # A post dated in the future stays hidden until that day (a daily rebuild publishes it).
    today = datetime.datetime.now(zoneinfo.ZoneInfo("America/Denver")).date().isoformat()
    posts = [m for m in posts if m["date"] <= today]
    posts.sort(key=lambda m: (m["date"], m["slug"]), reverse=True)  # newest first
    return posts


def post_cards(posts):
    """Card markup for a list of posts; {{root}} is resolved later by build_text."""
    cards = []
    for i, p in enumerate(posts):
        y, m, d = (int(x) for x in p["date"].split("-"))
        pretty = f"{MONTHS[m - 1][:3]} {d}, {y}"
        cards.append(
            f'          <a class="post-card" href="{{{{root}}}}resources/blog/{p["slug"]}/" data-reveal style="--d:{(i % 3) * 0.06:.2f}s">\n'
            f'            <div class="thumb">{yt_img(p, 'loading="lazy" ') if p.get("youtube") else '<img src="{{root}}' + p["image"] + '" alt="" loading="lazy">'}</div>\n'
            f'            <div class="body"><time datetime="{p["date"]}">{pretty}</time><h3>{inline(p["title"])}</h3><p>{inline(p["excerpt"])}</p></div>\n'
            f'          </a>')
    return "\n".join(cards)


def yt_img(post, extra=""):
    """The episode's own YouTube thumbnail (maxres, falling back to hqdefault), loaded by the reader's browser."""
    vid = post["youtube"]
    return (f'<img src="https://i.ytimg.com/vi/{vid}/maxresdefault.jpg" alt="" {extra}'
            f'onerror="this.onerror=null;this.src=\'https://i.ytimg.com/vi/{vid}/hqdefault.jpg\'">')


YT_WATCH = "https://www.youtube.com/watch?v="
YT_CHANNEL = "https://www.youtube.com/@YetIWillRejoice"


def watch_card(post):
    """Big YouTube button with the video's thumbnail (loaded from YouTube by the reader's browser)."""
    vid = post.get("youtube")
    if not vid:
        return ""
    return f"""<a class="watch-card" href="{YT_WATCH}{vid}" target="_blank" rel="noopener" data-track="watch-episode">
          <span class="watch-thumb">{yt_img(post, 'loading="lazy" ')}<span class="watch-play" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg></span></span>
          <span class="watch-text"><small>Yet I Will Rejoice</small><strong>Watch the full episode on YouTube</strong><span class="watch-sub">Opens in a new tab<span class="sr-only"> (YouTube)</span></span></span>
        </a>"""


def post_signup(post):
    """End-of-post block: send readers to the video and to subscribe on YouTube (no email signup for now)."""
    vid = post.get("youtube")
    if not vid:
        return ""
    return f"""<aside class="post-signup" aria-labelledby="post-signup-title">
          <h2 class="h3" id="post-signup-title">Keep going with <em>Yet I Will Rejoice.</em></h2>
          <p>A new episode comes out regularly on YouTube. Subscribe so you never miss one, or watch this one if you would rather hear it than read it.</p>
          <div class="btn-row" style="align-items:center">
            <a class="btn btn-ember" href="{YT_CHANNEL}?sub_confirmation=1" target="_blank" rel="noopener" data-track="subscribe-youtube">Subscribe on YouTube <span class="arrow" aria-hidden="true">→</span></a>
            <a class="btn btn-ghost" href="{YT_WATCH}{vid}" target="_blank" rel="noopener" data-track="watch-episode-end">Watch this episode</a>
          </div>
        </aside>"""


def render_post(post, newer, older):
    y, m, d = (int(x) for x in post["date"].split("-"))
    pretty = f"{MONTHS[m - 1]} {d}, {y}"
    header = json.dumps({
        "path": f"resources/blog/{post['slug']}/", "title": post["title"], "nav": "blog",
        "class": "post", "description": post["excerpt"],
        **({"og_image": f"https://i.ytimg.com/vi/{post['youtube']}/maxresdefault.jpg"} if post.get("youtube") else {}),
    })
    credit = f'<p class="post-credit">{inline(post["credit"])}</p>' if post.get("credit") else ""
    def link(other, label):
        if not other:
            return "<span></span>"
        return f'<a href="{{{{root}}}}resources/blog/{other["slug"]}/"><small>{label}</small><span>{inline(other["title"])}</span></a>'
    return f"""<!--{header}-->
    <section class="page-hero post-hero grain">
      <div class="bg">{yt_img(post) if post.get("youtube") else '<img src="{{root}}' + post['image'] + '" alt="">'}</div>
      <div class="container">
        <ol class="breadcrumb"><li><a href="{{{{root}}}}">Home</a></li><li><a href="{{{{root}}}}blog/">Blog</a></li></ol>
        <h1 class="display">{inline(post['title'])}</h1>
        <p class="post-meta"><time datetime="{post['date']}">{pretty}</time> · By {inline(post['author'])}</p>
      </div>
    </section>
    <section class="section">
      <div class="container container-narrow prose post-body">
        {watch_card(post)}
        {post_body(post['body'])}
        {post_signup(post)}
        {credit}
        <nav class="post-nav" aria-label="More posts">
          {link(older, "Previous post")}
          {link(newer, "Next post")}
        </nav>
        <p class="post-all"><a class="link-arrow" href="{{{{root}}}}blog/">All posts</a></p>
      </div>
    </section>
"""


MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


# Short addresses people may type (the paths shown in our ads), mapped to post slugs.
SHORT_PATHS = {"pray": "how-do-i-pray", "read/bible": "how-do-i-read-the-bible",
               "gospel": "what-is-the-gospel", "jesus": "is-jesus-god"}


def write_redirect(path, slug):
    """GitHub Pages has no server redirects, so write a tiny page that forwards to the post.
    The script keeps the query string (ad click IDs, utm tags); the meta refresh is the fallback."""
    url = f"/resources/blog/{slug}/"
    out = ROOT / "blog" / path / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
        '<title>Redirecting · Dare Ministries</title>\n'
        f'<link rel="canonical" href="https://dareministries.org{url}">\n'
        f'<script>location.replace("{url}" + location.search + location.hash);</script>\n'
        f'<meta http-equiv="refresh" content="0; url={url}">\n'
        f'</head><body><p><a href="{url}">Continue to the article</a></p></body></html>\n',
        encoding="utf-8")
    return out.relative_to(ROOT)


def write_blog_index_redirect():
    """/resources/blog/ holds the posts but had no page of its own; forward it to the blog list."""
    out = ROOT / "resources" / "blog" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
        '<title>Redirecting · Dare Ministries</title>\n'
        '<link rel="canonical" href="https://dareministries.org/blog/">\n'
        '<script>location.replace("/blog/" + location.search + location.hash);</script>\n'
        '<meta http-equiv="refresh" content="0; url=/blog/">\n'
        '</head><body><p><a href="/blog/">Continue to the blog</a></p></body></html>\n',
        encoding="utf-8")
    return out.relative_to(ROOT)


def main():
    layout = (SRC / "layout.html").read_text(encoding="utf-8")
    POSTS[:] = load_posts()
    for src_file in sorted((SRC / "pages").glob("*.html")):
        print("built", build_page(src_file, layout))
    posts = POSTS
    for i, post in enumerate(posts):
        newer = posts[i - 1] if i > 0 else None
        older = posts[i + 1] if i + 1 < len(posts) else None
        print("built", build_text(post["slug"], render_post(post, newer, older), layout))
        print("built", write_redirect(post["slug"], post["slug"]))
    published = {post["slug"] for post in posts}
    print("built", write_blog_index_redirect())
    for short, slug in SHORT_PATHS.items():
        if slug in published:
            print("built", write_redirect(short, slug))


if __name__ == "__main__":
    main()
