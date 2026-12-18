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
        if block.startswith("## "):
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
            f'            <div class="thumb"><img src="{{{{root}}}}{p["image"]}" alt="" loading="lazy"></div>\n'
            f'            <div class="body"><time datetime="{p["date"]}">{pretty}</time><h3>{inline(p["title"])}</h3><p>{inline(p["excerpt"])}</p></div>\n'
            f'          </a>')
    return "\n".join(cards)


YT_WATCH = "https://www.youtube.com/watch?v="
YT_CHANNEL = "https://www.youtube.com/@YetIWillRejoice"


def watch_card(post):
    """Big YouTube button with the video's thumbnail (loaded from YouTube by the reader's browser)."""
    vid = post.get("youtube")
    if not vid:
        return ""
    return f"""<a class="watch-card" href="{YT_WATCH}{vid}" target="_blank" rel="noopener" data-track="watch-episode">
          <span class="watch-thumb"><img src="https://i.ytimg.com/vi/{vid}/hqdefault.jpg" alt="" loading="lazy"><span class="watch-play" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg></span></span>
          <span class="watch-text"><small>Yet I Will Rejoice</small><strong>Watch the full episode on YouTube</strong><span class="watch-sub">Opens in a new tab<span class="sr-only"> (YouTube)</span></span></span>
        </a>"""


def post_signup(post):
    """End-of-post signup: same Mailchimp audience and Yet I Will Rejoice tag as the podcast page."""
    vid = post.get("youtube")
    if not vid:
        return ""
    btn = (f'<a class="btn btn-ghost" href="{YT_WATCH}{vid}" target="_blank" rel="noopener" data-track="watch-episode-end">Watch on YouTube</a>' if vid else "")
    return f"""<aside class="post-signup" aria-labelledby="post-signup-title">
          <h2 class="h3" id="post-signup-title">Keep going with <em>Yet I Will Rejoice.</em></h2>
          <p>New episodes and articles from the podcast. We will only email you about Yet I Will Rejoice, and you can unsubscribe at any time.</p>
          <form class="form post-signup-form" data-mailchimp-form action="https://dareministries.us11.list-manage.com/subscribe/post?u=7815c84e349b69a1d9ff1e6c3&amp;id=f63a27c3af&amp;f_id=00dbc4e3f0" method="post" target="_blank" novalidate>
            <div class="field"><label for="post-email">Email address</label><input id="post-email" name="EMAIL" type="email" autocomplete="email" required></div>
            <input type="hidden" name="tags" value="10289769">
            <div aria-hidden="true" style="position:absolute;left:-5000px"><input type="text" name="b_7815c84e349b69a1d9ff1e6c3_f63a27c3af" tabindex="-1" value=""></div>
            <div class="btn-row" style="align-items:center">
              <button class="btn btn-ember" type="submit">Sign up <span class="arrow" aria-hidden="true">→</span></button>
              {btn}
              <a class="btn btn-ghost" href="{YT_CHANNEL}" target="_blank" rel="noopener" data-track="subscribe-youtube">Subscribe on YouTube</a>
            </div>
            <p class="note" data-form-ok hidden role="status"></p>
          </form>
        </aside>"""


def render_post(post, newer, older):
    y, m, d = (int(x) for x in post["date"].split("-"))
    pretty = f"{MONTHS[m - 1]} {d}, {y}"
    header = json.dumps({
        "path": f"resources/blog/{post['slug']}/", "title": post["title"], "nav": "blog",
        "class": "post", "description": post["excerpt"],
    })
    credit = f'<p class="post-credit">{inline(post["credit"])}</p>' if post.get("credit") else ""
    def link(other, label):
        if not other:
            return "<span></span>"
        return f'<a href="{{{{root}}}}resources/blog/{other["slug"]}/"><small>{label}</small><span>{inline(other["title"])}</span></a>'
    return f"""<!--{header}-->
    <section class="page-hero post-hero grain">
      <div class="bg"><img src="{{{{root}}}}{post['image']}" alt=""></div>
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


if __name__ == "__main__":
    main()
