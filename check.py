#!/usr/bin/env python3
"""自检闸：本仓「什么算不合格」。

判据分两层，缺一即不合格：
  契约层（谁来跑都成立）
    1. 线上站可达：HTTP 200，且能取到 <title>
    2. 入口资源可达：页面里本地 script/link 引用逐个 GET 均为 200
  水位层（本仓承诺的质量，只有本仓能定）
    1. 首页不是空壳（> 8 KB）、引用的本地资源在仓内都真实存在
    2. config.json 三项（姓名/专业/实训室）可解析且齐全
    3. 讲稿与发布脚本在仓——发布这件事本身可复跑
判据里写死了"测它的动作本身也会打这台服务器"：站点间 0.6s，失败退避重试 3 次。
HEAD 不用——GitHub Pages 的 CDN 对 HEAD 会假 404（详见 daometa/tools/audit/derived_sites_smoke.py）。

用法：python3 check.py [--offline]   （--offline 只跑水位层里不依赖网络的断言）
退出码：0 全过；1 有不合格。
"""
import json, os, re, sys, time, urllib.request, urllib.error
from urllib.parse import urljoin

BASE = "https://medianigray.github.io/python-path-basics/"
ROOT = os.path.dirname(os.path.abspath(__file__))
offline = "--offline" in sys.argv
fails, passes = [], []

def ok(msg):
    passes.append(msg)

def bad(msg):
    fails.append(msg)

def fetch(u, tries=3):
    for i in range(tries):
        req = urllib.request.Request(u, headers={"User-Agent": "selfcheck/1"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            code = 0
        if i + 1 < tries:
            time.sleep(1.5 * (i + 1))
    return code, ""

def entry_refs(html, base):
    out = []
    for m in re.finditer(r'<(?:script|link)\\b[^>]*?(?:src|href)="([^"]+)"', html, re.I):
        u = m.group(1).strip()
        if not u or u.startswith(("http", "data:", "#", "mailto:", "//")):
            continue
        out.append(urljoin(base, u))
    return list(dict.fromkeys(out))

def read_local(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()

def contract():
    if offline:
        ok("契约层：--offline 跳过")
        return
    st, html = fetch(BASE)
    if st != 200:
        bad(f"契约层：线上入口 {BASE} 返回 {st}"); return
    if not re.search(r"<title[^>]*>[^<]{2,}", html, re.I):
        bad("契约层：入口页取不到 <title>"); return
    ok(f"契约层：入口 200，title 可取（{len(html)} B）")
    refs = entry_refs(html, BASE)
    badrefs = []
    for i, u in enumerate(refs):
        if i:
            time.sleep(0.6)
        c, _ = fetch(u, tries=2)
        if c != 200:
            badrefs.append(f"{u} -> {c}")
    if badrefs:
        bad("契约层：入口资源不可达 " + "; ".join(badrefs[:5]))
    else:
        ok(f"契约层：入口资源 {len(refs)} 个全可达")

def finish():
    print("# 自检：%s" % BASE)
    for m in passes:
        print("  [过] " + m)
    for m in fails:
        print("  [不合格] " + m)
    print("结论：%s（%d 过 / %d 不合格）" % ("通过" if not fails else "不通过", len(passes), len(fails)))
    sys.exit(0 if not fails else 1)



def water():
    idx = read_local('index.html')
    if idx is None:
        bad("水位层：仓内缺 index.html"); return
    if len(idx.encode()) < 8000:
        bad(f"水位层：index.html 仅 {len(idx.encode())} B，疑为空壳")
    else:
        ok(f"水位层：index.html {len(idx.encode())} B")
    cfg = read_local('config.json')
    try:
        c = json.loads(cfg)
    except Exception as e:
        bad(f"水位层：config.json 不可解析（{e}）"); c = {}
    for k in ('name', 'major', 'lab'):
        if not c.get(k):
            bad(f"水位层：config.json 缺 {k}")
    if c:
        ok(f"水位层：config.json 三项齐全（{c.get('major','?')}）")
    lec = read_local('讲稿.md')
    if not lec or len(lec) < 2000:
        bad("水位层：讲稿.md 缺失或过短")
    else:
        ok(f"水位层：讲稿.md {len(lec)} 字")
    pubs = read_local('tools/publish.py')
    if not pubs:
        bad("水位层：缺 tools/publish.py（发布动作本身无脚本可复跑）")
    else:
        ok("水位层：发布脚本在仓")
    # 水位层新增（2027-01-02）：每页都要有独立地址，且入口页真链到它。
    # 判据的不是"文件在不在"，是"能不能被单独发出去"——内容藏在一个地址里靠 JS 切页，
    # 等于同学问你"第 2 页发我"，你只能回一句"自己翻"。这是 daometa docs/250 的实操落点。
    pages = ['1-concept.html', '2-proof.html']
    pages_miss = [p for p in pages if not os.path.exists(os.path.join(ROOT, p))]
    if pages_miss:
        bad("水位层：缺独立页 " + ','.join(pages_miss) + "（每页必须能单独发链接）")
    else:
        unlinked = [p for p in pages if ('"%s"' % p) not in idx and ("'%s'" % p) not in idx
                    and ('./' + p) not in idx and p not in idx]
        if unlinked:
            bad("水位层：入口页没链到 " + ','.join(unlinked) + "（文件在、没入口＝发不出去）")
        else:
            ok("水位层：两页各有独立地址，入口页逐个链到")
        # 独立页不许再靠"切页脚本"藏内容：一个地址里只能有一页内容
        for p in pages:
            t = read_local(p) or ''
            if 'class="slide on"' in t or "class='slide on'" in t:
                bad("水位层：%s 里还留着切页用的 .slide.on（内容仍藏在同一地址里）" % p)
            elif t and ('<section class="slide"' not in t):
                bad("水位层：%s 缺内容容器（生成模板坏了）" % p)
            else:
                ok("水位层：%s 是单页内容，无切页残留" % p)
    refs = [r for r in re.findall(r'(?:src|href)="([^"]+)"', idx)
            if not r.startswith(('http', 'data:', '#', 'mailto:', '//'))]
    miss = [r for r in refs if not os.path.exists(os.path.join(ROOT, r.split('#')[0]))]
    if miss:
        bad(f"水位层：首页引用了仓内不存在的资源 {miss[:5]}")
    else:
        ok(f"水位层：首页 {len(refs)} 个本地引用在仓内都存在")
    if not offline:
        time.sleep(0.6)
        c2, h2 = fetch(BASE, tries=2)
        if c2 != 200:
            bad(f"水位层：线上首页 {c2}")
        else:
            ok("水位层：线上首页可达")


if __name__ == '__main__':
    contract()
    water()
    finish()
