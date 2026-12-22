"""Run trusted local commands sequentially. Requires POSIX and Python 3.9+."""
import fcntl, hashlib, json, pathlib, subprocess, sys
def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1048576), b''):
            h.update(chunk)
    return h.hexdigest()
def run(path):
    root = path.resolve().parent
    lock = (root / '.queue.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    jobs = json.loads(path.read_text())
    state = root / 'queue.state.json'
    old = json.loads(state.read_text()) if state.exists() else []
    done = []
    for i, job in enumerate(jobs):
        files = [root / f for f in job['outputs']]
        if not files or not job['argv'] or not isinstance(job['argv'], list):
            raise ValueError('Missing outputs or command')
        key = [job, [digest(root / f) for f in job['inputs']]]
        def proof():
            return [key, [digest(f) if f.is_file() and f.stat().st_size else None for f in files]]
        before = proof()
        if i < len(old) and None not in before[1] and old[i] == before:
            done.append(before)
            continue
        old = []
        print('RUN', i+1, flush=True)
        subprocess.run(job['argv'], cwd=root, check=True)
        after = proof()
        if None in after[1]:
            raise RuntimeError('Missing or empty output')
        if job.get('verify'):
            subprocess.run(job['verify'], cwd=root, check=True)
        done.append(after)
        tmp = state.with_suffix('.tmp')
        tmp.write_text(json.dumps(done, ensure_ascii=False))
        tmp.replace(state)
        assert json.loads(state.read_text()) == done
    print('QUEUE_OK', len(done))
if __name__ == '__main__':
    run(pathlib.Path(sys.argv[1]))
