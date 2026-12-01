# Qing 
# 21st May 2017 

import sys
import re
from copy import deepcopy
from collections import deque, namedtuple
from init import commit_slots, branch_setting, read_instruction, build_rs, ld_sd_entry, ld_sd_exe, ld_sd_mem, cdb, ROB_entry, PC
from print_status import ps, pss
import branch
from issue import issue, check_rs_space
from exe import exe 
from mem import mem
from wb import wb 
from commit import commit
'''initialize'''
# added by me: input file and issue width
# usage: python main.py [input_file] [issue_width] [number_of_cdbs]
# the input file can have the hardware table, "ROB entries = 64", "Issue width = 2",
# init lines like "R1=12, R2=32, F20=3.0" and "Mem[4]=3.0, Mem[8]=2.0",
# and the instructions. upper/lower case and commas are both fine.
input_file = 'code.in'
if len(sys.argv) > 1:
    input_file = sys.argv[1]
issue_width = 1
num_cdb = 1   # the assignment machine has one CDB
size_ROB = 64
# default hardware (same as the original code), can be changed by the table in the input file
config = {'int':  [4, 1, 0, 1],   # [# of rs, cycles in EX, cycles in MEM, # of FUs]
          'fpadd': [3, 4, 0, 1],
          'fpmul': [2, 15, 0, 1],
          'ldsd': [5, 1, 5, 1]}

# added by me: canonical names for every opcode, so "add.d", "ADD.D" and "Add.d" all work
OPCODES = {'add': 'Add', 'addi': 'Addi', 'sub': 'Sub',
           'add.d': 'Add.d', 'sub.d': 'Sub.d', 'mult.d': 'Mult.d', 'mul.d': 'Mult.d',
           'ld': 'Ld', 'l.d': 'Ld', 'sd': 'Sd', 's.d': 'Sd',
           'bne': 'Bne', 'beq': 'Beq'}

# added by me: turn one instruction line into the exact format the rest of the code expects
# example: "ld f4, 2(r10)" -> "Ld F4 2(R10)"
def normalize(line):
    line = line.split('#')[0].split('//')[0].split(';')[0]
    parts = line.replace(',', ' ').split()
    if len(parts) == 0:
        return None
    op = parts[0].lower()
    if op not in OPCODES:
        return None
    out = [OPCODES[op]]
    for part in parts[1:]:
        out.append(part.upper())
    return ' '.join(out)

# added by me: read one row of the hardware table, e.g. "FP adder  3  4   1"
def read_config_row(line):
    low = line.lower()
    if low.startswith('integer adder'):
        key = 'int'
    elif low.startswith('fp adder'):
        key = 'fpadd'
    elif low.startswith('fp multiplier'):
        key = 'fpmul'
    elif low.startswith('load/store') or low.startswith('load store'):
        key = 'ldsd'
    else:
        return False
    nums = [int(x) for x in re.findall(r'\d+', line)]
    if len(nums) >= 2:
        config[key][0] = nums[0]
        config[key][1] = nums[1]
    if key == 'ldsd' and len(nums) >= 3:
        config[key][2] = nums[2]
    # added by me: # of FUs (the last column)
    if key != 'ldsd' and len(nums) >= 3:
        config[key][3] = nums[2]
    return True

branch_mode = 'auto'
lines = read_instruction(input_file)
instructions = []
init_lines = []
for line in lines:
    line = line.strip()
    if line == '' or line[0] == '#':
        continue
    low = line.lower()
    if read_config_row(line):
        continue
    if low.startswith('#') or low.startswith('cycles') or 'of rs' in low:
        continue   # table header
    if '=' in line:
        if low.startswith('issue width'):
            issue_width = int(line.split('=')[1])
        elif low.startswith('rob entries'):
            size_ROB = int(line.split('=')[1])
        elif low.startswith('cdb'):
            num_cdb = int(line.split('=')[1])
        elif low.startswith('branch offset'):
            branch_mode = line.split('=')[1].strip().lower()
        else:
            init_lines.append(line)
    else:
        ins = normalize(line)
        if ins is None:
            # fixed by me: before, a line the simulator did not understand was silently
            # skipped and nothing ran. now it says so.
            print('WARNING: could not read this line, skipped: ' + line)
        else:
            instructions.append(ins)
if len(sys.argv) > 2:
    issue_width = int(sys.argv[2])   # command line wins
if len(sys.argv) > 3:
    num_cdb = int(sys.argv[3])
if issue_width < 1:
    issue_width = 1
if issue_width > 4:
    issue_width = 4
# added by me: pick how branch offsets are counted (see init.py)
if branch_mode.startswith('word'):
    branch_setting['bytes'] = False
elif branch_mode.startswith('byte'):
    branch_setting['bytes'] = True
else:
    # words like the handout ISA, unless that would jump outside the program
    # (that only happens with byte offsets, like the -12 in the given code.in)
    branch_setting['bytes'] = False
    for pc, ins in enumerate(instructions):
        if ins.split(' ')[0] in ('Bne', 'Beq'):
            target = pc + 1 + int(ins.split(' ')[-1])
            if target < 0 or target > len(instructions):
                branch_setting['bytes'] = True
if num_cdb < 1:
    num_cdb = 1
if num_cdb > 4:
    num_cdb = 4

'''initialize regs, RAT, memory''' 
reg_int = []
for i in range(32):
    reg_int.extend([0])
reg_fp = []
for i in range(32):
    reg_fp.extend([0])
memory = []
for i in range(256):
    memory.extend([0])
# changed by me: the handout says registers start at zero unless the input file sets them,
# so there are no hidden default values anymore (code.in now has its init lines in the file)
if True:
    # read the init values from the input file, everything else stays 0
    for line in init_lines:
        for part in line.split(','):
            part = part.strip()
            if part == '':
                continue
            name = part.split('=')[0].strip().upper()
            value = part.split('=')[1].strip()
            if name.startswith('MEM'):
                addr = int(name[name.index('[')+1:name.index(']')])
                memory[addr] = float(value)
            elif name[0] == 'R':
                reg_int[int(name[1:])] = int(value)
            elif name[0] == 'F':
                reg_fp[int(name[1:])] = float(value)
reg_int[0] = 0   # R0 is always 0
rat_int = deepcopy(reg_int)
rat_fp = deepcopy(reg_fp)
'''intialize reservation stations'''
# 2 integer adder rs 
size_rs_int_adder = config['int'][0]
rs_int_adder = build_rs(size_rs_int_adder)
# 3 fp adder rs
size_rs_fp_adder = config['fpadd'][0]
rs_fp_adder = build_rs(size_rs_fp_adder)
# 2 fp multiplier rs
size_rs_fp_multi = config['fpmul'][0]
rs_fp_multi = build_rs(size_rs_fp_multi)
'''initilize function unit'''
# 1 cycle in int adder 
fu_int_adder = deque()
time_fu_int_adder = config['int'][1]
# 3 cycles in fp adder 
fu_fp_adder = deque()
time_fu_fp_adder = config['fpadd'][1]
# 20 cycles in fp multiplier
fu_fp_multi = deque()
time_fu_fp_multi = config['fpmul'][1]
'''initialize load/store queue'''
ld_sd_queue = deque()
size_ld_sd_queue = config['ldsd'][0]
ld_sd_exe = ld_sd_exe()
ld_sd_exe.busy = 0
time_ld_sd_exe = config['ldsd'][1]
ld_sd_mem = ld_sd_mem()
ld_sd_mem.busy = 0
time_ld_sd_mem = config['ldsd'][2]
'''initialize ROB'''
ROB = deque()
'''initialize CDB'''
results_buffer = deque()
# changed by me: list of cdbs. default is 1 like the assignment machine,
# more can be given to see how much the single cdb limits a wide machine
cdb_list = []
for i in range(4):
    temp = cdb()
    temp.valid = 0
    cdb_list.append(temp)
"""issue first instruction"""
# instruction pointer 
PC = PC()
PC.PC = 0
PC.valid = 1 
commit_slots['width'] = issue_width
PC.resume = 0   # added by me: no issue before this cycle (after a misprediction)
cycle = 1

print('Input file: ' + input_file + '   Issue width: ' + str(issue_width) + '   CDBs: ' + str(num_cdb))
print('')
# print title 
item = ''.ljust(30)
item += 'ISSUE'.ljust(15)
item += 'EXE'.ljust(15)
item += 'MEM'.ljust(15)
item += 'WB'.ljust(15)
item += 'COMMIT'.ljust(15)
print (item)

# main
# fixed by me: also keep going while a store is still writing to memory,
# otherwise the last store can get lost when the ROB empties first
while ((len(ROB)>0)|(cycle==1)|(ld_sd_mem.busy==1)|(len(ld_sd_queue)>0)|(PC.PC<len(instructions))) and cycle < 5000:
    
    '''ISSUE stage'''
    if (PC.PC<len(instructions))&(PC.valid==1):
        issue(cycle, PC, instructions, ROB, size_ROB, 
                rs_int_adder, 
                rs_fp_adder, 
                rs_fp_multi, 
                ld_sd_queue, size_ld_sd_queue, 
                rat_int, rat_fp, issue_width)

    '''EXE stage'''
    exe(fu_int_adder, time_fu_int_adder, 
        fu_fp_adder, time_fu_fp_adder, 
        fu_fp_multi, time_fu_fp_multi, results_buffer,  
        rs_int_adder, rs_fp_adder, rs_fp_multi, 
        ld_sd_exe, time_ld_sd_exe, ld_sd_queue,
        cycle, ROB, PC, (config['int'][3], config['fpadd'][3], config['fpmul'][3]))
    # added by me: a branch found a misprediction in EX this cycle -> squash the wrong path
    branch.squash(ROB, [rs_int_adder, rs_fp_adder, rs_fp_multi],
                  [fu_int_adder, fu_fp_adder, fu_fp_multi], results_buffer, cdb_list,
                  ld_sd_queue, ld_sd_exe, ld_sd_mem, rat_int, rat_fp, reg_int, reg_fp,
                  PC, instructions, cycle)

    '''MEM stage'''
    mem(ld_sd_queue, ld_sd_mem, time_ld_sd_mem, results_buffer,
        memory, ROB, cycle)

    '''CDB stage'''
    wb(cdb_list, rat_int, rat_fp, 
        rs_int_adder, rs_fp_adder, rs_fp_multi,
        ld_sd_queue, ROB, cycle,
        results_buffer, num_cdb) 
    
    '''COMMIT stage'''
    commit(ROB, reg_int, reg_fp, cycle, instructions, issue_width)
    
    # cycle number 
    cycle +=1

# added by me: print total cycles, registers and non zero memory like the handout asks
# added by me: wrong path instructions that were squashed, and branch counts
if len(branch.squashed) > 0:
    print('')
    print('SQUASHED (wrong path): issued in cycle, squashed in cycle')
    for name, iss, sq in sorted(branch.squashed, key=lambda x: (x[2], x[1])):
        print('  ' + name.ljust(28) + 'issue ' + str(iss).ljust(6) + 'squashed ' + str(sq))
print('')
print('Branches: ' + str(branch.stats['branches']) + '   Mispredicted: ' + str(branch.stats['mispredicts']))
print('Total cycles: ' + str(cycle))
print('')
print('REGISTER VALUES')
line1 = '        '
line2 = 'value:  '
for i in range(32):
    if reg_int[i] != 0 or i < 8:
        line1 += ('R'+str(i)).ljust(8)
        line2 += str(reg_int[i]).ljust(8)
print(line1)
print(line2)
line1 = '        '
line2 = 'value:  '
for i in range(32):
    if reg_fp[i] != 0 or i < 8:
        line1 += ('F'+str(i)).ljust(8)
        line2 += str(reg_fp[i]).ljust(8)
print(line1)
print(line2)
print('')
print('NON-ZERO MEMORY VALUES')
print('Addresses     Values')
for i in range(len(memory)):
    if memory[i] != 0:
        print(str(i).ljust(14) + str(memory[i]))
