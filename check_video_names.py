"""Validate video stems and the UTF-8 tab-separated bilingual index in each supplied delivery directory."""
import argparse, csv, re
from pathlib import Path
INDEX = '中英文标题对照.txt'
HEADER = ['中文标题','英文标题','视频文件名','原文件名']
VIDEO = {'.mp4','.mov','.m4v','.mkv','.webm','.avi','.flv','.wmv','.ts','.m2ts','.mpg','.mpeg','.3gp'}
def validate(folder):
    media = {p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith('._') and p.suffix.lower() in VIDEO}
    if not media:
        raise ValueError(f'{folder} 未找到视频')
    seen=set()
    for name in media:
        stem=Path(name).stem
        if not re.fullmatch(r'[A-Za-z0-9_]+',stem) or not re.search(r'[A-Za-z]',stem) or stem.casefold() in seen:
            raise ValueError(f'非法或重名的上传标题 {stem}')
        seen.add(stem.casefold())
    indexed=set()
    with (folder/INDEX).open(encoding='utf-8-sig',newline='') as f:
        rows=csv.reader(f,delimiter='\t')
        if next(rows,None)!=HEADER:
            raise ValueError(f'{folder/INDEX} 表头不符')
        for line,row in enumerate(rows,2):
            if len(row)!=4:
                raise ValueError(f'第{line}行需要四列')
            cn,en,filename,old=row
            if not cn.strip() or not old.strip() or filename not in media or filename in indexed or Path(filename).stem!=en:
                raise ValueError(f'{folder} 第{line}行对应错误 {filename}')
            indexed.add(filename)
    if media!=indexed:
        raise ValueError(f'未登记 {sorted(media-indexed)}')
    return len(media)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folders',nargs='+',type=Path)
    for folder in p.parse_args().folders:
        try: print(f'OK {validate(folder)}  {folder}')
        except (OSError,ValueError,csv.Error) as e: p.exit(1,f'{e}\n')
