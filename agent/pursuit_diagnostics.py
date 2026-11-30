"""Bounded local evidence for pursuit decisions, with no image-library dependency."""
from pathlib import Path
import json
import struct
import time
import zlib
import atexit
import logging
import queue
import threading
import os
from contextlib import contextmanager

log = logging.getLogger(__name__)


def write_png(path, image):
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind+data) & 0xffffffff)
    height, width = image.shape[:2]
    rows = b''.join(b'\x00' + row[:, ::-1].tobytes() for row in image)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width,height,8,2,0,0,0))
                     + chunk(b'IDAT', zlib.compress(rows, 1)) + chunk(b'IEND', b''))


@contextmanager
def directory_lock(folder):
    """Nonblocking OS lock; separate Agents cannot overwrite one slot together."""
    handle = (folder/'.writer.lock').open('a+b')
    acquired = False
    try:
        handle.seek(0,2)
        if handle.tell()==0:
            handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            acquired=True
        except OSError:
            pass
        yield acquired
    finally:
        if acquired:
            handle.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
        handle.close()


def save_decision(frames, detail, map_frame=None, folder=None):
    debug = Path(os.environ.get('MRA_DEBUG_DIR', Path(__file__).resolve().parents[1]/'debug'))
    folder = Path(folder) if folder else debug / 'pursuit-decisions'
    folder.mkdir(parents=True, exist_ok=True)
    with directory_lock(folder) as acquired:
        if not acquired:
            log.warning('其他实例正在写入诊断，跳过本次截图')
            return False
        _save_decision(frames, detail, map_frame, folder)
    return True


def _save_decision(frames, detail, map_frame, folder):
    counter = folder / 'counter.json'
    try:
        index = int(json.loads(counter.read_text('utf-8')))
    except (OSError, ValueError, TypeError):
        index = 0
    slot = index % 12
    files = []
    for i, frame in enumerate(frames[:2]):
        name = f'decision-{slot:02d}-{i}.png'
        write_png(folder/name, frame)
        files.append(name)
    report = dict(detail, time=time.strftime('%Y-%m-%d %H:%M:%S'), images=files)
    if map_frame is not None:
        report['map_image'] = f'decision-{slot:02d}-map.png'
        write_png(folder/report['map_image'], map_frame)
    (folder/f'decision-{slot:02d}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2,
        default=lambda value: value.item() if hasattr(value, 'item') else str(value)), encoding='utf-8')
    counter.write_text(str(index+1), encoding='utf-8')


class DiagnosticWriter:
    """One bounded worker; a slow disk never blocks the next game action."""
    def __init__(self, writer=save_decision, capacity=4):
        self.writer = writer
        self.queue = queue.Queue(maxsize=capacity)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.dropped = 0

    def submit(self, frames, detail, map_frame=None):
        with self.lock:
            if self.stopping.is_set():
                return False
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name='mra-diagnostics', daemon=True)
                self.thread.start()
            try:
                self.queue.put_nowait((frames, detail, map_frame))
                return True
            except queue.Full:
                self.dropped += 1
                log.warning('追击诊断队列已满，跳过本次截图；累计跳过 %d 次', self.dropped)
                return False

    def _run(self):
        while not self.stopping.is_set() or not self.queue.empty():
            try:
                args = self.queue.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                self.writer(*args)
            except Exception:
                log.exception('无法保存追击诊断，不影响战斗任务')
            finally:
                self.queue.task_done()

    def close(self, timeout=5):
        with self.lock:
            self.stopping.set()
        if self.thread is not None:
            self.thread.join(timeout=timeout)
        return self.thread is None or not self.thread.is_alive()


diagnostics = DiagnosticWriter()
atexit.register(diagnostics.close)


def submit_decision(frames, detail, map_frame=None):
    return diagnostics.submit(frames, detail, map_frame)
