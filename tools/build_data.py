#!/usr/bin/env python3
"""把 Obsidian 庫裡的考古題、練習題、自測猜題、總表、背誦卡轉成 PSY_TEST 題庫 JSON。

用法：python3 tools/build_data.py <Obsidian 庫或檔案所在資料夾>... -o 題庫.json
會在給的資料夾裡（遞迴）找下列檔名，同名檔以後面給的資料夾為準。
"""
import argparse, json, os, re, sys, datetime, hashlib

SOURCES = [  # (檔名, 代碼, 科目, 種類)
    ('01_考古題.md', '01P', '普通心理學', 'past'),
    ('02_考古題.md', '02P', '輔導原理與諮商理論', 'past'),
    ('04_考古題.md', '04P', '心理測驗與統計', 'past'),
    ('05_考古題.md', '05P', '研究法', 'past'),
    ('01_練習題.md', '01X', '普通心理學', 'practice'),
    ('02_練習（一）理論學派.md', '02X1', '輔導原理與諮商理論', 'practice'),
    ('02_練習（二）悲傷、危機與創傷.md', '02X2', '輔導原理與諮商理論', 'practice'),
    ('02_練習（三）議題與實務.md', '02X3', '輔導原理與諮商理論', 'practice'),
    ('02_練習（四）擬真非選題.md', '02X4', '輔導原理與諮商理論', 'practice'),
    ('04_練習題.md', '04X', '心理測驗與統計', 'practice'),
    ('05_練習題.md', '05X', '研究法', 'practice'),
    ('05_練習.md', '05X', '研究法', 'practice'),
    ('09_01 每晚自測.md', '09A', None, 'selftest'),
    ('09_02 每週猜題.md', '09B', None, 'selftest'),
]
TERMS = '00 理論、名詞與實驗總表.md'
MOCKS = [('07_02 輔仁 模擬卷 社會文化專題（A、B卷）.md', '社會文化專題', 'FJS'),
         ('07_02 輔仁 模擬卷 助人工作專題（A、B卷）.md', '助人工作專題', 'FJH')]
MOCK_ANS = '07_02 輔仁 模擬卷 擬答要點與評分規準.md'
CARDS = [('01_背誦卡（概念、公式、解題模板）.md', '普通心理學'),
         ('02_背誦卡（概念、公式、解題模板）.md', '輔導原理與諮商理論'),
         ('03_背誦卡（概念、公式、解題模板）.md', '統計'),
         ('04_背誦卡（概念、公式、解題模板）.md', '心理測驗與統計'),
         ('05_背誦卡（概念、公式、解題模板）.md', '研究法')]
SUBJ_BY_CODE = {'01': '普通心理學', '02': '輔導原理與諮商理論', '03': '統計', '04': '心理測驗與統計', '05': '研究法'}
FIRST = ('北護', '輔仁')
SECOND = ('市北', '嘉義', '臺南', '台南')

ITEM = re.compile(r'^\*\*(\d+)\.\*\*\s*(.*)$|^\*\*(\d+)\.\s*(.*?)\*\*\s*(.*)$')
ANS_CHOICE = re.compile(r'^(?:\*\*)?(\d+)\.(?:\*\*)?\s*\*\*\s*([A-E](?:\s*[、,，/＋+]\s*[A-E])*)\s*(?:[（(](官方|推論)[)）])?\s*(⚠|❓)?\s*\*\*\s*(.*)$')
ANS_ITEM = re.compile(r'^\*\*(\d+)\.\*\*\s*(.*)$|^\*\*(\d+)\.\s*(.*?)\*\*\s*(.*)$|^(\d+)\.\s+(.*)$')
OPT = re.compile(r'[（(]([A-E])[)）]\s*')
TAG = re.compile(r'【([^】]+)】')
WIKI = re.compile(r'\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]')
CODE = re.compile(r'(0[1-5]_(?:[ABC](?:_\d\d)?|\d\d(?:-\d)?))(?:\s+([^\s，。；、→）)]+))?')


def find_files(roots):
    found = {}
    for r in roots:
        if os.path.isfile(r):
            found[os.path.basename(r)] = r
            continue
        for d, _, fs in os.walk(r):
            if '_封存' in d or '_備份' in d or '.obsidian' in d:
                continue
            for f in fs:
                if f.endswith('.md'):
                    found[f] = os.path.join(d, f)
    return found


def note_index(files):
    """筆記名稱清單（不含副檔名），用來把「→ 02_A_13」對到檔名。"""
    names = [f[:-3] for f in files if re.match(r'0[1-5]_', f)]
    return sorted(names)


def resolve_refs(text, names):
    refs, seen = [], set()
    for m in WIKI.finditer(text):
        n = m.group(1).strip()
        if n not in seen:
            seen.add(n); refs.append(n)
    tail = text.split('→')[-1] if '→' in text else ''
    for m in CODE.finditer(tail):
        code, word = m.group(1), (m.group(2) or '')
        cands = [n for n in names if n == code or n.startswith(code + ' ')]
        if code.endswith(('_B', '_C')) or len(cands) > 1:
            if word:
                c2 = [n for n in cands if word[:2] in n[len(code):]]
                if c2:
                    cands = c2
        if cands:
            n = cands[0]
            if n not in seen:
                seen.add(n); refs.append(n)
    return refs[:4]


def star_of(school):
    if not school:
        return ''
    if school.startswith(FIRST):
        return '★'
    if school.startswith(SECOND):
        return '☆'
    return ''


def parse_tag(text):
    m = TAG.search(text)
    if not m:
        return None, [], ''
    tag = m.group(1)
    school = re.split(r'[\s\d]', tag, maxsplit=1)[0]
    years = [int(y) for y in re.findall(r'(?<!\d)(\d{2,3})(?!\d)', tag) if 85 <= int(y) <= 120]
    return school, years, tag


def split_options(text):
    """把 (A)…(B)… 拆開；回傳 (題幹, 選項)。至少要有 A、B 才算。"""
    ms = list(OPT.finditer(text))
    keys = [m.group(1) for m in ms]
    if len(ms) < 2 or keys[0] != 'A':
        return text, []
    # 只取從 A 開始連續遞增的
    seq, want = [], 'A'
    for m in ms:
        if m.group(1) == want:
            seq.append(m); want = chr(ord(want) + 1)
    if len(seq) < 2:
        return text, []
    stem = text[:seq[0].start()].rstrip()
    opts = []
    for i, m in enumerate(seq):
        end = seq[i + 1].start() if i + 1 < len(seq) else len(text)
        opts.append({'k': m.group(1), 't': text[m.end():end].strip(' 　\n')})
    return stem, opts


def clean(s):
    return re.sub(r'\n{3,}', '\n\n', s).strip()


def parse_qfile(path, code, subject, kind, names):
    lines = open(path, encoding='utf-8').read().split('\n')
    split = next((i for i, l in enumerate(lines) if re.match(r'^##\s*(答案與解析|擬答要點|答案)', l)), len(lines))
    qs, cur = [], None
    h2 = h3 = h4 = ''
    if kind == 'selftest':
        return parse_selftest(lines, code, names)

    def flush():
        if cur:
            qs.append(cur)
    for l in lines[:split]:
        if l.startswith('#'):
            lvl = len(l) - len(l.lstrip('#')); t = l.lstrip('#').strip()
            if lvl <= 2: h2, h3, h4 = t, '', ''
            elif lvl == 3: h3, h4 = t, ''
            else: h4 = t
            flush(); cur = None
            continue
        m = ITEM.match(l)
        if m:
            flush()
            n = int(m.group(1) or m.group(3))
            body = (m.group(2) if m.group(1) else (m.group(4) + ' ' + m.group(5)).strip())
            cur = {'n': n, 'h2': h2, 'h3': h3, 'h4': h4, 'raw': [body]}
            continue
        if cur is not None:
            if l.startswith('> '):
                continue
            cur['raw'].append(l)
    flush()

    # 答案
    ans, buf_n, buf = {}, None, []
    grid_nums = None

    def flush_ans():
        if buf_n is not None:
            a = ans.setdefault(buf_n, {})
            txt = clean('\n'.join(buf))
            if txt:
                a['points'] = (a.get('points', '') + '\n' + txt).strip()
    for l in lines[split + 1:]:
        if l.startswith('#'):
            flush_ans(); buf_n, buf = None, []
            continue
        if l.startswith('|'):
            cells = [c.strip().strip('*').strip() for c in l.strip()[1:-1].split('|')]
            if cells and all(re.fullmatch(r'\d+|', c) for c in cells) and any(cells):
                grid_nums = cells; continue
            if grid_nums and not all(re.fullmatch(r'-+', c or '-') for c in cells):
                for n, c in zip(grid_nums, cells):
                    if n and c:
                        mm = re.match(r'([A-E](?:[、,/＋+][A-E])*)\s*(⚠|❓)?', c)
                        if mm:
                            a = ans.setdefault(int(n), {})
                            a.setdefault('answer', mm.group(1)); 
                            if mm.group(2) == '❓': a['uncertain'] = True
                grid_nums = None
                continue
            if buf_n is not None:
                buf.append(l)
            continue
        m = ANS_CHOICE.match(l)
        if m and (buf_n is None or int(m.group(1)) > buf_n):
            flush_ans(); buf_n, buf = None, []
            n = int(m.group(1)); a = ans.setdefault(n, {})
            a['answer'] = re.sub(r'\s', '', m.group(2))
            rest = m.group(5).strip()
            if m.group(4) == '❓' or '❓' in rest[:40]: a['uncertain'] = True
            if m.group(3) == '官方' or '官方' in rest[:8]: a['official'] = True
            rest = re.sub(r'^[（(](官方|推論)[)）]\s*', '', rest)
            rest = re.sub(r'^[。．.、]\s*', '', rest)
            a['expl'] = rest
            buf_n = n; buf = []  # 接續行也算解析
            continue
        m = ANS_ITEM.match(l)
        if m and m.group(6) and buf_n is not None and int(m.group(6)) <= buf_n:
            m = None
        if m and not l.startswith('|'):
            flush_ans()
            if m.group(1): buf_n, first = int(m.group(1)), m.group(2)
            elif m.group(3): buf_n, first = int(m.group(3)), m.group(5)
            else: buf_n, first = int(m.group(6)), m.group(7)
            buf = [first] if first and first.strip() else []
            continue
        if buf_n is not None:
            buf.append(l)
    flush_ans()

    out = []
    for q in qs:
        text = clean('\n'.join(q['raw']))
        text = re.sub(r'\n?回寫：.*$', '', text)
        school, years, tag = parse_tag(text)
        stem, opts = split_options(text)
        a = ans.get(q['n'], {})
        target = ('目標校' in q['h2'] and '非目標校' not in q['h2'])
        essay_sec = ('非選' in q['h3'] or '非選' in q['h2'] or '擬真' in q['h2'] or '申論' in q['h3'] or '名詞' in q['h3']
                     or '填充' in q['h3'] or '問答' in q['h3'])
        qtype = 'choice' if (opts or (a.get('answer') and not a.get('points') and not essay_sec)) else 'essay'
        if qtype == 'choice' and not a.get('answer'):
            qtype = 'essay' if not opts else 'choice'
        expl = a.get('expl', '')
        if a.get('points') and qtype == 'choice':
            expl = (expl + '\n' + a['points']).strip()
        points = a.get('points', '') if qtype == 'essay' else ''
        if qtype == 'essay' and a.get('answer') and not points:
            points = a['answer'] + ('。' + expl if expl else '')
        notes = resolve_refs(expl + '\n' + points + '\n' + q['h3'], names)
        if not notes and kind == 'practice':
            mm = re.search(r'(0[1-5]_[\w\-]+)', q['h3'])
            if mm:
                notes = resolve_refs('→ ' + mm.group(1), names)
        if kind == 'practice':
            mm = re.search(r'【([^】]*)型[^】]*】', text)
            pschool = mm.group(1) if mm else ''
        else:
            pschool = school or ''
        sch = pschool or ''
        item = {
            'id': f"{code}-{q['n']}", 'src': code, 'subject': subject, 'kind': kind,
            'target': bool(target) if kind == 'past' else False,
            'school': sch, 'years': sorted(set(years), reverse=True), 'tag': tag,
            'sec': q['h4'] or q['h3'], 'chapter': (notes[0] if notes else (q['h3'] if kind == 'practice' else '')),
            'qtype': qtype, 'text': stem if opts else text, 'options': opts,
            'answer': a.get('answer', '') if qtype == 'choice' else '',
            'uncertain': bool(a.get('uncertain')) or ('❓' in expl[:30]),
            'official': bool(a.get('official')),
            'expl': expl if qtype == 'choice' else '', 'points': points,
            'notes': notes, 'star': star_of(sch) if (kind == 'past' and target) else '',
        }
        if kind == 'past' and not target:
            item['star'] = ''
        if kind == 'past' and target:
            mm = re.search(r'「([^」]+)」', item['sec'])
            item['paper'] = mm.group(1) if mm else subject
        out.append(item)
    return out


def parse_selftest(lines, code, names):
    out, cur, h1, h2, idx = [], None, '', '', 0
    def flush():
        if cur:
            body = clean('\n'.join(cur['body']))
            notes = resolve_refs(body, names)
            body = re.sub(r'\n?回寫：.*', '', body).strip()
            m = TAG.search(cur['q'])
            school = ''
            if m:
                school = re.split(r'[\s\d型申論選擇名詞]', m.group(1), maxsplit=1)[0]
            subj = None
            for c, s in SUBJ_BY_CODE.items():
                if any(n.startswith(c) for n in notes[:1]):
                    subj = s
            out.append({'id': f"{code}-{cur['i']}", 'src': code, 'subject': subj or '綜合', 'kind': 'selftest',
                        'target': False, 'school': school, 'years': [], 'tag': '', 'sec': h2 or h1,
                        'chapter': notes[0] if notes else (h2 or h1), 'qtype': 'essay',
                        'text': re.sub(r'^〔[^〕]*〕\s*', '', cur['q']).strip(), 'options': [], 'answer': '',
                        'uncertain': False, 'official': False, 'expl': '', 'points': body, 'notes': notes,
                        'star': star_of(school)})
    for l in lines:
        if l.startswith('# '):
            flush(); cur = None; h1 = l[2:].strip(); h2 = ''; continue
        if l.startswith('## '):
            flush(); cur = None; h2 = l[3:].strip(); continue
        m = re.match(r'^\*\*(\d+)\.\s*(.*?)\*\*\s*$', l)
        if m:
            flush(); idx += 1
            cur = {'i': int(m.group(1)), 'q': m.group(2), 'body': []}; continue
        if cur is not None:
            cur['body'].append(l)
    flush()
    return out


def parse_mocks(files):
    """輔仁模擬卷：每卷 4 題申論，擬答在「擬答要點與評分規準」。"""
    if MOCK_ANS not in files:
        return []
    ans, part, key, buf = {}, '', None, []
    def fl():
        if key:
            ans[key] = clean('\n'.join(buf))
    for l in open(files[MOCK_ANS], encoding='utf-8').read().split('\n'):
        if l.startswith('# '):
            fl(); key = None; buf = []
            part = '社會文化專題' if '社會文化' in l else '助人工作專題' if '助人工作' in l else ''
            continue
        m = re.match(r'^## ([AB]\d) ', l)
        if m:
            fl(); key = (part, m.group(1)); buf = []; continue
        if l.startswith('## '):
            fl(); key = None; buf = []; continue
        if key:
            buf.append(l)
    fl()
    out = []
    for fname, paper, code in MOCKS:
        if fname not in files:
            continue
        roll, num, cur = '', 0, None
        def push():
            if cur:
                k = (paper, cur['id'])
                text = clean('\n'.join(cur['lines']))
                notes = [n.strip() for n in WIKI.findall(ans.get(k, ''))][:4]
                out.append({'id': f"{code}-{cur['id']}", 'src': code, 'subject': '輔仁 ' + paper, 'kind': 'practice',
                            'target': False, 'school': '輔仁', 'years': [], 'tag': f"輔仁模擬卷 {cur['id']}",
                            'sec': f"{paper} {cur['id'][0]} 卷", 'chapter': '輔仁 ' + paper, 'qtype': 'essay',
                            'text': f"【輔仁模擬卷 {cur['id']}】{cur['title']}\n{text}", 'options': [], 'answer': '',
                            'uncertain': False, 'official': False, 'expl': '', 'points': ans.get(k, ''),
                            'notes': notes, 'star': '★'})
        for l in open(files[fname], encoding='utf-8').read().split('\n'):
            if l.startswith('## '):
                push(); cur = None
                mm = re.match(r'^## ([AB]) 卷', l)
                roll = mm.group(1) if mm else ''; num = 0; continue
            mm = re.match(r'^### [一二三四五六]、(.*)$', l)
            if mm and roll:
                push(); num += 1
                cur = {'id': f'{roll}{num}', 'title': mm.group(1).strip(), 'lines': []}; continue
            if l.startswith('### ') or l.strip() == '---':
                push(); cur = None; continue
            if cur is not None:
                cur['lines'].append(l)
        push()
    return out


def apply_mine(qs, files, mapfile, report):
    """有自己答案的題目：points 換成自己的答案，不放 Claude 擬答。
    對照檔格式：{題目 id: {"file": 擬答檔名, "heads": [### 標題, ...]}}"""
    m = json.load(open(mapfile, encoding='utf-8'))
    secs = {}
    def sections(fname):
        if fname not in secs:
            out, cur = {}, None
            for l in open(files[fname], encoding='utf-8').read().split('\n'):
                if l.startswith('### ') or l.startswith('## ') or l.startswith('# '):
                    cur = l[4:].strip() if l.startswith('### ') else None
                    if cur:
                        out[cur] = []
                    continue
                if cur:
                    out[cur].append(l)
            secs[fname] = {k: clean('\n'.join(v)) for k, v in out.items()}
        return secs[fname]
    by_id = {q['id']: q for q in qs}
    done, empty = 0, []
    for qid, spec in m.items():
        q = by_id.get(qid)
        if not q or spec['file'] not in files:
            continue
        sec = sections(spec['file'])
        parts = []
        for h in spec['heads']:
            t = sec.get(h, '')
            if t:
                parts.append(f'**{h}**\n{t}' if len(spec['heads']) > 1 else t)
        if not parts:
            empty.append(f"{spec['file'][6:-6]} {'、'.join(spec['heads'])}")
            continue
        q['points'] = '\n'.join(parts)
        q['expl'] = ''
        q['mine'] = True
        done += 1
    report.append(f'換成我的答案：{done} 題' + (f'；擬答檔沒寫：{"；".join(empty)}' if empty else ''))


def md_cell(c):
    return c.replace('<br>', '\n').strip()


def parse_terms(path):
    cards, h2, h3 = [], '', ''
    for l in open(path, encoding='utf-8'):
        l = l.rstrip('\n')
        if l.startswith('## '):
            h2 = l[3:].strip(); h3 = ''; continue
        if l.startswith('### '):
            h3 = l[4:].strip(); continue
        if not l.startswith('|') or h2.startswith('附'):
            continue
        cells = [c.strip() for c in l.strip()[1:-1].split('|')]
        if len(cells) < 6 or cells[1] in ('中文', '') or re.fullmatch(r'-+', cells[1]):
            continue
        note = (WIKI.search(cells[0]).group(1) if WIKI.search(cells[0]) else '')
        zh, en, de, cmp_, mark = (md_cell(c) for c in cells[1:6])
        if not de and not en:
            continue
        code = note[:2]
        subj = SUBJ_BY_CODE.get(code, '輔仁書單' if '輔仁' in h2 else '其他')
        stars = '★' if '★' in mark else ('☆' if '☆' in mark else '')
        if '◇' in mark and not stars:
            stars = ''
        typ = 'exp' if h2.startswith('〇') else 'term'
        hid = hashlib.md5((typ + zh + en).encode()).hexdigest()[:10]
        cards.append({'id': f'T-{hid}', 'type': typ, 'subject': subj, 'chapter': note or h3, 'front': zh, 'en': en,
                      'back': de, 'compare': cmp_, 'mark': mark, 'star': stars, 'notes': [note] if note else []})
        # 易混配對卡
        for seg in re.split(r'[；;]', cmp_):
            line = next((x for x in seg.split('\n') if ' vs' in x), '')
            if line:
                short = re.sub(r'（[^）]*）|\([^)]*\)', '', line).strip().rstrip('：:').strip()
                short = re.sub(r'\s+', ' ', short)
                if len(short) < 4:
                    continue
                pid = hashlib.md5(('pair' + short).encode()).hexdigest()[:10]
                cards.append({'id': f'P-{pid}', 'type': 'pair', 'subject': subj, 'chapter': note or h3,
                              'front': short + '：差在哪？', 'en': '', 'back': seg.strip(), 'compare': '',
                              'mark': mark, 'star': stars, 'notes': [note] if note else [], 'about': zh})
    # 同一組 vs 只留一張
    seen, out = set(), []
    for c in cards:
        if c['id'] in seen:
            continue
        seen.add(c['id']); out.append(c)
    return out


def parse_formula_cards(path, subject):
    cards, h2, h3, block = [], '', '', []
    note_of_h3 = {}
    def flush():
        if h2.startswith('二') and h3 and block:
            body = clean('\n'.join(block))
            rows = [r for r in block if r.startswith('|')]
            two_col = rows and all(len(r.strip()[1:-1].split('|')) == 2 for r in rows)
            if two_col and len(rows) > 2 and not any(not r.startswith('|') and r.strip() for r in block):
                for r in rows[2:]:
                    a, b = [c.strip() for c in r.strip()[1:-1].split('|')]
                    if not a or re.fullmatch(r'-+', a):
                        continue
                    cid = hashlib.md5((subject + h3 + a).encode()).hexdigest()[:10]
                    cards.append({'id': f'F-{cid}', 'type': 'formula', 'subject': subject, 'chapter': h3,
                                  'front': re.sub(r'\*\*', '', a), 'en': '', 'back': md_cell(b), 'compare': '',
                                  'mark': '', 'star': '★' if '★' in b else ('☆' if '☆' in b else ''), 'notes': []})
            else:
                cid = hashlib.md5((subject + h3).encode()).hexdigest()[:10]
                cards.append({'id': f'F-{cid}', 'type': 'formula', 'subject': subject, 'chapter': h3,
                              'front': f'{h3}：默寫出來', 'en': '', 'back': body, 'compare': '', 'mark': '',
                              'star': '★' if '★' in body else ('☆' if '☆' in body else ''), 'notes': [],
                              'md': True})
    for l in open(path, encoding='utf-8'):
        l = l.rstrip('\n')
        if l.startswith('## '):
            flush(); block = []; h2 = l[3:].strip(); h3 = ''; continue
        if l.startswith('### '):
            flush(); block = []; h3 = l[4:].strip(); continue
        if h2.startswith('二'):
            block.append(l)
    flush()
    return cards


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('roots', nargs='+')
    ap.add_argument('-o', '--out', required=True)
    ap.add_argument('--mine', help='我的答案對照檔（JSON）；有對到的題目只放自己的答案')
    ap.add_argument('--since', help='舊的題庫檔；只輸出新增或內容有改的題目和卡片（追加匯入用）')
    a = ap.parse_args()
    files = find_files(a.roots)
    names = set(note_index(files))
    if TERMS in files:
        names |= {m.group(1).strip() for m in WIKI.finditer(open(files[TERMS], encoding='utf-8').read())
                  if re.match(r'0[1-5]_', m.group(1))}
    names = sorted(names)
    qs, report = [], []
    seen_codes = set()
    for fname, code, subj, kind in SOURCES:
        if fname not in files or code in seen_codes:
            continue
        seen_codes.add(code)
        items = parse_qfile(files[fname], code, subj, kind, names)
        nc = sum(1 for q in items if q['qtype'] == 'choice')
        na = sum(1 for q in items if q['qtype'] == 'choice' and q['answer'])
        ne = sum(1 for q in items if q['qtype'] == 'essay' and q['points'])
        report.append(f'{fname}: {len(items)} 題（選擇 {nc}，有答案 {na}；非選有擬答 {ne}/{len(items)-nc}）')
        qs.extend(items)
    mk = parse_mocks(files)
    if mk:
        report.append(f'輔仁模擬卷: {len(mk)} 題（有擬答 {sum(1 for q in mk if q["points"])}）')
        qs.extend(mk)
    if a.mine:
        apply_mine(qs, files, a.mine, report)
    cards = []
    if TERMS in files:
        cards += parse_terms(files[TERMS])
    for fname, subj in CARDS:
        if fname in files:
            cards += parse_formula_cards(files[fname], subj)
    from collections import Counter
    report.append('卡片：' + str(Counter(c['type'] for c in cards)))
    partial = False
    if a.since:
        old = json.load(open(a.since, encoding='utf-8'))
        sig = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)
        prev = {x['id']: sig(x) for x in old.get('questions', []) + old.get('cards', [])}
        qs = [q for q in qs if prev.get(q['id']) != sig(q)]
        cards = [c for c in cards if prev.get(c['id']) != sig(c)]
        partial = True
        report.append(f'只輸出新增或有改的：{len(qs)} 題、{len(cards)} 張卡')
    data = {'app': 'PSY_TEST', 'format': 2, 'partial': partial, 'version': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
            'questions': qs, 'cards': cards}
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(report))
    print('輸出', a.out, os.path.getsize(a.out) // 1024, 'KB')

if __name__ == '__main__':
    main()
