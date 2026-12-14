"""Export a registered native UI/API library into a NEW review snapshot."""
import hashlib
import json
from pathlib import Path
import re
from .config import read_json, write_new, contained

MEDIA={'.png','.jpg','.jpeg','.webp','.gif','.bmp','.tiff','.tif','.exr','.avif','.heic',
       '.mp4','.mov','.webm','.mkv','.avi','.m4v','.wav','.mp3','.flac','.m4a','.aac','.ogg','.opus',
       '.glb','.gltf','.fbx','.blend'}
LOCAL_PATH=re.compile(r"""(?<![\w:])(?:[A-Za-z]:[\\/]|/(?:Users|home)/|\\\\)[^\r\n`<>"']+""")


def export(cfg, source_catalog, out):
    source_catalog=Path(source_catalog).expanduser().resolve();out=Path(out).expanduser().absolute()
    if out.exists():raise FileExistsError('Use a new snapshot directory; existing sources are preserved')
    source=read_json(source_catalog)
    if not isinstance(source,list):raise ValueError('Source catalog must be a list of registered model/function/API/UI entries')
    replacements={}
    for path, marker in [(source_catalog.parent.parent,'${LEGACY_MANAGEMENT_ROOT}'), (cfg.comfy,'${COMFYUI_ROOT}')]:
        if path and path!=path.parent:
            replacements.update({str(path):marker,path.as_posix():marker})
    def scrub_paths(text):
        for old,new in sorted(replacements.items(),key=lambda x:-len(x[0])):
            text=text.replace(old,new)
        return LOCAL_PATH.sub('${LOCAL_PATH}',text)
    rows=[];planned=[]
    for row in source:
        model,function=row['model'],row['function']
        for fragment in [model,function]:
            if Path(fragment).is_absolute() or '..' in Path(fragment.replace('\\','/')).parts or ':' in fragment:raise ValueError('Unsafe source catalog function')
        media={}
        def scrub(v):
            if isinstance(v,dict):return {k:scrub(x) for k,x in v.items() if k not in {'nodeOutputs','last_outputs','workflowRendererVersion'}}
            if isinstance(v,list):return [scrub(x) for x in v]
            if not isinstance(v,str):return v
            stripped=v.strip()
            if stripped.lower().startswith('data:'):return ''
            if stripped.startswith(('{','[')):
                try:return json.dumps(scrub(json.loads(v)),ensure_ascii=False)
                except ValueError:pass
            ext=Path(stripped.split('?',1)[0].split('#',1)[0]).suffix.lower()
            if ext in MEDIA and not stripped.lower().startswith(('http://','https://')):
                media.setdefault(v,f'UPLOAD_{len(media)+1}{ext}');return media[v]
            return scrub_paths(v)
        api_source=Path(row['api']);ui_source=Path(row['workflow'])
        if not api_source.is_file() or not ui_source.is_file():raise FileNotFoundError('Source registered UI/API is missing')
        graph=scrub(read_json(api_source));ui=scrub(read_json(ui_source))
        api_rel=f'workflows/api/{model}/{function}.api.json';ui_rel=f'workflows/ui/{model}/{function}.json'
        for rel,value in [(api_rel,graph),(ui_rel,ui)]:
            contained(out/rel,out);planned.append((out/rel,value))
        rows.append({'model':model,'function':function,'api':api_rel,'workflow':ui_rel,'legacy_functions':scrub(row.get('legacy_functions',[])),
                     'weights':scrub(row.get('weights',[])),'content_label':scrub(row.get('content_label')),'required_uploads':sorted(media.values()),
                     'source_api_sha256':hashlib.sha256(api_source.read_bytes()).hexdigest(),
                     'validation':{'scope':'imported-record; not rerun','label':scrub_paths(str(row.get('status','not provided'))),'current_install_tested':False}})
    out.mkdir(parents=True)
    for p,value in planned:write_new(p,value)
    write_new(out/'workflows/catalog.json',rows)
    write_new(out/'export-summary.json',{'workflows':len(rows),'inference_performed':False,'next':'Review paths, model/node metadata, graph semantics and required uploads before promoting this snapshot into the canonical repository.'})
    return {'snapshot':str(out),'workflows':len(rows),'modified_source':False}
