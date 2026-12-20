use async_trait::async_trait;
use std::any::Any;
use std::collections::{BTreeMap, HashMap};
use std::io::{IoSlice, IoSliceMut, SeekFrom};
use std::sync::{Arc, Mutex, atomic::{AtomicBool, AtomicU64, Ordering}};
use std::path::PathBuf;
use wasi_common::{Error, ErrorExt, WasiDir, WasiFile};
use wasi_common::snapshots::preview_1::error::Errno;
use wasi_common::dir::{OpenResult, ReaddirCursor, ReaddirEntity};
use wasi_common::file::{Advice, FdFlags, FileType, Filestat, OFlags};

#[derive(Clone, Copy)]
pub struct Quotas { pub storage_bytes: usize, pub file_bytes: usize, pub file_count: usize, pub directory_count: usize }

#[derive(Clone)]
enum Entry { Directory { inode: u64, charged: bool }, File { inode: u64 } }
struct FileRecord { bytes: Vec<u8>, links: usize, opens: usize, charged: bool }
struct State {
    entries: BTreeMap<String, Entry>,
    files: HashMap<u64, FileRecord>,
    used: usize,
    quotas: Quotas,
    next_inode: u64,
    persist_root: Option<PathBuf>,
}
#[derive(Clone)]
pub struct QuotaFs { state: Arc<Mutex<State>>, exceeded: Arc<AtomicBool>, sync_lock: Arc<Mutex<()>> }

impl QuotaFs {
    pub fn new(quotas: Quotas) -> Self {
        let mut entries=BTreeMap::new(); entries.insert(String::new(),Entry::Directory{inode:1,charged:false});
        Self { state:Arc::new(Mutex::new(State{entries,files:HashMap::new(),used:0,quotas,next_inode:2,persist_root:None})), exceeded:Arc::new(AtomicBool::new(false)), sync_lock:Arc::new(Mutex::new(())) }
    }
    pub fn with_persistence(quotas:Quotas,root:PathBuf)->Self{let fs=Self::new(quotas);fs.state.lock().unwrap().persist_root=Some(root);fs}
    pub fn exceeded(&self) -> bool { self.exceeded.load(Ordering::SeqCst) }
    pub fn root(&self) -> Box<dyn WasiDir> { Box::new(QuotaDir{fs:self.clone(),base:String::new()}) }
    pub fn insert_dir(&self,path:&str) -> Result<(),Error> { self.create_initial_dir(path) }
    pub fn insert_file(&self,path:&str,bytes:&[u8],read_only:bool) -> Result<(),Error> {
        let path=normalise(path)?; let parent=split_parent(&path).0.to_string(); let mut s=self.state.lock().unwrap();
        if !matches!(s.entries.get(&parent),Some(Entry::Directory{..})) { return Err(Error::not_dir()); }
        if s.entries.contains_key(&path) { return Err(Error::exist()); }
        if !read_only && (bytes.len()>s.quotas.file_bytes || s.used.saturating_add(bytes.len())>s.quotas.storage_bytes || s.files.values().filter(|r|r.charged).count()>=s.quotas.file_count) {
            self.exceeded.store(true,Ordering::SeqCst); return Err(no_space());
        }
        let inode=s.next_inode;s.next_inode+=1;if !read_only{s.used+=bytes.len()}s.files.insert(inode,FileRecord{bytes:bytes.to_vec(),links:1,opens:0,charged:!read_only});
        s.entries.insert(path,Entry::File{inode}); Ok(())
    }
    pub fn read_file(&self,path:&str)->Result<Vec<u8>,Error>{
        let path=normalise(path)?;let s=self.state.lock().unwrap();let inode=match s.entries.get(&path){Some(Entry::File{inode})=>*inode,Some(Entry::Directory{..})=>return Err(Error::not_dir()),None=>return Err(Error::not_found())};
        Ok(s.files.get(&inode).ok_or_else(Error::io)?.bytes.clone())
    }
    pub fn files_under(&self,prefix:&str)->Vec<(String,Vec<u8>)>{
        let s=self.state.lock().unwrap();let root=prefix.trim_matches('/');s.entries.iter().filter_map(|(p,e)|{
            let rel=if root.is_empty(){p.as_str()}else{p.strip_prefix(root).and_then(|x|x.strip_prefix('/'))?};
            if rel.is_empty(){return None} match e{Entry::File{inode}=>s.files.get(inode).map(|r|(rel.to_string(),r.bytes.clone())),_=>None}
        }).collect()
    }
    pub fn sync_all(&self)->Result<(),Error>{
        static TEMP_ID:AtomicU64=AtomicU64::new(1);
        let _serial=self.sync_lock.lock().map_err(|_|Error::io())?;
        let (root,dirs,files)={
            let s=self.state.lock().map_err(|_|Error::io())?;
            let Some(root)=s.persist_root.clone() else{return Ok(())};
            let dirs=s.entries.iter().filter_map(|(path,entry)|{
                if !matches!(entry,Entry::Directory{..})||path=="work"{return None}
                path.strip_prefix("work/").map(str::to_owned)
            }).collect::<Vec<_>>();
            let files=s.entries.iter().filter_map(|(path,entry)|{
                let Entry::File{inode}=entry else{return None};
                let rel=path.strip_prefix("work/")?;
                s.files.get(inode).map(|record|(rel.to_owned(),record.bytes.clone()))
            }).collect::<Vec<_>>();
            (root,dirs,files)
        };
        let parent=root.parent().ok_or_else(Error::io)?;
        let id=TEMP_ID.fetch_add(1,Ordering::Relaxed);
        let temp=parent.join(format!(".ygg-vfs-{}-{id}",std::process::id()));
        let backup=parent.join(format!(".ygg-vfs-old-{}-{id}",std::process::id()));
        std::fs::create_dir(&temp).map_err(|e|{eprintln!("snapshot create {temp:?}: {e}");Error::io()})?;
        let populate=(||->Result<(),Error>{
            for rel in &dirs{std::fs::create_dir_all(temp.join(rel)).map_err(|_|Error::io())?;}
            for (rel,bytes) in files{
                let target=temp.join(&rel);
                if let Some(parent)=target.parent(){std::fs::create_dir_all(parent).map_err(|e|{eprintln!("snapshot mkdir {parent:?}: {e}");Error::io()})?;}
                std::fs::write(&target,bytes).map_err(|e|{eprintln!("snapshot write {target:?}: {e}");Error::io()})?;
                std::fs::OpenOptions::new().write(true).open(&target).and_then(|f|f.sync_all()).map_err(|e|{eprintln!("snapshot flush {target:?}: {e}");Error::io()})?;
            }
            Ok(())
        })();
        if let Err(error)=populate{let _=std::fs::remove_dir_all(&temp);return Err(error)}
        if root.exists(){std::fs::rename(&root,&backup).map_err(|e|{eprintln!("snapshot backup {root:?} to {backup:?}: {e}");let _=std::fs::remove_dir_all(&temp);Error::io()})?;}
        if let Err(e)=std::fs::rename(&temp,&root){ eprintln!("snapshot install {temp:?} to {root:?}: {e}");
            if backup.exists(){let _=std::fs::rename(&backup,&root);}
            let _=std::fs::remove_dir_all(&temp);
            return Err(Error::io());
        }
        if backup.exists(){std::fs::remove_dir_all(backup).map_err(|_|Error::io())?;}
        Ok(())
    }
    fn create_initial_dir(&self,path:&str)->Result<(),Error>{
        let path=normalise(path)?;let mut s=self.state.lock().unwrap();
        if s.entries.contains_key(&path){return match s.entries.get(&path){Some(Entry::Directory{..})=>Ok(()),_=>Err(Error::not_dir())}}
        let (parent,_)=split_parent(&path);if !matches!(s.entries.get(parent),Some(Entry::Directory{..})){return Err(Error::not_dir())}
        let inode=s.next_inode;s.next_inode+=1;s.entries.insert(path,Entry::Directory{inode,charged:false});Ok(())
    }
    fn create_guest_dir(&self,path:&str)->Result<(),Error>{
        let path=normalise(path)?;let mut s=self.state.lock().unwrap();
        if s.entries.contains_key(&path){return Err(Error::exist())}
        let(parent,_)=split_parent(&path);if !matches!(s.entries.get(parent),Some(Entry::Directory{..})){return Err(Error::not_dir())}
        if dir_count(&s)>=s.quotas.directory_count{self.exceeded.store(true,Ordering::SeqCst);return Err(no_space())}
        let inode=s.next_inode;s.next_inode+=1;s.entries.insert(path,Entry::Directory{inode,charged:true});Ok(())
    }
}

struct QuotaDir { fs:QuotaFs, base:String }
impl QuotaDir {
    fn path(&self,path:&str)->Result<String,Error>{let rel=normalise(path)?;if rel.is_empty(){return Ok(self.base.clone())}if self.base.is_empty(){Ok(rel)}else{Ok(format!("{}/{}",self.base,rel))}}
    fn writable_path(&self,path:&str)->bool{path=="work"||path.starts_with("work/")}
}

#[async_trait]
impl WasiDir for QuotaDir {
    fn as_any(&self)->&dyn Any{self}
    async fn open_file(&self,symlink_follow:bool,path:&str,oflags:OFlags,read:bool,write:bool,fdflags:FdFlags)->Result<OpenResult,Error>{
        let _ = symlink_follow; let full=self.path(path)?;
        if write && !self.writable_path(&full){return Err(Error::perm())}
        let mut s=self.fs.state.lock().unwrap();
        if oflags.contains(OFlags::DIRECTORY){return match s.entries.get(&full){Some(Entry::Directory{..})=>Ok(OpenResult::Dir(Box::new(QuotaDir{fs:self.fs.clone(),base:full}))),Some(_)=>Err(Error::not_dir()),None=>Err(Error::not_found())}}
        let existing=s.entries.get(&full).cloned();
        if existing.is_some() && oflags.contains(OFlags::EXCLUSIVE) && oflags.contains(OFlags::CREATE) { return Err(Error::exist()); }
        let inode=match existing{
            Some(Entry::File{inode})=>inode,Some(Entry::Directory{..})=>return Err(Error::not_dir()),
            None if oflags.contains(OFlags::CREATE)=>{
                if !write{return Err(Error::perm())}let(parent,_)=split_parent(&full);if !matches!(s.entries.get(parent),Some(Entry::Directory{..})){return Err(Error::not_dir())}
                if s.files.values().filter(|r|r.charged).count()>=s.quotas.file_count{self.fs.exceeded.store(true,Ordering::SeqCst);return Err(no_space())}
                let id=s.next_inode;s.next_inode+=1;s.files.insert(id,FileRecord{bytes:Vec::new(),links:1,opens:0,charged:true});s.entries.insert(full.clone(),Entry::File{inode:id});id
            },None=>return Err(Error::not_found())
        };
        if oflags.contains(OFlags::TRUNCATE){if !write{return Err(Error::perm())}let old=s.files.get(&inode).ok_or_else(Error::io)?.bytes.len();s.files.get_mut(&inode).unwrap().bytes.clear();s.used=s.used.saturating_sub(old);}
        s.files.get_mut(&inode).ok_or_else(Error::io)?.opens+=1;
        Ok(OpenResult::File(Box::new(QuotaFile{fs:self.fs.clone(),inode,offset:Mutex::new(0),flags:Mutex::new(fdflags),can_read:read,can_write:write})))
    }
    async fn create_dir(&self,path:&str)->Result<(),Error>{let full=self.path(path)?;if !self.writable_path(&full){return Err(Error::perm())}self.fs.create_guest_dir(&full)?;self.fs.sync_all()}
    async fn readdir(&self,cursor:ReaddirCursor)->Result<Box<dyn Iterator<Item=Result<ReaddirEntity,Error>>+Send>,Error>{
        let s=self.fs.state.lock().unwrap();let mut items=Vec::new();let start=self.base.clone();let base_len=if start.is_empty(){0}else{start.len()+1};
        let prefix=if start.is_empty(){String::new()}else{format!("{start}/")};
        for (path,e) in &s.entries{if path.is_empty()||path==&start{continue}let Some(rest)=path.get(base_len..)else{continue};if !path.starts_with(&prefix)||rest.is_empty()||rest.contains('/') {continue}
            let (inode,ft)=match e{Entry::Directory{inode,..}=>(*inode,FileType::Directory),Entry::File{inode}=>(*inode,FileType::RegularFile)};items.push((rest.to_string(),inode,ft));}
        items.sort_by(|a,b|a.0.cmp(&b.0));let from=usize::try_from(u64::from(cursor)).unwrap_or(usize::MAX).min(items.len());
        let rows=items.into_iter().enumerate().skip(from).map(|(i,(name,inode,filetype))|Ok(ReaddirEntity{next:ReaddirCursor::from((i+1) as u64),inode,name,filetype})).collect::<Vec<_>>();Ok(Box::new(rows.into_iter()))
    }
    async fn remove_dir(&self,path:&str)->Result<(),Error>{
        let full=self.path(path)?;if !self.writable_path(&full){return Err(Error::perm())}
        {let mut s=self.fs.state.lock().unwrap();if !matches!(s.entries.get(&full),Some(Entry::Directory{..})){return Err(Error::not_found())}
        if s.entries.keys().any(|p|p!=&full&&p.starts_with(&format!("{full}/"))){return Err(Errno::Notempty.into())}s.entries.remove(&full);}
        self.fs.sync_all()
    }
    async fn unlink_file(&self,path:&str)->Result<(),Error>{
        let full=self.path(path)?;if !self.writable_path(&full){return Err(Error::perm())}
        {let mut s=self.fs.state.lock().unwrap();let inode=match s.entries.remove(&full){Some(Entry::File{inode})=>inode,Some(e)=>{s.entries.insert(full,e);return Err(Errno::Isdir.into())},None=>return Err(Error::not_found())};
        let dead=if let Some(f)=s.files.get_mut(&inode){f.links=f.links.saturating_sub(1);f.links==0&&f.opens==0}else{false};if dead{if let Some(f)=s.files.remove(&inode){s.used=s.used.saturating_sub(f.bytes.len());}}}
        self.fs.sync_all()
    }
    async fn get_filestat(&self)->Result<Filestat,Error>{let s=self.fs.state.lock().unwrap();stat_for(&s,&self.base)}
    async fn get_path_filestat(&self,path:&str,_follow:bool)->Result<Filestat,Error>{let full=self.path(path)?;let s=self.fs.state.lock().unwrap();stat_for(&s,&full)}
    async fn rename(&self,path:&str,dest_dir:&dyn WasiDir,dest_path:&str)->Result<(),Error>{
        let Some(dest)=dest_dir.as_any().downcast_ref::<QuotaDir>()else{return Err(Error::not_supported())};if !Arc::ptr_eq(&self.fs.state,&dest.fs.state){return Err(Error::not_supported())}
        let src=self.path(path)?;let dst=dest.path(dest_path)?;if !self.writable_path(&src)||!dest.writable_path(&dst){return Err(Error::perm())}
        if dst.is_empty()||src==dst||dst.starts_with(&format!("{src}/")){return Err(Error::invalid_argument())}
        let mut s=self.fs.state.lock().unwrap();let Some(source)=s.entries.get(&src).cloned()else{return Err(Error::not_found())};let(parent,_)=split_parent(&dst);if !matches!(s.entries.get(parent),Some(Entry::Directory{..})){return Err(Error::not_dir())}
        if let Some(old)=s.entries.get(&dst).cloned(){
            match (&source,&old){
                (Entry::File{..},Entry::Directory{..})=>return Err(Errno::Isdir.into()),
                (Entry::Directory{..},Entry::File{..})=>return Err(Errno::Notdir.into()),
                (Entry::Directory{..},Entry::Directory{..}) if s.entries.keys().any(|p|p.starts_with(&format!("{dst}/")))=>return Err(Errno::Notempty.into()),
                _=>{}
            }
            s.entries.remove(&dst);
            if let Entry::File{inode}=old{if let Some(f)=s.files.get_mut(&inode){f.links=f.links.saturating_sub(1);if f.links==0&&f.opens==0{let f=s.files.remove(&inode).unwrap();s.used=s.used.saturating_sub(f.bytes.len());}}}
        }
        match source{Entry::File{inode}=>{s.entries.remove(&src);s.entries.insert(dst,Entry::File{inode});},Entry::Directory{..}=>{let moving=s.entries.iter().filter(|(p,_)|*p==&src||p.starts_with(&format!("{src}/"))).map(|(p,e)|(p.clone(),e.clone())).collect::<Vec<_>>();for(p,_)in &moving{s.entries.remove(p);}for(p,e)in moving{let suffix=p.strip_prefix(&src).unwrap();s.entries.insert(format!("{dst}{suffix}"),e);}}}
        drop(s);self.fs.sync_all()
    }
}

struct QuotaFile { fs:QuotaFs, inode:u64, offset:Mutex<u64>, flags:Mutex<FdFlags>, can_read:bool, can_write:bool }
impl Drop for QuotaFile{fn drop(&mut self){if let Ok(mut s)=self.fs.state.lock(){if let Some(f)=s.files.get_mut(&self.inode){f.opens=f.opens.saturating_sub(1);if f.opens==0&&f.links==0{if let Some(f)=s.files.remove(&self.inode){s.used=s.used.saturating_sub(f.bytes.len());}}}}if self.can_write{let _=self.fs.sync_all();}}}
#[async_trait]
impl WasiFile for QuotaFile {
    fn as_any(&self)->&dyn Any{self}
    async fn get_filetype(&self)->Result<FileType,Error>{Ok(FileType::RegularFile)}
    async fn datasync(&self)->Result<(),Error>{self.fs.sync_all()}
    async fn sync(&self)->Result<(),Error>{self.fs.sync_all()}
    async fn get_fdflags(&self)->Result<FdFlags,Error>{Ok(*self.flags.lock().unwrap())}
    async fn set_fdflags(&mut self,flags:FdFlags)->Result<(),Error>{*self.flags.lock().unwrap()=flags;Ok(())}
    async fn get_filestat(&self)->Result<Filestat,Error>{let s=self.fs.state.lock().unwrap();let f=s.files.get(&self.inode).ok_or_else(Error::badf)?;Ok(Filestat{device_id:1,inode:self.inode,filetype:FileType::RegularFile,nlink:f.links as u64,size:f.bytes.len() as u64,atim:None,mtim:None,ctim:None})}
    async fn set_filestat_size(&self,size:u64)->Result<(),Error>{if !self.can_write{return Err(Error::badf())}self.resize(size)?;self.fs.sync_all()}
    async fn advise(&self,_offset:u64,_len:u64,_advice:Advice)->Result<(),Error>{Ok(())}
    async fn read_vectored<'a>(&self,buffs:&mut[IoSliceMut<'a>])->Result<u64,Error>{if !self.can_read{return Err(Error::badf())}let mut pos=self.offset.lock().unwrap();let n=self.read_at(buffs,*pos)?;*pos=pos.saturating_add(n);Ok(n)}
    async fn read_vectored_at<'a>(&self,buffs:&mut[IoSliceMut<'a>],offset:u64)->Result<u64,Error>{if !self.can_read{return Err(Error::badf())}self.read_at(buffs,offset)}
    async fn write_vectored<'a>(&self,buffs:&[IoSlice<'a>])->Result<u64,Error>{if !self.can_write{return Err(Error::badf())}let append=self.flags.lock().unwrap().contains(FdFlags::APPEND);let mut pos=self.offset.lock().unwrap();let offset=if append{self.file_size()?}else{*pos};let n=self.write_at(buffs,offset)?;*pos=offset.saturating_add(n);Ok(n)}
    async fn write_vectored_at<'a>(&self,buffs:&[IoSlice<'a>],offset:u64)->Result<u64,Error>{if !self.can_write{return Err(Error::badf())}self.write_at(buffs,offset)}
    async fn seek(&self,pos:SeekFrom)->Result<u64,Error>{let size=self.file_size()?;let mut offset=self.offset.lock().unwrap();let next=match pos{SeekFrom::Start(x)=>i128::from(x),SeekFrom::Current(x)=>i128::from(*offset)+i128::from(x),SeekFrom::End(x)=>i128::from(size)+i128::from(x)};if next<0||next>i128::from(u64::MAX){return Err(Error::invalid_argument())}*offset=next as u64;Ok(*offset)}
    async fn peek(&self,buf:&mut[u8])->Result<u64,Error>{let offset=*self.offset.lock().unwrap();let mut slices=[IoSliceMut::new(buf)];self.read_vectored_at(&mut slices,offset).await}
    fn num_ready_bytes(&self)->Result<u64,Error>{let s=self.fs.state.lock().unwrap();let f=s.files.get(&self.inode).ok_or_else(Error::badf)?;let off=*self.offset.lock().unwrap() as usize;Ok(f.bytes.len().saturating_sub(off) as u64)}
}
impl QuotaFile {
    fn file_size(&self)->Result<u64,Error>{let s=self.fs.state.lock().unwrap();Ok(s.files.get(&self.inode).ok_or_else(Error::badf)?.bytes.len() as u64)}
    fn read_at(&self,buffs:&mut[IoSliceMut<'_>],offset:u64)->Result<u64,Error>{let s=self.fs.state.lock().unwrap();let data=&s.files.get(&self.inode).ok_or_else(Error::badf)?.bytes;let mut off=usize::try_from(offset).unwrap_or(usize::MAX).min(data.len());let mut total=0;for b in buffs{let n=b.len().min(data.len().saturating_sub(off));b[..n].copy_from_slice(&data[off..off+n]);off+=n;total+=n;if n<b.len(){break}}Ok(total as u64)}
    fn write_at(&self,buffs:&[IoSlice<'_>],offset:u64)->Result<u64,Error>{let start=usize::try_from(offset).map_err(|_|Error::too_big())?;let len:usize=buffs.iter().map(|b|b.len()).sum();let end=start.checked_add(len).ok_or_else(Error::too_big)?;let mut s=self.fs.state.lock().unwrap();let old=s.files.get(&self.inode).ok_or_else(Error::badf)?.bytes.len();let new=old.max(end);if new>s.quotas.file_bytes||s.used.saturating_add(new-old)>s.quotas.storage_bytes{self.fs.exceeded.store(true,Ordering::SeqCst);return Err(no_space())}if new>old{s.used+=new-old}let f=s.files.get_mut(&self.inode).unwrap();if new>old{f.bytes.resize(new,0)}let mut off=start;for b in buffs{f.bytes[off..off+b.len()].copy_from_slice(b);off+=b.len()}Ok(len as u64)}
    fn resize(&self,size:u64)->Result<(),Error>{let size=usize::try_from(size).map_err(|_|Error::too_big())?;let mut s=self.fs.state.lock().unwrap();let old=s.files.get(&self.inode).ok_or_else(Error::badf)?.bytes.len();if size>s.quotas.file_bytes||s.used.saturating_add(size.saturating_sub(old))>s.quotas.storage_bytes{self.fs.exceeded.store(true,Ordering::SeqCst);return Err(no_space())}s.files.get_mut(&self.inode).unwrap().bytes.resize(size,0);s.used=s.used-old+size;Ok(())}
}

fn normalise(path:&str)->Result<String,Error>{
    if path.contains('\\') || path.contains(':') { return Err(Error::not_found()); }
    if path.len()>240 || path.contains('\0') { return Err(Error::name_too_long()); }
    let mut parts=Vec::new();
    for part in path.split('/') {
        if part.is_empty()||part=="." { continue; }
        if part==".."||part.len()>80||part.ends_with('.')||part.ends_with(' ')||part.chars().any(|c|c<' '||"<>\"|?*".contains(c)) { return Err(Error::perm()); }
        parts.push(part);
    }
    Ok(parts.join("/"))
}
fn split_parent(path:&str)->(&str,&str){match path.rsplit_once('/'){Some((p,n))=>(p,n),None=>("",path)}}
fn dir_count(s:&State)->usize{s.entries.values().filter(|e|matches!(e,Entry::Directory{charged:true,..})).count()}
fn no_space()->Error{Errno::Nospc.into()}
fn stat_for(s:&State,path:&str)->Result<Filestat,Error>{match s.entries.get(path){Some(Entry::Directory{inode,..})=>Ok(Filestat{device_id:1,inode:*inode,filetype:FileType::Directory,nlink:1,size:0,atim:None,mtim:None,ctim:None}),Some(Entry::File{inode})=>{let f=s.files.get(inode).ok_or_else(Error::io)?;Ok(Filestat{device_id:1,inode:*inode,filetype:FileType::RegularFile,nlink:f.links as u64,size:f.bytes.len() as u64,atim:None,mtim:None,ctim:None})},None=>Err(Error::not_found())}}

#[cfg(test)]
mod tests {
    use super::*;

    fn fs() -> QuotaFs {
        let fs=QuotaFs::new(Quotas{storage_bytes:8,file_bytes:6,file_count:2,directory_count:4});
        fs.insert_dir("work").unwrap();
        fs
    }

    #[test]
    fn writes_are_atomic_at_storage_and_file_boundaries() {
        let fs=fs(); fs.insert_file("work/a",b"1234",false).unwrap();
        let inode=match fs.state.lock().unwrap().entries.get("work/a").unwrap(){Entry::File{inode}=>*inode,_=>unreachable!()};
        let file=QuotaFile{fs:fs.clone(),inode,offset:Mutex::new(0),flags:Mutex::new(FdFlags::empty()),can_read:true,can_write:true};
        let too_large=[IoSlice::new(b"567890")];
        assert!(file.write_at(&too_large,4).is_err());
        assert_eq!(fs.read_file("work/a").unwrap(),b"1234");
        let exact=[IoSlice::new(b"56")];
        assert_eq!(file.write_at(&exact,4).unwrap(),2);
        assert_eq!(fs.read_file("work/a").unwrap(),b"123456");
        assert_eq!(fs.state.lock().unwrap().used,6);
        assert!(fs.exceeded());
    }

    #[test]
    fn resize_and_new_files_preserve_quota_accounting() {
        let fs=fs(); fs.insert_file("work/a",b"1234",false).unwrap();
        let inode=match fs.state.lock().unwrap().entries.get("work/a").unwrap(){Entry::File{inode}=>*inode,_=>unreachable!()};
        let file=QuotaFile{fs:fs.clone(),inode,offset:Mutex::new(0),flags:Mutex::new(FdFlags::empty()),can_read:true,can_write:true};
        assert!(file.resize(7).is_err());
        assert_eq!(fs.state.lock().unwrap().used,4);
        assert!(fs.insert_file("work/b",b"56789",false).is_err());
        assert_eq!(fs.state.lock().unwrap().used,4);
        assert_eq!(fs.read_file("work/a").unwrap(),b"1234");
    }

    #[test]
    fn parent_traversal_is_rejected() {
        assert!(normalise("work/../secret").is_err());
        assert!(normalise("work\\secret").is_err());
    }

    #[test]
    fn persistent_snapshot_replaces_the_work_tree_atomically() {
        let root=std::env::temp_dir().join(format!("ygg-vfs-test-{}",std::process::id()));
        let _=std::fs::remove_dir_all(&root);
        let work=root.join("work");std::fs::create_dir_all(&work).unwrap();
        let fs=QuotaFs::with_persistence(Quotas{storage_bytes:32,file_bytes:16,file_count:4,directory_count:4},work.clone());
        fs.insert_dir("work").unwrap();fs.insert_file("work/save.json",b"old",false).unwrap();fs.sync_all().unwrap();
        let inode=match fs.state.lock().unwrap().entries.get("work/save.json").unwrap(){Entry::File{inode}=>*inode,_=>unreachable!()};
        let file=QuotaFile{fs:fs.clone(),inode,offset:Mutex::new(0),flags:Mutex::new(FdFlags::empty()),can_read:true,can_write:true};
        file.write_at(&[IoSlice::new(b"new")],0).unwrap();fs.sync_all().unwrap();
        assert_eq!(std::fs::read(work.join("save.json")).unwrap(),b"new");
        drop(file);std::fs::remove_dir_all(root).unwrap();
    }
}
