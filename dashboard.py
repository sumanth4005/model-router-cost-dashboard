"""Static HTML cost dashboard with inline SVG charts (no JavaScript, no CDN)."""
from html import escape

CSS = """body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:1000px;margin:28px auto;padding:0 16px;color:#1f2328}
h1{font-size:22px;margin:0 0 2px}.sub{color:#59636e;margin:0 0 18px;font-size:14px}
.cards{display:flex;gap:12px;margin-bottom:18px}.card{border:1px solid #d1d9e0;border-radius:8px;padding:10px 14px;flex:1}
.card .n{font-size:24px;font-weight:600}.card .l{color:#59636e;font-size:12px}.ok{color:#1a7f37}
.row{display:flex;gap:16px}.panel{border:1px solid #d1d9e0;border-radius:8px;padding:12px 14px;flex:1}
.panel h2{font-size:14px;margin:0 0 8px}.legend{font-size:12px;color:#59636e}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px}
text{font-size:11px;fill:#59636e}"""


def _bars(router, base, w=440, h=190):
    top = max(base + router) * 1.1
    bw, gap = 22, (w - 40) / len(base)
    out = [f'<svg width="{w}" height="{h + 24}">']
    for i, (r, b) in enumerate(zip(router, base)):
        x = 34 + i * gap
        for j, (v, col) in enumerate(((b, "#d1d9e0"), (r, "#0969da"))):
            bh = v / top * h
            out.append(f'<rect x="{x + j * bw:.0f}" y="{h - bh:.0f}" width="{bw - 3}" height="{bh:.0f}" rx="2" fill="{col}"/>')
        out.append(f'<text x="{x + bw - 6:.0f}" y="{h + 16}">Day {i + 1}</text>')
    out.append(f'<text x="0" y="12">${top:.0f}</text><line x1="30" y1="{h}" x2="{w}" y2="{h}" stroke="#d1d9e0"/></svg>')
    return "".join(out)


def _mix(mix, w=440):
    total = sum(mix.values())
    rows, y = [], 0
    for name, n in sorted(mix.items(), key=lambda kv: -kv[1]):
        bw = n / total * (w - 150)
        rows.append(f'<text x="0" y="{y + 13}">{escape(name)}</text><rect x="80" y="{y + 2}" width="{bw:.0f}" height="14" rx="2" fill="#0969da"/>'
                    f'<text x="{86 + bw:.0f}" y="{y + 13}">{n / total:.0%}</text>')
        y += 24
    return f'<svg width="{w}" height="{y}">{"".join(rows)}</svg>'


def write_dashboard(path, m, router_daily, base_daily):
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Model router cost dashboard</title><style>{CSS}</style></head><body>
<h1>Model Router: cost dashboard</h1><p class="sub">Simulated week: {m['requests']:,} requests, 3 tenants, example prices. Baseline sends every call to the largest model.</p>
<div class="cards">
 <div class="card"><div class="n ok">{m['saved']:.1%}</div><div class="l">cheaper than always-largest</div></div>
 <div class="card"><div class="n">{m['router_usable']:.1%}</div><div class="l">usable answers (baseline {m['base_usable']:.1%})</div></div>
 <div class="card"><div class="n">{m['cache_hit']:.1%}</div><div class="l">cache hit rate</div></div>
 <div class="card"><div class="n">{m['router_p95']/1000:.1f} s</div><div class="l">p95 latency (baseline {m['base_p95']/1000:.1f} s)</div></div>
</div>
<div class="row">
 <div class="panel"><h2>Spend per day</h2><div class="legend"><span class="sw" style="background:#0969da"></span>router<span class="sw" style="background:#d1d9e0"></span>always-largest</div>{_bars(router_daily, base_daily)}</div>
 <div class="panel"><h2>Model mix (calls, excluding cache hits)</h2>{_mix(m['mix'])}
 <p class="legend" style="margin-top:10px">{m['escalations']} quality escalations · {m['fallbacks']} SLO fallbacks ({m['outage_fallbacks']} on the outage day) · {m['denied']} budget denials</p></div>
</div></body></html>"""
    open(path, "w", encoding="utf-8").write(html)
    return path
