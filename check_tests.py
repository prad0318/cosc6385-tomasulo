# added by me: runs every test with issue width 1 to 4 (with 1 CDB, and with as many CDBs
# as the issue width) and checks two things automatically:
#   1. the final registers and memory are the same as a simple one-instruction-at-a-time
#      interpreter of the same program (so the answer is right, not just fast)
#   2. the timing table follows the rules: issue and commit in program order, at most W issues
#      and W commits per cycle, at most one EX start per unit per cycle, at most N broadcasts
#      per cycle with N CDBs, at most (# of FUs) EX starts per unit type per cycle, and EX after ISSUE, WB after EX, COMMIT after WB
# usage: python3 check_tests.py
import os, re, subprocess, sys, glob

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(HERE, 'code')
sys.path.insert(0, CODE)


def read_program(path):
    # use the same reader as the simulator so both see the same program
    lines = open(path).read().split('\n')
    import importlib.util
    spec = importlib.util.spec_from_file_location('m', os.path.join(CODE, 'main.py'))
    src = open(os.path.join(CODE, 'main.py')).read()
    # pull out OPCODES + normalize + read_config_row without running the simulator
    start = src.index('OPCODES = {')
    end = src.index('lines = read_instruction(input_file)')
    ns = {'re': re, 'config': {'int': [4, 1, 0, 1], 'fpadd': [3, 4, 0, 1], 'fpmul': [2, 15, 0, 1], 'ldsd': [5, 1, 5, 1]}}
    exec(src[start:end], ns)
    ins, init = [], []
    mode = 'auto'
    for line in lines:
        line = line.strip()
        if line == '' or line[0] == '#':
            continue
        low = line.lower()
        if ns['read_config_row'](line) or 'of rs' in low:
            continue
        if '=' in line:
            if low.startswith('branch offset'):
                mode = line.split('=')[1].strip().lower()
            elif not (low.startswith('issue width') or low.startswith('rob entries') or low.startswith('cdb')):
                init.append(line)
        else:
            n = ns['normalize'](line)
            if n:
                ins.append(n)
    words = mode.startswith('word')
    if mode == 'auto':
        words = True
        for pc, i in enumerate(ins):
            if i.split(' ')[0] in ('Bne', 'Beq'):
                t = pc + 1 + int(i.split(' ')[-1])
                if t < 0 or t > len(ins):
                    words = False
    cfg = ns['config']
    nfu = {'int': cfg['int'][3], 'fpadd': cfg['fpadd'][3], 'fpmul': cfg['fpmul'][3], 'ldsd': 1}
    return ins, init, words, nfu


def reference(ins, init, words):
    R = [0] * 32
    F = [0] * 32
    M = [0] * 256
    for line in init:
        for part in line.split(','):
            part = part.strip()
            if not part:
                continue
            name, val = [x.strip() for x in part.split('=')]
            name = name.upper()
            if name.startswith('MEM'):
                M[int(name[name.index('[') + 1:name.index(']')])] = float(val)
            elif name[0] == 'R':
                R[int(name[1:])] = int(val)
            elif name[0] == 'F':
                F[int(name[1:])] = float(val)
    R[0] = 0

    def get(r):
        return R[int(r[1:])] if r[0] == 'R' else F[int(r[1:])]

    def put(r, v):
        if r == 'R0':
            return
        if r[0] == 'R':
            R[int(r[1:])] = v
        else:
            F[int(r[1:])] = v

    pc, steps = 0, 0
    while pc < len(ins) and steps < 10000:
        p = ins[pc].split(' ')
        op = p[0]
        steps += 1
        nxt = pc + 1
        if op in ('Ld', 'Sd'):
            off = p[2]
            addr = int(off[:off.index('(')]) + R[int(off[off.index('(') + 2:off.index(')')])]
            if op == 'Ld':
                put(p[1], M[addr])
            else:
                M[addr] = get(p[1])
        elif op in ('Bne', 'Beq'):
            a, b = get(p[1]), get(p[2])
            taken = (a != b) if op == 'Bne' else (a == b)
            if taken:
                nxt = int(pc + 1 + (int(p[3]) if words else int(p[3]) / 4))
        else:
            a = get(p[2])
            b = int(p[3]) if op == 'Addi' else get(p[3])
            if op in ('Add', 'Addi', 'Add.d'):
                v = a + b
            elif op in ('Sub', 'Sub.d'):
                v = a - b
            else:
                v = a * b
            put(p[1], v)
        pc = nxt
    return R, F, M, steps


def parse_output(text):
    rows = []
    regs = {}
    mem = {}
    lines = text.split('\n')
    for i, line in enumerate(lines):
        lists = re.findall(r'\[[^\]]*\]', line)
        if len(lists) == 5:
            name = line[:30].strip()
            vals = [eval(x) for x in lists]
            rows.append((name, vals))
        if line.startswith('value:'):
            header = lines[i - 1].split()
            for h, v in zip(header, line.split()[1:]):
                regs[h] = float(v)
    m = text.split('NON-ZERO MEMORY VALUES')[1].split('\n')[2:]
    for line in m:
        if line.strip():
            a, v = line.split()
            mem[int(a)] = float(v)
    return rows, regs, mem


def unit_of(op):
    if op in ('Add', 'Addi', 'Sub', 'Bne', 'Beq'):
        return 'int'
    if op in ('Add.d', 'Sub.d'):
        return 'fpadd'
    if op == 'Mult.d':
        return 'fpmul'
    return 'ldsd'


def check_timing(rows, width, ncdb, nfu):
    errs = []
    issue = [r[1][0][0] for r in rows]
    if issue != sorted(issue):
        errs.append('issue not in program order')
    for c in set(issue):
        if issue.count(c) > width:
            errs.append('more than W issues in cycle %d' % c)
    commits = [r[1][4][0] for r in rows if r[1][4]]
    if commits != sorted(commits):
        errs.append('commit not in program order')
    for c in set(commits):
        if commits.count(c) > width:
            errs.append('more than W commits in cycle %d' % c)
    wbs = [r[1][3][0] for r in rows if r[1][3]]
    for c in set(wbs):
        if wbs.count(c) > ncdb:
            errs.append('more than %d broadcasts in cycle %d' % (ncdb, c))
    starts = {}
    for name, v in rows:
        u = unit_of(name.split(' ')[0])
        if v[1]:
            starts.setdefault((u, v[1][0]), 0)
            starts[(u, v[1][0])] += 1
            if v[1][0] <= v[0][0]:
                errs.append(name + ': EX not after ISSUE')
        if v[3] and v[1] and v[3][0] <= v[1][-1]:
            errs.append(name + ': WB not after EX')
        if v[4] and v[3] and v[4][0] <= v[3][0]:
            errs.append(name + ': COMMIT not after WB')
    for k, n in starts.items():
        if n > nfu[k[0]]:
            errs.append('too many EX starts in %s units in cycle %d' % k)
    return errs


def main():
    tests = sorted(glob.glob(os.path.join(HERE, 'tests', '*.in')), key=lambda f: int(re.search(r'test(\d+)', os.path.basename(f)).group(1)))
    total, bad = 0, 0
    print('%-24s %-6s %-5s %-7s %-6s %s' % ('test', 'width', 'CDBs', 'cycles', 'values', 'timing'))
    for t in tests:
        ins, init, words, nfu = read_program(t)
        R, F, M, steps = reference(ins, init, words)
        for w in (1, 2, 3, 4):
            for ncdb in sorted({1, w}):
                out = subprocess.run([sys.executable, 'main.py', t, str(w), str(ncdb)],
                                     cwd=CODE, capture_output=True, text=True, timeout=60).stdout
                rows, regs, mem = parse_output(out)
                cyc = re.search(r'Total cycles: (\d+)', out).group(1)
                ok_vals = True
                for i in range(32):
                    if regs.get('R%d' % i, 0) != R[i] or regs.get('F%d' % i, 0) != F[i]:
                        ok_vals = False
                for a in range(256):
                    if mem.get(a, 0) != M[a]:
                        ok_vals = False
                if len(rows) != steps:
                    ok_vals = False
                errs = check_timing(rows, w, ncdb, nfu)
                total += 1
                if not ok_vals or errs:
                    bad += 1
                print('%-24s %-6d %-5d %-7s %-6s %s' % (os.path.basename(t)[:-3], w, ncdb, cyc,
                      'ok' if ok_vals else 'WRONG', 'ok' if not errs else '; '.join(errs[:3])))
    print('')
    print('%d runs, %d failed' % (total, bad))


if __name__ == '__main__':
    main()
