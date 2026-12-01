Tomasulo simulator with multi issue (issue width 1 to 4)

Started from the given tomasulo-python code. Files I changed: main.py, issue.py, exe.py, mem.py, wb.py, commit.py, init.py. New files: branch.py, check_tests.py, fuzz_tests.py. Every change is marked in the code with "added by me", "changed by me" or "fixed by me".

How to run:

```
cd code
python3 main.py                                       # runs code.in with issue width 1
python3 main.py ../tests/test6_handout_format.in      # issue width comes from the file
python3 main.py ../tests/test1_independent.in 2       # input file, issue width
python3 main.py ../tests/test1_independent.in 4 4     # input file, issue width, number of CDBs
```

The input file follows the handout: it is case insensitive, commas are optional, and it can have the hardware table, "ROB entries = N", "Issue width = N", register lines like "R1=10, F2=30.1" and memory lines like "Mem[4]=1". Registers and memory start at 0 unless the file sets them. The machine has one CDB by default, like the handout.

Branch offsets: the handout ISA counts the offset in instructions (PC+4+offset<<2), but the given code.in counts bytes (Bne R1 R0 -12 = 3 instructions back). Both work. Words are the default; if a word offset would jump outside the program, the file is using bytes, so bytes are used. "Branch offset = words" or "Branch offset = bytes" in the input file picks one directly.

The "# of FUs" column sets how many units of each type there are (integer adder, FP adder, FP multiplier). The load/store unit keeps one address adder and one memory port.

Run all my tests with widths 1-4 and check them (outputs go in results/):

```
sh run_tests.sh
```

check_tests.py runs every test with widths 1-4, with 1 CDB and with W CDBs (91 runs), and checks the final registers and memory against a simple one-instruction-at-a-time interpreter, plus the timing rules (in-order issue and commit, at most W per cycle, one broadcast per CDB per cycle, at most # of FUs EX starts per unit type per cycle). All 91 runs pass. The summary is in results/check_summary.txt.

Branch unit (code/branch.py): a 1-bit predictor and an 8-entry BTB indexed by the low 3 bits of the branch's word address. Branches are predicted at issue and resolved at the end of EX. On a misprediction found in cycle n, every younger instruction is squashed (ROB, reservation stations, functional units, result queue, CDB, load/store queue), the RAT is recovered from a copy taken when the branch issued, and the right path issues from cycle n+2. Squashed instructions are listed under the timing table, followed by the number of branches and mispredictions.

Random testing:

```
python3 fuzz_tests.py 300 1     # number of random programs, seed
```

It makes random programs (ALU ops, loads and stores to overlapping addresses, forward branches, small loops) on random hardware configurations, runs each at widths 1-4, and checks them the same way as check_tests.py.

Report is report.pdf
