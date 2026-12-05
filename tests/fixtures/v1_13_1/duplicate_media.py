"""只读查找同字节文件候选；流式 SHA-256，不删除或改动文件。"""
import argparse, hashlib, json, os
from pathlib import Path

def run(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir(): raise ValueError('路径必须是目录')
    sizes, warnings = {}, []
    def onerror(error): warnings.append({'path':str(error.filename or root),'reason':type(error).__name__})
    for base, dirs, files in os.walk(root,followlinks=False,onerror=onerror):
        dirs[:] = [x for x in dirs if not x.startswith('.') and not (Path(base)/x).is_symlink()]
        for name in files:
            p=Path(base)/name
            try:
                st=p.lstat()
                if p.is_symlink() or (getattr(st,'st_file_attributes',0) & 0x400):
                    warnings.append({'path':str(p.relative_to(root)),'reason':'链接或云端占位项未读取'});continue
                if not p.is_file():continue
                sizes.setdefault(st.st_size,[]).append(p)
            except OSError as e:warnings.append({'path':str(p.relative_to(root)),'reason':type(e).__name__})
    hashes={}
    for size, paths in sizes.items():
        if len(paths)<2:continue
        for p in paths:
            try:
                before=p.stat(); h=hashlib.sha256()
                with p.open('rb') as f:
                    for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
                after=p.stat()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('读取时文件变化')
                hashes.setdefault((size,h.hexdigest()),[]).append(str(p.relative_to(root)))
            except (OSError,ValueError) as e:warnings.append({'path':str(p.relative_to(root)),'reason':str(e) if isinstance(e,ValueError) else type(e).__name__})
    return {'root':str(root),'groups':[{'bytes':k[0],'sha256':k[1],'paths':v} for k,v in hashes.items() if len(v)>1],'warnings':warnings,'note':'相同字节仅为候选；不同来源、权限与用途可能不同，不能自动删除。'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description='只读查找相同字节文件候选');p.add_argument('root');a=p.parse_args()
    try:print(json.dumps(run(a.root),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as e:p.exit(2,'无法扫描：'+str(e)+'\n')
