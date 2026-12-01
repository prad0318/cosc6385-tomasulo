# Qing 
# 24th May 2017

''' 
1. calculate valid instructions
    -- for ALU instructions, write results into fu_results, remove that fu entry  
    -- for LD/SD, write address result immediately back to ld_sd_queue
2. fetch instructions into function unit with spare space
    -- remove ALU instructions from rs
    -- don't remove ld/sd instructions
'''
from collections import deque
from init import fu_entry, fu_result, branch_setting
import branch

# function: check rs and return valid instruction index
def check_valid_ins_in_rs(rs):
    index = -1
    if len(rs)!=0:
        for i in range(len(rs)):
            if (rs[i].valid_1st==1)&(rs[i].valid_2nd==1)&(rs[i].busy==1):
                index = i
                break
    return index

# function: check ld_sd_queue and return valid instruction index
def check_valid_ins_in_ldsd(ldsd):
    index = -1
    if len(ldsd)!=0:
        for i in range(len(ldsd)):
            if (ldsd[i].valid==1) & (ldsd[i].ready==0):
                index = i
                break
    return index

# function: add entry into fu 
def add_entry_into_fu(fu, ins_in_rs):
    fu[-1].cycle = 0
    fu[-1].op = ins_in_rs.op
    fu[-1].value1 = ins_in_rs.value_1st
    fu[-1].value2 = ins_in_rs.value_2nd
    fu[-1].dest_tag = ins_in_rs.dest_tag

# function: find ROB entry by tag
def find_ROB_entry(ROB, tag):
    for index in range(len(ROB)):
        if ROB[index].ROB_tag == tag:
            break
    return index

# function: functional units execution 
# changed by me: returns how many instructions started this cycle, and finishes
# every instruction that reaches the last cycle (not only the head of the queue).
# needed when a class has more than one unit ("# of FUs"), since then two
# instructions can start, and finish, in the same cycle
def fu_exe(fu, fu_results, ROB, time_fu, cycle, PC):
    started = 0
    if len(fu)!=0:
        for element in fu:
            element.cycle += 1
        # write starting cycle 
        for element in fu:
            if element.cycle == 1:
                index = find_ROB_entry(ROB, element.dest_tag)
                ROB[index].exe.append(cycle)
                started += 1
        # finish cycle
        done = [element for element in fu if element.cycle == time_fu]
        for element in done:
            finish_one(element, fu_results, ROB, cycle, PC)
            fu.remove(element)
    return started

# the original finish code, moved into its own function
def finish_one(e, fu_results, ROB, cycle, PC):
    index = find_ROB_entry(ROB, e.dest_tag)
    ROB[index].exe.append(cycle)
    # calculation result
    fu_results.append(fu_result())
    fu_results[-1].dest_tag = e.dest_tag
    if (e.op=='Add')|(e.op=='Add.d')|(e.op=='Addi'):
        fu_results[-1].value = e.value1 + e.value2
    elif (e.op=='Sub')|(e.op=='Sub.d'):
        fu_results[-1].value = e.value1 - e.value2
    elif (e.op=='Mult.d'):
        fu_results[-1].value = e.value1 * e.value2
    elif (e.op=='Bne')|(e.op=='Beq'):
        fu_results.pop()
        # changed by me: Beq is taken when equal, Bne when not equal
        if e.op=='Bne':
            taken = (e.value1 != e.value2)
        else:
            taken = (e.value1 == e.value2)
        # changed by me: work out the real next pc from the branch's own pc
        # (fetch has moved on along the predicted path), update the BTB, and if
        # the prediction was wrong ask main.py to squash at the end of this cycle
        pc = ROB[index].PC
        offset = ROB[index].dest_tag
        # offset can be in bytes (given code.in) or words (handout)
        if branch_setting['bytes']:
            target = int(pc + 1 + offset/4)
        else:
            target = int(pc + 1 + offset)
        actual = target if taken else pc + 1
        branch.update(pc, taken, target)
        if actual != ROB[index].pred_next:
            branch.stats['mispredicts'] += 1
            branch.pending.append((ROB[index].ROB_tag, actual))

# function: ld_sd_execution 
def ld_sd_execution(ld_sd_exe, time_ld_sd_exe, ld_sd_queue, ROB, cycle):
    started = False
    if ld_sd_exe.busy == 1:
        # write down starting cycle
        if ld_sd_exe.cycle == 0:            
            for element in ld_sd_queue:
                if element.ld_sd_tag == ld_sd_exe.dest_tag:
                    break
            index = find_ROB_entry(ROB, element.dest_tag)
            ROB[index].exe.append(cycle)
            started = True
            # execute 
            ld_sd_exe.cycle += 1
        # write address back to ld_sd_queue
        if ld_sd_exe.cycle == time_ld_sd_exe:
            address = ld_sd_exe.value1 + ld_sd_exe.value2
            for element in ld_sd_queue:
                if element.ld_sd_tag == ld_sd_exe.dest_tag:
                    element.address = address
                    element.ready = 1
                    break
            # write down finish cycle
            index = find_ROB_entry(ROB, element.dest_tag)
            ROB[index].exe.append(cycle)
            ld_sd_exe.busy = 0
    return started

# function: execution
def exe(fu_int_adder, time_fu_int_adder,
        fu_fp_adder, time_fu_fp_adder,
        fu_fp_multi, time_fu_fp_multi, results_buffer,
        rs_int_adder, rs_fp_adder, rs_fp_multi, 
        ld_sd_exe, time_ld_sd_exe, ld_sd_queue,
        cycle, ROB, PC, num_fu=(1, 1, 1)):
    '''execution in fu and ld_sd address calculation'''
    # changed by me: remember if each unit already started something this cycle.
    # with multi issue two instructions can be ready at once, and the old code
    # could start both on the same (single) unit in one cycle
    ldsd_started = ld_sd_execution(ld_sd_exe, time_ld_sd_exe, ld_sd_queue, ROB, cycle) 
    # functional units 
    int_started = fu_exe(fu_int_adder, results_buffer, ROB, time_fu_int_adder, cycle, PC)
    fpadd_started = fu_exe(fu_fp_adder, results_buffer, ROB, time_fu_fp_adder, cycle, PC)
    fpmul_started = fu_exe(fu_fp_multi, results_buffer, ROB, time_fu_fp_multi, cycle, PC)
    '''fetch instructions from rs and ld_sd_queue'''
    # from ld_sd_queue
    # check valid ins in ld_sd_queue 
    index = check_valid_ins_in_ldsd(ld_sd_queue)
    # put ins into ld_sd_exe (only if the address adder didnt already start one this cycle)
    if (index>=0)&(ld_sd_exe.busy==0)&(ldsd_started==False):
        ld_sd_exe.busy = 1
        ld_sd_exe.cycle = 0
        ld_sd_exe.value1 = ld_sd_queue[index].reg_value
        ld_sd_exe.value2 = ld_sd_queue[index].immediate
        ld_sd_exe.dest_tag = ld_sd_queue[index].ld_sd_tag
        if ROB[find_ROB_entry(ROB, ld_sd_queue[index].dest_tag)].issue[0] < cycle:
            ld_sd_execution(ld_sd_exe, time_ld_sd_exe, ld_sd_queue, ROB, cycle)
    # from rs 
    # changed by me: the integer adder is unpipelined (handout), the FP units are pipelined
    fetch_from_rs(rs_int_adder, fu_int_adder, int_started, results_buffer, ROB, time_fu_int_adder, cycle, PC, num_fu[0], pipelined=False)
    fetch_from_rs(rs_fp_adder, fu_fp_adder, fpadd_started, results_buffer, ROB, time_fu_fp_adder, cycle, PC, num_fu[1])
    fetch_from_rs(rs_fp_multi, fu_fp_multi, fpmul_started, results_buffer, ROB, time_fu_fp_multi, cycle, PC, num_fu[2])

# added by me: same fetch code as before for each rs, just in one function
# and it skips if that unit already started an instruction this cycle
# changed by me: with n units of this type (# of FUs), up to n instructions can be
# taken from the rs in one cycle. with n = 1 this is the same as before
def fetch_from_rs(rs, fu, started, results_buffer, ROB, time_fu, cycle, PC, n_fu=1, pipelined=True):
    free = n_fu - started
    if not pipelined:
        # an unpipelined unit takes a new instruction only when it is empty
        free = min(free, n_fu - len(fu))
    for k in range(free):
        if check_valid_ins_in_rs(rs) < 0:
            break
        fetch_one_from_rs(rs, fu, results_buffer, ROB, time_fu, cycle, PC)

def fetch_one_from_rs(rs, fu, results_buffer, ROB, time_fu, cycle, PC):
    if check_valid_ins_in_rs(rs)>=0:
        index = check_valid_ins_in_rs(rs)
        # added by me: start the OLDEST ready instruction (smallest position in the ROB)
        # instead of whatever is in the lowest rs slot. with multi issue the rs slots get
        # reused out of order so the lowest slot is not always the oldest one
        best = -1
        for i in range(len(rs)):
            if (rs[i].busy==1)&(rs[i].valid_1st==1)&(rs[i].valid_2nd==1):
                pos = find_ROB_entry(ROB, rs[i].dest_tag)
                if best == -1 or pos < best:
                    best = pos
                    index = i
        # check if it's a waiting instruction
        if ROB[find_ROB_entry(ROB, rs[index].dest_tag)].issue[0] < cycle:
            # fixed by me: start it on its own. the old code called fu_exe on the
            # whole pipeline again, so instructions already inside got moved
            # forward twice in one cycle (an fp add took 3 cycles instead of 4)
            temp = deque()
            temp.append(fu_entry())
            add_entry_into_fu(temp, rs[index])
            fu_exe(temp, results_buffer, ROB, time_fu, cycle, PC)
            if len(temp) > 0:
                fu.append(temp[0])
        else:
            fu.append(fu_entry())
            add_entry_into_fu(fu, rs[index])
        # remove ins from rs 
        rs[index].busy = 0
