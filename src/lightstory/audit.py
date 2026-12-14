"""Release and readiness checks with explicit evidence boundaries."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote
from .config import read_json
from . import dependencies, models, workflows


PUBLIC_MEDIA={'docs/film/assets/lightstory-intro.mp4','media/product-film/assets/soundtrack.m4a'}
PRIVATE_EXTENSIONS={'.safetensors','.ckpt','.pkl','.pt','.pth','.npz','.blend','.blend1','.fbx','.glb',
                    '.mp4','.mov','.webm','.mkv','.avi','.m4v','.wav','.flac','.mp3','.m4a','.aac','.ogg','.opus','.dmp'}


def package_files(root):
    # Prune local state and dependency caches before walking their contents.
    excluded={'.git','.local','.lightstory','__pycache__','.hyperframes','node_modules','.venv','venv'}
    for parent,dirs,files in os.walk(root):
        dirs[:]=[d for d in dirs if d not in excluded and not d.endswith('.egg-info')]
        for name in files:
            path=Path(parent)/name
            if name in {'task_plan.md','findings.md','progress.md'}:
                continue
            if path.parent==root/'config' and (name.startswith('local') or name.endswith('.private.json')):
                continue
            yield path


def document_links(root):
    """Source-layout links; H3 prefixes use their explicit assembled layout."""
    broken=[];checked=0;installed=0
    class Hrefs(HTMLParser):
        def __init__(self):super().__init__();self.links=[]
        def handle_starttag(self,tag,attrs):
            self.links += [value for key,value in attrs if key=='href' and value]
    for p in package_files(root):
        relative=p.relative_to(root)
        if p.suffix not in {'.md','.html'}:continue
        text=p.read_text('utf-8-sig')
        if p.suffix=='.html':
            parser=Hrefs();parser.feed(text);links=parser.links
        else:links=re.findall(r'\[[^\]]*\]\(([^)]+)\)',text)
        for raw in links:
            link=raw.strip().strip('<>').split(' "',1)[0]
            if not link or link.startswith('#') or re.match(r'[A-Za-z][\w+.-]*:',link):continue
            link=unquote(link.split('#',1)[0].split('?',1)[0])
            if not link:continue
            if relative.parent.as_posix()=='third_party/overlays/minimax-h3' and p.name!='README.md':
                if link=='../video-production-workflows/references/h3-skill-adaptation.md':
                    installed+=1;continue
            checked+=1
            target=(p.parent/link).resolve()
            if not target.is_relative_to(root) or not target.exists():broken.append({'source':relative.as_posix(),'target':raw})
    return {'checked':checked,'overlay_install_time_links':installed,'broken':broken}


def workflow_errors(row, api, ui, requirements):
    """Compare the portable flat graphs. Dynamic widgets still need live frontend readback."""
    errors = []
    if not isinstance(api, dict) or not api or not all(
        isinstance(n, dict) and isinstance(n.get('class_type'), str) and isinstance(n.get('inputs'), dict)
        for n in api.values()
    ):
        return ['Invalid API graph']
    classes = {n['class_type'] for n in api.values()}
    if not isinstance(requirements, list) or not all(isinstance(x,str) for x in requirements) or set(requirements) != classes:
        errors.append('Node requirements differ from API graph')
    if not isinstance(ui, dict) or not isinstance(ui.get('nodes'), list) or not isinstance(ui.get('links'), list):
        return errors + ['Invalid UI graph']

    for label, graph in (('API', api), ('UI', ui)):
        uploads = set(re.findall(r'UPLOAD_[\w.-]+', json.dumps(graph, ensure_ascii=False)))
        if uploads != set(row.get('required_uploads', [])):
            errors.append(f'{label} upload placeholders differ from catalog')

    expected = {}
    for identifier, node in api.items():
        for key, value in node['inputs'].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and type(value[1]) is int:
                if value[0] not in api or value[1] < 0:
                    errors.append(f'Dangling API link at {identifier}.{key}')
                expected[identifier, key] = tuple(value)

    try:
        nodes = {str(n['id']): n for n in ui['nodes']}
        actual = {i: n['type'] for i, n in nodes.items() if n['type'] not in ('Note', 'MarkdownNote')}
        if len(nodes) != len(ui['nodes']) or actual != {i: n['class_type'] for i, n in api.items()}:
            errors.append('UI node IDs or types differ from API graph')
        edges = {}
        seen = set()
        for edge in ui['links']:
            link, origin, slot, target, index, _ = edge
            if link in seen or slot < 0 or index < 0:
                raise ValueError('Invalid UI link')
            seen.add(link)
            socket = nodes[str(target)]['inputs'][index]
            if socket['link'] != link or link not in nodes[str(origin)]['outputs'][slot]['links']:
                errors.append(f'Inconsistent UI socket for link {link}')
            edges[str(target), socket['name']] = (str(origin), slot)
        if edges != expected or len(edges) != len(seen):
            errors.append('UI connections differ from API graph')
    except (KeyError, IndexError, TypeError, ValueError):
        errors.append('Malformed UI node or link')
    return errors


def validate(cfg):
    root=cfg.repository;errors=[];rows=workflows.catalog(cfg);classes=set();files=0
    required=[f'adapters/comfyui/runtime/{name}.py' for name in ['memory_guard','owned_working_set','inspect_glb','inspect_rigged_glb']]
    required+=['adapters/motion2mixamorig/run.ps1','adapters/motion2mixamorig/restore_materials.py','skills/runtime-map.md','docs/overview.html']
    errors+=['Missing execution/document resource: '+name for name in required if not (root/name).is_file()]
    requirements=read_json(root/'workflows/node-requirements.json')
    registered=set()
    for row in rows:
        name=row['model']+'/'+row['function']
        if name in registered:
            errors.append('Duplicate workflow: '+name)
        registered.add(name)
        graphs={}
        for key,folder in [('api','api'),('workflow','ui')]:
            p=(root/row[key]).resolve()
            if not p.is_relative_to(root/'workflows'/folder) or not p.is_file():
                errors.append('Missing/outside workflow: '+row[key])
                continue
            try:
                graphs[key]=read_json(p)
            except ValueError:
                errors.append('Invalid JSON: '+row[key])
                continue
            files+=1
        if len(graphs)==2:
            api=graphs['api']
            problems=workflow_errors(row,api,graphs['workflow'],requirements.get(name))
            errors.extend(f'{name}: {problem}' for problem in problems)
            if not problems:
                classes.update(n['class_type'] for n in api.values())
    errors.extend('Stale node requirements: '+key for key in sorted(set(requirements)-registered))
    req=read_json(root/'workflows/node-providers.json')
    errors += ['Missing node provider: '+x for x in classes if x not in req]
    weightrows=models.registry(cfg);known={Path(x['relative_path']).name for x in weightrows}
    errors += ['Missing model provenance: '+x for x in read_json(root/'workflows/required-model-files.json') if Path(x).name not in known]
    for x in weightrows:
        if not re.fullmatch('[0-9a-f]{64}',x.get('sha256') or ''):errors.append('Invalid model checksum: '+x['id'])
        if Path(x['relative_path']).is_absolute() or '..' in Path(x['relative_path']).parts:errors.append('Unsafe model destination: '+x['id'])
    for dep in dependencies.registry(cfg):
        if dep['kind']=='git' and not re.fullmatch('[0-9a-f]{40}',dep.get('revision','')):errors.append('Unpinned dependency: '+dep['id'])
        for patch in dep.get('patches',[]):
            p=root/patch['path']
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=patch['sha256']:errors.append('Patch checksum mismatch: '+patch['path'])
    sensitive=[];code=0
    for p in package_files(root):
        if p.suffix=='.py':
            code+=1
            try:ast.parse(p.read_text('utf-8-sig'),filename=str(p))
            except SyntaxError as e:errors.append('Python parse: '+str(e))
        relative=p.relative_to(root).as_posix()
        if p.suffix.lower() in PRIVATE_EXTENSIONS and relative not in PUBLIC_MEDIA:sensitive.append(relative)
        if p.suffix.lower() in {'.md','.json','.py','.ps1','.yml','.yaml','.toml','.txt','.html','.patch'}:
            text=p.read_text('utf-8-sig',errors='replace')
            pattern = r'C:[\\/]+Users[\\/]+Administrator|hf_[A-Za-z0-9]{25,}|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{20,}|' + 'xsec_' + 'token='
            host_path=str(root).replace('\\','/').casefold()
            normalized=text.replace('\\\\','/').replace('\\','/').casefold()
            if re.search(pattern,text,re.I) or host_path in normalized:sensitive.append(p.relative_to(root).as_posix())
    errors+=['Review public-file privacy/content: '+x for x in sensitive]
    links=document_links(root)
    errors+=['Broken document link: '+x['source']+' -> '+x['target'] for x in links['broken']]
    return {'passed':not errors,'errors':errors,'workflows':len(rows),'UI_API_JSON_checked':files,'required_node_types':len(classes),'model_records':len(weightrows),'python_files_parsed':code,'document_links_checked':links['checked'],'overlay_install_time_links':links['overlay_install_time_links'],'scope':'Static portable package checks only; no model inference, editor launch, provider login or paid operation.'}


def doctor(cfg, *, online=False, workflow=None):
    row=workflows.resolve(cfg,workflow) if workflow else None
    result={'configuration':cfg.summary(),'python':sys.version.split()[0],
            'executables':{x:{'path':cfg.executable(x,x if x in {'ffmpeg','ffprobe','git'} else None),'present':bool(cfg.executable(x,x if x in {'ffmpeg','ffprobe','git'} else None) and Path(cfg.executable(x,x if x in {'ffmpeg','ffprobe','git'} else None)).is_file())} for x in ['git','ffmpeg','ffprobe','blender','comfyui_python','unreal_editor','motion_python']},
            'dependencies':[{"id":x['id'],"pinned_checkout_present":dependencies.verify(cfg,x)} for x in dependencies.registry(cfg)],
            'native_plugins':{'game_studio':'discover in your agent client; not implied by files','unreal_mcp':'requires editor project and a successful live read-only call','capcut':'requires this client/account integration or the documented local editing route'},'gpu_inference_tested':False}
    if online:
        status=workflows.status(cfg);result['comfyui']=status
        if status.get('service_ready'):
            info=workflows.http(cfg,'/object_info')
            classes=read_json(cfg.repository/'workflows/node-requirements.json')
            needed=classes[row['model']+'/'+row['function']] if row else sorted({x for v in classes.values() for x in v})
            result['missing_node_types']=[x for x in needed if x not in info]
    if row:
        result['models']=models.inspect(cfg,models.selection(cfg,workflow=workflow))
        result['required_media_uploads']=row.get('required_uploads',[])
    return result
