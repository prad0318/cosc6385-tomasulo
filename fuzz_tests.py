# added by me: random testing. makes random programs (ALU ops, loads and stores to
# overlapping addresses, forward branches and small counted loops) on random hardware
# configurations, runs each one at issue widths 1 to 4, and checks the final registers
# and memory against the reference interpreter and the timing rules in check_tests.py.
# usage: python3 fuzz_tests.py [number_of_programs] [seed]
import os, random, subprocess, sys, tempfile
import check_tests as ct

HERE = os.path.dirname(os.path.abspath(__file__))


def make_program(rnd):
    lines = []
    n_rs = lambda: rnd.randint(1, 4)
    lines.append('Integer adder %d %d %d' % (n_rs(), rnd.choice([1, 1, 2]), rnd.choice([1, 1, 2])))
    lines.append('FP adder %d %d %d' % (n_rs(), rnd.randint(2, 4), rnd.choice([1, 2])))
    lines.append('FP multiplier %d %d %d' % (n_rs(), rnd.randint(3, 10), rnd.choice([1, 2])))
    lines.append('Load/store unit %d 1 %d 1' % (rnd.randint(1, 4), rnd.randint(2, 5)))
    lines.append('ROB entries = %d' % rnd.choice([4, 6, 8, 16, 64]))
    lines.append('R1=%d, R2=%d, R3=%d, F1=1.5, F2=2.0, F3=0.5' % (rnd.randint(0, 3), rnd.randint(0, 3), rnd.randint(0, 3)))
    lines.append('Mem[0]=1.0, Mem[4]=2.0, Mem[8]=3.0, Mem[12]=4.0')
    body = []
    n = rnd.randint(5, 16)
    i = 0
    while i < n:
        k = rnd.random()
        r = lambda: 'R%d' % rnd.randint(1, 5)
        f = lambda: 'F%d' % rnd.randint(1, 6)
        if k < 0.15:
            body.append('Ld %s %d(R0)' % (f(), 4 * rnd.randint(0, 4)))
        elif k < 0.25:
            body.append('Sd %s %d(R0)' % (f(), 4 * rnd.randint(0, 4)))
        elif k < 0.45:
            body.append('%s %s %s %s' % (rnd.choice(['Add.d', 'Sub.d', 'Mult.d']), f(), f(), f()))
        elif k < 0.65:
            body.append('%s %s %s %s' % (rnd.choice(['Add', 'Sub']), r(), r(), r()))
        elif k < 0.8:
            body.append('Addi %s %s %d' % (r(), r(), rnd.randint(-3, 3)))
        elif k < 0.9 and n - i > 3:
            # forward branch over 1 or 2 instructions
            body.append('%s %s %s %d' % (rnd.choice(['Beq', 'Bne']), r(), r(), rnd.randint(1, 2)))
        else:
            # small counted loop: R6 counts from 0 up to 2 or 3
            cnt = rnd.randint(2, 3)
            body.append('Addi R6 R0 0')
            body.append('Addi R7 R0 %d' % cnt)
            inner = ['Add.d F%d F%d F1' % (rnd.randint(1, 6), rnd.randint(1, 6)),
                     'Addi R%d R%d 1' % (rnd.randint(1, 5), rnd.randint(1, 5))]
            body += inner
            body.append('Addi R6 R6 1')
            body.append('Bne R6 R7 -%d' % (len(inner) + 2))
            i += 4
        i += 1
    lines.append('Branch offset = words')
    return '\n'.join(lines + body) + '\n'


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rnd = random.Random(seed)
    fails = 0
    runs = 0
    tmpdir = tempfile.mkdtemp()
    for p in range(count):
        path = os.path.join(tmpdir, 'fuzz%d.in' % p)
        open(path, 'w').write(make_program(rnd))
        ins, init, words, nfu = ct.read_program(path)
        R, F, M, steps = ct.reference(ins, init, words)
        if steps >= 10000:
            continue
        for w in (1, 2, 3, 4):
            out = subprocess.run([sys.executable, 'main.py', path, str(w)], cwd=ct.CODE,
                                 capture_output=True, text=True, timeout=60).stdout
            runs += 1
            try:
                rows, regs, mem = ct.parse_output(out)
                ok = all(regs.get('R%d' % i, 0) == R[i] and regs.get('F%d' % i, 0) == F[i] for i in range(32))
                ok = ok and all(mem.get(a, 0) == M[a] for a in range(256)) and len(rows) == steps
                errs = ct.check_timing(rows, w, 1, nfu)
            except Exception as e:
                ok, errs = False, [repr(e)]
            if not ok or errs:
                fails += 1
                print('FAIL', path, 'width', w, 'values ok' if ok else 'WRONG VALUES', errs[:2])
    print('%d random programs, %d runs, %d failed' % (count, runs, fails))


if __name__ == '__main__':
    main()
