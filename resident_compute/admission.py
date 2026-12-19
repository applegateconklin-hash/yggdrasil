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
    def __init__(self,path,*,host_programs=4,per_world=2,per_resident=1,stale_after=90):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        self.host_programs=host_programs; self.per_world=per_world; self.per_resident=per_resident; self.stale_after=stale_after
        db=sqlite3.connect(self.path); db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, installation TEXT, world TEXT, resident TEXT, incarnation TEXT, created REAL, heartbeat REAL)"); db.commit(); db.close()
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
    def admit(self,installation,world,resident,incarnation,*,now=None):
        if not all(isinstance(v,str) and v and len(v)<=80 for v in (installation,world,resident,incarnation)):
            raise AdapterError('invalid_identity','Admission identity is invalid')
        now=time.time() if now is None else float(now); db=sqlite3.connect(self.path,timeout=10)
        try:
            with self._locked(),db:
                db.execute('DELETE FROM reservations WHERE heartbeat < ?',(now-self.stale_after,))
                rows=db.execute('SELECT world,resident FROM reservations').fetchall()
                if len(rows)>=self.host_programs:raise AdapterError('host_capacity','Host program quota reached')
                if sum(w==world for w,r in rows)>=self.per_world:raise AdapterError('world_capacity','World program quota reached')
                if sum(w==world and r==resident for w,r in rows)>=self.per_resident:raise AdapterError('resident_capacity','Resident program quota reached')
                rid=uuid.uuid4().hex
                db.execute('INSERT INTO reservations VALUES (?,?,?,?,?,?,?)',(rid,installation,world,resident,incarnation,now,now))
                return rid
        finally:db.close()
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
                return {'host_active':db.execute('SELECT count(*) FROM reservations').fetchone()[0], 'host_limit':self.host_programs,'reservations':[dict(id=r[0],world=r[1],resident=r[2],incarnation=r[3]) for r in db.execute('SELECT id,world,resident,incarnation FROM reservations ORDER BY created')]}
        finally:db.close()
