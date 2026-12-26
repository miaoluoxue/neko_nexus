import argparse
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sandbox import channel


def execute(image, payload):
    name = 'nexus-' + uuid.uuid4().hex
    script = (ROOT/'sandbox/decoder.py').read_text(encoding='utf8')
    args = ['docker', 'run', '--rm', '--pull=never', '--name', name, '--label=neko_nexus.decoder=true', '--network=none', '--read-only',
            '--cap-drop=ALL', '--security-opt=no-new-privileges', '--user=65534:65534', '--pids-limit=24',
            '--memory=384m', '--memory-swap=384m', '--cpus=1', '--log-driver=none', '-i',
            '--entrypoint=python', image, '-I', '-B', '-c', script]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        completed = False
        try:
            out, _ = proc.communicate(payload, timeout=6)
        except (subprocess.TimeoutExpired, OSError):
            return b''
        else:
            completed = True
            return out if not proc.returncode and len(out) <= 5242880 else b''
        finally:
            # 客户端退出与容器退出不同步，异常时仍按本任务名称清理。
            if not completed:
                with suppress(OSError):
                    proc.kill()
                with suppress(OSError, subprocess.TimeoutExpired):
                    subprocess.run(['docker', 'rm', '-f', name], timeout=4,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def heartbeat(stop, token):
    delay = .45
    while not stop.wait(delay):
        try:
            with channel.queue() as db:
                db.execute('UPDATE live SET beat=? WHERE token=?', (time.time(), token))
        except sqlite3.OperationalError as exc:
            if not any(word in str(exc).lower() for word in ('locked', 'busy')):
                raise
            delay = .05
        else:
            delay = .45


def serve(port, image):
    token = uuid.uuid4().hex
    channel.DB.parent.mkdir(parents=True, exist_ok=True)
    with channel.queue() as db:
        db.execute('CREATE TABLE IF NOT EXISTS live(token TEXT,port INT,beat REAL)')
        db.execute('CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,token TEXT,input BLOB,output BLOB)')
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM live WHERE beat>?', (time.time()-3,)).fetchone():
            raise SystemExit('已有控制器运行')
        db.execute('DELETE FROM live')
        db.execute('DELETE FROM tasks')
    leftovers = subprocess.check_output(['docker','ps','-aq','--filter','label=neko_nexus.decoder=true'], timeout=5)
    if leftovers.strip():
        raise SystemExit('存在未清理的猫枢解码容器，请核对后清理再启动')
    if execute(image, b'{"mode":"text","field":[],"shape":"any"}\nready') != b'ready':
        raise SystemExit('隔离镜像自检失败，保持离线')
    with channel.queue() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM live').fetchone():
            raise SystemExit('另一控制器已启动')
        db.execute('INSERT INTO live VALUES (?,?,?)', (token,port,time.time()))
    stop = threading.Event()

    threading.Thread(target=heartbeat, args=(stop, token), daemon=True).start()
    if sys.platform == 'win32':
        from tools.desktop_review import listen
        threading.Thread(target=listen, args=(stop, token), daemon=True).start()
    print('控制器已就绪，出口 IP 未验证。按 Ctrl+C 停止。')
    try:
        while channel.session()[0] == token:
            with channel.queue() as db:
                row = db.execute('SELECT id,input FROM tasks WHERE token=? AND output IS NULL LIMIT 1',(token,)).fetchone()
            if not row:
                time.sleep(.12)
                continue
            output = execute(image,row[1])
            with channel.queue() as db:
                db.execute('UPDATE tasks SET input=NULL, output=? WHERE id=? AND token=?',(output,row[0],token))
    finally:
        stop.set()
        with channel.queue() as db:
            db.execute('DELETE FROM live WHERE token=?',(token,))
            db.execute('DELETE FROM tasks WHERE token=?',(token,))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--image', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', args.image) or not 1024 <= args.port <= 65535:
        parser.error('请核对镜像 ID 和回环端口')
    try:
        serve(args.port, args.image)
    except KeyboardInterrupt:
        print('已停止')
