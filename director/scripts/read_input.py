"""Read complete UTF-8 inputs in bounded, resumable pages without changing values."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


PAGE_LIMIT = 12000
PAGE_BYTE_LIMIT = 8000
MAX_PAGE_BYTE_LIMIT = 24000


def read_page(path, offset=0, limit=PAGE_LIMIT, expected_sha256=None, byte_limit=PAGE_BYTE_LIMIT):
    path = Path(path).expanduser().resolve()
    raw = path.read_bytes()
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and actual_sha256 != expected_sha256:
        raise ValueError('Input SHA256 mismatch; use the hash of this reading file, not its canonical source')
    text = raw.decode('utf-8')
    if not 0 <= offset <= len(text):
        raise ValueError('offset must be a Unicode character position within the file')
    if not 1 <= limit <= PAGE_LIMIT:
        raise ValueError(f'limit must be between 1 and {PAGE_LIMIT} Unicode characters')
    if not 4 <= byte_limit <= MAX_PAGE_BYTE_LIMIT:
        raise ValueError(f'byte_limit must be between 4 and {MAX_PAGE_BYTE_LIMIT} bytes')
    # Bound the actual transport payload too: one Unicode character may occupy
    # four UTF-8 bytes. Decoding the bounded prefix never splits a character.
    chunk = text[offset:offset + limit].encode('utf-8')[:byte_limit].decode('utf-8', errors='ignore')
    end = offset + len(chunk)
    return {'path': str(path), 'sha256': actual_sha256, 'offset_unit': 'unicode_characters',
            'offset': offset, 'next_offset': end, 'total_characters': len(text),
            'page_bytes': len(chunk.encode('utf-8')), 'byte_limit': byte_limit,
            'eof': end == len(text), 'text': chunk}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path')
    parser.add_argument('--offset', type=int, default=0, help='Unicode character offset; resume with next_offset')
    parser.add_argument('--limit', type=int, default=PAGE_LIMIT, help=f'Maximum page characters, at most {PAGE_LIMIT}')
    parser.add_argument('--sha256', help='Expected SHA256 of this exact file, when declared')
    parser.add_argument('--byte-limit', type=int, default=PAGE_BYTE_LIMIT,
                        help=f'Host transport cap, at most {MAX_PAGE_BYTE_LIMIT} UTF-8 bytes')
    args = parser.parse_args()
    try:
        page = read_page(args.path, args.offset, args.limit, args.sha256, args.byte_limit)
    except (OSError, UnicodeError, ValueError) as exc:
        parser.exit(2, f'{exc}\n')
    print(f"BEGIN INPUT path={page['path']} sha256={page['sha256']} "
          f"offset={page['offset']} offset_unit={page['offset_unit']} total_characters={page['total_characters']}")
    print(page['text'], end='')
    print(f"\nEND INPUT next_offset={page['next_offset']} eof={str(page['eof']).lower()}")


if __name__ == '__main__':
    main()
