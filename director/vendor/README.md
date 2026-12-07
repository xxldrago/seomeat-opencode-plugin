# PDF reader dependency

`pypdf` 6.10.0 is bundled unchanged for bounded, local PDF text extraction.
Source: https://pypi.org/project/pypdf/6.10.0/ ; license: `pypdf-LICENSE` (BSD-3-Clause).
Copied from the workspace's installed distribution after verifying its RECORD
SHA-256 entries; bytecode caches are excluded. No package installation or network
service is needed by a content worker. Encrypted files and OCR are unsupported.
The reader is called only through `scripts/pdf_extract.py`, in a subprocess with
time/output bounds. Update the dependency explicitly, never during research.
