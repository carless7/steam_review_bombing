"""Labelling sheets in the browser, keyboard only: y/n = about_game, 1-8 = topic, t = translated.

    python -m radar.label_ui sheet_dev.csv sheet_matias.csv sheet_oriol.csv [--host 127.0.0.1] [--port 8766]

Each sheet gets its own secret link (printed at start, kept in `.label_ui_tokens.json` next to the first
sheet), so a labeller only sees their own sheet: the 50 double labels stay independent. The sheets have
review text: serve them only on your own machine or a private network (e.g. behind a reverse proxy), never on
the internet. Every label is saved into the same CSV as you go, so `labels.read_labels` reads it as before.
The page shows the scheme's definitions, never a model's or the keywords' guess (no anchoring).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pandas as pd

from radar.config import ALL_GAMES
from radar.labels import ABOUT_GAME, TOPICS, TOPIC_NAMES

FIELDS = ("about_game", "topic", "translated", "notes")


class Sheet:
    """The CSV in memory; every change is written back at once (temp file + rename, so a crash never
    leaves half a file)."""

    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()
        self.df = pd.read_csv(self.path, dtype=str, keep_default_na=False)
        for c in FIELDS:
            if c not in self.df:
                self.df[c] = ""

    def rows(self) -> list[dict]:
        d = self.df
        return [{"i": i, "review_id": r.review_id, "game": ALL_GAMES.get(int(r.appid), r.appid),
                 "language": r.language, "text": r.review_clean, "translation": r.get("translation_en", ""),
                 "double": r.get("double", ""), **{f: r[f] for f in FIELDS}} for i, r in d.iterrows()]

    def set(self, i: int, about_game: str, topic: str, translated: str = "no", notes: str = "") -> None:
        if about_game not in ("yes", "no") or topic not in TOPIC_NAMES or translated not in ("yes", "no"):
            raise ValueError(f"outside the scheme: {about_game!r}, {topic!r}, {translated!r}")
        with self.lock:
            if not 0 <= i < len(self.df):
                raise ValueError(f"no row {i}")
            self.df.loc[i, list(FIELDS)] = [about_game, topic, translated, notes.replace("\n", " ")]
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", newline="") as f:
                self.df.to_csv(f, index=False)
            os.replace(tmp, self.path)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Label reviews</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{color-scheme:light dark;--bg:#fafaf9;--fg:#1c1917;--mut:#78716c;--card:#fff;--line:#e7e5e4;--on:#0f766e;--onfg:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--mut:#a8a29e;--card:#292524;--line:#44403c;--on:#2dd4bf;--onfg:#042f2e}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:16px}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;color:var(--mut);font-size:14px}
progress{flex:1;min-width:120px;height:8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:12px 0}
.text{white-space:pre-wrap;font-size:17px}.tr{white-space:pre-wrap;color:var(--mut);border-top:1px solid var(--line);margin-top:12px;padding-top:12px}
.opts{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}
button{all:unset;cursor:pointer;border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:var(--card);font-size:14px}
button.on{background:var(--on);color:var(--onfg);border-color:var(--on)}button:focus-visible{outline:2px solid var(--on)}
kbd{font:600 12px ui-monospace,monospace;border:1px solid var(--line);border-radius:4px;padding:0 4px;margin-right:6px}
small{color:var(--mut)}input{width:100%;box-sizing:border-box;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}
#msg{min-height:1.5em;font-size:14px;color:var(--mut)}</style></head><body><main>
<div class="bar"><span id="pos"></span><progress id="prog"></progress><span id="done"></span>
<button id="prev">&larr; back</button><button id="next">next &rarr;</button><button id="todo"><kbd>u</kbd>next unlabelled</button></div>
<div class="card"><div class="bar"><b id="game"></b><span id="lang"></span><span id="rid"></span><span id="dbl"></span></div>
<div class="text" id="text"></div><div class="tr" id="tr" hidden></div></div>
<div class="card"><b>About the game?</b> <small id="agdef"></small><div class="opts" id="ag" style="margin-top:8px"></div></div>
<div class="card"><b>Topic</b><div class="opts" id="topic" style="margin-top:8px"></div></div>
<div class="card"><div class="opts"><button id="trbtn"><kbd>t</kbd>read through the translation</button></div>
<label><small>Notes (optional)</small><input id="notes" autocomplete="off"></label></div>
<div id="msg" role="status"></div></main><script>
const S=__SCHEME__;let rows=[],i=0,cur={};
const $=id=>document.getElementById(id);
const done=r=>r.about_game&&r.topic;
function btn(parent,key,label,title,on){const b=document.createElement("button");b.innerHTML="<kbd></kbd>";b.firstChild.textContent=key;
 b.append(label);b.title=title;b.onclick=on;parent.append(b);return b}
const agB=[btn($("ag"),"y","yes: about playing the game",S.about.true,()=>pick("about_game","yes")),
           btn($("ag"),"n","no: something outside the game",S.about.false,()=>pick("about_game","no"))];
const tB=S.topics.map(([k,d],j)=>btn($("topic"),j+1,d,k,()=>pick("topic",k)));
function show(){const r=rows[i];cur={about_game:r.about_game,topic:r.topic,translated:r.translated||"no",notes:r.notes};
 $("pos").textContent=`${i+1} / ${rows.length}`;const n=rows.filter(done).length;$("prog").max=rows.length;$("prog").value=n;
 $("done").textContent=`${n} labelled`;$("game").textContent=r.game;$("lang").textContent=r.language;
 $("rid").textContent="#"+r.review_id;$("dbl").textContent=r.double==="True"?"labelled twice":"";
 $("text").textContent=r.text;$("tr").hidden=!r.translation;$("tr").textContent=r.translation?"Translation: "+r.translation:"";
 $("notes").value=cur.notes||"";paint();$("msg").textContent=""}
function paint(){agB[0].classList.toggle("on",cur.about_game==="yes");agB[1].classList.toggle("on",cur.about_game==="no");
 tB.forEach((b,j)=>b.classList.toggle("on",cur.topic===S.topics[j][0]));$("trbtn").classList.toggle("on",cur.translated==="yes")}
async function save(){if(!(cur.about_game&&cur.topic))return false;cur.notes=$("notes").value;
 const res=await fetch("api/label",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({i:rows[i].i,...cur})});
 if(!res.ok){$("msg").textContent="Not saved: "+await res.text();return false}
 Object.assign(rows[i],cur);$("msg").textContent="Saved";return true}
// moves on when this key completes an unlabelled review; re-labelling one stays put
async function pick(k,v){const was=done(rows[i]);cur[k]=v;paint();if(await save()&&!was)go(1)}
function go(d){i=Math.max(0,Math.min(rows.length-1,i+d));show()}
function todo(){const j=rows.findIndex((r,k)=>k>i&&!done(r)),f=j<0?rows.findIndex(r=>!done(r)):j;if(f<0){$("msg").textContent="All labelled";return}i=f;show()}
$("prev").onclick=()=>go(-1);$("next").onclick=()=>go(1);$("todo").onclick=todo;
$("trbtn").onclick=async()=>{cur.translated=cur.translated==="yes"?"no":"yes";paint();await save()};
$("notes").onchange=save;
addEventListener("keydown",e=>{if(e.target.tagName==="INPUT"){if(e.key==="Enter"){save();e.target.blur()}return}
 const k=e.key.toLowerCase();if(k==="y")pick("about_game","yes");else if(k==="n")pick("about_game","no");
 else if(k>="1"&&k<="8")pick("topic",S.topics[+k-1][0]);else if(k==="t")$("trbtn").click();
 else if(k==="arrowright"||k==="enter")go(1);else if(k==="arrowleft")go(-1);else if(k==="u")todo();else return;e.preventDefault()});
fetch("api/rows").then(r=>r.json()).then(d=>{rows=d;i=Math.max(0,rows.findIndex(r=>!done(r)));show()});
</script></body></html>"""


def tokens_for(paths) -> dict[str, Path]:
    """Secret URL token per sheet, created once and kept next to the first sheet."""
    store = Path(paths[0]).resolve().parent / ".label_ui_tokens.json"
    known = json.loads(store.read_text()) if store.exists() else {}
    for p in paths:
        known.setdefault(Path(p).name, secrets.token_urlsafe(12))
    fd = os.open(store, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(known, f, indent=1)
    return {known[Path(p).name]: Path(p) for p in paths}


def make_handler(sheets: dict[str, Sheet]):
    page = PAGE.replace("__SCHEME__", json.dumps({"about": ABOUT_GAME, "topics": list(TOPICS.items())}))

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="text/plain; charset=utf-8"):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _route(self):
            """/<token>/<rest> -> (sheet, rest); unknown tokens look exactly like any other 404."""
            parts = self.path.split("?")[0].split("/", 2)
            if len(parts) < 3 or parts[1] not in sheets:
                return None, None
            return sheets[parts[1]], parts[2]

        def do_GET(self):
            sheet, rest = self._route()
            if sheet is None:
                self._send(404, "not found")
            elif rest == "":
                self._send(200, page, "text/html; charset=utf-8")
            elif rest == "api/rows":
                self._send(200, json.dumps(sheet.rows(), ensure_ascii=False), "application/json")
            else:
                self._send(404, "not found")

        def do_POST(self):
            sheet, rest = self._route()
            # JSON only: a page on another site cannot send this without a CORS preflight we never answer
            if rest != "api/label" or not self.headers.get("Content-Type", "").startswith("application/json"):
                return self._send(404 if sheet is None else 400, "bad request")
            try:
                b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                sheet.set(int(b["i"]), b.get("about_game", ""), b.get("topic", ""), b.get("translated", "no"),
                          b.get("notes", "") or "")
            except (ValueError, KeyError, TypeError) as e:
                return self._send(400, str(e))
            self._send(200, "ok")

        def log_message(self, *args):        # quiet: requests carry no secrets but the terminal stays readable
            pass

    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sheets", nargs="+")
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this machine only)")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--base-url", help="public base URL to print the links with, e.g. https://labels.example.lan")
    a = ap.parse_args(argv)
    sheets = {t: Sheet(p) for t, p in tokens_for(a.sheets).items()}
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(sheets))
    base = (a.base_url or f"http://{a.host}:{a.port}").rstrip("/")
    for t, s in sheets.items():
        print(f"{s.path.name}: {len(s.df)} reviews -> {base}/{t}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
