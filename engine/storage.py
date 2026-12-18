"""Small transaction journal. Raw preimages stay on the local machine."""
import ctypes
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


class Blocked(Exception):
    """A diagnostic safe to show without disclosing configuration contents."""


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else "-"


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def _pairs(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise Blocked("JSON 有重复键")
    return obj


def _invalid(_):
    raise Blocked("JSON 含非标准数值")


def parse(data):
    return json.loads(data.decode("utf-8-sig") if isinstance(data, bytes) else data,
                      object_pairs_hook=_pairs, parse_constant=_invalid)


def local(path):
    p = Path(path)
    if not p.is_absolute() or str(p).startswith(("\\\\", "//")) or ".." in p.parts:
        raise Blocked("仅接受明确的本地绝对路径")
    for part in (*reversed(p.parents), p):
        try:
            s = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 1024:
            raise Blocked("路径包含链接或重解析点，保留原状")
    return p


def read(path):
    path = local(path)
    try:
        s = path.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > 16 * 1024 * 1024:
        raise Blocked("文件类型、链接数或大小需人工检查")
    return path.read_bytes()


def private_folder(path):
    local(path).mkdir(parents=True, mode=0o700, exist_ok=False)
    if os.name == "nt":
        system = Path(os.environ["SystemRoot"]) / "System32"
        try:
            sid = subprocess.check_output([system / "whoami.exe", "/user", "/fo", "csv", "/nh"], stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as exc:
            raise Blocked("无法确定本机备份所有者") from exc
        sid = re.search(rb"S-1-[\d-]+", sid)
        if not sid:
            raise Blocked("无法确定本机备份所有者")
        grant = subprocess.run([system / "icacls.exe", str(path), "/inheritance:r",
                        "/grant:r", "*" + sid[0].decode() + ":(OI)(CI)F"],
                       capture_output=True)
        if grant.returncode:
            raise Blocked("备份权限设置失败")
    else:
        path.chmod(0o700)


def put(path, before, after):
    """Compare before publishing. Do not overwrite a file created after preview."""
    if read(path) != before:
        raise Blocked("预览后文件已变化")
    if after is None:
        path.unlink()
        return
    fd, name = tempfile.mkstemp(prefix=".easy-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(after)
            f.flush()
            os.fsync(f.fileno())
        if read(path) != before:
            raise Blocked("写入前检测到并发变化")
        if before is None:
            if os.name == "nt":
                temp.rename(path)
            else:
                os.link(temp, path)
        elif os.name == "nt":
            replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
            replace.argtypes = [ctypes.c_wchar_p] * 3 + [ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            if not replace(str(path), str(temp), None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:10]


def apply(changes, targets, vault, verify=None):
    if not changes:
        return None
    folder = local(vault / stamp())
    private_folder(folder)
    entries = []
    for key, (before, after) in changes.items():
        path = targets[key]
        if read(path) != before or not path.parent.is_dir():
            raise Blocked("目标已变化或尚未初始化")
        if before is not None:
            copy = folder / (key + ".bak")
            with copy.open("xb") as f:
                f.write(before)
                f.flush()
                os.fsync(f.fileno())
            if read(copy) != before:
                raise Blocked("备份核验失败")
        entries.append(dict(key=key, path=str(path), before=sha(before), after=sha(after)))
    with (folder / "journal.json").open("xb") as out:
        out.write(encoded(entries))
        out.flush()
        os.fsync(out.fileno())
    done = []
    try:
        for key, (before, after) in changes.items():
            put(targets[key], before, after)
            done.append(key)
            if read(targets[key]) != after:
                raise Blocked("回读结果不符")
        if verify:
            verify()
    except Exception as ex:
        failed = []
        for key in reversed(done):
            before, after = changes[key]
            try:
                put(targets[key], after, before)
                if read(targets[key]) != before:
                    failed.append(key)
            except Exception:
                failed.append(key)
        state = "需人工恢复 " + ",".join(failed) if failed else "已撤销本次已完成写入"
        raise Blocked(f"{state}，备份编号 {folder.name}") from ex
    return folder.name


def rollback(run, targets, vault):
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{10}", run):
        raise Blocked("备份编号无效")
    folder = local(vault / run)
    entries = parse(read(folder / "journal.json") or b"[]")
    if not entries:
        raise Blocked("未找到备份")
    restore = {}
    seen = set()
    for row in entries:
        key = row["key"]
        if key not in targets or key in seen or str(targets[key]) != row["path"]:
            raise Blocked("当前目标与备份不匹配")
        seen.add(key)
        old = read(folder / (key + ".bak"))
        now = read(targets[key])
        if sha(old) != row["before"]:
            raise Blocked("备份内容校验失败")
        if now == old:
            continue
        if sha(now) != row["after"]:
            raise Blocked("目标有后续改动，拒绝覆盖")
        restore[key] = (now, old)
    return apply(restore, targets, vault)
