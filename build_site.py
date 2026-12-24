"""Inject public/latest.json into dashboard_template.html -> public/index.html"""
import json

t = open("dashboard_template.html", encoding="utf-8").read()
d = json.load(open("public/latest.json", encoding="utf-8"))
# embed safely inside an inline <script>: no "</script>" or "<!--" can end the block early
data = json.dumps(d, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
assert "__DATA__" in t, "dashboard_template.html has no __DATA__ placeholder"
open("public/index.html", "w", encoding="utf-8", newline="\n").write(t.replace("__DATA__", data))
print("built public/index.html", len(data) // 1024, "KB of data")
