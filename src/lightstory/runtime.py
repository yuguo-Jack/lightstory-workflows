"""Explicit service plans and owned-process lifecycle; no automatic activation."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from .config import read_json
from . import workflows


def backend_command_matches(command, source, port):
    args=list(map(str,command))
    # Match the script and option as distinct arguments, not substrings of unrelated paths or numbers.
    script=Path(source)/'main.py'
    if args.count('--port')!=1:
        return False
    index=args.index('--port')
    entry=next((arg for arg in args[1:index] if not arg.startswith('-')),None)
    return args[index+1:index+2]==[str(port)] and entry is not None and Path(entry)==script


def owned_listener(cfg, record):
    """Check the backend *and* its loopback listener before changing a live queue."""
    import psutil
    parsed=urlsplit(cfg.url)
    port=record.get('port')
    if (record.get('owner')!='lightstory start' or record.get('source')!=str(cfg.comfy)
            or port!=parsed.port or record.get('url',cfg.url)!=cfg.url):
        raise ValueError('Process record does not match the configured backend and endpoint')
    root=psutil.Process(record['pid'])
    if record.get('create_time') and abs(root.create_time()-record['create_time'])>0.05:
        raise ValueError('Recorded PID has been reused')
    if not backend_command_matches(root.cmdline(),cfg.comfy,port):
        raise ValueError('Process command does not match configured ComfyUI')
    addresses={'127.0.0.1','::1'} if parsed.hostname=='localhost' else {parsed.hostname}
    listeners={c.pid for c in psutil.net_connections(kind='tcp') if c.status=='LISTEN'
               and c.laddr.port==port and c.laddr.ip in addresses}
    if len(listeners)!=1 or None in listeners:
        raise ValueError('Cannot identify a unique managed ComfyUI listener')
    pid=listeners.pop()
    listener=root if pid==root.pid else psutil.Process(pid)
    if pid!=root.pid and (root.pid not in [p.pid for p in listener.parents()]
                          or not backend_command_matches(listener.cmdline(),cfg.comfy,port)):
        raise ValueError('ComfyUI listener does not belong to the recorded backend')
    return root,listener


def start_plan(cfg, profile="Balanced", guard=True):
    if profile not in {"Default", "Balanced", "Conservative", "PixalStable"}: raise ValueError("Unknown startup profile")
    if not cfg.comfy or not (cfg.comfy / "main.py").is_file(): raise ValueError("Configure an installed ComfyUI root containing main.py")
    executable=cfg.executable('comfyui_python')
    if not executable or not Path(executable).is_file(): raise ValueError('Configure the existing ComfyUI Python interpreter')
    parsed=urlsplit(cfg.url);port=parsed.port
    if not port or parsed.path or parsed.scheme!='http':
        raise ValueError('Managed startup needs a local HTTP URL with an explicit port and no path')
    args=[executable,'-u',str(cfg.comfy/'main.py'),'--listen',parsed.hostname,'--port',str(port),
          '--models-directory',str(cfg.models),'--input-directory',str(cfg.inputs),'--output-directory',str(cfg.outputs),
          '--temp-directory',str(cfg.runtime/'temp'),'--disable-auto-launch','--disable-partner-nodes','--reserve-vram','1.5']
    if profile in {'Balanced','Conservative','PixalStable'}:
        args[args.index('--reserve-vram')+1]='4'
        args += ['--use-split-cross-attention' if profile=='PixalStable' else '--use-pytorch-cross-attention','--disable-async-offload','--disable-pinned-memory','--disable-cuda-malloc','--cache-none']
    if profile=='Balanced':args += ['--enable-dynamic-vram','--fast-disk']
    if profile=='Conservative':args += ['--disable-dynamic-vram']
    return {'profile':profile,'port':port,'command':args,'cwd':str(cfg.comfy),'guard':guard and sys.platform=='win32','runtime':str(cfg.runtime),'applied':False}


def save_process_record(cfg, record):
    # The guard may read this file while its own PID is being added.
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=cfg.runtime,delete=False) as tmp:
        json.dump(record,tmp,indent=2)
        tmp.write('\n')
    Path(tmp.name).replace(cfg.runtime/'process.json')


def start(cfg, profile='Balanced', *, apply=False, guard=True):
    plan=start_plan(cfg,profile,guard)
    if not apply:return plan
    try:
        stats=workflows.http(cfg,'/system_stats')
    except ConnectionRefusedError:
        pass
    except OSError as exc:
        if not isinstance(getattr(exc,'reason',None),ConnectionRefusedError):
            raise RuntimeError('Cannot confirm the ComfyUI endpoint is free') from exc
    else:
        if not isinstance(stats,dict) or not isinstance(stats.get('system'),dict):
            raise ValueError('Configured endpoint is not returning ComfyUI system statistics')
        return {'reused':True,'url':cfg.url,'profile_changed':False}
    try:
        import psutil
    except ImportError as error:
        if plan['guard']:
            raise RuntimeError('Memory guard requires system-Python psutil; install the windows extra first') from error
        psutil=None
    previous=read_json(cfg.runtime/'process.json',{})
    if psutil and previous.get('owner')=='lightstory start':
        try:
            worker=psutil.Process(previous['pid'])
            if backend_command_matches(worker.cmdline(),previous['source'],previous['port']):
                raise RuntimeError('A managed backend is still starting or running. Check its logs and endpoint before restarting.')
        except psutil.NoSuchProcess:
            pass
        except psutil.Error as exc:
            raise RuntimeError('Cannot verify the previously recorded process') from exc
    # Validate this version's flags before starting; a missing flag is a setup error, not permission to downgrade the profile.
    help_=subprocess.run([plan['command'][0],str(cfg.comfy/'main.py'),'--help'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
    if help_.returncode:raise RuntimeError('ComfyUI --help failed; inspect its environment first')
    unsupported=[x for x in plan['command'] if x.startswith('--') and x not in help_.stdout]
    if unsupported:raise ValueError('Configured ComfyUI version lacks required flags: '+', '.join(unsupported))
    env=os.environ.copy();env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',LIGHTSTORY_ROOT=str(cfg.repository),LIGHTSTORY_CONFIG=str(cfg.file))
    env['PYTHONPATH']=str(cfg.repository/'src')+os.pathsep+env.get('PYTHONPATH','')
    dirs={'TEMP':'temp/system','TMP':'temp/system','TMPDIR':'temp/system','TORCHINDUCTOR_CACHE_DIR':'temp/torchinductor','TRITON_CACHE_DIR':'temp/triton','CUDA_CACHE_PATH':'temp/cuda','COMFYUI_H3_CACHE_DIR':'cache/h3','MPLCONFIGDIR':'matplotlib','YOLO_CONFIG_DIR':'yolo'}
    for key,tail in dirs.items():
        path=cfg.runtime/tail;path.mkdir(parents=True,exist_ok=True);env[key]=str(path)
    cache=cfg.path('model_cache_root')
    if cache:env.update(HF_HOME=str(cache/'huggingface'),TORCH_HOME=str(cache/'torch'))
    env['OPENBLAS_NUM_THREADS']='1'
    logs=cfg.runtime/'logs';logs.mkdir(parents=True,exist_ok=True)
    timestamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=logs/(timestamp+'.stdout.log');err=logs/(timestamp+'.stderr.log')
    kwargs={'creationflags':subprocess.CREATE_NO_WINDOW} if sys.platform=='win32' else {'start_new_session':True}
    with out.open('ab') as stdout,err.open('ab') as stderr:
        worker=subprocess.Popen(plan['command'],cwd=cfg.comfy,env=env,stdout=stdout,stderr=stderr,**kwargs)
    record={'owner':'lightstory start','pid':worker.pid,'source':str(cfg.comfy),'url':cfg.url,'port':plan['port'],'profile':profile,'arguments':plan['command'][1:],'started_at':time.time(),'stdout':str(out),'stderr':str(err)}
    if psutil:
        try:
            record['create_time']=psutil.Process(worker.pid).create_time()
        except (OSError,psutil.Error) as exc:
            save_process_record(cfg,record)
            raise RuntimeError(f'Cannot identify started backend {worker.pid}. Check {err}') from exc
    save_process_record(cfg,record)
    if plan['guard']:
        with (logs/(timestamp+'.guard.log')).open('ab') as log:
            helper=subprocess.Popen([sys.executable,'-B','-X','utf8',str(cfg.repository/'adapters/comfyui/runtime/memory_guard.py'),
                                     '--port',str(plan['port']),'--backend-pid',str(worker.pid)],env=env,stdout=log,stderr=log,**kwargs)
        record['guard_pid']=helper.pid
        save_process_record(cfg,record)
    return {'applied':True,'process':record,'ready':False,'next':'Wait for /system_stats and check startup logs; process creation alone is not startup success.'}


def stop(cfg, *, apply=False, cancel=False):
    record=read_json(cfg.runtime/'process.json',{})
    if not record:return {'stopped':False,'reason':'No owned process record; use the application that launched the service'}
    if record.get('owner')!='lightstory start' or record.get('source')!=str(cfg.comfy):raise ValueError('Process record is not owned by this configuration')
    if not apply:return {'applied':False,'record':record,'cancel_running':cancel}
    try:import psutil
    except ImportError as e:raise RuntimeError('Install psutil to verify owned PID identity before stopping') from e
    try:
        root,_=owned_listener(cfg,record)
    except psutil.NoSuchProcess as exc:
        if exc.pid==record['pid']:return {'stopped':False,'already_exited':True}
        raise RuntimeError('Backend listener changed during verification') from exc
    except psutil.Error as exc:
        raise RuntimeError('Cannot verify the managed backend') from exc
    try:
        running,pending=workflows.queue_entries(workflows.http(cfg,'/queue'))
        if (running or pending) and not cancel:raise ValueError('Backend has work; preserve it or explicitly pass --cancel')
        if pending:workflows.http(cfg,'/queue',{'delete':[x[1] for x in pending]})
        if running:workflows.http(cfg,'/interrupt',{})
    except OSError as exc:
        raise RuntimeError('Cannot read or update the queue. Backend left running.') from exc
    processes=root.children(recursive=True)+[root]
    guard_pid=record.get('guard_pid')
    if guard_pid:
        try:
            g=psutil.Process(guard_pid)
            args=g.cmdline()
            if (str(cfg.repository/'adapters/comfyui/runtime/memory_guard.py') in args
                    and args[-2:]==['--backend-pid',str(root.pid)]):processes.append(g)
        except psutil.NoSuchProcess:pass
    try:
        for p in processes:
            try:
                p.terminate()
            except psutil.NoSuchProcess:
                continue
        stopped,alive=psutil.wait_procs(processes,timeout=5)
    except psutil.Error as exc:
        raise RuntimeError('Unable to stop the managed backend completely') from exc
    if alive:
        raise RuntimeError(f'Managed processes still running: {[p.pid for p in alive]}')
    return {'stopped':True,'pids':[p.pid for p in stopped],'record_retained':True}
