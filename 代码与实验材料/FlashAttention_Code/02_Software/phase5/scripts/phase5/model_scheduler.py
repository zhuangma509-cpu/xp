#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight discrete-event/time-stepped scheduler for Phase 5 (non-RTL model)."""
import math

READ_WORDS = 256
WRITE_WORDS = 64
READ_SEGMENTS = 10
WRITE_RUNS_TOTAL = 8


def array_block_service(kind, s):
    """Calibrated at s=8 from trace: QK 54, PV 30 (wavefront + row export)."""
    k = 32 if kind == 'QK' else 8
    if s == 4:
        # 8x8 output block split into four 4x4 subblocks
        wave = k + 4 + 4 - 2
        return 4 * (wave + 4)
    if s in (8, 16):
        # s=8 full active; s=16 fixed-block mapping activates one 8x8 region
        wave = k + 8 + 8 - 2
        return wave + 8
    raise ValueError(s)


def task_lens(s):
    qk_arr = array_block_service('QK', s)
    pv_arr = array_block_service('PV', s)
    return {
        'qk_len': qk_arr + 5,
        'sm_len': 17,
        'pv_lens': [pv_arr + 5, pv_arr + 2, pv_arr + 2, pv_arr + 5],
    }


def simulate_constrained(s=8, M=8, prefetch=1, cross=1, cycle_limit=30000, record=True):
    L = task_lens(s)
    qk_len, sm_len, pv_lens = L['qk_len'], L['sm_len'], L['pv_lens']
    read_beats = math.ceil(READ_WORDS / M)
    write_beats = math.ceil(WRITE_WORDS / M)

    events = []

    def ev(group, name, start=None, end=None, resource='', depends='', notes=''):
        if record:
            events.append({
                'group': group, 'event': name, 'start_cycle': start, 'end_cycle': end,
                'duration': (end - start + 1) if (start is not None and end is not None) else None,
                'resource': resource, 'depends_on': depends, 'notes': notes,
            })

    reqs = []
    def add_read(name, group, idx, ready):
        reqs.append({
            'name': name, 'group': group, 'idx': idx, 'ready': ready,
            'beats': read_beats, 'start': None, 'end': None, 'remaining': None,
        })

    # initial group-0 requests: dispatch first read at cycle 6
    add_read('Q_g0', 0, 0, 6)
    add_read('K_g0_0', 0, 1, 6)

    load_done = {}
    active_read = None
    read_cooldown = 0
    write_jobs = []
    active_write = None

    def add_write_runs(group, pv_end):
        for k in range(4):
            write_jobs.append({
                'name': f'W_g{group}_r{k}', 'group': group, 'k': k,
                'ready': pv_end + 15 + 16 * k, 'beats': write_beats,
                'start': None, 'end': None, 'remaining': None,
            })

    groups = []
    for g in range(2):
        groups.append({
            'allowed': 1 if g == 0 else None,
            'phase': 'WAIT_QK0', 'phase_end': None,
            'qk0_start': None, 'qk0_end': None,
            'sm0_start': None, 'sm0_end': None,
            'pv0_start': None, 'pv0_end': None,
            'p_v0_req': False, 'p_k1_req': False, 'p_v1_req': False,
            'qk1_start': None, 'qk1_end': None,
            'sm1_start': None, 'sm1_end': None,
            'pv1_start': None, 'pv1_end': None,
            'writes_expected': 0, 'done': False, 'boundary': None,
        })

    final_T = None
    request_events = []  # record trigger metadata maybe
    pv0_prep_waits = []

    for t in range(1, cycle_limit + 1):
        # ---------------- bus write / read step ----------------
        write_consumed = False
        if active_write is not None:
            active_write['remaining'] -= 1
            write_consumed = True
            if active_write['remaining'] == 0:
                w = active_write
                w['end'] = t
                active_write = None
        else:
            ready_w = [w for w in write_jobs if w['start'] is None and w['ready'] <= t]
            if ready_w:
                w = sorted(ready_w, key=lambda z: (z['ready'], z['group'], z['k']))[0]
                w['start'] = t
                w['remaining'] = w['beats'] - 1
                write_consumed = True
                ev(w['group'], f"write_run_{w['k']}", t, None, 'bus_write', 'backend_out_normalized',
                   f"words={WRITE_WORDS};beats={write_beats};ready={w['ready']}")
                if w['remaining'] == 0:
                    w['end'] = t
                else:
                    active_write = w

        if not write_consumed:
            if active_read is not None:
                active_read['remaining'] -= 1
                if active_read['remaining'] == 0:
                    r = active_read
                    r['end'] = t
                    load_done[r['name']] = t
                    active_read = None
                    read_cooldown = t + 2
                    ev(r['group'], f"read_{r['name']}", r['start'], r['end'], 'bus_read',
                       '', f"words={READ_WORDS};beats={read_beats}")
            else:
                ready_r = [r for r in reqs if r['start'] is None and r['ready'] <= t]
                if ready_r and t >= read_cooldown:
                    r = min(ready_r, key=lambda z: z['idx'])
                    r['start'] = t
                    r['remaining'] = r['beats'] - 1
                    active_read = r
                    if r['remaining'] == 0:
                        r['end'] = t
                        load_done[r['name']] = t
                        active_read = None
                        read_cooldown = t + 2
                        ev(r['group'], f"read_{r['name']}", r['start'], r['end'], 'bus_read',
                           '', f"words={READ_WORDS};beats={read_beats}")

        # ---------------- group compute engines ----------------
        # process group 0 and group 1; group1 allowed set later
        for g, st in enumerate(groups):
            if st['done']:
                continue
            if st['phase'] == 'WAIT_QK0':
                if st['allowed'] is None:
                    continue
                nameQ, nameK = f'Q_g{g}', f'K_g{g}_0'
                if nameQ in load_done and nameK in load_done:
                    start = max(st['allowed'], load_done[nameQ] + 2, load_done[nameK] + 2)
                    if t >= start:
                        st['qk0_start'] = t
                        st['qk0_end'] = t + qk_len - 1
                        st['phase'] = 'QK0'
                        st['phase_end'] = st['qk0_end']
                        ev(g, 'QK0', t, st['qk0_end'], 'array_QK', f"{nameQ},{nameK}",
                           f"block_mac=2048;frame_qk_mac=8192;array_service={array_block_service('QK', s)};window_overhead=5")
                        if prefetch:
                            add_read(f'V_g{g}_0', g, 2 if g == 0 else 7, t + 2)
                            request_events.append((g, 'request_V0_prefetch', t, t + 2))
            elif st['phase'] == 'QK0':
                if t > st['phase_end']:
                    # QK0 finished at phase_end
                    if not prefetch:
                        add_read(f'V_g{g}_0', g, 2 if g == 0 else 7, st['qk0_end'] + 2)
                        request_events.append((g, 'request_V0_late', st['qk0_end'], st['qk0_end'] + 2))
                    st['sm0_start'] = st['qk0_end'] + 1
                    st['sm0_end'] = st['sm0_start'] + sm_len - 1
                    st['phase'] = 'SM0'
                    st['phase_end'] = st['sm0_end']
                    ev(g, 'SM0', st['sm0_start'], st['sm0_end'], 'softmax', 'QK0',
                       f"service={sm_len};contains_exp_alpha_p_batches")
            elif st['phase'] == 'SM0':
                if t > st['phase_end']:
                    st['pv0_start'] = st['sm0_end'] + 1
                    st['phase'] = 'PV0_WAIT'
                    st['phase_end'] = st['pv0_start']
                    ev(g, 'PV0_prepare_start', st['pv0_start'], st['pv0_start'], 'backend_prepare', 'SM0',
                       'state14_start_triggers_K1_prefetch')
                    if prefetch:
                        add_read(f'K_g{g}_1', g, 3 if g == 0 else 8, st['pv0_start'] + 5)
                        request_events.append((g, 'request_K1_prefetch', st['pv0_start'], st['pv0_start'] + 5))
            elif st['phase'] == 'PV0_WAIT':
                nameV = f'V_g{g}_0'
                if nameV in load_done:
                    vdone = load_done[nameV]
                    f0_end = max(st['pv0_start'], vdone) + (pv_lens[0] - 1)
                    if vdone > st['pv0_start']:
                        pv0_prep_waits.append((g, vdone - st['pv0_start']))
                    pv0_end = f0_end + sum(pv_lens[1:])
                    st['pv0_end'] = pv0_end
                    st['phase'] = 'PV0'
                    st['phase_end'] = pv0_end
                    ev(g, 'PV0', st['pv0_start'], pv0_end, 'array_PV', 'SM0,V_g0',
                       f"block_mac=2048;per_feature_mac=512;frame_pv_mac=8192;array_service_per_feature={array_block_service('PV', s)};pv_prepare_start={st['pv0_start']};effective_compute_start={max(st['pv0_start'], vdone)};v_done={vdone};f0_end={f0_end}")
            elif st['phase'] == 'PV0':
                if t > st['phase_end']:
                    if not prefetch:
                        add_read(f'K_g{g}_1', g, 3 if g == 0 else 8, st['pv0_end'] + 2)
                        request_events.append((g, 'request_K1_late', st['pv0_end'], st['pv0_end'] + 2))
                    st['phase'] = 'WAIT_QK1'
                    st['phase_end'] = None
            elif st['phase'] == 'WAIT_QK1':
                nameK = f'K_g{g}_1'
                if nameK in load_done:
                    start = max(st['pv0_end'] + 2, load_done[nameK] + 2)
                    if t >= start:
                        st['qk1_start'] = t
                        st['qk1_end'] = t + qk_len - 1
                        st['phase'] = 'QK1'
                        st['phase_end'] = st['qk1_end']
                        ev(g, 'QK1', t, st['qk1_end'], 'array_QK', f"K_g{g}_1",
                           f"block_mac=2048;frame_qk_mac=8192;array_service={array_block_service('QK', s)}")
                        if prefetch:
                            add_read(f'V_g{g}_1', g, 4 if g == 0 else 9, t + 2)
                            request_events.append((g, 'request_V1_prefetch', t, t + 2))
            elif st['phase'] == 'QK1':
                if t > st['phase_end']:
                    if not prefetch:
                        add_read(f'V_g{g}_1', g, 4 if g == 0 else 9, st['qk1_end'] + 2)
                        request_events.append((g, 'request_V1_late', st['qk1_end'], st['qk1_end'] + 2))
                    if g == 0 and cross:
                        add_read('Q_g1', 1, 5, st['qk1_end'] + 3)
                        add_read('K_g1_0', 1, 6, st['qk1_end'] + 3)
                        request_events.append((0, 'request_cross_Q1_K0', st['qk1_end'], st['qk1_end'] + 3))
                    st['sm1_start'] = st['qk1_end'] + 1
                    st['sm1_end'] = st['sm1_start'] + sm_len - 1
                    st['phase'] = 'SM1'
                    st['phase_end'] = st['sm1_end']
                    ev(g, 'SM1', st['sm1_start'], st['sm1_end'], 'softmax', 'QK1', f"service={sm_len}")
            elif st['phase'] == 'SM1':
                if t > st['phase_end']:
                    st['pv1_start'] = st['sm1_end'] + 1
                    st['phase'] = 'PV1_WAIT'
                    st['phase_end'] = st['pv1_start']
            elif st['phase'] == 'PV1_WAIT':
                nameV = f'V_g{g}_1'
                if nameV in load_done:
                    vdone = load_done[nameV]
                    f0_end = max(st['pv1_start'], vdone) + (pv_lens[0] - 1)
                    if vdone > st['pv1_start']:
                        pv0_prep_waits.append((g, vdone - st['pv1_start']))
                    pv1_end = f0_end + sum(pv_lens[1:])
                    st['pv1_end'] = pv1_end
                    st['phase'] = 'PV1'
                    st['phase_end'] = pv1_end
                    ev(g, 'PV1', st['pv1_start'], pv1_end, 'array_PV', 'SM1,V_g1',
                       f"block_mac=2048;per_feature_mac=512;frame_pv_mac=8192;array_service_per_feature={array_block_service('PV', s)};pv_prepare_start={st['pv1_start']};effective_compute_start={max(st['pv1_start'], vdone)};v_done={vdone};f0_end={f0_end}")
                    add_write_runs(g, pv1_end)
                    st['writes_expected'] = 4
            elif st['phase'] == 'PV1':
                if t > st['phase_end']:
                    st['phase'] = 'WAIT_WRITE'
                    st['phase_end'] = None
            elif st['phase'] == 'WAIT_WRITE':
                jobs = [w for w in write_jobs if w['group'] == g]
                if len(jobs) == 4 and all(w['end'] is not None for w in jobs):
                    last_w_end = max(w['end'] for w in jobs)
                    boundary = max(st['pv1_end'] + 72, last_w_end + 2)
                    if t >= boundary:
                        st['boundary'] = boundary
                        ev(g, 'group_boundary', boundary, boundary, 'group_barrier', 'PV1,writes',
                           f"pv1_end={st['pv1_end']};last_write_end={last_w_end};transition_next=+3")
                        if g == 0:
                            if not cross:
                                add_read('Q_g1', 1, 5, boundary + 2)
                                add_read('K_g1_0', 1, 6, boundary + 2)
                                request_events.append((0, 'request_group1_Q_K_C0', boundary, boundary + 2))
                            groups[1]['allowed'] = boundary + 3
                            st['done'] = True
                        else:
                            final_T = boundary
                            st['done'] = True

        if final_T is not None:
            break
    if final_T is None:
        raise RuntimeError(f"scheduler did not finish s={s} M={M}")

    # summarize bus transfer counts
    reads_done = [r for r in reqs if r['start'] is not None]
    writes_done = [w for w in write_jobs if w['start'] is not None]
    return {
        'final_T': final_T,
        'events': events,
        'requests': reqs,
        'writes': write_jobs,
        'groups': groups,
        'read_beats_total': sum(r['beats'] for r in reads_done),
        'write_beats_total': sum(w['beats'] for w in writes_done),
        'read_transfers': len(reads_done),
        'write_runs': len(writes_done),
        'request_events': request_events,
        'pv0_prep_waits': pv0_prep_waits,
        'load_done': load_done,
    }


def simulate_serial(s=8, M=8, record=True):
    """Strict serial/no-overlap model policy: external bus transfers do not overlap
    compute; no prefetch/cross-group overlap. Explicit theoretical control."""
    L = task_lens(s)
    qk_len, sm_len, pv_lens = L['qk_len'], L['sm_len'], L['pv_lens']
    pv_total = sum(pv_lens)
    read_beats = math.ceil(READ_WORDS / M)
    write_beats = math.ceil(WRITE_WORDS / M)

    events = []
    def ev(group, name, start, end, resource='', depends='', notes=''):
        if record:
            events.append({
                'group': group, 'event': name, 'start_cycle': start, 'end_cycle': end,
                'duration': end - start + 1, 'resource': resource,
                'depends_on': depends, 'notes': notes,
            })

    # group 0 first read starts at measured startup cycle 6
    cur = 6
    group_starts = []
    group_boundaries = []
    last_write_end = None

    for g in range(2):
        if g > 0:
            # measured last-write-end -> group state3 = +2, request latency +2
            cur = last_write_end + 4
        group_starts.append(cur)
        def do_read(name, idx, start, depends=''):
            r = {
                'name': name, 'group': g, 'idx': idx, 'ready': start,
                'beats': read_beats, 'start': start, 'end': start + read_beats - 1,
            }
            ev(g, f'read_{name}', r['start'], r['end'], 'bus_read', depends,
               f"serial_no_overlap;words={READ_WORDS};beats={read_beats}")
            return r
        def next_read_start(prev_end):
            # measured read-to-read turnaround 1 idle cycle
            return prev_end + 2

        reads = []
        q_start = cur
        reads.append(do_read(f'Q_g{g}', 0 if g == 0 else 5, q_start))
        k0_start = next_read_start(reads[-1]['end'])
        reads.append(do_read(f'K_g{g}_0', 1 if g == 0 else 6, k0_start, 'Q_load'))
        v0_start = next_read_start(reads[-1]['end'])
        reads.append(do_read(f'V_g{g}_0', 2 if g == 0 else 7, v0_start, 'QK/K0_load'))

        # compute kb0 after all kb0 inputs loaded + dependency latency 2
        qk0_start = reads[-1]['end'] + 2
        qk0_end = qk0_start + qk_len - 1
        ev(g, 'QK0', qk0_start, qk0_end, 'array_QK', f"Q_g{g},K_g{g}_0",
           f"block_mac=2048;frame_qk_mac=8192;array_service={array_block_service('QK', s)}")
        sm0_start = qk0_end + 1
        sm0_end = sm0_start + sm_len - 1
        ev(g, 'SM0', sm0_start, sm0_end, 'softmax', 'QK0', f"service={sm_len}")
        pv0_start = sm0_end + 1
        pv0_end = pv0_start + pv_total - 1
        ev(g, 'PV0', pv0_start, pv0_end, 'array_PV', 'SM0,V_g0',
           f"block_mac=2048;per_feature_mac=512;frame_pv_mac=8192;array_service_per_feature={array_block_service('PV', s)};serial_total_features={pv_total}")

        # load kb1 inputs after kb0 compute finishes (no prefetch/no overlap)
        k1_start = pv0_end + 2
        reads.append(do_read(f'K_g{g}_1', 3 if g == 0 else 8, k1_start, 'PV0_done'))
        v1_start = next_read_start(reads[-1]['end'])
        reads.append(do_read(f'V_g{g}_1', 4 if g == 0 else 9, v1_start, 'PV0_done'))
        qk1_start = reads[-1]['end'] + 2
        qk1_end = qk1_start + qk_len - 1
        ev(g, 'QK1', qk1_start, qk1_end, 'array_QK', f"K_g{g}_1",
           f"block_mac=2048;frame_qk_mac=8192;array_service={array_block_service('QK', s)}")
        sm1_start = qk1_end + 1
        sm1_end = sm1_start + sm_len - 1
        ev(g, 'SM1', sm1_start, sm1_end, 'softmax', 'QK1', f"service={sm_len}")
        pv1_start = sm1_end + 1
        pv1_end = pv1_start + pv_total - 1
        ev(g, 'PV1', pv1_start, pv1_end, 'array_PV', 'SM1,V_g1',
           f"block_mac=2048;per_feature_mac=512;frame_pv_mac=8192;array_service_per_feature={array_block_service('PV', s)};serial_total_features={pv_total}")

        # output writes after PV1, measured backend production offset 15 and interval 16
        write_jobs = []
        prev_w_end = None
        for k in range(4):
            ready = pv1_end + 15 + 16 * k
            w_start = ready
            if prev_w_end is not None:
                w_start = max(ready, prev_w_end + 2)
            w_end = w_start + write_beats - 1
            ev(g, f'write_run_{k}', w_start, w_end, 'bus_write', 'PV1,backend_normalize',
               f"words={WRITE_WORDS};beats={write_beats};serial_no_overlap;ready={ready}")
            write_jobs.append({'group': g, 'k': k, 'ready': ready,
                               'start': w_start, 'end': w_end, 'beats': write_beats})
            prev_w_end = w_end
        last_write_end = prev_w_end
        boundary = max(pv1_end + 72, last_write_end + 2)
        group_boundaries.append(boundary)
        ev(g, 'group_boundary', boundary, boundary, 'group_barrier', 'PV1,writes',
           f"pv1_end={pv1_end};last_write_end={last_write_end}")

    final_T = group_boundaries[1]
    # gather read events/data by rerunning not needed; return summary
    return {
        'final_T': final_T,
        'events': events,
        'group_boundaries': group_boundaries,
        'group_starts': group_starts,
        'last_write_end': last_write_end,
        'read_beats_total': READ_SEGMENTS * read_beats,
        'write_beats_total': WRITE_RUNS_TOTAL * write_beats,
        'read_transfers': READ_SEGMENTS,
        'write_runs': WRITE_RUNS_TOTAL,
        'classification': 'model_theoretical_strict_serial',
    }


if __name__ == '__main__':
    import csv
    # compare normal 16 measured
    acct = {}
    with open('results/cycle_accounting.csv', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            key = (int(r['exp']), int(r['prefetch']), int(r['cross']), r['profile'])
            acct[key] = r
    for exp in (0, 1):
        for p in (0, 1):
            for c in (0, 1):
                res = simulate_constrained(s=8, M=8, prefetch=p, cross=c, record=False)
                meas = acct[(exp, p, c, 'normal')]
                print(f"e{exp} p{p} c{c} normal model={res['final_T']} meas={meas['T_cycles']} "
                      f"read={res['read_beats_total']}/{meas['bus_read_beats']} write={res['write_beats_total']}/{meas['bus_write_beats']}")
    for s in (4,8,16):
        for M in (4,8,16):
            rs=simulate_serial(s,M,record=False)
            rc=simulate_constrained(s,M,prefetch=1,cross=1,record=False)
            print('s',s,'M',M,'serial',rs['final_T'],'constrained',rc['final_T'],'beats',rc['read_beats_total'],rc['write_beats_total'])
