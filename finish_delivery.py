"""Per-project cleanup, only after independently verified 5P delivery."""
import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from check_video_names import validate, VIDEO

STATION = Path(__file__).resolve().parent
TEMP = re.compile(r'(trial|render|preview|duplicate)_[A-Za-z0-9_\-]+(?:\.part)?\.mp4')
REPORT = '清理记录.jsonl'


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def clean_path(path):
    require(path.is_absolute() and path.resolve(strict=True) == path, f'拒绝链接或非规范路径 {path}')
    return path


def inside(path, folder):
    return path == folder or folder in path.parents


def identity(path):
    s = clean_path(path).lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_size and s.st_blocks and
            not getattr(s, 'st_flags', 0) & 0x40000000, f'需要本地非空普通文件 {path}')
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink]


def fingerprint(path):
    initial = identity(path)
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4194304), b''):
            h.update(block)
    require(identity(path) == initial, f'计算期间文件变化 {path}')
    return [initial[2], h.hexdigest()]


def video(path):
    result = subprocess.check_output([
        'ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
        '-show_entries', 'format=duration:stream=codec_type', '-of', 'json', str(path)
    ], timeout=60)
    info = json.loads(result)
    require(float(info['format']['duration']) > 0 and
            {'video', 'audio'} <= {s['codec_type'] for s in info['streams']},
            f'时长或音视频轨道异常 {path}')


def store_once(path, data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    if path.exists():
        require(clean_path(path).read_text() == encoded, f'记录已变化，请核实并使用新轮次 {path}')
        return
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(f.name, path)
    finally:
        os.unlink(f.name)


def load(path):
    return json.loads(clean_path(path).read_text())


def audit(folder, event, **details):
    fd = os.open(folder/REPORT, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'a') as out:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, '日志路径异常')
        print(json.dumps(dict(time=time.strftime('%Y-%m-%d %H:%M:%S'), event=event,
                              **details), ensure_ascii=False), file=out, flush=True)
        os.fsync(fd)


def source_set(project, cfg, scratch):
    names = cfg.get('local_sources') or [project['source']]
    require(isinstance(names, list) and len(names) > 0, '缺少本地原片')
    if Path(project['source']).is_absolute():
        require(project['source'] in names, '未保护主原片')
    results = {}
    for name in names:
        path = clean_path(Path(name))
        require(not inside(path, scratch) and '.Trash' not in path.parts, '原片必须独立保存')
        video(path)
        results[name] = fingerprint(path)
    return results


def package(folder, expected):
    require(clean_path(folder).is_dir(), f'缺少交付目录 {folder}')
    paths = {}
    for root, dirs, files in os.walk(folder, onerror=raise_error):
        for name in dirs:
            clean_path(Path(root)/name)
        for name in files:
            if name == '.DS_Store':
                continue
            p = clean_path(Path(root)/name)
            paths[p.relative_to(folder).as_posix()] = p
    movies = {n for n,p in paths.items() if p.suffix.lower() in VIDEO}
    require(isinstance(expected, list) and expected and len(expected) == len(movies)
            and movies == set(expected) and all(n.endswith('.mp4') for n in movies),
            '正式视频缺失、多出或者与计划不符')
    for directory in {paths[n].parent for n in movies}:
        validate(directory)
    for n in movies:
        video(paths[n])
    docs = [p for p in paths.values() if p.suffix.lower() == '.docx' and not p.name.startswith('~$')]
    require(docs, '缺少 Word 发布资料')
    for doc in docs:
        with zipfile.ZipFile(doc) as z:
            require('word/document.xml' in z.namelist() and z.testzip() is None, 'Word 文件异常')
    return {n:fingerprint(p) for n,p in paths.items()}


def raise_error(error):
    raise error


def candidate(scratch, name):
    require(isinstance(name, str) and TEMP.fullmatch(name), f'超出临时视频范围 {name}')
    path = scratch/name
    st = identity(path)
    require(st[-1] == 1 and st[0] == scratch.parent.stat().st_dev, f'多重链接或跨设备 {name}')
    digest = fingerprint(path)
    require(st == identity(path), f'临时文件变化 {name}')
    return dict(identity=st, digest=digest)


def run(args, manifest, project, cfg, folder, scratch):
    job = manifest.parent
    step = args.step
    source_file, seal = folder/'原片.json', folder/'交付指纹.json'
    if step == 'retire':
        require(args.files and not seal.exists() and source_file.is_file(), '须在登记原片之后、封存交付之前登记')
        for name in args.files:
            row = candidate(scratch, name)
            store_once(folder/(name+'.json'), row)
        print('REGISTERED', len(args.files))
        return
    require(not args.files, '只有 retire 接收文件名')
    origins = source_set(project, cfg, scratch)
    if step == 'source':
        store_once(source_file, origins)
        print('SOURCES_PINNED', len(origins))
        return
    require(load(source_file) == origins, '原片与制作前指纹不符')
    staging, archive = job/'delivery', Path(project['archive_path'])
    require(archive.is_absolute() and archive.resolve() == archive and
            not inside(archive, STATION/'jobs') and not inside(job, archive)
            and '.Trash' not in archive.parts, '归档目标必须是工作区外的独立目录')
    expected = cfg['planned_videos']
    stamp = dict(project_id=project['project_id'], revision=cfg['revision'], sources=origins,
                 archive=str(archive), videos=expected, files=package(staging, expected))
    if step == 'seal':
        store_once(seal, stamp)
        print('SEALED', seal.relative_to(job))
        return
    require(load(seal) == stamp, '交付包或项目资料与封存指纹不符')
    require(project['state'] == 'DELIVERED' and cfg.get('jobs_finished') is True
            and cfg.get('pending') == [] and cfg.get('enabled') is True,
            '尚未交付、仍有任务或已关闭清理')
    subprocess.run([sys.executable, str(STATION/'verify_release_gates.py'),
                    str(manifest)], check=True)
    evidence = {clean_path(job/ref) for gate in project['gates'].values() for ref in gate['evidence']}
    require(seal in {job/ref for ref in project['gates']['G8']['evidence']}, 'G8 缺少本轮交付指纹')
    require(package(archive, expected) == stamp['files'], '目标副本与交付包不一致')
    protected = evidence | {manifest,source_file,seal} | {Path(s) for s in origins}
    protected.update(parent/n for parent in (archive, staging) for n in stamp['files'])
    require(isinstance(cfg['keep'], list), '保护清单格式错误')
    protected.update(clean_path(job/n) for n in cfg['keep'])
    protected.add(STATION/'WORKFLOW_LOCK')
    protected.update(STATION/name for name in load(STATION/'WORKFLOW_LOCK')['baseline'])
    baseline = {p:identity(p) for p in protected}
    protected_ids = {tuple(st[:2]) for st in baseline.values()}
    allowed = {}
    kept = []
    require(clean_path(scratch).is_dir(), '临时目录异常')
    require(not any(p in protected for p in (folder/REPORT,folder/'.lock')), '保护文件与日志路径冲突')
    for path in sorted(scratch.iterdir()):
        name = path.name
        ticket = folder/(name+'.json')
        if not TEMP.fullmatch(name) or path in protected or not ticket.is_file():
            kept.append(name)
            continue
        item = candidate(scratch, name)
        if tuple(item['identity'][:2]) in protected_ids:
            kept.append(name)
            continue
        require(item == load(ticket), f'登记后临时文件已变化 {name}')
        if name.startswith('duplicate_'):
            require(item['digest'] in [stamp['files'][n] for n in expected], f'副本未匹配正式成片 {name}')
        allowed[name] = item
    require(load(manifest) == project and load(seal) == stamp, '核验期间项目变更')
    print('PLAN',len(allowed),'files',sum(r['digest'][0] for r in allowed.values()),'bytes',flush=True)
    if step == 'plan':
        print(json.dumps(dict(files=list(allowed), retained=kept),ensure_ascii=False))
        return
    free = shutil.disk_usage(job).free
    audit(folder,'PLAN',files=allowed,retained=kept,free=free)
    deleted = 0
    fd = os.open(scratch, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name,item in allowed.items():
            require(all(identity(p) == st for p,st in baseline.items()), '清理期间保护文件变化')
            require(os.path.samestat(os.fstat(fd),clean_path(scratch).stat()), '临时目录变化')
            require(identity(scratch/name) == item['identity'] and
                    os.path.samestat(os.stat(name,dir_fd=fd,follow_symlinks=False),(scratch/name).lstat()),
                    f'清理期间临时文件变化 {name}')
            os.unlink(name, dir_fd=fd)
            deleted += item['digest'][0]
            audit(folder,'REMOVED',name=name,bytes=item['digest'][0])
    finally:
        os.close(fd)
    require(source_set(project,cfg,scratch) == origins and
            package(staging,expected) == stamp['files'] == package(archive,expected)
            and all(identity(p) == st for p,st in baseline.items()), '清理后复验失败')
    result = dict(removed=len(allowed),bytes=deleted,retained=kept,
                  free_delta=shutil.disk_usage(job).free-free,verified_videos=len(expected))
    audit(folder,'VERIFIED',**result)
    print('CLEANUP_VERIFIED',json.dumps(result,ensure_ascii=False))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('manifest',type=Path)
    cli.add_argument('step',choices=('source','retire','seal','plan','finish'))
    cli.add_argument('files',nargs='*')
    args = cli.parse_args()
    manifest = clean_path(args.manifest.absolute())
    job = manifest.parent
    project = load(manifest)
    require(job.parent == STATION/'jobs' and manifest.name == '项目清单.json' and
            project['project_id'] == job.name, '项目路径与编号不一致')
    cfg = project['cleanup']
    rev = cfg['revision']
    require(isinstance(rev,str) and re.fullmatch('[A-Za-z0-9_-]{1,64}',rev),'无效轮次')
    scratch = job/'temporary'/rev
    folder = job/'cleanup'/rev
    if args.step == 'source':
        for sub in (folder,scratch):
            for d in (sub.parent,sub):
                d.mkdir(exist_ok=True)
                clean_path(d)
    clean_path(folder)
    clean_path(scratch)
    with os.fdopen(os.open(folder/'.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,0o600),'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(args,manifest,project,cfg,folder,scratch)
        except Exception as exc:
            if args.step == 'finish':
                audit(folder,'STOPPED',reason=str(exc))
            raise


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, csv.Error, zipfile.BadZipFile,
            subprocess.SubprocessError) as exc:
        sys.exit(f'CLEANUP_STOPPED {exc}')
