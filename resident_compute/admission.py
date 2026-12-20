"""Cross-instance host resource admission with durable owner reservations."""
from __future__ import annotations
import json, os, sqlite3, time, uuid
from contextlib import contextmanager
from pathlib import Path
from .adapter import AdapterError

class HostAdmission:
    """SQLite reservation ledger. A process-shared file lock serializes admission.

    Reservations expire only when their heartbeat is stale; caller must heartbeat
    while an execution owns capacity and release on every terminal path.
    """
    def __init__(self,path,*,host_programs=4,per_world=2,per_resident=1,stale_after=90,max_wait_seconds=0):
        if not 0<=max_wait_seconds<=30:raise ValueError("Admission wait must be between 0 and 30 seconds")
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        self.host_programs=host_programs; self.per_world=per_world; self.per_resident=per_resident; self.stale_after=stale_after;self.max_wait_seconds=max_wait_seconds
        db=sqlite3.connect(self.path); db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, installation TEXT, world TEXT, resident TEXT, incarnation TEXT, created REAL, heartbeat REAL)"); db.commit(); db.close()
        db=sqlite3.connect(self.path);db.execute("CREATE TABLE IF NOT EXISTS admission_queue(ticket INTEGER PRIMARY KEY AUTOINCREMENT,installation TEXT,world TEXT,resident TEXT,incarnation TEXT,enqueued REAL,expires REAL)");db.commit();db.close()
        self.lock_path=self.path.with_suffix(self.path.suffix+'.lock')
    @contextmanager
    def _locked(self):
        handle=self.lock_path.open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                if handle.seek(0,os.SEEK_END)==0:handle.write(b'0');handle.flush()
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK,1)
            else:
                import fcntl;fcntl.flock(handle,fcntl.LOCK_EX)
            yield
        finally:
            if os.name=='nt':
                import msvcrt
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl;fcntl.flock(handle,fcntl.LOCK_UN)
            handle.close()
    def admit(self,installation,world,resident,incarnation,*,now=None,wait_seconds=None,cancel_event=None):
        if not all(isinstance(v,str) and v and len(v)<=80 for v in (installation,world,resident,incarnation)):
            raise AdapterError('invalid_identity','Admission identity is invalid')
        wait=self.max_wait_seconds if wait_seconds is None else wait_seconds
        if not isinstance(wait,(int,float)) or not 0<=wait<=30:raise AdapterError('invalid_wait','Admission wait must be 0–30 seconds')
        started=time.monotonic();deadline=started+wait;enqueued=time.time() if now is None else float(now);ticket=None
        while True:
            wall_now=(time.time() if now is None else enqueued+time.monotonic()-started)
            db=sqlite3.connect(self.path,timeout=10)
            try:
                with self._locked(),db:
                    db.execute('DELETE FROM reservations WHERE heartbeat < ?',(wall_now-self.stale_after,))
                    db.execute('DELETE FROM admission_queue WHERE expires < ? OR enqueued < ?',(wall_now,wall_now-self.stale_after))
                    if ticket is None:
                        cursor=db.execute('INSERT INTO admission_queue(installation,world,resident,incarnation,enqueued,expires) VALUES (?,?,?,?,?,?)',
                            (installation,world,resident,incarnation,wall_now,wall_now+max(wait,0.001)))
                        ticket=cursor.lastrowid
                    head=db.execute('SELECT min(ticket) FROM admission_queue').fetchone()[0]
                    rows=db.execute('SELECT world,resident FROM reservations').fetchall()
                    capacity_error=None
                    if len(rows)>=self.host_programs:capacity_error=('host_capacity','Host program quota reached')
                    elif sum(w==world for w,r in rows)>=self.per_world:capacity_error=('world_capacity','World program quota reached')
                    elif sum(w==world and r==resident for w,r in rows)>=self.per_resident:capacity_error=('resident_capacity','Resident program quota reached')
                    if ticket==head and capacity_error is None:
                        rid=uuid.uuid4().hex
                        db.execute('INSERT INTO reservations VALUES (?,?,?,?,?,?,?)',(rid,installation,world,resident,incarnation,wall_now,wall_now))
                        db.execute('DELETE FROM admission_queue WHERE ticket=?',(ticket,))
                        return rid
                    if cancel_event is not None and cancel_event.is_set():
                        db.execute('DELETE FROM admission_queue WHERE ticket=?',(ticket,))
                        db.commit()
                        raise AdapterError('admission_cancelled','Queued admission was cancelled')
                    if time.monotonic()>=deadline:
                        db.execute('DELETE FROM admission_queue WHERE ticket=?',(ticket,))
                        db.commit()
                        if capacity_error:raise AdapterError(*capacity_error)
                        raise AdapterError('admission_timeout','Fair admission wait expired')
            finally:db.close()
            if cancel_event is not None:cancel_event.wait(min(0.025,max(0.0,deadline-time.monotonic())))
            else:time.sleep(min(0.025,max(0.0,deadline-time.monotonic())))
    def heartbeat(self,reservation_id,incarnation,*,now=None):
        now=time.time() if now is None else float(now)
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with self._locked(),db:
                changed=db.execute('UPDATE reservations SET heartbeat=? WHERE id=? AND incarnation=?',(now,reservation_id,incarnation)).rowcount
                if not changed:raise AdapterError('stale_reservation','Reservation missing or incarnation changed')
        finally:db.close()
    def release(self,reservation_id,incarnation):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with self._locked(),db:db.execute('DELETE FROM reservations WHERE id=? AND incarnation=?',(reservation_id,incarnation))
        finally:db.close()
    def snapshot(self,*,now=None):
        now=time.time() if now is None else float(now); db=sqlite3.connect(self.path,timeout=10)
        try:
            with self._locked(),db:
                db.execute('DELETE FROM reservations WHERE heartbeat < ?',(now-self.stale_after,))
                db.execute('DELETE FROM admission_queue WHERE expires < ? OR enqueued < ?',(now,now-self.stale_after))
                queued=[dict(ticket=r[0],world=r[1],resident=r[2],incarnation=r[3],expires_utc=r[4])
                        for r in db.execute('SELECT ticket,world,resident,incarnation,expires FROM admission_queue ORDER BY ticket LIMIT 128')]
                return {'host_active':db.execute('SELECT count(*) FROM reservations').fetchone()[0], 'host_limit':self.host_programs,'reservations':[dict(id=r[0],world=r[1],resident=r[2],incarnation=r[3]) for r in db.execute('SELECT id,world,resident,incarnation FROM reservations ORDER BY created')],"pending_count":len(queued),"queue":queued}
        finally:db.close()
