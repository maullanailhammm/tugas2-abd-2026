"""Compare runtime profiles in fresh processes; does not change the dataset.
Run from the project root with the project's Python interpreter.
Only the parent samples RSS. Results are written after parity succeeds.
"""
from __future__ import annotations
import argparse
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import pickle
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def equivalent(a, b):
    import polars as pl
    if type(a) is not type(b):
        return False
    if isinstance(a, pl.DataFrame):
        if a.shape != b.shape or a.schema != b.schema:
            return False
        for c, dtype in a.schema.items():
            if dtype in (pl.Float32, pl.Float64):
                if not all(equivalent(x, y) for x, y in zip(a[c].to_list(), b[c].to_list())):
                    return False
            elif not a[c].equals(b[c]):
                return False
        return True
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, (tuple, list)):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return a == b or (math.isnan(a) and math.isnan(b)) or math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9)
    return a == b


def worker(output):
    from src import cache
    from src.queries import QueryFilters
    from dataclasses import replace
    default = QueryFilters(event_scope='Earthquake')
    year = replace(default,start_date=date(2020,1,1),end_date=date(2020,12,31))
    shallow = replace(year,min_magnitude=4,min_depth=0,max_depth=70)
    empty = replace(default,region_labels=('__abd_nonexistent_region_test__',))
    groups = ('kpi_temporal','distribution_quality','spatial','explorer')
    cases = [('metadata_options', 'global', None)] + [(g,n,f) for n,f in [('default',default),('shallow_2020',shallow),('empty',empty)] for g in groups] + [('kpi_temporal','year_2020',year)]
    values = {}; timings = []
    cache.clear_cache()
    for group, name, filters in cases:
        label = f'{name}/{group}'
        # Clear this group so every measured cold call is a cache miss.
        cache.clear_cache(group)
        before = cache.get_cache_info()['miss_counts'][group]
        start = time.perf_counter()
        cold = cache.get_cached_group(group, filters)
        cold_ms = (time.perf_counter()-start)*1000
        after = cache.get_cache_info()['miss_counts'][group]
        start = time.perf_counter()
        warm = cache.get_cached_group(group, filters)
        warm_ms = (time.perf_counter()-start)*1000
        final = cache.get_cache_info()['miss_counts'][group]
        assert after == before+1 and final == after, f'Cache misses: {label}'
        assert equivalent(cold, warm), f'Cold/warm parity: {label}'
        size = cache.validate_cache_payload(cold,group)
        values[label] = cold
        timings.append({'case':label, 'cold_ms':cold_ms, 'warm_ms':warm_ms, 'payload_bytes':size})
        print(f'{label}: PASS ({cold_ms:.1f} ms cold, {warm_ms:.1f} ms warm)', flush=True)
    assert values['default/kpi_temporal']['kpi']['presentation']['Value'].to_list() == ['2,802,491','1.72','9.1','-4.70%']
    assert values['global/metadata_options']['region_options'].height == 731
    assert values['default/kpi_temporal']['monthly'].height == 298
    assert values['default/kpi_temporal']['yearly'].height == 25
    assert values['year_2020/kpi_temporal']['kpi']['presentation']['Value'].to_list()[0] == '191,407'
    assert values['shallow_2020/explorer']['page_info']['total_records'] == 9251
    assert values['empty/explorer']['page_info']['total_records'] == 0
    # Verify CSV contract without caching or silently lowering its existing cap.
    before = cache.get_cache_info()['miss_counts']
    start = time.perf_counter()
    export = cache.get_uncached_csv_export(default,max_records=50000)
    export_ms = (time.perf_counter()-start)*1000
    assert export['raw']['exported_records'] == 50000
    assert export['spreadsheet_safe']['exported_records'] == 50000
    assert export['raw']['matching_records'] == 2802491
    assert cache.get_cache_info()['miss_counts'] == before
    values['default/csv_export'] = export
    info = cache.get_cache_info()
    with output.open('wb') as f:
        pickle.dump({'values':values,'timings':timings,'export_ms':export_ms,'info':info},f)
    print('WORKER PASSED',flush=True)


def run_profile(name, directory, timeout):
    import psutil
    env = dict(os.environ, ABD_RUNTIME_PROFILE=name)
    out = directory / f'{name}.pkl'
    log = directory / f'{name}.log'
    with log.open('w',encoding='utf-8') as f:
        proc = subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker',str(out)],cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT)
        observed = psutil.Process(proc.pid)
        start=time.monotonic(); peak=0; samples=0
        try:
            while proc.poll() is None:
                try:
                    processes = [
                        observed,
                        *observed.children(recursive=True),
                    ]

                    total_rss = 0

                    for process in processes:
                        try:
                            total_rss += process.memory_info().rss
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue

                    peak = max(peak, total_rss)
                    samples += 1
                except (psutil.NoSuchProcess,psutil.AccessDenied):
                    pass
                if time.monotonic()-start > timeout:
                    raise TimeoutError(f'{name} worker exceeded {timeout} seconds')
                time.sleep(0.025)
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f'{name} failed:\n'+log.read_text(encoding='utf-8',errors='replace')[-7000:])
    if not samples:
        raise RuntimeError('No RSS samples collected')
    print(log.read_text(encoding='utf-8',errors='replace')[-4000:])
    # The pickle is created by our own child in a private temporary directory.
    with out.open('rb') as f:
        result=pickle.load(f)
    result.update(peak_sampled_rss_mib=peak/1024**2,rss_samples=samples,elapsed_seconds=time.monotonic()-start)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--timeout',type=int,default=600)
    args=parser.parse_args()
    if args.worker is not None:
        worker(args.worker); return
    destination=ROOT/'docs'/'runtime_validation'/'backend_memory_profiles.json'
    with tempfile.TemporaryDirectory(prefix='abd_memory_') as temp:
        directory=Path(temp)
        local=run_profile('local',directory,args.timeout)
        constrained=run_profile('constrained',directory,args.timeout)
        assert local['info']['fingerprints']['dataset']==constrained['info']['fingerprints']['dataset'], 'Dataset fingerprint mismatch'
        assert local['info']['fingerprints']['combined']!=constrained['info']['fingerprints']['combined'], 'Profile must be part of fingerprint'
        assert local['info']['max_entries']==120 and constrained['info']['max_entries']==14
        assert local['values'].keys()==constrained['values'].keys()
        for label in local['values']:
            if not equivalent(local['values'][label],constrained['values'][label]):
                raise AssertionError(f'Cross-profile analytical parity failed: {label}')
        report={'status':'PASSED','created_at_utc':datetime.now(timezone.utc).isoformat(),'method':'Single fresh worker per profile; 25 ms sampled worker RSS; not Streamlit server, concurrency, or a cloud memory cap. Results retained for parity; timing not a repeated formal benchmark.', 'dataset_fingerprint':local['info']['fingerprints']['dataset'], 'parity_cases':list(local['values']), 'profiles':{n:{k:v for k,v in r.items() if k!='values'} for n,r in [('local',local),('constrained',constrained)]}}
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    print(f'Cross-profile parity: {len(report["parity_cases"])}/{len(report["parity_cases"])} PASSED')
    for name,result in report['profiles'].items():
        print(f'{name}: peak sampled RSS = {result["peak_sampled_rss_mib"]:.2f} MiB')
    print(f'Report: {destination}')

if __name__=='__main__':
    main()
