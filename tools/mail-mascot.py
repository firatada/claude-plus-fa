# Writes server/src/mascot.js, the picture the Worker serves at /mascot.png for the verification e-mail: the repo's
# mascot/logo.png at 240 px (shown at 120, so it stays sharp), palette PNG to keep it small. Run after logo.png changes:
#   python tools/mail-mascot.py     (needs Pillow, so without -I)
import base64, io, os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
img = Image.open(os.path.join(ROOT, "mascot", "logo.png")).convert("RGBA").resize((240, 240), Image.LANCZOS)
buf = io.BytesIO()
img.quantize(colors=256, method=Image.FASTOCTREE).save(buf, "PNG", optimize=True)
with open(os.path.join(ROOT, "server", "src", "mascot.js"), "w", encoding="utf-8", newline="\n") as f:
    f.write("// Made by tools/mail-mascot.py from mascot/logo.png (240 px wide PNG). Do not edit.\n"
            'export const MASCOT_B64 =\n  "%s";\n' % base64.b64encode(buf.getvalue()).decode("ascii"))
print("%d bytes" % len(buf.getvalue()))
