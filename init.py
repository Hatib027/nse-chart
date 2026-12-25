"""INIT: one command to start everything locally: installs deps, fetches NSE data, builds the site.
Usage:  python init.py            (then open public/index.html)
        python init.py --serve    (also serves http://localhost:8000)
The first run also runs the 5-year swing backtest, which takes a while.
"""
import subprocess, sys
from pathlib import Path

def sh(*a): subprocess.check_call([sys.executable, *a])

def optional(name, *a):          # a failed extra must not stop the site
    print(f"\n== {name}")
    try:
        sh(*a)
    except subprocess.CalledProcessError as e:
        print(f"!! {name} failed ({e.returncode}); continuing")

sh("-m", "pip", "install", "-q", "pandas", "numpy")
sh("nse_scanner.py", "--out", "public")
sh("build_site.py")
optional("install yfinance", "-m", "pip", "install", "-q", "yfinance")
optional("fundamentals", "fetch_fundamentals.py")
optional("swing signals", "swing_engine.py", "signals")
if not Path("public/data/swing_backtest.json").exists():
    optional("swing backtest (first run only)", "swing_engine.py", "backtest")
print("\nDone -> public/index.html")
if "--serve" in sys.argv:
    sh("-m", "http.server", "8000", "--directory", "public")
