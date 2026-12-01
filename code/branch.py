# added by me: the branch unit from the handout
# - one bit predictor and an 8 entry BTB, indexed by the low 3 bits of the
#   word address of the branch (its position in the program)
# - prediction at ISSUE, resolution at the end of EX
# - on a misprediction found in cycle n: squash every younger instruction
#   (ROB, reservation stations, functional units, result queue, CDB,
#   load/store queue), recover the RAT, and fetch the right path in n+2
from copy import deepcopy

BTB_SIZE = 8
btb = [{'valid': 0, 'tag': -1, 'target': 0, 'taken': 0} for i in range(BTB_SIZE)]
pending = []          # mispredicted branches found this cycle: (rob_tag, correct_pc)
squashed = []         # (instruction text, issue cycle, squash cycle) for the output
stats = {'branches': 0, 'mispredicts': 0}


def predict(pc):
    # returns (predicted taken?, predicted next pc)
    e = btb[pc % BTB_SIZE]
    if e['valid'] == 1 and e['tag'] == pc and e['taken'] == 1:
        return True, e['target']
    return False, pc + 1   # BTB miss or last time not taken -> fall through


def update(pc, taken, target):
    e = btb[pc % BTB_SIZE]
    e['valid'] = 1
    e['tag'] = pc
    e['taken'] = 1 if taken else 0
    if taken:
        e['target'] = target


def checkpoint(rat_int, rat_fp):
    return deepcopy(rat_int), deepcopy(rat_fp)


def resolved(entry):
    # a branch is resolved once its EX has finished (start and end cycle written)
    return len(entry.exe) >= 2


def squash(ROB, rs_list, fu_list, results_buffer, cdb_list, ld_sd_queue,
           ld_sd_exe, ld_sd_mem, rat_int, rat_fp, reg_int, reg_fp,
           PC, instructions, cycle):
    if len(pending) == 0:
        return
    # if more than one branch mispredicted this cycle, the oldest one wins
    order = {e.ROB_tag: i for i, e in enumerate(ROB)}
    pending.sort(key=lambda p: order.get(p[0], 10**6))
    tag, correct_pc = pending[0]
    del pending[:]
    if tag not in order:
        return
    pos = order[tag]
    branch = ROB[pos]
    gone = set()
    # 3. clear ROB entries after the branch (from the tail)
    while len(ROB) > pos + 1:
        e = ROB.pop()
        gone.add(e.ROB_tag)
        squashed.insert(0, (instructions[e.PC], e.issue[0], cycle))
    # 2. clear reservation stations (and their wait-for tags) of wrong path instructions
    for rs in rs_list:
        for r in rs:
            if r.busy == 1 and r.dest_tag in gone:
                r.busy = 0
                r.tag_1st = None
                r.tag_2nd = None
    # functional units, result queue and CDB
    for fu in fu_list:
        for f in [f for f in fu if f.dest_tag in gone]:
            fu.remove(f)
    for r in [r for r in results_buffer if r.dest_tag in gone]:
        results_buffer.remove(r)
    for bus in cdb_list:
        if bus.valid == 1 and bus.dest_tag in gone:
            bus.valid = 0
    # load/store queue, address adder, memory port (a wrong path load can be using it;
    # a wrong path store never is, because stores only go to memory at commit)
    removed_ldsd = [q for q in ld_sd_queue if q.dest_tag in gone]
    removed_tags = set(q.ld_sd_tag for q in removed_ldsd)
    for q in removed_ldsd:
        ld_sd_queue.remove(q)
    if ld_sd_exe.busy == 1 and ld_sd_exe.dest_tag in removed_tags:
        ld_sd_exe.busy = 0
    # only a load is stopped: a store in the memory port has already committed and its
    # ROB tag may now belong to a wrong path instruction, so it must finish its write
    if ld_sd_mem.busy == 1 and ld_sd_mem.op == 'Ld' and ld_sd_mem.dest_tag in gone:
        ld_sd_mem.busy = 0
    # 1. recover the RAT from the checkpoint taken when the branch issued.
    # a tag in the checkpoint may belong to an instruction that broadcast since
    # then (take its value) or already committed (take the architectural register)
    ck_int, ck_fp = branch.checkpoint
    live = {e.ROB_tag: e for e in ROB}
    for rat, ck, regs in ((rat_int, ck_int, reg_int), (rat_fp, ck_fp, reg_fp)):
        for i in range(len(rat)):
            v = ck[i]
            if type(v) == str:
                if v in live:
                    if len(live[v].cdb) != 0:
                        v = live[v].value
                else:
                    v = regs[i]
            rat[i] = v
    rat_int[0] = 0
    # fetch from the right path; no issue in n+1, so the first right instruction issues in n+2
    PC.PC = correct_pc
    PC.valid = 1
    PC.resume = cycle + 2
