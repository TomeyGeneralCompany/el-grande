"""Regression checks that Outreach & Prospects screens match El Grande's gold-and-teal theme."""
from pathlib import Path
import unittest

from webui import theme

WEBUI_DIR = Path(__file__).resolve().parent.parent / "webui"
LEGACY_DARK_COLORS = ("#101512", "#164c48", "#1a2521", "#0f1917", "#111a16", "#23322c")


class OutreachThemeTests(unittest.TestCase):
    def test_shared_theme_matches_el_grande_palette(self):
        for token in ("#e09915", "#00beb6", "#00a9a2", "#008f8b", "#c9031e"):
            self.assertIn(token, theme.EL_GRANDE_CSS)
        nav = theme.nav_bar("prospects")
        self.assertIn("EL GRANDE", nav)
        self.assertIn('href="/prospects" class="active"', nav)
        self.assertIn("eg-mark", nav)

    def test_static_webui_pages_use_el_grande_theme_and_drop_legacy_dark_styles(self):
        for name in ("outreach.html", "index.html", "terminal.html"):
            content = (WEBUI_DIR / name).read_text(encoding="utf-8")
            self.assertIn("/el-grande-theme.css", content, name)
            self.assertIn("#e09915", content, name)
            self.assertIn("EL GRANDE", content, name)
            for legacy in LEGACY_DARK_COLORS:
                self.assertNotIn(legacy, content, f"{name} still contains {legacy}")

    def test_python_webui_modules_drop_legacy_dark_styles(self):
        for name in ("prospects.py", "dialer.py"):
            content = (WEBUI_DIR / name).read_text(encoding="utf-8")
            self.assertIn("webui.theme", content, name)
            self.assertIn("#e09915", content, name)
            for legacy in LEGACY_DARK_COLORS:
                self.assertNotIn(legacy, content, f"{name} still contains {legacy}")


if __name__ == "__main__":
    unittest.main()
