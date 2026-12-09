"""Draw the robot's actions over the page so the operator can follow them."""

from __future__ import annotations

from playwright.sync_api import Page


_SCRIPT = """
([x, y, label, kind]) => {
  let root = document.getElementById('__rpa_overlay__');
  if (!root) {
    root = document.createElement('div');
    root.id = '__rpa_overlay__';
    root.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483647';
    document.body.appendChild(root);
  }
  const color = kind === 'type' ? '#1a73e8' : kind === 'learn' ? '#f9ab00' : '#d93025';
  if (kind !== 'type') {
    const ring = document.createElement('div');
    ring.style.cssText = `position:absolute;left:${x - 14}px;top:${y - 14}px;width:28px;height:28px;`
      + `border:3px solid ${color};border-radius:50%;box-sizing:border-box;transition:opacity .6s, transform .6s`;
    root.appendChild(ring);
    requestAnimationFrame(() => { ring.style.opacity = '0'; ring.style.transform = 'scale(1.8)'; });
    setTimeout(() => ring.remove(), 700);
  }
  const tag = document.createElement('div');
  tag.textContent = label;
  tag.style.cssText = `position:absolute;left:${x + 18}px;top:${y - 10}px;padding:1px 6px;background:${color};`
    + 'color:#fff;font:12px sans-serif;border-radius:3px;transition:opacity .8s';
  root.appendChild(tag);
  setTimeout(() => { tag.style.opacity = '0'; }, 500);
  setTimeout(() => tag.remove(), 1400);
}
"""


def show(page: Page, x: float, y: float, label: str, kind: str = "click") -> None:
    """Best effort: a failure here must never stop the automation."""
    try:
        page.evaluate(_SCRIPT, [x, y, label, kind])
    except Exception:
        pass


def _set_visibility(page: Page, value: str) -> None:
    try:
        page.evaluate(
            "(v) => { const r = document.getElementById('__rpa_overlay__'); if (r) r.style.visibility = v; }",
            value,
        )
    except Exception:
        pass


def hide(page: Page) -> None:
    _set_visibility(page, "hidden")


def unhide(page: Page) -> None:
    _set_visibility(page, "visible")
