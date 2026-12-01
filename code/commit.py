from init import commit_slots
# Qing 
# 29th may 2017
'''
1. commit ROB_buffer
2. fetch header into ROB_buffer
'''

# function: print ROB entry 
def print_ROB(entry, instructions):
    item = instructions[entry.PC].ljust(30)
    item += str(entry.issue).ljust(15) 
    item += str(entry.exe).ljust(15) 
    item += str(entry.mem).ljust(15)
    item += str(entry.cdb).ljust(15)
    item += str(entry.commit)
    print(item)
# function: modify architectual reg
def modify_arch_reg(entry, reg_int, reg_fp):
    if entry.dest_tag == 'R0':   # added by me: R0 stays 0
        return
    if entry.dest_tag[0] == 'F':
        reg_fp[int(entry.dest_tag[1:])] = entry.value
    elif entry.dest_tag[0] == 'R':
        reg_int[int(entry.dest_tag[1:])] = entry.value
    else:
        pass

# function: commit
# changed by me: commit up to issue_width instructions per cycle, in order.
# a resolved branch and a store that already started its memory write leave
# the ROB without using a slot (the store used its slot when it started).
def commit(ROB, reg_int, reg_fp, cycle, instructions, issue_width=1):
    used = commit_slots['used']
    while len(ROB) > 0:
        head = ROB[0]
        op = instructions[head.PC].split(' ')[0]
        if op in ('Bne', 'Beq'):
            if len(head.exe) >= 2:   # only after the branch is resolved (end of EX)
                print_ROB(ROB.popleft(), instructions)
                continue
            break
        if op == 'Sd':
            if len(head.commit) != 0:   # store already committed (writing memory)
                print_ROB(ROB.popleft(), instructions)
                continue
            break
        if len(head.cdb) != 0 and used.get(cycle+1, 0) < issue_width:
            head.commit.append(cycle+1)
            used[cycle+1] = used.get(cycle+1, 0) + 1
            entry = ROB.popleft()
            modify_arch_reg(entry, reg_int, reg_fp)
            print_ROB(entry, instructions)
            continue
        break

# original single commit (not used anymore, kept for reference)
def commit_one(ROB, reg_int, reg_fp, cycle, instructions):
    if len(ROB)>0:
        if instructions[ROB[0].PC].split(' ')[0] in ('Bne', 'Beq'):
            if len(ROB[0].exe)>=2:
                entry = ROB.popleft()
                print_ROB(entry, instructions)
        if (len(ROB)>0) and (instructions[ROB[0].PC].split(' ')[0] not in ('Bne', 'Beq')):
            if len(ROB[0].cdb)!=0: # broadcasted instructions
                ROB[0].commit.append(cycle+1)
                entry = ROB.popleft()
                modify_arch_reg(entry, reg_int, reg_fp)
                print_ROB(entry, instructions)
            elif len(ROB[0].commit)!=0: # Sd
                entry = ROB.popleft()
                print_ROB(entry, instructions)
                if len(ROB)>0:
                    if len(ROB[0].cdb)!=0: # broadcasted instructions
                        ROB[0].commit.append(cycle+1)
                        entry = ROB.popleft()
                        modify_arch_reg(entry, reg_int, reg_fp)
                        print_ROB(entry, instructions)
            else:
                pass
