"""These settings must run before any Hugging Face import."""

import os

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # its downloads can hang without an error
# Off, because it downloads and runs extra code from the Hub, which also fails on Windows.
os.environ.setdefault("USE_HUB_KERNELS", "NO")
