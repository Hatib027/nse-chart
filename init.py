"""INIT: one command to start the bot locally -> installs deps, fetches NSE data, builds the site.
Usage:  python init.py            (then open public/index.html)
        python init.py --serve    (also serves http://localhost:8000)
"""
import subprocess, sys

def sh(*a): subprocess.check_call([sys.executable, *a])

sh("-m", "pip", "install", "-q", "pandas", "numpy")
sh("nse_scanner.py", "--out", "public")
sh("build_site.py")
print("\nDone -> public/index.html")
if "--serve" in sys.argv:
    sh("-m", "http.server", "8000", "--directory", "public")
