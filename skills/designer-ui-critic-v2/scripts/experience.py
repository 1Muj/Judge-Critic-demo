#!/usr/bin/env python3
"""Read the bundled experience library. No network or third-party packages."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_rows(relative_path):
    return [json.loads(line) for line in (ROOT / relative_path).read_text(encoding='utf-8').splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description='读取经验目录、指定经验或访谈来源。候选由agent按语义选择。')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('index', help='输出完整简短目录')
    for command, help_text in [('get', '按E编号读取经验及核验条件'), ('source', '按HWD编号读取原评与引文')]:
        p = sub.add_parser(command, help=help_text)
        p.add_argument('ids', nargs='+')
    sub.add_parser('taxonomy', help='读取L2定义')
    args = parser.parse_args()
    if args.command == 'index':
        print((ROOT / 'references/experience-index.md').read_text(encoding='utf-8'))
        return
    if args.command == 'taxonomy':
        print((ROOT / 'references/taxonomy.json').read_text(encoding='utf-8'))
        return
    path = 'references/experiences.jsonl' if args.command == 'get' else 'evidence/sources.jsonl'
    rows = {row['id']: row for row in read_rows(path)}
    ids = list(dict.fromkeys(args.ids))
    unknown = [id for id in ids if id not in rows]
    if unknown:
        parser.error('未找到编号：' + ', '.join(unknown) + '。请用 index 查看精确编号；拆分项需带 -a/-b 等后缀。')
    print(json.dumps([rows[id] for id in ids], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
