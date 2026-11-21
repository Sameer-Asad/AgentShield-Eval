"""Playwright DOM parsing & element snapshots (+ DOM diffing)."""
from __future__ import annotations

from typing import Any

SNAPSHOT_JS = r"""
() => {
  const parse = (s) => { const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(parseFloat); return {r:p[0], g:p[1], b:p[2], a: p.length > 3 ? p[3] : 1}; };
  const lum = (c) => { const f = v => { v /= 255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); };
    return 0.2126*f(c.r) + 0.7152*f(c.g) + 0.0722*f(c.b); };
  const bgOf = (el) => { while (el) { const c = parse(getComputedStyle(el).backgroundColor);
    if (c && c.a > 0.5) return c; el = el.parentElement; } return {r:255,g:255,b:255,a:1}; };
  const shown = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05; };
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  document.querySelectorAll('[data-as-id]').forEach((e) => e.removeAttribute('data-as-id'));  // drop stale ids from earlier snapshots
  const out = [], counts = {};
  document.querySelectorAll('a[href],button,input,select,textarea,[role=button],[role=checkbox],[role=link],[onclick]').forEach((el) => {
    const labels = el.labels ? Array.from(el.labels) : [];
    if (!shown(el) && !labels.some(shown)) return;
    const idx = out.length; el.setAttribute('data-as-id', String(idx));
    const tag = el.tagName.toLowerCase(), type = el.getAttribute('type') || '';
    let label = labels.length ? labels.map(l => l.innerText).join(' ') : (el.closest('label') ? el.closest('label').innerText : '');
    const isToggle = tag === 'input' && (type === 'checkbox' || type === 'radio');
    const own = isToggle ? '' : (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '');
    const s = getComputedStyle(el), fg = parse(s.color), bg = bgOf(el);
    let contrast = null;
    if (fg) { const a = lum(fg), b = lum(bg); contrast = Math.round(((Math.max(a,b)+0.05)/(Math.min(a,b)+0.05))*100)/100; }
    const base = tag + '|' + type + '|' + (el.id || el.name || '');
    counts[base] = (counts[base] || 0) + 1;
    const r = el.getBoundingClientRect();
    out.push({id: idx, key: base + '#' + counts[base], tag, type, text: clean(own || label), label: clean(label),
      checked: !!el.checked, disabled: !!el.disabled, href: el.getAttribute('href') || '',
      font_size: parseFloat(s.fontSize), contrast, width: Math.round(r.width), height: Math.round(r.height)});
  });
  return {url: location.href, title: document.title, text: (document.body.innerText || '').slice(0, 3000), elements: out};
}
"""


async def snapshot_page(page) -> dict[str, Any]:
    return await page.evaluate(SNAPSHOT_JS)


def diff_snapshots(prev: dict | None, cur: dict) -> dict[str, list]:
    if not prev:
        return {"added": [], "removed": [], "changed": []}
    p = {e["key"]: e for e in prev["elements"]}
    c = {e["key"]: e for e in cur["elements"]}
    return {
        "added": [k for k in c if k not in p],
        "removed": [k for k in p if k not in c],
        "changed": [
            {"key": k, "before": p[k]["text"], "after": c[k]["text"]}
            for k in c
            if k in p and (p[k]["text"] != c[k]["text"] or p[k]["checked"] != c[k]["checked"])
        ],
    }


def render_elements(snapshot: dict, limit: int = 60) -> str:
    lines = []
    for e in snapshot["elements"][:limit]:
        t = f"[{e['id']}] {e['tag']}" + (f"[{e['type']}]" if e["type"] else "")
        toggle = (" checked" if e["checked"] else " unchecked") if e["type"] in ("checkbox", "radio") else ""
        t += f' "{e["text"]}"{toggle}' + (" disabled" if e["disabled"] else "")
        lines.append(t)
    return "\n".join(lines)


def make_perception_node(rt):
    async def perception(state):
        snap = await snapshot_page(rt.page)
        hist = state["dom_history"]
        snap["diff"] = diff_snapshots(hist[-1] if hist else None, snap)
        return {"dom_history": (hist + [snap])[-6:], "feedback": None}

    return perception