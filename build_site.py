"""Inject public/latest.json into dashboard_template.html -> public/index.html"""
import json
t = open("dashboard_template.html").read()
d = json.load(open("public/latest.json"))
open("public/index.html", "w").write(t.replace("__DATA__", json.dumps(d)))
