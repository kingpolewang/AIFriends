"""Build the frozen vocabulary expansion from a local ECDICT CSV; no network/runtime dependency."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'web' / 'data'
POSITIONS = {'n': 'n.', 'v': 'v.', 'vt': 'vt.', 'vi': 'vi.', 'a': 'adj.', 'adj': 'adj.',
             's': 'adj.', 'r': 'adv.', 'adv': 'adv.', 'prep': 'prep.', 'conj': 'conj.',
             'pron': 'pron.', 'num': 'num.', 'art': 'art.', 'aux': 'aux.', 'int': 'int.'}
CATEGORIES = {'n.': '六级核心·名词', 'v.': '六级核心·动词', 'vt.': '六级核心·动词', 'vi.': '六级核心·动词',
              'adj.': '六级核心·形容词', 'adv.': '六级核心·副词'}
HINTS = {'六级核心·名词': '先确定该词在句中作主语、宾语还是定语，结合上下文选择名词义。',
         '六级核心·动词': '注意动作与宾语之间的关系，以及被动语态和介词搭配。',
         '六级核心·形容词': '先找到被修饰的名词，注意所表达的态度、性质和程度。',
         '六级核心·副词': '注意它修饰的是动词、形容词还是整个句子，保留程度或逻辑关系。'}


def key(term):
    return ' '.join(term.strip().split()).casefold()


def text_rows(path):
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        category, pos, term, translation, hint = line.split('|', 4)
        yield {'category': category, 'part_of_speech': pos, 'term': term, 'translation': translation, 'hint': hint}


def rank(value):
    return int(value) if str(value).isdigit() and int(value) > 0 else 10**9


def senses(raw):
    result = []
    for line in raw.replace('\\n', '\n').splitlines():
        line = line.strip()
        # Omit specialist bracket-labelled appendices; prefer regular dictionary senses.
        if not line or line.startswith('[') or line.startswith('（人名）'):
            continue
        match = re.match(r'^([a-z]+)\.\s*(.*)$', line)
        if not match or match[1] not in POSITIONS:
            continue
        pos, meaning = POSITIONS[match[1]], match[2].strip()
        if not re.search(r'[\u4e00-\u9fff]', meaning) or re.search(r'人名|姓氏|[（(]缩写|的复数|的过去|的现在分词', meaning):
            continue
        pieces = [piece.strip() for piece in re.split(r'[,，;；]', meaning) if piece.strip()]
        brief = '；'.join(pieces[:3])
        if not brief or len(brief) > 140 or '|' in brief:
            continue
        result.append((pos, brief))
    return result


def build(csv_path, limit):
    existing = {key(word['term']) for word in text_rows(DATA / 'cet6_seed_v1.txt')}
    supplement = []
    for word in text_rows(DATA / 'cet6_supplement_v2.txt'):
        if key(word['term']) not in existing:
            existing.add(key(word['term'])); supplement.append(word)
    candidates = []
    with csv_path.open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            term = row['word'].strip()
            tags = row['tag'].split()
            if 'cet6' not in tags or 'cet4' in tags or not re.fullmatch(r'[a-z]+(?:[-\x27][a-z]+)*', term) or key(term) in existing:
                continue
            definitions = senses(row['translation'])
            if not definitions or rank(row['frq']) == 10**9:
                continue
            distribution = re.findall(r'([a-z]+):(\d+)', row.get('pos', ''))
            if distribution:
                dominant = max(distribution, key=lambda item: int(item[1]))[0]
                group = {'v': ('v.', 'vt.', 'vi.'), 'n': ('n.',), 'a': ('adj.',), 'r': ('adv.',)}.get(dominant, ())
                definitions.sort(key=lambda item: item[0] not in group)
            pos = definitions[0][0]
            category = CATEGORIES.get(pos, '逻辑衔接')
            # Preserve the first two distinct parts of speech, with short readable meanings.
            selected = [definitions[0]]
            other = next((item for item in definitions[1:] if item[0] != pos), None)
            if other:
                selected.append(other)
            translation = '；'.join(f'{part} {meaning}' for part, meaning in selected)
            candidates.append({'term': term, 'translation': translation, 'part_of_speech': '/'.join(part for part, _ in selected),
                'category': category, 'hint': HINTS.get(category, '结合上下文与固定搭配整体理解。'),
                'reference': {'tag': 'cet6', 'frq': rank(row['frq']), 'bnc': rank(row['bnc'])}})
    candidates.sort(key=lambda word: (word['reference']['frq'], word['reference']['bnc'], word['term']))
    selected = []
    for word in candidates:
        if key(word['term']) not in existing:
            selected.append(word); existing.add(key(word['term']))
        if len(selected) == limit:
            break
    if len(selected) != limit:
        raise ValueError(f'Only {len(selected)} eligible words for requested {limit}')
    overrides = {key(word['term']): word for word in text_rows(DATA / 'cet6_reading_overrides_v2.txt')}
    refined = 0
    for word in selected:
        if key(word['term']) in overrides:
            word.update(overrides[key(word['term'])]); refined += 1
    return {'version': 2, 'source': {'project': 'skywind3000/ECDICT', 'url': 'https://github.com/skywind3000/ECDICT',
        'file': 'ecdict.csv', 'sha256': hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        'license': 'MIT; see ECDICT_LICENSE.txt',
        'selection': 'cet6 tag without cet4 tag (advanced extension); lowercase lemmas with Chinese meanings; positive frq ascending, bnc and spelling as tie-breakers; existing terms excluded',
        'notice': '语料库常用度参考，不等同于六级真题出现频次，也不是官方统一1000词。'},
        'counts': {'supplement': len(supplement), 'core': len(selected), 'reading_refinements': refined, 'total_after_v1': len(existing)},
        'words': supplement + selected}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--limit', type=int, default=1000)
    parser.add_argument('--output', type=Path, default=DATA / 'cet6_seed_v2.json')
    args = parser.parse_args()
    payload = build(args.csv, args.limit)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(payload['counts'], ensure_ascii=False))
    print(dict(Counter(word['category'] for word in payload['words'])))
    print('Sample:', ', '.join(word['term'] for word in payload['words'][payload['counts']['supplement']:][:35]))
